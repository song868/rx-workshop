# -*- coding: utf-8 -*-
"""YSC IO: PSB <-> python tree, semantic comparison.

Uses the vendored pure-Python PSB reader/writer (`psb.py` / `psbw.py`,
MIT-licensed port of emote-psb by storycraft)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import psb
import psbw
from psbw import F32, F64

# keep float32/float64 distinction so a rebuild does not silently widen floats
psb.TYPE_FAITHFUL = True

__all__ = ['F32', 'F64', 'load', 'write', 'semantic_equal', 'diff', 'tree_counts']


class TreeNode(object):
    pass


def load(path):
    p = psb.load(path)
    return p, p.root()


def load_bytes(raw):
    p = psb.Psb(raw)
    return p, p.root()


def dumps(root, version=3, encrypted=0, resources=None, dedupe=True):
    return psbw.dumps(root, version=version, encrypted=encrypted,
                      resources=list(resources or []), dedupe=dedupe)


def write(path, root, version=3, encrypted=0, resources=None, dedupe=True):
    data = psbw.dumps(root, version=version, encrypted=encrypted,
                      resources=list(resources or []), dedupe=dedupe)
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(path, 'wb') as f:
        f.write(data)
    return len(data)


def _norm_num(v):
    if isinstance(v, F32):
        return ('f32', float(v))
    if isinstance(v, F64):
        return ('f64', float(v))
    if isinstance(v, bool):
        return ('bool', v)
    if isinstance(v, int):
        return ('int', v)
    if isinstance(v, float):
        return ('f64', v)
    return None


def semantic_equal(a, b):
    return not diff(a, b, limit=1)


def diff(a, b, path='$', out=None, limit=50):
    if out is None:
        out = []
    if len(out) >= limit:
        return out
    na, nb = _norm_num(a), _norm_num(b)
    if na is not None or nb is not None:
        if na != nb:
            out.append('%s: %r != %r' % (path, a, b))
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        ka, kb = list(a.keys()), list(b.keys())
        if set(ka) != set(kb):
            out.append('%s: keys differ (+%r -%r)' % (
                path, sorted(set(ka) - set(kb))[:5], sorted(set(kb) - set(ka))[:5]))
            return out
        for k in ka:
            diff(a[k], b[k], path + '.' + str(k), out, limit)
        return out
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            out.append('%s: len %d != %d' % (path, len(a), len(b)))
            return out
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, path + '[%d]' % i, out, limit)
        return out
    if type(a) is not type(b) or a != b:
        out.append('%s: %r != %r' % (path, a, b))
    return out


def tree_counts(v, acc=None):
    if acc is None:
        acc = {'dict': 0, 'list': 0, 'str': 0, 'int': 0, 'float': 0, 'other': 0, 'nodes': 0}
    acc['nodes'] += 1
    if isinstance(v, dict):
        acc['dict'] += 1
        for k, x in v.items():
            tree_counts(x, acc)
    elif isinstance(v, (list, tuple)):
        acc['list'] += 1
        for x in v:
            tree_counts(x, acc)
    elif isinstance(v, str):
        acc['str'] += 1
    elif isinstance(v, bool):
        acc['other'] += 1
    elif isinstance(v, int):
        acc['int'] += 1
    elif isinstance(v, float):
        acc['float'] += 1
    else:
        acc['other'] += 1
    return acc
