# -*- coding: utf-8 -*-
"""KAG (.ks) lexer / parser / index.  Read-only front end for kag.py."""

import os
import re
import json
import collections

import kag_io

TAG_NAME_RE = re.compile(r'[A-Za-z0-9_]+')
LABEL_RE = re.compile(r'\*([^\s|]+)')
ATTR_SPLIT_RE = re.compile(r'[ \t]+')


class Arg(object):
    __slots__ = ('key', 'value', 'quote', 'raw')

    def __init__(self, key, value, quote, raw):
        self.key = key
        self.value = value
        self.quote = quote
        self.raw = raw

    def __repr__(self):
        return 'Arg(%r=%r)' % (self.key, self.value)


class Tag(object):
    __slots__ = ('raw', 'start', 'end', 'name', 'args', 'balanced')

    def __init__(self, raw, start, end, name, args, balanced=True):
        self.raw = raw
        self.start = start
        self.end = end
        self.name = name
        self.args = args
        self.balanced = balanced

    def arg(self, key, default=None):
        for a in self.args:
            if a.key == key:
                return a.value
        return default

    def __repr__(self):
        return 'Tag(%s, %d args)' % (self.name, len(self.args))


def _unquote(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        q = value[0]
        inner = value[1:-1]
        inner = inner.replace('\\\\' + q, q)
        return inner, q
    return value, ''


def split_args(body):
    """Split "a=1 b='x y' flag" into Args; quotes keep spaces."""
    args = []
    i = 0
    n = len(body)
    while i < n:
        while i < n and body[i] in ' \t':
            i += 1
        if i >= n:
            break
        start = i
        quote = None
        while i < n:
            c = body[i]
            if quote:
                if c == '\\':
                    i += 2
                    continue
                if c == quote:
                    quote = None
                i += 1
                continue
            if c in ('"', "'"):
                quote = c
                i += 1
                continue
            if c in ' \t':
                break
            i += 1
        token = body[start:i]
        if not token:
            continue
        key = None
        value = token
        # split on first '=' that is not inside quotes
        q = None
        cut = -1
        for k, ch in enumerate(token):
            if q:
                if ch == q:
                    q = None
                continue
            if ch in ('"', "'"):
                q = ch
                continue
            if ch == '=':
                cut = k
                break
        if cut > 0:
            key = token[:cut]
            value = token[cut + 1:]
        value, quote = _unquote(value)
        args.append(Arg(key, value, quote, token))
    return args


def _parse_tag(raw, start, end, balanced=True):
    body = raw[1:-1] if raw.endswith(']') else raw[1:]
    m = TAG_NAME_RE.match(body)
    if not m:
        return Tag(raw, start, end, '', [], balanced)
    name = m.group(0)
    rest = body[m.end():]
    return Tag(raw, start, end, name, split_args(rest), balanced)


def find_tags(line):
    """Return (tags, balanced). Brackets inside quotes are ignored."""
    tags = []
    i = 0
    n = len(line)
    while i < n:
        j = line.find('[', i)
        if j < 0:
            break
        depth = 0
        quote = None
        k = j
        end = -1
        while k < n:
            c = line[k]
            if quote:
                if c == '\\':
                    k += 2
                    continue
                if c == quote:
                    quote = None
                k += 1
                continue
            if c in ('"', "'"):
                quote = c
                k += 1
                continue
            if c == '[':
                depth += 1
            elif c == ']':
                depth -= 1
                if depth == 0:
                    end = k + 1
                    break
            k += 1
        if end < 0:
            tags.append(_parse_tag(line[j:], j, n, False))
            return tags, False
        tags.append(_parse_tag(line[j:end], j, end, True))
        i = end
    return tags, True


class KLine(object):
    __slots__ = ('no', 'text', 'eol', 'kind', 'tags', 'label', 'cmd', 'cmd_args')

    def __init__(self, no, text, eol, kind, tags=None, label=None, cmd=None, cmd_args=None):
        self.no = no
        self.text = text
        self.eol = eol
        self.kind = kind
        self.tags = tags or []
        self.label = label
        self.cmd = cmd
        self.cmd_args = cmd_args or []

    def plain(self):
        """Message text with inline tags removed."""
        if not self.tags:
            return self.text
        out = []
        pos = 0
        for t in self.tags:
            out.append(self.text[pos:t.start])
            pos = t.end
        out.append(self.text[pos:])
        return ''.join(out)

    def __repr__(self):
        return 'KLine(%d, %s)' % (self.no, self.kind)


def parse_line(no, text, eol):
    stripped = text.lstrip()
    if not stripped:
        return KLine(no, text, eol, 'blank')
    if stripped.startswith(';'):
        return KLine(no, text, eol, 'comment')
    if stripped.startswith('*'):
        m = LABEL_RE.match(stripped)
        label = m.group(1) if m else ''
        return KLine(no, text, eol, 'label', label=label)
    if stripped.startswith('@'):
        body = stripped[1:]
        m = TAG_NAME_RE.match(body)
        cmd = m.group(0) if m else ''
        rest = body[m.end():] if m else ''
        return KLine(no, text, eol, 'command', cmd=cmd, cmd_args=split_args(rest))
    tags, balanced = find_tags(text)
    if tags and not balanced:
        return KLine(no, text, eol, 'message', tags=tags)
    visible = text
    for t in reversed(tags):
        visible = visible[:t.start] + visible[t.end:]
    if tags and not visible.strip():
        return KLine(no, text, eol, 'tag', tags=tags)
    if tags:
        return KLine(no, text, eol, 'message', tags=tags)
    return KLine(no, text, eol, 'message')


class KFile(object):
    def __init__(self, path, doc, lines):
        self.path = path
        self.doc = doc
        self.lines = lines
        self.labels = collections.OrderedDict()
        for ln in lines:
            if ln.kind == 'label' and ln.label:
                self.labels.setdefault(ln.label, ln)

    def name(self):
        return os.path.basename(self.path)


def parse_file(path):
    doc = kag_io.read(path)
    lines = []
    for i, ln in enumerate(doc.lines, 1):
        lines.append(parse_line(i, ln.text, ln.eol))
    return KFile(path, doc, lines)


def iter_ks(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, _dirs, files in os.walk(p):
                for f in files:
                    if f.lower().endswith('.ks'):
                        out.append(os.path.join(root, f))
        elif os.path.isfile(p):
            out.append(p)
    return sorted(set(out))


def _is_dynamic(value):
    if value is None:
        return False
    v = value.strip()
    if not v:
        return False
    return any(ch in v for ch in '&%+?()') or v.startswith(('"', "'"))


def _refs(kfile):
    refs = []
    for ln in kfile.lines:
        if ln.kind == 'tag':
            for t in ln.tags:
                st = t.arg('storage')
                tg = t.arg('target')
                if st is None and tg is None:
                    continue
                refs.append({
                    'line': ln.no, 'tag': t.name, 'storage': st, 'target': tg,
                    'dynamic': _is_dynamic(st) or _is_dynamic(tg),
                })
        elif ln.kind == 'command' and ln.cmd in ('call', 'jump', 'next', 'goto', 'sysjump'):
            st = tg = None
            for a in ln.cmd_args:
                if a.key == 'storage':
                    st = a.value
                elif a.key == 'target':
                    tg = a.value
            if st is not None or tg is not None:
                refs.append({'line': ln.no, 'tag': '@' + ln.cmd, 'storage': st, 'target': tg,
                             'dynamic': _is_dynamic(st) or _is_dynamic(tg)})
    return refs


def index(paths):
    files = iter_ks(paths)
    data = []
    tag_counter = collections.Counter()
    total_labels = total_refs = total_dyn = 0
    for p in files:
        kf = parse_file(p)
        refs = _refs(kf)
        for ln in kf.lines:
            if ln.kind in ('tag', 'message'):
                for t in ln.tags:
                    tag_counter[t.name] += 1
        item = {
            'file': p,
            'name': kf.name(),
            'lines': len(kf.lines),
            'labels': list(kf.labels.keys()),
            'refs': refs,
            'tags': collections.Counter(t.name for ln in kf.lines for t in ln.tags).most_common(),
            'messages': sum(1 for ln in kf.lines if ln.kind == 'message' and ln.plain().strip()),
        }
        total_labels += len(kf.labels)
        total_refs += len(refs)
        total_dyn += sum(1 for r in refs if r['dynamic'])
        data.append(item)
    return {
        'files': data, 'tags': tag_counter.most_common(),
        'totals': {'files': len(files), 'labels': total_labels, 'refs': total_refs,
                   'dynamic': total_dyn},
    }


def check_files(paths):
    files = iter_ks(paths)
    kfs = [parse_file(p) for p in files]
    by_name = {kf.name(): kf for kf in kfs}
    problems = []
    for kf in kfs:
        for ln in kf.lines:
            if ln.kind in ('tag', 'message'):
                for t in ln.tags:
                    if not t.balanced:
                        problems.append((kf.name(), ln.no, 'unbalanced tag: ' + t.raw[:60]))
        seen = {}
        for ln in kf.lines:
            if ln.kind == 'label' and ln.label:
                if ln.label in seen:
                    problems.append((kf.name(), ln.no, 'duplicate label *%s (first at line %d)' % (ln.label, seen[ln.label])))
                else:
                    seen[ln.label] = ln.no
        for r in _refs(kf):
            if r['dynamic']:
                continue
            tg = r['target']
            if tg and tg.startswith('*'):
                name = tg[1:]
                st = r['storage']
                target_file = kf
                if st and not st.endswith('.ks'):
                    st2 = st + '.ks'
                else:
                    st2 = st
                if st2 and os.path.basename(st2) != kf.name():
                    cand = by_name.get(os.path.basename(st2))
                    if cand is not None:
                        target_file = cand
                    else:
                        problems.append((kf.name(), r['line'], 'storage %s not in scanned set (tag %s)' % (st, r['tag'])))
                        continue
                if name not in target_file.labels:
                    problems.append((kf.name(), r['line'], 'label *%s not found (tag %s -> %s)' % (name, r['tag'], st or kf.name())))
    return kfs, problems

def label_at(kf):
    """Map line number -> enclosing label (None before the first label)."""
    cur = None
    out = {}
    for ln in kf.lines:
        if ln.kind == 'label' and ln.label:
            cur = ln.label
        out[ln.no] = cur
    return out


def messages(kf, label=None):
    """Dialogue lines (message kind with non-empty plain text)."""
    ctx = label_at(kf)
    out = []
    for ln in kf.lines:
        if ln.kind != 'message':
            continue
        text = ln.plain().strip()
        if not text:
            continue
        cur = ctx.get(ln.no)
        if label and cur != label.lstrip('*'):
            continue
        out.append({'line': ln.no, 'label': cur, 'text': text,
                    'tags': [t.name for t in ln.tags]})
    return out


def graph(paths):
    """Label-level graph from static refs."""
    files = iter_ks(paths)
    kfs = [parse_file(p) for p in files]
    by_name = {kf.name(): kf for kf in kfs}
    nodes = []
    seen = set()
    for kf in kfs:
        for lab in list(kf.labels) + ['<entry>']:
            key = (kf.name(), lab)
            seen.add(key)
            nodes.append({'id': '%s|%s' % key, 'file': kf.name(), 'label': lab,
                          'entry': lab == '<entry>'})
    edges = []
    for kf in kfs:
        ctx = label_at(kf)
        for r in _refs(kf):
            if r['dynamic']:
                edges.append({'from': '%s|%s' % (kf.name(), ctx.get(r['line']) or '<entry>'),
                              'to': '?', 'kind': 'dynamic', 'tag': r['tag'], 'line': r['line']})
                continue
            st = r['storage']
            tg = r['target']
            dst_file = kf.name()
            if st and not st.endswith('.ks'):
                st2 = st + '.ks'
            else:
                st2 = st
            if st2:
                dst_file = os.path.basename(st2)
            if tg and tg.startswith('*'):
                lab = tg[1:]
                if (dst_file, lab) not in seen:
                    edges.append({'from': '%s|%s' % (kf.name(), ctx.get(r['line']) or '<entry>'),
                                  'to': '%s|%s' % (dst_file, lab), 'kind': 'missing',
                                  'tag': r['tag'], 'line': r['line']})
                    continue
                dst = '%s|%s' % (dst_file, lab)
            else:
                dst = '%s|<entry>' % dst_file
            edges.append({'from': '%s|%s' % (kf.name(), ctx.get(r['line']) or '<entry>'),
                          'to': dst, 'kind': 'ref', 'tag': r['tag'], 'line': r['line']})
    return {'nodes': nodes, 'edges': edges, 'files': [kf.name() for kf in kfs]}
