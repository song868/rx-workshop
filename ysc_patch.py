# -*- coding: utf-8 -*-
"""YSC patches (YSP 2): declarative, anchor-checked edits on a .scn entry.

Syntax (line based, '#' comments):

    #YSP 2
    entry 【共通】01.ks.scn
    base 9f1c... (optional sha256 of the base entry; refuses other builds)
    scene *chapter1-1
    set 2 "new text"
    set 2 as "辉耶" "new text with speaker"
    insert after 2 "inserted narration"
    insert after 2 as "辉耶" "inserted with speaker"
    insert after 2 as none "explicit narration"
    cmd after 2 ["delay", 300]
    delete 5
    speaker 3 "辉耶"
    speaker 3 none
    jump *part_002
    jump 【 comum... 】01.ks *part_002

Every patch is applied to the PSB tree of the base entry.  After writing, the
result is re-read and compared with the base; only the whitelisted leaf paths
(text body, speaker, character count, line reference count, nexts) may differ.
Anything else fails the gate, so a patch can never silently corrupt unrelated
parts of the script.
"""
import copy
import hashlib
import json
import re

import ysc_io
import ysc_lang

ENTRY_RE = re.compile(r'^entry\s+(.+?)\s*$')
BASE_RE = re.compile(r'^base\s+([0-9a-fA-F]{64})\s*$')
SCENE_RE = re.compile(r'^scene\s+(\S+)\s*$')
SET_RE = re.compile(
    r'^set\s+(\d+)(?:\s+as\s+("(?:[^"\\]|\\.)*"|none))?\s+("(?:[^"\\]|\\.)*")\s*$')
INSERT_RE = re.compile(
    r'^insert\s+after\s+(\d+)(?:\s+as\s+("(?:[^"\\]|\\.)*"|none))?\s+("(?:[^"\\]|\\.)*")\s*$')
CMD_RE = re.compile(r'^cmd\s+after\s+(\d+)\s+(\[.*\])\s*$')
DELETE_RE = re.compile(r'^delete\s+(\d+)\s*$')
SPEAKER_RE = re.compile(r'^speaker\s+(\d+)\s+("(?:[^"\\]|\\.)*"|none)\s*$')
JUMP_RE = re.compile(r'^jump\s+(\S+)(?:\s+(\S+))?\s*$')
LANG_RE = re.compile(r'^lang\s+(\S+)\s*$')

EXPECTED_RE = re.compile(
    r'\$\.scenes\[\d+\]\.(?:'
    r'texts\[\d+\]\[0\]'                    # speaker change
    r'|texts\[\d+\]\[1\]\[\d+\]\[\d+\]'      # text body / count (any language)
    r'|texts: len \d+ != \d+'               # appended text entry
    r'|lines: len \d+ != \d+'               # inserted / deleted line reference
    r'|nexts(?:\[.*\])?'                    # jump rewrote nexts
    r')')


def _unquote(tok):
    if tok == 'none':
        return None
    body = tok[1:-1]
    return re.sub(r'\\(.)', lambda m: {'n': '\n', 't': '\t'}.get(m.group(1), m.group(1)), body)


