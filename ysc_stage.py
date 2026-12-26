# -*- coding: utf-8 -*-
"""YSC stage: parse `envupdate` lines into objects/state, edit fields,
sync the per-text `env` snapshots.

An envupdate line looks like

    ["envupdate", "update", [act1, act2, ..., {state}, ...], "revupdate", [...],
     "wait", {...}, "trans", {...}, "msgoff", 1]

`update` is a mixed list: action triplets ([op, name, class]) and state dicts
(self-identifying by name/class).  Text lines carry a snapshot of the same
state dicts under `line[1]["data"]` as [name, class, state].
"""
import copy
import re

__all__ = [
    'coerce',
    'ops', 'update_items', 'state_dicts', 'merge_state', 'replay', 'describe',
    'get_path', 'set_path', 'parse_tokens', 'parse_value', 'find_state',
    'attr_names', 'find_attr', 'add_attr', 'del_attr',
    'sync_snapshots', 'snapshot_entries', 'is_text_line', 'is_envupdate',
]

INDEX_RE = re.compile(r"\[(-?\d+)\]")


def is_text_line(item):
    return isinstance(item, list) and bool(item) and isinstance(item[0], int)


def is_envupdate(item):
    return isinstance(item, list) and item and item[0] == "envupdate"


def ops(line):
    """[(key, value)] of an envupdate payload, in file order."""
    body = line[1:]
    out = []
    i = 0
    while i < len(body):
        out.append((body[i], body[i + 1] if i + 1 < len(body) else None))
        i += 2
    return out


def update_items(line):
    for k, v in ops(line):
        if k == "update" and isinstance(v, list):
            return v
    return []


def state_dicts(line):
    """State dicts of one envupdate (update + revupdate), in order."""
    out = []
    for k, v in ops(line):
        if k not in ("update", "revupdate") or not isinstance(v, list):
            continue
        for item in v:
            if isinstance(item, dict):
                out.append((k, item))
    return out


def _merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)


def merge_state(state, item):
    name = str(item.get("name") or "")
    if not name:
        return
    ent = state.setdefault(name, {"class": None, "dict": {"name": name}})
    if item.get("class"):
        ent["class"] = item["class"]
    _merge(ent["dict"], item)


def replay(scene, upto=None):
    """Objects live at line index `upto` (inclusive), name -> {class, dict}."""
    state = {}
    for li, item in enumerate(scene.get("lines") or []):
        if upto is not None and li > upto:
            break
        if not is_envupdate(item):
            continue
        for k, v in ops(item):
            if k != "update" or not isinstance(v, list):
                continue
            for x in v:
                if isinstance(x, list) and x:
                    op = str(x[0])
                    name = str(x[1]) if len(x) > 1 else ""
                    if op == "new":
                        ent = state.setdefault(name, {"class": None, "dict": {"name": name}})
                        if len(x) > 2 and x[2]:
                            ent["class"] = str(x[2])
                    elif op == "del":
                        state.pop(name, None)
                    elif op == "ren" and len(x) > 2:
                        if name in state:
                            state[str(x[2])] = state.pop(name)
                elif isinstance(x, dict):
                    merge_state(state, x)
    return state


def _action_value(d, key):
    for a in (d.get("action") or []):
        if isinstance(a, list) and len(a) >= 2 and a[0] == key:
            return a[1]
    return None



def attr_names(d):
    """Fields you can pass to --set for this state dict.

    Top-level keys, plus every named entry of the `action` list."""
    out = [k for k in d if k != "action"]
    act = d.get("action")
    if isinstance(act, list):
        for a in act:
            if isinstance(a, list) and len(a) == 2 and isinstance(a[0], str):
                out.append(a[0])
    return out


