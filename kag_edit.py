# -*- coding: utf-8 -*-
"""Span-level edits for KAG .ks with a byte-level isolation gate."""

import os
import shutil

import kag_io
import kag_parse


def _rebuild_tag(tag, changes):
    parts = []
    for a in tag.args:
        if a.key in changes:
            q = a.quote or ''
            prefix = (a.key + '=') if a.key else ''
            parts.append(prefix + q + changes[a.key] + q)
        else:
            parts.append(a.raw)
    if not parts:
        return '[' + tag.name + ']'
    return '[' + tag.name + ' ' + ' '.join(parts) + ']'


def set_text(doc, no, text):
    """Replace a plain message line (no inline tags)."""
    if not (1 <= no <= len(doc.lines)):
        raise SystemExit('line %d out of range (file has %d lines)' % (no, len(doc.lines)))
    ln = doc.lines[no - 1]
    parsed = kag_parse.parse_line(no, ln.text, ln.eol)
    if parsed.kind != 'message':
        raise SystemExit('line %d is %s, not a message line' % (no, parsed.kind))
    if parsed.tags:
        raise SystemExit('line %d has %d inline tag(s); edit a plain line for now' % (no, len(parsed.tags)))
    ln.text = text


def set_attr(doc, no, tag_name, attr, value):
    if not (1 <= no <= len(doc.lines)):
        raise SystemExit('line %d out of range (file has %d lines)' % (no, len(doc.lines)))
    ln = doc.lines[no - 1]
    parsed = kag_parse.parse_line(no, ln.text, ln.eol)
    cand = [t for t in parsed.tags if (tag_name is None or t.name == tag_name)]
    cand = [t for t in cand if t.arg(attr) is not None]
    if not cand:
        raise SystemExit('line %d has no tag with attribute %s' % (no, attr))
    tag = cand[0]
    new_tag = _rebuild_tag(tag, {attr: value})
    ln.text = ln.text[:tag.start] + new_tag + ln.text[tag.end:]
    return tag.name


def _lines_equal_except(a, b, skip):
    if len(a) != len(b):
        return False, 'line count %d != %d' % (len(a), len(b))
    for i, (x, y) in enumerate(zip(a, b), 1):
        if i == skip:
            continue
        if x.text != y.text or x.eol != y.eol:
            return False, 'line %d differs' % i
    return True, ''


def write_checked(src_doc, out_path, no):
    """Write and verify that only line `no` changed; returns (ok, message)."""
    data = src_doc.encode()
    d = os.path.dirname(os.path.abspath(out_path))
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = out_path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, out_path)
    back = kag_io.read(out_path)
    ok, why = _lines_equal_except(src_doc.lines, back.lines, no)
    if not ok:
        return False, why
    # reparse the edited file to make sure the line is still valid
    kf = kag_parse.parse_file(out_path)
    bad = []
    for ln in kf.lines:
        if ln.kind in ('tag', 'message'):
            for t in ln.tags:
                if not t.balanced:
                    bad.append((ln.no, t.raw[:40]))
    if bad:
        return False, 'unbalanced tag at line %d' % bad[0][0]
    return True, ''
