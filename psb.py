# -*- coding: utf-8 -*-
"""M2/EMT PSB (.psb/.scn) reader - port of emote-psb reader (MIT, storycraft)."""
import struct, sys, json, os

PSB_SIG = 0x425350

from psbw import F32, F64  # shared wrapper types so the writer recognises them

TYPE_FAITHFUL = False  # True -> floats keep F32/F64 wrapper types for re-encoding

class PsbError(Exception):
    pass

class Psb:
    def __init__(self, data):
        self.d = data
        if len(data) < 44:
            raise PsbError('too short')
        sig, self.version, self.encrypted, self.header_len = struct.unpack_from('<IHHI', data, 0)
        if sig != PSB_SIG:
            raise PsbError('bad signature %08x' % sig)
        (self.name_off, self.string_off, self.string_data_start,
         self.resource_offset, self.resource_lengths, self.resource_data_start,
         self.entrypoint) = struct.unpack_from('<IIIIIII', data, 12)
        self.checksum = struct.unpack_from('<I', data, 40)[0] if self.version > 2 else None
        self.extra = []
        if self.version > 3:
            eo, el, ed = struct.unpack_from('<III', data, 44)
            self.extra = self._read_resources(eo, el, ed)
        self.names = self._read_btree(self.name_off)
        self.strings = self._read_strings()
        self.resources = self._read_resources(self.resource_offset, self.resource_lengths,
                                              self.resource_data_start)
        self._memo = {}

    # ---- low level ----
    def _uint(self, pos, size):
        if size == 0:
            return 0, pos
        return int.from_bytes(self.d[pos:pos+size], 'little'), pos+size

    def _uint_array(self, pos):
        d = self.d
        tag = d[pos]
        pos += 1
        if not (0x0D <= tag <= 0x14):
            raise PsbError('bad array tag 0x%02x at %d' % (tag, pos-1))
        len_n = tag - 0x0C
        n, pos = self._uint(pos, len_n)
        item_n = d[pos] - 0x0C
        pos += 1
        if item_n < 0 or item_n > 8:
            raise PsbError('bad item size %d' % item_n)
        out = []
        for _ in range(n):
            v, pos = self._uint(pos, item_n)
            out.append(v)
        return out, pos

    def _read_btree(self, pos):
        offsets, pos = self._uint_array(pos)
        tree, pos = self._uint_array(pos)
        indexes, pos = self._uint_array(pos)
        names = []
        for index in indexes:
            cur = tree[index]
            acc = bytearray()
            while cur != 0:
                nxt = tree[cur]
                dec = cur - offsets[nxt]
                cur = nxt
                acc.append(dec & 0xFF)
            acc.reverse()
            names.append(acc.decode('utf-8', 'replace'))
        return names

    def _read_strings(self):
        offs, _ = self._uint_array(self.string_off)
        out = []
        base = self.string_data_start
        for o in offs:
            p = base + o
            e = self.d.index(b'\x00', p)
            out.append(self.d[p:e].decode('utf-8', 'replace'))
        return out

    def _read_resources(self, off_pos, len_pos, data_pos):
        offs, _ = self._uint_array(off_pos)
        lens, _ = self._uint_array(len_pos)
        out = []
        for i in range(min(len(offs), len(lens))):
            out.append((data_pos + offs[i], lens[i]))
        return out

    # ---- value parsing ----
    def value(self, pos):
        if pos in self._memo:
            return self._memo[pos]
        d = self.d
        tag = d[pos]
        p = pos + 1
        if tag == 0x01:
            v = None
        elif tag == 0x02:
            v = False
        elif tag == 0x03:
            v = True
        elif tag == 0x1D:
            v = F32(0.0) if TYPE_FAITHFUL else 0.0
        elif tag == 0x1E:
            f = struct.unpack_from('<f', d, p)[0]
            v = F32(f) if TYPE_FAITHFUL else f
        elif tag == 0x1F:
            f = struct.unpack_from('<d', d, p)[0]
            v = F64(f) if TYPE_FAITHFUL else f
        elif 0x04 <= tag <= 0x0C:
            n = tag - 0x04
            raw = d[p:p+n]
            if n and raw[-1] > 0x7F:
                raw = raw + b'\xff' * (8 - n)
            v = int.from_bytes(raw, 'little', signed=True)
        elif 0x15 <= tag <= 0x18:
            n = tag - 0x14
            idx, _ = self._uint(p, n)
            v = self.strings[idx] if idx < len(self.strings) else '<str#%d>' % idx
        elif 0x19 <= tag <= 0x1C:
            n = tag - 0x18
            idx, _ = self._uint(p, n)
            v = {'__PSB@RESOURCE': idx}
        elif 0x22 <= tag <= 0x25:
            n = tag - 0x21
            idx, _ = self._uint(p, n)
            v = {'__PSB@EXTRA@RESOURCE': idx}
        elif tag == 0x20:
            offs, p2 = self._uint_array(p)
            data_start = p2
            v = [self.value(data_start + o) for o in offs]
        elif tag == 0x21:
            name_ids, p2 = self._uint_array(p)
            offs, p3 = self._uint_array(p2)
            data_start = p3
            v = {}
            for i, nid in enumerate(name_ids):
                key = self.names[nid] if nid < len(self.names) else '<name#%d>' % nid
                if i < len(offs):
                    v[key] = self.value(data_start + offs[i])
        elif tag >= 0x80:
            v = {'__PSB@CP@%02X' % tag: True}
        else:
            raise PsbError('unknown tag 0x%02X at %d' % (tag, pos))
        self._memo[pos] = v
        return v

    def root(self):
        return self.value(self.entrypoint)

