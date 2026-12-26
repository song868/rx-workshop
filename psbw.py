# -*- coding: utf-8 -*-
"""PSB (.psb/.scn) writer - Python port of emote-psb 0.8.0 writer (MIT, storycraft).

Encodes a value tree into a complete PSB file:
  dict -> OBJECT, list/tuple -> LIST, str -> string table, int, bool, None,
  F32/F64 -> float tags, ResourceRef -> resource reference.

Layout: header | name btree | entrypoint value | string offsets | string data
        | (v4 extra) | resource offsets | resource lengths | resource data
Header offsets are patched afterwards; checksum = Adler-32 over the LE u32s.
"""
import struct, zlib

PSB_SIG = 0x425350

NULL = 0x01
FALSE = 0x02
TRUE = 0x03
INT_N = 0x04
INTARR_N = 0x0C
STR_N = 0x14
RES_N = 0x18
FLOAT0 = 0x1D
FLOAT = 0x1E
DOUBLE = 0x1F
LIST = 0x20
OBJECT = 0x21

M64 = 0xFFFFFFFFFFFFFFFF


class F32(float):
    pass


class F64(float):
    pass


class ResourceRef(object):
    __slots__ = ('idx',)

    def __init__(self, idx):
        self.idx = idx

    def __eq__(self, o):
        return isinstance(o, ResourceRef) and o.idx == self.idx


def uint_n(v):
    if v <= 0xFF:
        return 1
    if v <= 0xFFFF:
        return 2
    if v <= 0xFFFFFF:
        return 3
    if v <= 0xFFFFFFFF:
        return 4
    if v <= 0xFFFFFFFFFF:
        return 5
    if v <= 0xFFFFFFFFFFFF:
        return 6
    if v <= 0xFFFFFFFFFFFFFF:
        return 7
    return 8


def int_n(v):
    return uint_n((((v & M64) << 1) & M64))


def enc_uint_array(vals):
    out = bytearray()
    len_n = uint_n(len(vals))
    out.append(INTARR_N + len_n)
    out += len(vals).to_bytes(len_n, 'little')
    max_n = uint_n(max(vals) if vals else 0)
    out.append(INTARR_N + max_n)
    for v in vals:
        out += v.to_bytes(max_n, 'little')
    return bytes(out)


# ---------------------------------------------------------------- name btree
class _Node(object):
    __slots__ = ('ch', 'begin_pos', 'id')

    def __init__(self):
        self.ch = {}
        self.begin_pos = 0
        self.id = 0


class _Sparse(object):
    __slots__ = ('v',)

    def __init__(self):
        self.v = []

    def __len__(self):
        return len(self.v)

    def get(self, i):
        return self.v[i] if i < len(self.v) else None

    def set(self, i, val):
        if i >= len(self.v):
            self.v.extend([0] * (i + 1 - len(self.v)))
        self.v[i] = val

    def push(self, val):
        self.v.append(val)


def _build_tree(strings_bytes):
    root = _Node()
    for s in strings_bytes:
        node = root
        for b in s:
            nxt = node.ch.get(b)
            if nxt is None:
                nxt = _Node()
                node.ch[b] = nxt
            node = nxt
        if 0 not in node.ch:
            node.ch[0] = _Node()
    return root


def _make_sub_tree(strings_bytes, node, value, offsets, tree, indexes):
    keys = sorted(node.ch)
    min_value = keys[0] if keys else 0
    begin_pos = node.begin_pos
    current_id = node.id

    for cv in keys:
        child = node.ch[cv]
        if current_id == 0 or min_value < 1:
            base = offsets.get(current_id)
            if base is None:
                base = 0
            cid = cv + base
        else:
            cid = (cv - min_value) + begin_pos
        tree.set(cid, current_id)
        child.id = cid

    for cv in keys:
        child = node.ch[cv]
        ck = sorted(child.ch)
        child_max = ck[-1] if ck else 0
        child_min = ck[0] if ck else 0
        pos = len(tree)
        if pos <= child_max:
            tree.set(child_max, 0)
            pos = len(tree)
        end = pos + (child_max - child_min)
        tree.set(end, 0)
        if cv == 0:
            try:
                index = strings_bytes.index(value)
            except ValueError:
                index = 0
            offsets.set(child.id, index)
            indexes.set(index, child.id)
        else:
            offsets.set(child.id, pos - child_min)
            child.begin_pos = pos

    for cv in keys:
        _make_sub_tree(strings_bytes, node.ch[cv], value + bytes([cv]),
                       offsets, tree, indexes)


def write_btree(strings):
    """strings: list of str, already sorted. Returns the three uint arrays."""
    sb = [s.encode('utf-8') for s in strings]
    root = _build_tree(sb)
    offsets = _Sparse()
    tree = _Sparse()
    indexes = _Sparse()
    offsets.push(1)
    _make_sub_tree(sb, root, b'', offsets, tree, indexes)
    return enc_uint_array(offsets.v) + enc_uint_array(tree.v) + enc_uint_array(indexes.v)


# ---------------------------------------------------------------- values
def _collect(v, names, strings):
    if isinstance(v, str):
        strings.add(v)
    elif isinstance(v, dict):
        for k, val in v.items():
            names.add(k)
            _collect(val, names, strings)
    elif isinstance(v, (list, tuple)):
        for x in v:
            _collect(x, names, strings)