def parse(text):
    """Return [{'entry': name_or_None, 'ops': [...], 'langs': {...}}, ...].

    Ops are 7-tuples (kind, scene, idx, speaker, text, lineno, lang); lang is
    the code from the last 'lang <code>' directive (None means jp).
    """
    blocks = []
    cur = {'entry': None, 'ops': [], 'langs': set(), 'base': None}
    blocks.append(cur)
    scene = None
    lang = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith('#'):
            continue
        m = BASE_RE.match(s)
        if m:
            cur['base'] = m.group(1).lower()
            continue
        m = ENTRY_RE.match(s)
        if m:
            name = m.group(1)
            if cur['entry'] is not None and not cur['ops']:
                cur['entry'] = name
            else:
                cur = {'entry': name, 'ops': [], 'langs': set(), 'base': None}
                blocks.append(cur)
                scene = None
                lang = None
            continue
        m = SCENE_RE.match(s)
        if m:
            scene = m.group(1)
            continue
        m = LANG_RE.match(s)
        if m:
            lang = m.group(1)
            continue
        m = SET_RE.match(s)
        if m:
            cur['ops'].append(('set', scene, int(m.group(1)),
                               None if m.group(2) is None else _unquote(m.group(2)),
                               _unquote(m.group(3)), lineno, lang))
            cur['langs'].add(lang)
            continue
        m = INSERT_RE.match(s)
        if m:
            cur['ops'].append(('insert', scene, int(m.group(1)),
                               None if m.group(2) is None else _unquote(m.group(2)),
                               _unquote(m.group(3)), lineno, lang))
            cur['langs'].add(lang)
            continue
        m = CMD_RE.match(s)
        if m:
            try:
                payload = json.loads(m.group(2))
            except ValueError as exc:
                raise SystemExit('patch:%d: bad JSON command (%s)' % (lineno, exc))
            if not isinstance(payload, list) or not payload or not isinstance(payload[0], str):
                raise SystemExit('patch:%d: command must be a JSON array starting with an opcode' % lineno)
            cur['ops'].append(('cmd', scene, int(m.group(1)), payload, None, lineno, lang))
            cur['langs'].add(lang)
            continue
        m = DELETE_RE.match(s)
        if m:
            cur['ops'].append(('delete', scene, int(m.group(1)), None, None, lineno, lang))
            cur['langs'].add(lang)
            continue
        m = SPEAKER_RE.match(s)
        if m:
            cur['ops'].append(('speaker', scene, int(m.group(1)), _unquote(m.group(2)), None, lineno, lang))
            continue
        m = JUMP_RE.match(s)
        if m:
            a, b = m.group(1), m.group(2)
            if b is None:
                cur['ops'].append(('jump', scene, 0, None, a, lineno, lang))
            else:
                cur['ops'].append(('jump', scene, 0, a, b, lineno, lang))
            continue
        raise SystemExit('patch:%d: cannot parse %r' % (lineno, s))
    return [b for b in blocks if b['entry'] is not None or b['ops']]


def _scene_of(root, label):
    for sc in root.get('scenes') or []:
        if isinstance(sc, dict) and str(sc.get('label')) == label:
            return sc
    raise SystemExit('no scene %r in base file' % label)


def _plain(raw):
    return raw[3:] if raw.startswith('%n;') else raw


def digest(data):
    """sha256 of raw bytes, as written in a 'base' anchor line."""
    return hashlib.sha256(data).hexdigest()


def payload_head(payload, width=44):
    """Readable one-line rendering of a raw command payload."""
    head = payload[0]
    rest = payload[1:]
    body = json.dumps(rest, ensure_ascii=False) if rest else ''
    text = ('%s %s' % (head, body)).strip()
    return text if len(text) <= width else text[:width - 3] + '...'


def _set_text(entry, text, li=0):
    """Replace one language variant, returning a fresh entry (shared nodes safe)."""
    return ysc_lang.set_text(entry, li, text)


