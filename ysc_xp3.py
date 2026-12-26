# -*- coding: utf-8 -*-
"""YSC XP3: reader/writer for the 'plain' XP3 variant used by the game.

Layout (verified against unencrypted.xp3 shipped with the Chinese patch):

  [11B signature 58 50 33 0D 0A 20 0A 1A 8B 67 01][u64 index_offset]
  data blobs (zlib streams) ...
  index: [u8 0x00][u64 index_payload_size]
         for each file: 'File' u64 file_chunk_size
             sub-chunks: 'info' u64 payload
                         'segm' u64 payload
                         'adlr' u64 4 + u32 0
  info payload: u32 flags, u64 raw_size, u64 stored_size, u16 name_len, name UTF-16LE
  segm payload: u32 count, per segment: u64 offset, u64 raw_size, u64 stored_size

No tag bytes, no 'Index' chunk magic in this variant.
"""
import os
import struct
import zlib

SIG = bytes.fromhex('5850330d0a200a1a8b6701')
HEADER_LEN = 19


def _chunk(magic, payload):
    return magic + struct.pack('<Q', len(payload)) + payload


def _info(name, raw_size, stored_size, flags=0):
    n = name.encode('utf-16-le')
    return _chunk(b'info', struct.pack('<IQQH', flags, raw_size, stored_size, len(n) // 2) + n)


def _segm(segments):
    body = struct.pack('<I', len(segments))
    for off, raw_size, stored_size in segments:
        body += struct.pack('<QQQ', off, raw_size, stored_size)
    return _chunk(b'segm', body)


def _adlr():
    return _chunk(b'adlr', struct.pack('<I', 0))


class Xp3(object):
    """Lazy reader: parses the index only, reads entry payloads on demand."""

    def __init__(self, path):
        self.path = path
        self.size = os.path.getsize(path)
        self.entries = {}      # name -> [(off, raw, stored), ...]
        self.raw_sizes = {}
        self.order = []
        self._parse()

    def _parse(self):
        with open(self.path, 'rb') as f:
            head = f.read(HEADER_LEN)
            if head[:11] != SIG:
                raise ValueError('not a kkc-format xp3 (index may be encrypted): %s' % self.path)
            self.index_offset = struct.unpack_from('<Q', head, 11)[0]
            f.seek(self.index_offset)
            blob = f.read(9)
            if not blob or blob[0] != 0:
                raise ValueError('bad index header at %d' % self.index_offset)
            index_len = struct.unpack_from('<Q', blob, 1)[0]
            data = f.read(index_len)
        p, end = 0, len(data)
        while p < end:
            magic = data[p:p + 4]
            if magic != b'File':
                raise ValueError('corrupt index @%d: %r' % (p, magic))
            fsize = struct.unpack_from('<Q', data, p + 4)[0]
            q, stop = p + 12, p + 12 + fsize
            subs = {}
            while q < stop:
                m2 = data[q:q + 4]
                s2 = struct.unpack_from('<Q', data, q + 4)[0]
                subs[m2] = data[q + 12:q + 12 + s2]
                q += 12 + s2
            info, segm = subs[b'info'], subs[b'segm']
            _flags, raw_size, stored = struct.unpack_from('<IQQ', info, 0)
            nlen = struct.unpack_from('<H', info, 20)[0]
            name = info[22:22 + nlen * 2].decode('utf-16-le')
            cnt = struct.unpack_from('<I', segm, 0)[0]
            segs = [struct.unpack_from('<QQQ', segm, 4 + 24 * i) for i in range(cnt)]
            self.entries[name] = segs
            self.raw_sizes[name] = raw_size
            self.order.append(name)
            p = stop

    # -- public --
    def names(self):
        return list(self.order)

    def has(self, name):
        return name in self.entries

    def read(self, name):
        segs = self.entries[name]
        parts = []
        with open(self.path, 'rb') as f:
            for off, raw_size, stored_size in segs:
                f.seek(off)
                blob = f.read(stored_size)
                if raw_size != stored_size:
                    blob = zlib.decompress(blob)
                parts.append(blob)
        return parts[0] if len(parts) == 1 else b''.join(parts)

    def read_segments(self, name):
        """Return the stored (still compressed) segment bytes."""
        segs = self.entries[name]
        parts = []
        with open(self.path, 'rb') as f:
            for off, raw_size, stored_size in segs:
                f.seek(off)
                parts.append(f.read(stored_size))
        return parts


def build_stream(out_path, items, compress=True, level=9, log=None):
    """Write an archive from an iterator of (name, raw_bytes).

    Streams entry by entry so a 300 MB archive never needs to be fully
    materialised in memory.
    """
    if log is None:
        log = lambda *a: None
    tmp = out_path + '.tmp'
    metas = []
    pos = HEADER_LEN
    n = 0
    with open(tmp, 'wb') as f:
        f.write(SIG + b'\x00' * 8)
        for name, data in items:
            body = zlib.compress(data, level) if compress else data
            f.write(body)
            metas.append((name, len(data), len(body), pos))
            pos += len(body)
            n += 1
            if n % 25 == 0:
                log('  ... %d entries, %.1f MB' % (n, pos / 1048576.0))
        index = b''
        for name, raw_size, stored, off in metas:
            payload = _info(name, raw_size, stored) + _segm([(off, raw_size, stored)]) + _adlr()
            index += b'File' + struct.pack('<Q', len(payload)) + payload
        f.write(b'\x00' + struct.pack('<Q', len(index)) + index)
        f.seek(11)
        f.write(struct.pack('<Q', pos))
    os.replace(tmp, out_path)
    return n, pos


def repack(base_path, replacements, out_path, compress=True, log=None):
    """Copy every entry of base_path, substituting names present in replacements."""
    if log is None:
        log = lambda *a: None
    x = Xp3(base_path)

    def items():
        for name in x.names():
            data = replacements.get(name)
            if data is None:
                data = x.read(name)
            yield name, data

    return build_stream(out_path, items(), compress=compress, log=log)


def read_all(path):
    x = Xp3(path)
    return [(n, x.read(n)) for n in x.names()]