def load(path):
    with open(path, 'rb') as f:
        return Psb(f.read())

def _lang_pick(obj, prefer=('cn', 'zh', 'zh_cn', 'ja', 'jp', 'tw', 'zh_tw')):
    for k in prefer:
        if k in obj and isinstance(obj[k], str):
            return obj[k]
    for k, v in obj.items():
        if isinstance(v, str):
            return v
    return ''

def scn_texts(scn_root):
    """yield (label, title, [(char, text), ...]) per scene; only real dialogue lines (int refs)."""
    for i, sc in enumerate(scn_root.get('scenes') or []):
        if not isinstance(sc, dict):
            continue
        label = sc.get('label') or ('scene%d' % i)
        title = sc.get('title')
        if isinstance(title, list):
            title = ' / '.join(str(t) for t in title if isinstance(t, str))
        elif not isinstance(title, str):
            title = ''
        texts = sc.get('texts') or []
        lines = sc.get('lines') or []
        out = []
        for ln in lines:
            if not isinstance(ln, int):
                continue
            if ln < 0 or ln >= len(texts):
                continue
            t = texts[ln]
            if not isinstance(t, list) or not t:
                continue
            char = t[0] if isinstance(t[0], str) else ''
            body = t[1] if len(t) > 1 else None
            txt = ''
            if isinstance(body, list) and body and isinstance(body[0], list) and len(body[0]) > 1:
                c = body[0][1]
                if isinstance(c, str):
                    txt = c
                elif isinstance(c, dict):
                    txt = _lang_pick(c)
                if not char and isinstance(body[0][0], str):
                    char = body[0][0]
            elif isinstance(body, str):
                txt = body
            elif isinstance(body, dict):
                txt = _lang_pick(body)
            elif len(t) > 2:
                b2 = t[2]
                if isinstance(b2, str):
                    txt = b2
                elif isinstance(b2, dict):
                    txt = _lang_pick(b2)
            if txt:
                out.append((char, txt.replace('\u3000', ' ').strip()))
        yield label, title, out

def main():
    path = sys.argv[1]
    p = Psb(open(path, 'rb').read())
    print('version', p.version, 'enc', p.encrypted, 'names', len(p.names), 'strings', len(p.strings),
          'resources', len(p.resources))
    root = p.root()
    print('root keys:', list(root.keys()) if isinstance(root, dict) else type(root))
    n = 0
    for label, title, items in scn_texts(root):
        print('== scene', label, title, 'lines', len(items))
        for c, t in items:
            print('%s%s' % (('[%s] ' % c) if c else '', t))
            n += 1
            if n > 40:
                return

if __name__ == '__main__':
    main()