"""Urban Reign P3Dp/PBD sound bank reader.
  python -I p3d.py list BANK                 show tones of one bank (name such as at00)
  python -I p3d.py wav BANK TONE OUT.wav     decode one tone (16 bit mono)
  python -I p3d.py catalog OUTDIR            read every pair on the disc, check it, write the TSV tables
Library: Bank(p3d_bytes, pbd_bytes).tones / .pcm(tone) -> (samples, loop_start, repeats)
"""
import struct, sys, wave, re, collections
AFS = 'E:/UrbanReign/disc/DVD000.AFS'; ELF = 'E:/UrbanReign/disc/SLUS_212.09'; PAIRS = (558, 1592)

def tone(b, o):
    g = lambda f, p: struct.unpack_from('<' + f, b, o + p)[0]
    return dict(index=g('H', 0), flags=b[o+2], group=g('b', 3), priority=b[o+4], chance=b[o+5], randmode=b[o+6], volcurve=b[o+7],
        link_no=g('H', 8), link_num=g('H', 0xA), x0C=g('I', 0xC), volgroup=b[o+0x10], send_bus=b[o+0x11], send_vol=b[o+0x12], x13=b[o+0x13],
        x14=g('I', 0x14), pitch=g('H', 0x18), detune=g('h', 0x1A), rand_detune=g('h', 0x1C), vol=b[o+0x1E], rand_vol=g('b', 0x1F),
        pan=b[o+0x20], pan2=b[o+0x21], rand_pan=g('b', 0x22), x23=b[o+0x23], vol_offset=g('f', 0x24), vol_min=g('f', 0x28), vol_max=g('f', 0x2C),
        adsr1=g('H', 0x30), adsr2=g('H', 0x32), x34=g('I', 0x34), vag_size=g('I', 0x38), vag_ofs=g('I', 0x3C),
        bend_scale=g('f', 0x40), vol_scale=g('f', 0x44), x48=b[o+0x48:o+0x50].hex())

FIL = ((0, 0), (60, 0), (115, -52), (98, -55), (122, -60))
def adpcm(d):
    """PS2 SPU2 ADPCM -> samples, loop start sample or None, True if the end block jumps back"""
    o = []; h1 = h2 = 0; ls = None; rep = False
    for i in range(0, len(d) - 15, 16):
        p, sh = d[i] >> 4, d[i] & 15; f = d[i+1]; a, b = FIL[p]
        if f & 4: ls = len(o)
        for c in d[i+2:i+16]:
            for n in (c & 15, c >> 4):
                v = (((n - 16 if n > 7 else n) << 12) >> sh) + int((h1 * a + h2 * b) / 64)  # truncation = ffmpeg; the chip may round differently (a few LSB)
                v = max(-32768, min(32767, v)); h2, h1 = h1, v; o.append(v)
        if f & 1: rep = bool(f & 2); break
    return o, ls, rep

class Bank:
    def __init__(s, p, b):
        m, s.version, s.id, n, s.hdsize, s.bdsize = struct.unpack_from('<4s4HI', p)
        if not (m == b'P3Dp' and s.version == 0xA01 and s.hdsize == len(p) == 16 + 104*n and s.bdsize == len(b)):
            raise ValueError((m, s.version, n, s.hdsize, len(p), s.bdsize, len(b)))
        s.pbd = b; s.tones = [tone(p, 16 + 80*i) for i in range(n)]
        for i, t in enumerate(s.tones):
            if t['index'] != i: raise ValueError('tone index')
            t['cone'] = struct.unpack_from('<6f', p, 16 + 80*n + 24*i); t['rate'] = t['pitch'] * 48000 / 4096
    def data(s, t): return s.pbd[t['vag_ofs']:t['vag_ofs'] + t['vag_size']]
    def pcm(s, t): return adpcm(s.data(t))
    def check(s):
        """every PBD byte belongs to exactly one sample; every sample is well formed ADPCM; returns notes"""
        pos = 0; notes = []
        for o, z in sorted({(t['vag_ofs'], t['vag_size']) for t in s.tones}):
            d = s.pbd[o:o+z]
            if o != pos or z % 16 or len(d) != z: notes.append(('layout', o, z, pos))
            pos = o + z
            if not all(x >> 4 < 5 and x & 15 < 13 for x in d[::16]): notes.append(('filter', o))
            fl = d[1::16]
            if not fl or not fl[-1] & 1: notes.append(('no end flag', o))
            if any(f & 1 for f in fl[:-2]): notes.append(('early end flag', o))
        if pos != len(s.pbd): notes.append(('tail', pos, len(s.pbd)))
        return notes

def pairs():
    f = open(AFS, 'rb'); n = struct.unpack('<4xI', f.read(8))[0]; t = struct.unpack('<%dI' % (2*n + 2), f.read(8*n + 8))
    f.seek(t[2*n]); nb = f.read(t[2*n+1])
    def rd(i): f.seek(t[2*i]); return f.read(t[2*i+1])
    d = {}
    for i in range(PAIRS[0], PAIRS[1] + 1):
        x = nb[48*i:48*i+32].split(b'\0')[0].decode(); m = re.match(r'sound/ok_se/se/(.+)\.(p3d|pbd)$', x)
        if m: d.setdefault(m[1], {})[m[2]] = i
    for k, v in d.items(): yield k, v['p3d'], v['pbd'], Bank(rd(v['p3d']), rd(v['pbd']))