def apply_ops(root, ops):
    done = []
    for op in ops:
        kind, scene, idx, speaker, text, lineno = op[:6]
        lang = op[6] if len(op) > 6 else None
        li = ysc_lang.index_of(root, lang)
        tag = '' if li == 0 else (' [%s]' % ysc_lang.codes(root)[li])
        sc = _scene_of(root, scene)
        texts = sc.setdefault('texts', [])
        lines = sc.setdefault('lines', [])
        if kind == 'jump':
            if speaker is not None:          # 'jump <storage> <target>'
                storage, target = speaker, text
            else:                            # 'jump <target>' -> same storage
                storage, target = root.get('name'), text
            if not storage:
                raise SystemExit('patch:%d: no storage name for jump' % lineno)
            sc['nexts'] = [{'storage': storage, 'target': target, 'type': 0}]
            done.append('jump    %-16s -> %s %s' % (scene, storage, target))
            continue
        if kind == 'cmd':
            if idx == 0:
                lines.insert(0, copy.deepcopy(speaker))
                done.append('cmd     %-16s at the top -> %s' % (scene, payload_head(speaker)))
                continue
            if not (1 <= idx <= len(texts)):
                raise SystemExit('patch:%d: text index %d out of range 1..%d' % (lineno, idx, len(texts)))
            pos = None
            for i, item in enumerate(lines):
                if isinstance(item, int) and item == idx:
                    pos = i
                    break
            if pos is None:
                raise SystemExit('patch:%d: text #%d is not referenced by any line' % (lineno, idx))
            lines.insert(pos + 1, copy.deepcopy(speaker))
            done.append('cmd     %-16s after #%-4d -> %s' % (scene, idx, payload_head(speaker)))
            continue
        if not (1 <= idx <= len(texts)):
            raise SystemExit('patch:%d: text index %d out of range 1..%d' % (lineno, idx, len(texts)))
        if kind == 'set':
            texts[idx - 1] = _set_text(texts[idx - 1], text, li)
            if speaker is not None:
                texts[idx - 1][0] = speaker
            done.append('set     %-16s #%-4d%s %s' % (scene, idx, tag, text[:50]))
        elif kind == 'speaker':
            texts[idx - 1][0] = speaker
            done.append('speaker %-16s #%-4d %s' % (scene, idx, speaker))
        elif kind == 'insert':
            tmpl = copy.deepcopy(texts[idx - 1])
            if speaker is not None:
                tmpl[0] = speaker
            tmpl = _set_text(tmpl, text, li)
            texts.append(tmpl)
            new_idx = len(texts)
            pos = None
            for i, item in enumerate(lines):
                if isinstance(item, int) and item == idx:
                    pos = i
                    break
            if pos is None:
                raise SystemExit('patch:%d: text #%d is not referenced by any line' % (lineno, idx))
            lines.insert(pos + 1, new_idx)
            done.append('insert  %-16s after #%-4d -> #%d%s %s' % (scene, idx, new_idx, tag, text[:50]))
        elif kind == 'delete':
            pos = None
            for i, item in enumerate(lines):
                if isinstance(item, int) and item == idx:
                    pos = i
                    break
            if pos is None:
                raise SystemExit('patch:%d: text #%d is not referenced by any line' % (lineno, idx))
            del lines[pos]
            done.append('delete  %-16s pos %-4d (text #%d kept as dead entry)' % (scene, pos, idx))
    return done


LINE_EDIT_RE = re.compile(r'^\$\.scenes\[\d+\]\.lines\[\d+\]: ')


def gate(base, patched, limit=200, allow_line_edits=False):
    d = ysc_io.diff(base, patched, limit=limit)

    def ok(x):
        if EXPECTED_RE.match(x):
            return True
        return allow_line_edits and LINE_EDIT_RE.match(x) is not None

    unexpected = [x for x in d if not ok(x)]
    return d, unexpected


def compile_on_root(base_root, ops):
    """Apply ops to a fresh copy of base_root and return (work_root, done)."""
    work = copy.deepcopy(base_root)
    done = apply_ops(work, ops)
    return work, done


def verify_written(work, out_path, ver, enc):
    n = ysc_io.write(out_path, work, version=ver, encrypted=enc)
    _, back = ysc_io.load(out_path)
    fidelity = ysc_io.diff(work, back, limit=50)
    return n, back, fidelity


def _header(path):
    import struct
    with open(path, 'rb') as f:
        head = f.read(12)
    sig, ver, enc, hl = struct.unpack_from('<IHHI', head, 0)
    if sig != 0x425350:
        raise SystemExit('not a PSB file: %s' % path)
    return ver, enc