def find_attr(d, name):
    """Resolve a friendly attribute name to a real path.

    `zoomx` -> `action[6][1]` when the value lives in the action list."""
    if name in d:
        return name
    act = d.get("action")
    if isinstance(act, list):
        for i, a in enumerate(act):
            if isinstance(a, list) and len(a) == 2 and a[0] == name:
                return "action[%d][1]" % i
    return None


def describe(ent):
    d = ent.get("dict") or {}
    cls = ent.get("class") or d.get("class") or "?"
    bits = []
    red = d.get("redraw") or {}
    img = red.get("imageFile") or {}
    if img.get("file"):
        bits.append(str(img["file"]))
    opt = img.get("options") or {}
    for k in ("dress", "face", "pose"):
        if opt.get(k) not in (None, ""):
            bits.append("%s=%s" % (k, opt[k]))
    if red.get("posName"):
        bits.append("pos=%s" % red["posName"])
    for k in ("xpos", "ypos", "zoomx", "zoomy", "visvalue", "opacity"):
        v = _action_value(d, k)
        if v is not None:
            bits.append("%s=%s" % (k, v))
    rep = d.get("replay") or {}
    if rep.get("filename"):
        bits.append("%s" % rep["filename"])
        vol = rep.get("volume")
        if vol is not None:
            bits.append("vol=%s" % vol)
    sm = d.get("showmode")
    if sm is not None:
        bits.append("show=%s" % sm)
    return "%-10s %-10s %s" % (d.get("name"), cls, "  ".join(bits))


def parse_tokens(path):
    """'redraw.imageFile.options.face' -> ['redraw','imageFile','options','face']
    indices are ints: 'action[2][1]' -> ['action', 2, 1]"""
    out = []
    for part in str(path).split("."):
        m = INDEX_RE.match(part)
        if m:
            out.append(int(m.group(1)))
            part = part[m.end():]
            if part.startswith("."):
                part = part[1:]
        if part:
            i = 0
            while True:
                m = INDEX_RE.search(part, i)
                if not m:
                    break
                head = part[i:m.start()]
                if head:
                    out.append(head)
                out.append(int(m.group(1)))
                i = m.end()
            tail = part[i:]
            if tail:
                out.append(tail)
    return out


def parse_value(raw):
    s = str(raw).strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    low = s.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "none"):
        return None
    if re.match(r'^-?0\d+$', s):
        # keep zero padded ids ('07' is a face id, not the number 7)
        return s
    try:
        return int(s, 0)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