class Elf:
    def __init__(s): s.b = open(ELF, 'rb').read()
    def o(s, va): return 2409856 + va - 0x34b580 if va >= 0x34b580 else 4096 + va - 0x100000
    def u(s, va, f): return struct.unpack_from('<' + f, s.b, s.o(va))
    def str(s, va):
        if not 0x34b580 <= va < 0x70bd00: return ''
        o = s.o(va); return s.b[o:s.b.index(b'\0', o)].decode('cp932', 'replace').replace('\t', ' ').replace('\n', ' ')

COLS = ('flags group priority chance randmode volcurve link_no link_num x0C volgroup send_bus send_vol x13 x14 detune rand_detune vol rand_vol pan pan2 '
        'rand_pan x23 vol_offset vol_min vol_max adsr1 adsr2 x34 bend_scale vol_scale x48').split()
def line(*a): return '\t'.join(map(str, a)) + '\n'

def catalog(out):
    e = Elf(); bt = {}; se = {}; st = collections.Counter(); uniq = set(); mism = []; bad = []
    for i in range(1, 477):
        a, c, n, t = e.u(0x624538 + 12*i, 'HHII'); assert a == i; bt[e.str(n)] = (i, c)
    for i in range(1, 3750):
        a, b, t, n, m = e.u(0x625BA0 + 20*i, '5I'); assert a == i; se[b, t] = (i, e.str(n), e.str(m))
    with open(out + '/sound-banks.banks.tsv', 'w', encoding='utf-8') as B, open(out + '/sound-banks.tones.tsv', 'w', encoding='utf-8') as T:
        B.write(line(*'bank code_index file_id p3d_afs0 pbd_afs0 p3d_size pbd_size tones distinct_samples seconds looped silent'.split()))
        T.write(line(*'bank tone se_id name comment rate seconds loop_start loop_repeat vag_ofs vag_size'.split(), *COLS,
                     *'cone_in cone_out cone_out_gain dist_max dist_begin dist_end'.split()))
        for name, p, q, b in pairs():
            r = b.check(); st['pairs'] += 1; idx, cnt = bt.get(name, ('', None))
            if r: bad.append((name, r[:3]))
            if cnt is not None and cnt != len(b.tones): mism.append((name, cnt, len(b.tones)))
            cache = {}; tot = lp = emp = 0
            for t in b.tones:
                k = t['vag_ofs'], t['vag_size']
                if k not in cache:
                    d = b.data(t); fl = d[1::16]; ls = next((i*28 for i, f in enumerate(fl) if f & 4), None)
                    end = next(i for i, f in enumerate(fl) if f & 1) + 1
                    cache[k] = end*28, ls, bool(fl[end-1] & 2), not any(any(d[i+2:i+16]) for i in range(0, end*16, 16))
                    uniq.add(d); tot += end*28 / t['rate']; lp += cache[k][2]; emp += cache[k][3]
                n, ls, rep, silent = cache[k]; s = se.pop((idx, t['index']), ('', '', '')) if idx else ('', '', '')
                st['tones'] += 1; st['flags%d repeat%d' % (t['flags'], rep)] += 1; st['named'] += bool(s[1]); st['silent'] += silent
                T.write(line(name, t['index'], *s, round(t['rate']), 'stub' if t['vag_size'] <= 32 else 'silent' if silent else round(n / t['rate'], 3), '' if ls is None else ls, int(rep), hex(k[0]), k[1],
                    *[round(t[c], 4) if isinstance(t[c], float) else t[c] for c in COLS], *['%g' % x for x in t['cone']]))
            B.write(line(name, idx, b.id, p, q, b.hdsize, b.bdsize, len(b.tones), len(cache), round(tot, 2), lp, emp)); st['samples'] += len(cache)
            st['bank not in code'] += idx == ''; st['file id != code index-1'] += bool(idx) and idx - 1 != b.id
    print(dict(st)); print('distinct sample data', len(uniq)); print('check notes', len(bad), bad[:5]); print('count mismatch', mism); print('SE ids without tone', len(se), list(se.items())[:5])
    with open(out + '/sound-banks.adxtable.tsv', 'w', encoding='utf-8') as A:
        A.write(line(*'id name file comment w10 w14 f18 f1C f20 w24 w28 w2C'.split()))
        for i in range(1586):
            w = e.u(0x63FD48 + 48*i, 'IIIIIi3f3I'); assert w[0] == i, (i, w)
            A.write(line(i, e.str(w[1]), e.str(w[2]), e.str(w[3]), *w[4:]))

if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'catalog': catalog(sys.argv[2])
    else:
        b = next(x for x in pairs() if x[0] == sys.argv[2])[3]
        if c == 'list':
            for t in b.tones: print(t['index'], round(t['rate']), 'Hz', t)
        else:
            t = b.tones[int(sys.argv[3])]; o, ls, r = b.pcm(t)
            with wave.open(sys.argv[4], 'wb') as w:
                w.setparams((1, 2, round(t['rate']), 0, 'NONE', '')); w.writeframes(struct.pack('<%dh' % len(o), *o))
            print(len(o), 'samples', round(t['rate']), 'Hz loop', ls, r, 'rms', round((sum(x*x for x in o) / len(o))**.5), 'peak', max(map(abs, o)))
