# -*- coding: utf-8 -*-
"""YSC text codec - lossless textual form of a PSB value tree.

Syntax (PSBT 0.1):
  # comment to end of line
  { "key": value, ... }     object (key order preserved)
  [ value, ... ]            list
  "..."                     JSON string
  123 / -4                  int
  1.5                       double (F64)
  1.5f                      float32 (F32)
  true / false / null
"""
import json
import re

from ysc_io import F32, F64


def _q(s):
    return json.dumps(s, ensure_ascii=False)


def fmt(v, ind=0):
    pad = ' ' * ind
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    # wrappers first: they are float subclasses
    if isinstance(v, F32):
        f = float(v)
        if f == int(f) and abs(f) < 1e16:
            return str(int(f)) + 'f'
        return repr(f) + 'f'
    if isinstance(v, F64):
        return repr(float(v))
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return _q(v)
    if isinstance(v, (list, tuple)):
        if not v:
            return '[]'
        body = ',\n'.join(' ' * (ind + 1) + fmt(x, ind + 1) for x in v)
        return '[\n' + body + '\n' + pad + ']'
    if isinstance(v, dict):
        if not v:
            return '{}'
        body = ',\n'.join(' ' * (ind + 1) + _q(str(k)) + ': ' + fmt(x, ind + 1)
                           for k, x in v.items())
        return '{\n' + body + '\n' + pad + '}'
    raise TypeError('unserializable type %r' % (type(v),))


TOK = re.compile(r'''
    \s+
  | \#[^\n]*
  | (?P<str>"(?:[^"\\]|\\.)*")
  | (?P<num>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?[fF]?)
  | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<punct>[{}\[\]:,])
''', re.X)


class ParseError(Exception):
    pass


def _tokens(text):
    pos = 0
    n = len(text)
    while pos < n:
        m = TOK.match(text, pos)
        if not m:
            raise ParseError('bad token at %d: %r' % (pos, text[pos:pos + 30]))
        pos = m.end()
        kind = m.lastgroup
        if kind is None:
            continue
        yield kind, m.group(kind)


class _Parser(object):
    def __init__(self, text):
        self.t = list(_tokens(text))
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expect(self, val):
        k, v = self.next()
        if v != val:
            raise ParseError('expected %r, got %r' % (val, v))

    def value(self):
        k, v = self.next()
        if k == 'punct':
            if v == '{':
                return self.obj()
            if v == '[':
                return self.arr()
            raise ParseError('unexpected %r' % (v,))
        if k == 'str':
            return json.loads(v)
        if k == 'num':
            if v[-1] in 'fF':
                return F32(float(v[:-1]))
            if '.' in v or 'e' in v or 'E' in v:
                return F64(float(v))
            return int(v)
        if k == 'ident':
            if v == 'true':
                return True
            if v == 'false':
                return False
            if v == 'null':
                return None
            raise ParseError('bad ident %r' % (v,))
        raise ParseError('unexpected token %r' % (v,))

    def obj(self):
        out = {}
        if self.peek()[1] == '}':
            self.next()
            return out
        while True:
            k, key = self.next()
            if k != 'str':
                raise ParseError('object key must be a string, got %r' % (key,))
            self.expect(':')
            out[json.loads(key)] = self.value()
            k2, v2 = self.next()
            if v2 == ',':
                continue
            if v2 == '}':
                return out
            raise ParseError('expected , or } got %r' % (v2,))

    def arr(self):
        out = []
        if self.peek()[1] == ']':
            self.next()
            return out
        while True:
            out.append(self.value())
            k2, v2 = self.next()
            if v2 == ',':
                continue
            if v2 == ']':
                return out
            raise ParseError('expected , or ] got %r' % (v2,))


def parse(text):
    p = _Parser(text)
    v = p.value()
    if p.i != len(p.t):
        raise ParseError('trailing tokens at %d' % p.i)
    return v