def coerce(value, like):
    """Keep the type of the value we are replacing (face '07' stays a string)."""
    if like is None or isinstance(like, bool):
        return value
    if isinstance(like, str):
        if isinstance(value, bool):
            return 'true' if value else 'false'
        return value if isinstance(value, str) else ('%g' % value if isinstance(value, float) else str(value))
    if isinstance(like, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            return value
    if isinstance(like, int):
        try:
            return int(value)
        except (TypeError, ValueError):
            return value
    return value


def get_path(obj, path):
    cur = obj
    for tok in parse_tokens(path):
        if isinstance(tok, int):
            if not isinstance(cur, list) or not (-len(cur) <= tok < len(cur)):
                raise SystemExit("path %r: no index %d" % (path, tok))
            cur = cur[tok]
        else:
            if not isinstance(cur, dict) or tok not in cur:
                raise SystemExit("path %r: no key %r" % (path, tok))
            cur = cur[tok]
    return cur


def set_path(obj, path, value):
    toks = parse_tokens(path)
    if not toks:
        raise SystemExit("empty path")
    cur = obj
    for i, tok in enumerate(toks[:-1]):
        nxt = toks[i + 1]
        if isinstance(tok, int):
            if not isinstance(cur, list) or not (-len(cur) <= tok < len(cur)):
                raise SystemExit("path %r: no index %d" % (path, tok))
            cur = cur[tok]
        else:
            if not isinstance(cur, dict):
                raise SystemExit("path %r: %r is not a dict" % (path, tok))
            if tok not in cur:
                cur[tok] = [] if isinstance(nxt, int) else {}
            cur = cur[tok]
    last = toks[-1]
    if isinstance(last, int):
        if not isinstance(cur, list) or not (-len(cur) <= last < len(cur)):
            raise SystemExit("path %r: no index %d" % (path, last))
        cur[last] = value
    else:
        if not isinstance(cur, dict):
            raise SystemExit("path %r: %r is not a dict" % (path, last))
        cur[last] = value
    return value


def find_state(line, name=None, cls=None, section=None):
    """State dicts of one envupdate matching name/class/section ('update' or 'revupdate')."""
    out = []
    for sec, d in state_dicts(line):
        if section and sec != section:
            continue
        if name and str(d.get("name")) != str(name):
            continue
        if cls and str(d.get("class")) != str(cls):
            continue
        out.append(d)
    return out


def snapshot_entries(line):
    """[(name, class, dict)] from a text line's env snapshot."""
    out = []
    if not is_text_line(line) or len(line) < 2 or not isinstance(line[1], dict):
        return out
    for item in line[1].get("data") or []:
        if isinstance(item, list) and len(item) >= 3 and isinstance(item[2], dict):
            out.append((str(item[0]), str(item[1]), item[2]))
    return out



def add_attr(d, name, value):
    """Append a new [name, value] pair to the action list."""
    if name in d:
        raise SystemExit("attribute %r already exists: use --set to change it" % name)
    act = d.get("action")
    if act is None:
        act = []
        d["action"] = act
    if not isinstance(act, list):
        raise SystemExit("'action' is not a list")
    for a in act:
        if isinstance(a, list) and len(a) == 2 and a[0] == name:
            raise SystemExit("action %r already exists: use --set to change it" % name)
    act.append([name, value])
    return "action[%d][1]" % (len(act) - 1)


def del_attr(d, name):
    """Delete a top-level key or an action entry."""
    if name in d:
        del d[name]
        return name
    act = d.get("action")
    if isinstance(act, list):
        for i, a in enumerate(act):
            if isinstance(a, list) and len(a) == 2 and a[0] == name:
                del act[i]
                return "action[%d]" % i
    raise SystemExit("no attribute %r on this object" % name)


def sync_snapshots(scene, start, name, cls, path, value, limit=None, attr=None, mode="set"):
    """Copy one field into later text-line snapshots until the object changes it.

    `attr` is the friendly name (e.g. `zoomx`); when given, each snapshot resolves
    it on its own (the action list index can differ between snapshots)."""
    lines = scene.get("lines") or []
    changed = []
    for li in range(start + 1, len(lines)):
        item = lines[li]
        if is_envupdate(item):
            stop = False
            for d in find_state(item, name=name):
                real = (find_attr(d, attr) if attr else path)
                if not real:
                    continue
                try:
                    get_path(d, real)
                except SystemExit:
                    continue
                stop = True
                break
            if stop:
                # the object re-sets this field here: stop mirroring
                return changed
            continue
        for n, c, d in snapshot_entries(item):
            if n != name:
                continue
            if cls and c != cls:
                continue
            if mode == "add":
                if attr and find_attr(d, attr) is None:
                    try:
                        add_attr(d, attr, copy.deepcopy(value))
                    except SystemExit:
                        continue
                    changed.append(li)
                    if limit and len(changed) >= limit:
                        return changed
                continue
            if mode == "del":
                if attr and find_attr(d, attr) is not None:
                    try:
                        del_attr(d, attr)
                    except SystemExit:
                        continue
                    changed.append(li)
                    if limit and len(changed) >= limit:
                        return changed
                continue
            real = (find_attr(d, attr) if attr else path)
            if not real:
                continue
            try:
                old = get_path(d, real)
            except SystemExit:
                continue
            if old != value:
                set_path(d, real, copy.deepcopy(value))
                changed.append(li)
                if limit and len(changed) >= limit:
                    return changed
    return changed

