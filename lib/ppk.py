"""ppk.py - Urban Reign PPK container reader (Namco, PS2, SLUS-21209).

  python -I ppk.py list    ID|FILE              directory of one container (nested containers included)
  python -I ppk.py extract ID|FILE OUTDIR       write every member (nested containers too)
  python -I ppk.py find    ID|FILE PATH         look a member up by its build path, as the game does
  python -I ppk.py crc     PATH                 name hash of a build path
build([(path, data), ...]) makes a container; member order = storage order.
ID = entry number in DVD000.AFS (1864-1939, 2246-2429).

from ppk import Ppk, crc ;  p = Ppk(data) ;  p.members -> [Member]   p.find('tec/motion/...') -> Member
"""
import struct, sys, os

MAGIC = b'ppk\0'


def _table():
    t = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ POLY) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        t.append(c)
    return t


# CRC parameter set 2 of the table at 0x6FBCD0: width 16, poly, init, refin, refout, xorout
POLY, INIT = 0x0811, 0xFFFF
_T = _table()


def crc(path):
    c = INIT
    for ch in path.encode('latin1') if isinstance(path, str) else path:
        c = ((c << 8) & 0xFFFF) ^ _T[(c >> 8) ^ ch]
    return c


class Fncc:
    """File name CRC table.  dsize = payload bytes per entry (8 in a ppk, 6 for the AFS tables in the ELF)."""

    def __init__(self, b, o=0):
        self.magic, self.size, self.pad, self.dsize, self.nfile, self.nhash = struct.unpack_from('<4sI4H', b, o)
        if self.magic != b'fncc':
            raise ValueError('no fncc at %#x' % o)
        self.entries = []        # (hash, name tail or None, payload)
        self.end = 0x10          # end of the data actually used, for byte accounting
        p, d = o + 0x10, self.dsize
        spans = []
        for _ in range(self.nhash):
            h, n = struct.unpack_from('<HB', b, p)
            if n == 1:
                self.entries.append((h, None, b[p + 3:p + 3 + d]))
            else:
                ln = b[p + 3]
                q = o + int.from_bytes(b[p + 4:p + 7], 'little')
                spans.append((q - o, q - o + n * (ln + d)))
                for k in range(n):
                    s = b[q:q + ln]
                    self.entries.append((h, s.split(b'\0')[0].decode('latin1'), b[q + ln:q + ln + d]))
                    q += ln + d
                self.rest = getattr(self, 'rest', []) + [b[p + 7:p + 3 + d]]
            p += 3 + d
        self.table_end = p - o
        self.spans = spans


class Member:
    __slots__ = ('index', 'hash', 'tail', 'offset', 'size', 'data', 'path')

    def __repr__(self):
        return '%3d %04X %#9x %8d %-16s %s' % (self.index, self.hash, self.offset, self.size, self.data[:16].hex(), self.tail or '')


class Ppk:
    def __init__(self, b):
        self.magic, self.size8, self.hsize, self.reserved = struct.unpack_from('<4sIII', b, 0)
        if self.magic != MAGIC:
            raise ValueError('not a ppk')
        self.total = self.size8 + 8
        self.dir = Fncc(b, 0x10)
        self.members = []
        for i, (h, tail, d) in enumerate(self.dir.entries):
            m = Member()
            m.index, m.hash, m.tail, m.path = i, h, tail, None
            o, m.size = struct.unpack('<II', d)
            m.offset = self.hsize + o
            m.data = b[m.offset:m.offset + m.size]
            self.members.append(m)

    def find(self, path):
        h = crc(path)
        for m in self.members:
            if m.hash == h and (m.tail is None or path.endswith(m.tail)):
                return m


def _align(b):
    return b + b'\0' * (-len(b) % 0x80)


def build(items):
    """items = [(path, data)] in storage order -> container bytes.  Byte-identical for 259 of 260 disc files (build_test.py; main.ppk has one member without a known name)."""
    if not items:
        return _align(MAGIC + struct.pack('<3I', 0x78, 0x80, 0) + b'fncc' + struct.pack('<I', 8))
    blob, pay, by = b'', [], {}
    for path, data in items:
        blob = _align(blob)
        by.setdefault(crc(path), []).append((path, struct.pack('<2I', len(blob), len(data))))
        blob += data
    recs, extra, base = b'', b'', 0x10 + 11 * len(by)
    for h in sorted(by):
        g = sorted(by[h])
        if len(g) == 1:
            recs += struct.pack('<HB', h, 1) + g[0][1]
            continue
        n = next(n for n in range(1, 256) if len({q[0][-n:] for q in g}) == len(g))   # shortest ending that tells them apart
        recs += struct.pack('<HBB', h, len(g), n + 1) + (base + len(extra)).to_bytes(3, 'little') + bytes(4)
        for path, d in g:
            extra += path[-n:].encode('latin1') + b'\0' + d
    t = b'fncc' + struct.pack('<I4H', base + len(extra), 0, 8, len(items), len(by)) + recs + extra
    head = len(_align(bytes(0x10) + t))
    body = _align(blob)
    return _align(MAGIC + struct.pack('<3I', head + len(body) - 8, head, 0) + t) + body


def load(src):
    if src.isdigit():
        sys.path.insert(0, 'E:/UrbanReign/tools/lead')
        from afs import read
        return read(0, int(src))
    return open(src, 'rb').read()


def walk(p, pre=''):
    for m in p.members:
        yield pre + '%03d_%04X' % (m.index, m.hash), m
        if m.data[:4] == MAGIC:
            yield from walk(Ppk(m.data), pre + '%03d_%04X/' % (m.index, m.hash))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 2 else ''
    if cmd == 'crc':
        print('%04X' % crc(sys.argv[2]))
    elif cmd == 'find':
        print(Ppk(load(sys.argv[2])).find(sys.argv[3]))
    elif cmd in ('list', 'extract'):
        for name, m in walk(Ppk(load(sys.argv[2]))):
            print(name, m)
            if cmd == 'extract' and m.size:
                out = os.path.join(sys.argv[3], name.replace('/', '__') + '.bin')
                os.makedirs(sys.argv[3], exist_ok=True)
                open(out, 'wb').write(m.data)
    else:
        print(__doc__)
