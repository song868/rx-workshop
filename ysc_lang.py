# -*- coding: utf-8 -*-
"""YSC language layer: multi-language PSB text access.

A PSB text entry looks like [speaker, variants, ..., ...] where 'variants' is
one list per language:  [None, raw, char_count] (+ optional extra copies).

  single-language files:  variants = [[None, raw, n]]              -> jp only
  HikariField official:   variants = [jp, en, cn, tw]              -> index 0..3
  languages list (root['languages']) names index 1.. in order.

All edits replace the variant list instead of mutating it: the PSB reader
shares identical nodes (cn and tw are often the very same object), so an
in-place write to one language would silently rewrite the others.
"""

JP = 'jp'


def plain(raw):
    """Strip the '%n;' page-break prefix used by the ruby/name markup."""
    if isinstance(raw, str) and raw.startswith('%n;'):
        return raw[3:]
    return raw


def codes(root):
    """Ordered language codes; index in this list == variant index."""
    out = [JP]
    langs = root.get('languages') if isinstance(root, dict) else None
    if isinstance(langs, list):
        out.extend(str(x) for x in langs)
    return out


def index_of(root, name):
    """Language name -> variant index. Accepts None/''/'jp' for 0."""
    if name in (None, '', JP, 'ja'):
        return 0
    cs = codes(root)
    if name in cs:
        return cs.index(name)
    raise SystemExit('unknown language %r (available: %s)' % (name, ', '.join(cs)))


def variants(entry):
    """The per-language variant list of a text entry, or None."""
    if not isinstance(entry, (list, tuple)) or len(entry) < 2:
        return None
    v = entry[1]
    if isinstance(v, list) and v and isinstance(v[0], list):
        return v
    return None


def count_of(entry, li=None):
    vs = variants(entry)
    if vs is None:
        return 0
    idxs = range(len(vs)) if li is None else [li]
    for i in idxs:
        if i < len(vs) and len(vs[i]) > 2 and isinstance(vs[i][2], int):
            return vs[i][2]
    return 0


def get_text(entry, li=0, fallback=True):
    """Text of language index li; falls back to jp when empty/missing."""
    vs = variants(entry)
    if vs is None:
        return ''
    if 0 <= li < len(vs):
        raw = vs[li][1] if len(vs[li]) > 1 else None
        if isinstance(raw, str) and raw:
            return raw
    if fallback and li != 0:
        return get_text(entry, 0, fallback=False)
    return ''


def has_lang(entry, li):
    vs = variants(entry)
    return bool(vs) and 0 <= li < len(vs) and isinstance(vs[li][1], str) and bool(vs[li][1])


def make_variant(v, text):
    """Clone one variant shell with a new body and synced char count."""
    nv = list(v) if isinstance(v, list) else [None, '', 0]
    while len(nv) < 3:
        nv.append(0 if len(nv) == 2 else None)
    nv[1] = text
    nv[2] = len(plain(text))
    if len(nv) >= 5:            # jp entries keep two extra plain copies
        nv[3] = plain(text)
        nv[4] = plain(text)
    return nv


def set_text(entry, li, text):
    """Return entry with language li replaced (shared nodes stay untouched)."""
    vs = variants(entry)
    if vs is None:
        raise SystemExit('text entry has no language variants')
    if not (0 <= li < len(vs)):
        raise SystemExit('language index %d not present (entry has %d variants)' % (li, len(vs)))
    new_vs = list(vs)
    new_vs[li] = make_variant(vs[li], text)
    out = list(entry) if isinstance(entry, (list, tuple)) else entry
    out[1] = new_vs
    return out


def set_speaker(entry, speaker):
    out = list(entry)
    out[0] = speaker
    return out


def grow(entry, n):
    """Extend the variant list to n shells (a file may gain a language later)."""
    vs = variants(entry)
    if vs is None or len(vs) >= n:
        return list(entry) if isinstance(entry, (list, tuple)) else entry
    shape = next((v for v in vs if isinstance(v, list) and len(v) == 3), None)
    new_vs = list(vs)
    while len(new_vs) < n:
        new_vs.append(list(shape) if shape is not None else [None, '', 0])
    out = list(entry)
    out[1] = new_vs
    return out


def fill_languages(entry, text, targets=None, total=None):
    """Write the same text into every target variant.

    targets=None means every variant (growing the list to `total` when the file
    knows more languages than this entry carries). Char counts are kept in sync
    per language, and shared nodes stay untouched (set_text copies).
    """
    vs = variants(entry)
    if vs is None:
        raise SystemExit('text entry has no language variants')
    n = max(total or 0, len(vs))
    out = grow(entry, n) if n > len(vs) else (
        list(entry) if isinstance(entry, (list, tuple)) else entry)
    for li in (range(n) if targets is None else sorted(set(targets))):
        if 0 <= li < n:
            out = set_text(out, li, text)
    return out


def guard(base, patched, allowed):
    """Verify every language except the allowed one(s) is identical to base.

    allowed may be an int variant index or a collection of them.
    Returns a list of human readable violations (empty == isolated).
    """
    allowed = {allowed} if isinstance(allowed, int) else set(allowed)
    bad = []
    sb = base.get('scenes') or []
    sp = patched.get('scenes') or []
    for i, (a, b) in enumerate(zip(sb, sp)):
        label = a.get('label') if isinstance(a, dict) else i
        ta = a.get('texts') or [] if isinstance(a, dict) else []
        tb = b.get('texts') or [] if isinstance(b, dict) else []
        if len(ta) != len(tb):
            bad.append('scene %s: text count %d -> %d' % (label, len(ta), len(tb)))
            continue
        for j, (x, y) in enumerate(zip(ta, tb)):
            vx, vy = variants(x), variants(y)
            if vx is None or vy is None:
                continue
            for k in range(min(len(vx), len(vy))):
                if k in allowed:
                    continue
                if not _same(vx[k], vy[k]):
                    bad.append('scene %s text #%d language[%d] changed: %r -> %r'
                               % (label, j + 1, k, vx[k][1] if len(vx[k]) > 1 else None,
                                  vy[k][1] if len(vy[k]) > 1 else None))
                    if len(bad) >= 20:
                        return bad
    return bad


def _same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b
