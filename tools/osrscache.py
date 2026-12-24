"""Reader for the Old School RuneScape disk cache (main_file_cache.dat2/.idx*).

File formats follow RuneLite's cache library (BSD-2-Clause, see THIRD-PARTY.md).
Only the pieces needed for player models are implemented.
"""
import bz2, gzip, os, struct, zlib


class Buf:
    def __init__(self, data, pos=0):
        self.d, self.p = data, pos

    def u8(self):
        v = self.d[self.p]; self.p += 1; return v

    def s8(self):
        v = self.u8(); return v - 256 if v > 127 else v

    def u16(self):
        v = (self.d[self.p] << 8) | self.d[self.p + 1]; self.p += 2; return v

    def s16(self):
        v = self.u16(); return v - 65536 if v > 32767 else v

    def u24(self):
        return (self.u8() << 16) | self.u16()

    def i32(self):
        v = struct.unpack_from('>i', self.d, self.p)[0]; self.p += 4; return v

    def smart(self):  # signed short smart
        return self.u8() - 64 if self.d[self.p] < 128 else self.u16() - 0xC000

    def bigsmart(self):
        return self.i32() & 0x7FFFFFFF if self.d[self.p] & 128 else self.u16()

    def string(self):
        e = self.d.index(0, self.p)
        s = bytes(self.d[self.p:e]).decode('cp1252', 'replace'); self.p = e + 1
        return s


def decompress(raw):
    kind = raw[0]; clen = struct.unpack_from('>I', raw, 1)[0]
    if kind == 0:
        return raw[5:5 + clen]
    body = raw[9:9 + clen]
    if kind == 1:
        return bz2.decompress(b'BZh1' + body)
    return gzip.decompress(body)


class Cache:
    def __init__(self, folder):
        self.folder = folder
        self.dat = open(os.path.join(folder, 'main_file_cache.dat2'), 'rb')
        self._idx, self._refs = {}, {}

    def raw(self, index, group):
        if index not in self._idx:
            with open(os.path.join(self.folder, f'main_file_cache.idx{index}'), 'rb') as f:
                self._idx[index] = f.read()
        e = self._idx[index][group * 6:group * 6 + 6]
        if len(e) < 6:
            return None
        size, sector = int.from_bytes(e[:3], 'big'), int.from_bytes(e[3:], 'big')
        if not size or not sector:
            return None
        out, part, left = [], 0, size
        head = 10 if group > 65535 else 8
        while left > 0:
            self.dat.seek(sector * 520)
            s = self.dat.read(520)
            if head == 10:
                g, p, nxt, ix = struct.unpack('>IH', s[:6]) + (int.from_bytes(s[6:9], 'big'), s[9])
            else:
                g, p, nxt, ix = struct.unpack('>HH', s[:4]) + (int.from_bytes(s[4:7], 'big'), s[7])
            if (g, p, ix) != (group, part, index):
                raise IOError(f'corrupt sector for {index}/{group}')
            take = min(left, 520 - head)
            out.append(s[head:head + take])
            left -= take; part += 1; sector = nxt
        return b''.join(out)

    def group(self, index, group):
        r = self.raw(index, group)
        return None if r is None else decompress(r)

    def refs(self, index):
        """{group id: [file ids]} from the index's reference table."""
        if index in self._refs:
            return self._refs[index]
        b = Buf(self.group(255, index))
        proto = b.u8()
        if proto >= 6:
            b.i32()
        flags = b.u8()
        num = b.bigsmart if proto >= 7 else b.u16
        n = num(); ids, last = [], 0
        for _ in range(n):
            last += num(); ids.append(last)
        # per-group: name hash (named), crc, sizes (sized), revision
        b.p += n * ((4 if flags & 1 else 0) + 4 + (8 if flags & 4 else 0) + 4)
        counts = [num() for _ in range(n)]
        res = {}
        for g, c in zip(ids, counts):
            last, files = 0, []
            for _ in range(c):
                last += num(); files.append(last)
            res[g] = files
        self._refs[index] = res
        return res

    def files(self, index, group):
        """{file id: bytes} for a group."""
        ids = self.refs(index)[group]
        d = self.group(index, group)
        if d is None:
            return {}
        if len(ids) == 1:
            return {ids[0]: d}
        n = len(ids); chunks = d[-1]
        t = Buf(d, len(d) - 1 - chunks * n * 4)
        parts, pos = [[] for _ in ids], 0
        for _ in range(chunks):
            size = 0
            for i in range(n):
                size += t.i32(); parts[i].append(d[pos:pos + size]); pos += size
        return {fid: b''.join(p) for fid, p in zip(ids, parts)}