def _container(tag, kids, ids=None, dedupe=False):
    """Build a LIST/OBJECT payload; with dedupe, identical children share one offset."""
    if dedupe:
        posmap = {}
        blob = []
        total = 0
        offs = []
        for b in kids:
            if b not in posmap:
                posmap[b] = total
                blob.append(b)
                total += len(b)
            offs.append(posmap[b])
        data = b''.join(blob)
    else:
        offs = []
        o = 0
        for b in kids:
            offs.append(o)
            o += len(b)
        data = b''.join(kids)
    head = bytes([tag])
    if ids is not None:
        head += enc_uint_array(ids)
    head += enc_uint_array(offs)
    return head + data


def enc_value(v, string_index, name_index, dedupe=False):
    if v is None:
        return b'\x01'
    if v is True:
        return b'\x03'
    if v is False:
        return b'\x02'
    if isinstance(v, ResourceRef):
        n = uint_n(v.idx)
        return bytes([RES_N + n]) + v.idx.to_bytes(n, 'little')
    if isinstance(v, F64):
        return bytes([DOUBLE]) + struct.pack('<d', float(v))
    if isinstance(v, F32):
        f = float(v)
        if f == 0.0:
            return bytes([FLOAT0])
        return bytes([FLOAT]) + struct.pack('<f', f)
    if isinstance(v, float):
        if v == 0.0:
            return bytes([FLOAT0])
        return bytes([FLOAT]) + struct.pack('<f', v)
    if isinstance(v, int):
        if v == 0:
            return bytes([INT_N])
        n = int_n(v)
        return bytes([INT_N + n]) + (v & M64).to_bytes(8, 'little')[:n]
    if isinstance(v, str):
        i = string_index[v]
        n = uint_n(i)
        if n > 4:
            raise ValueError('string table index too large: %d' % i)
        return bytes([STR_N + n]) + i.to_bytes(n, 'little')
    if isinstance(v, dict):
        if len(v) == 1 and '__PSB@RESOURCE' in v:
            return enc_value(ResourceRef(v['__PSB@RESOURCE']), string_index, name_index)
        keys = sorted(v.keys(), key=lambda k: name_index[k])
        kids = [enc_value(v[k], string_index, name_index, dedupe) for k in keys]
        ids = [name_index[k] for k in keys]
        return _container(OBJECT, kids, ids, dedupe)
    if isinstance(v, (list, tuple)):
        kids = [enc_value(x, string_index, name_index, dedupe) for x in v]
        return _container(LIST, kids, None, dedupe)
    raise TypeError('cannot encode type %r' % (type(v),))


def dumps(root, version=3, encrypted=0, resources=None, extra=None, dedupe=False):
    """Serialize root to a complete PSB byte string.

    resources / extra: list of bytes objects stored in the resource sections.
    """
    resources = list(resources or [])
    extra = list(extra or [])
    names = set()
    strings = set()
    _collect(root, names, strings)
    names_l = sorted(names, key=lambda s: s.encode('utf-8'))
    strings_l = sorted(strings, key=lambda s: s.encode('utf-8'))
    if len(strings_l) > 0xFFFFFFFF:
        raise ValueError('too many strings')
    name_index = {s: i for i, s in enumerate(names_l)}
    string_index = {s: i for i, s in enumerate(strings_l)}

    body = enc_value(root, string_index, name_index, dedupe)
    names_bytes = write_btree(names_l)

    soffs = []
    o = 0
    for s in strings_l:
        soffs.append(o)
        o += len(s.encode('utf-8')) + 1
    sdata = b''.join(s.encode('utf-8') + b'\x00' for s in strings_l)

    header_len = 40 if version < 3 else (44 if version == 3 else 56)
    out = bytearray()
    out += struct.pack('<IHHI', PSB_SIG, version, encrypted, header_len)
    out += b'\x00' * (header_len - 12)

    name_off = len(out)
    out += names_bytes
    entrypoint = len(out)
    out += body
    string_off = len(out)
    out += enc_uint_array(soffs)
    string_data = len(out)
    out += sdata

    extra_triple = None
    if version > 3:
        eo = len(out)
        out += enc_uint_array([])
        el = len(out)
        out += enc_uint_array([])
        ed = len(out)
        for r in extra:
            out += r
        extra_triple = (eo, el, ed)

    res_offs = []
    o = 0
    for r in resources:
        res_offs.append(o)
        o += len(r)
    resource_offset = len(out)
    out += enc_uint_array(res_offs)
    resource_length = len(out)
    out += enc_uint_array([len(r) for r in resources])
    resource_data = len(out)
    for r in resources:
        out += r

    vals = [name_off, string_off, string_data,
            resource_offset, resource_length, resource_data, entrypoint]
    head = bytearray()
    for v in vals:
        head += struct.pack('<I', v)
    if version > 2:
        adler = zlib.adler32(struct.pack('<I', header_len) + bytes(head))
        head += struct.pack('<I', adler & 0xFFFFFFFF)
    if extra_triple:
        for v in extra_triple:
            head += struct.pack('<I', v)
    if len(head) != header_len - 12:
        raise AssertionError('header size %d' % len(head))
    out[12:12 + len(head)] = head
    return bytes(out)


def write_file(path, root, version=3, **kw):
    data = dumps(root, version=version, **kw)
    with open(path, 'wb') as f:
        f.write(data)
    return len(data)
