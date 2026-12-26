# -*- coding: utf-8 -*-
"""KAG (.ks) file IO that preserves encoding, BOM and line endings."""

import os
import re

BOM_UTF16LE = b'\xff\xfe'
BOM_UTF16BE = b'\xfe\xff'
BOM_UTF8 = b'\xef\xbb\xbf'


def detect(data):
    """Return (encoding, bom, text). Encoding names are Python codecs."""
    if data.startswith(BOM_UTF16LE):
        return 'utf-16le', BOM_UTF16LE, data[2:].decode('utf-16le', 'replace')
    if data.startswith(BOM_UTF16BE):
        return 'utf-16be', BOM_UTF16BE, data[2:].decode('utf-16be', 'replace')
    if data.startswith(BOM_UTF8):
        return 'utf-8', BOM_UTF8, data[3:].decode('utf-8', 'replace')
    sample = data[:4096]
    if sample:
        zeros = sample.count(0)
        if zeros > len(sample) * 0.2:
            even = sum(1 for i in range(0, len(sample), 2) if sample[i] == 0)
            odd = sum(1 for i in range(1, len(sample), 2) if sample[i] == 0)
            enc = 'utf-16be' if even > odd else 'utf-16le'
            return enc, b'', data.decode(enc, 'replace')
    try:
        return 'utf-8', b'', data.decode('utf-8')
    except UnicodeDecodeError:
        return 'cp932', b'', data.decode('cp932', 'replace')


class Line(object):
    __slots__ = ('text', 'eol')

    def __init__(self, text, eol):
        self.text = text
        self.eol = eol

    def __repr__(self):
        return 'Line(%r, %r)' % (self.text, self.eol)


class Doc(object):
    def __init__(self, path, raw, encoding, bom, lines):
        self.path = path
        self.raw = raw
        self.encoding = encoding
        self.bom = bom
        self.lines = lines

    def text(self):
        return ''.join(l.text + l.eol for l in self.lines)

    def encode(self):
        body = self.text()
        enc = self.encoding
        if enc == 'utf-8':
            return self.bom + body.encode('utf-8')
        return self.bom + body.encode(enc)


def split_lines(text):
    """Split text into Line(text_without_eol, eol), preserving mixed EOLs."""
    out = []
    pos = 0
    n = len(text)
    while pos < n:
        m = re.search(r'\r\n|\n|\r', text[pos:])
        if not m:
            out.append(Line(text[pos:], ''))
            break
        eol = m.group(0)
        cut = pos + m.start()
        out.append(Line(text[pos:cut], eol))
        pos = cut + len(eol)
    return out


def read(path):
    with open(path, 'rb') as f:
        raw = f.read()
    enc, bom, text = detect(raw)
    return Doc(path, raw, enc, bom, split_lines(text))


def write(doc, path):
    data = doc.encode()
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)
    return len(data)


def read_text(path):
    return read(path).text()
