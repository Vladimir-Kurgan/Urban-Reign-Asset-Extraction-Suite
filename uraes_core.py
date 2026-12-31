"""uraes_core.py - Urban Reign asset extraction engine (ISO -> unpack folder).

Reads DVD000.AFS straight out of the disc image and writes, under the output
folder:

  Models/Character/<Name>/chrNN.vmd      the 72 fighters
  Models/Props/<name>/weaponNN.vmd       loose props: weapons and rats
  Models/Stages/<Name>/bgNNm.vmd         the 32 stages, named from stages.tsv
  Anims/Clips/<group>/<pack>/<bank>/     one-clip .gyu banks + index.tsv
  Sounds/<family or Character|Stages>/<bank>/  P3Dp tones decoded to .wav

cb(label, i, n) reports progress per file. Catalog metadata lives in ../data.
"""
import struct, sys, wave, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE / 'lib'
DATA = HERE / 'data'
sys.path.insert(0, str(LIB))
from ppk import Ppk                                   # noqa: E402
from p3d import Bank as SoundBank                    # noqa: E402
from gyu import Bank as GyuBank                      # noqa: E402

DVD000_OFF = 1496016 * 2048


def rows(name):
    lines = (DATA / name).read_text(encoding='utf8').splitlines()
    head = lines[0].split('\t')
    return [dict(zip(head, r.split('\t'))) for r in lines[1:] if r]


class Iso:
    def __init__(self, path):
        self.f = open(path, 'rb')
        self.f.seek(DVD000_OFF)
        self.f.seek(4, 1)
        n = struct.unpack('<I', self.f.read(4))[0]
        self.ents = [struct.unpack('<II', self.f.read(8)) for _ in range(n + 1)]

    def read(self, i):
        o, s = self.ents[i]
        self.f.seek(DVD000_OFF + o)
        return self.f.read(s)

    def src(self, s):
        p = [int(x) for x in s.split('/')]
        d = self.read(p[0])
        for i in p[1:]:
            d = next(m.data for m in Ppk(d).members if m.index == i)
        return d


def write_manifest(path, head, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\t'.join(head) + '\n' + ''.join(l + '\n' for l in lines), encoding='utf8')


def _char_name(chars, col, bank):
    for c in chars:
        if bank in (c[col] or '').split():
            return c['name'] or c['debug_name'] or bank
    return bank


# ---------------------------------------------------------------- models
def extract_characters(iso, out, cb):
    chars = rows('characters.tsv')
    bymodel = {c['model']: c for c in chars}
    rs = [r for r in rows('models.files.tsv') if r['name'].startswith('chr')]
    man = []
    for i, r in enumerate(sorted(rs, key=lambda r: r['name'])):
        ch = bymodel.get(r['name'] + '.vmd', {})
        name = (ch.get('name') or ch.get('debug_name') or r['name']).replace('/', '_')
        d = out / 'Models' / 'Character' / name
        d.mkdir(parents=True, exist_ok=True)
        (d / (r['name'] + '.vmd')).write_bytes(iso.src(r['source (AFS0 id/ppk member)'] if 'source (AFS0 id/ppk member)' in r else r['source']))
        man.append('\t'.join([r['name'], name, r['name'] + '.vmd', ch.get('id', ''), r['md5']]))
        cb('Models/Character/%s/%s.vmd' % (name, r['name']), i + 1, len(rs))
    write_manifest(out / 'Models' / 'Character' / 'manifest.tsv', ['model', 'folder', 'file', 'fighter_id', 'md5'], man)


def extract_props(iso, out, cb):
    rs = [r for r in rows('models.files.tsv') if r['name'].startswith(('weapon', 'rat'))]
    for i, r in enumerate(sorted(rs, key=lambda r: r['name'])):
        d = out / 'Models' / 'Props' / r['name']
        d.mkdir(parents=True, exist_ok=True)
        (d / (r['name'] + '.vmd')).write_bytes(iso.src(r['source (AFS0 id/ppk member)'] if 'source (AFS0 id/ppk member)' in r else r['source']))
        cb('Models/Props/%s/%s.vmd' % (r['name'], r['name']), i + 1, len(rs))


def extract_stages(iso, out, cb):
    stages = {s['file_no']: s for s in rows('stages.tsv')}
    rs = [r for r in rows('models.files.tsv') if r['name'].startswith('bg')]
    man = []
    for i, r in enumerate(sorted(rs, key=lambda r: r['name'])):
        st = stages.get(r['name'][2:4], {})
        name = (st.get('name') or 'stage' + r['name'][2:4]).replace('/', '_')
        d = out / 'Models' / 'Stages' / name
        d.mkdir(parents=True, exist_ok=True)
        (d / (r['name'] + '.vmd')).write_bytes(iso.src(r['source (AFS0 id/ppk member)'] if 'source (AFS0 id/ppk member)' in r else r['source']))
        man.append('\t'.join([r['name'], name, r['name'] + '.vmd', st.get('id', ''), r['md5']]))
        cb('Models/Stages/%s/%s.vmd' % (name, r['name']), i + 1, len(rs))
    write_manifest(out / 'Models' / 'Stages' / 'manifest.tsv', ['model', 'folder', 'file', 'stage_id', 'md5'], man)


# ---------------------------------------------------------------- animations
def _split_bank(data, dest, cb, tag):
    b = GyuBank(data)
    dest.mkdir(parents=True, exist_ok=True)
    for ci in range(b.count):
        one = struct.pack('<II', 1, b.nch) + struct.pack('<%dI' % b.nch, *b.flags) + struct.pack('<I', 0) + \
            data[b.base + b.off[ci]: b.base + b.off[ci + 1] if ci + 1 < b.count else len(data)]
        (dest / ('%03d.gyu' % ci)).write_bytes(one)
        cb('%s/%03d.gyu' % (tag, ci), ci + 1, b.count)
    return b


def extract_anims(iso, out, cb):
    clips = rows('code-motion_clips.tsv')
    bybank = {}
    for c in clips:
        bybank.setdefault(c['bank_file'], []).append(c)
    man = []
    done = [0]
    tot = [0]

    def cb2(label, i, n):
        done[0] += 1
        cb(label, done[0], tot[0])

    def index_for(folder, bank_file):
        rs = sorted(bybank.get(bank_file, []), key=lambda c: int(c['clip']))
        lines = []
        for c in rs:
            nm = c['original_name']
            lines.append('\t'.join([folder + '/%03d_%s.gyu' % (int(c['clip']), nm) if nm else '%03d.gyu' % int(c['clip']),
                                    c['clip'], c['motion_id_in_bank'], c['global_motion_id'], c['frames_60hz'], nm, bank_file]))
        write_manifest(folder / 'index.tsv', ['file', 'clip', 'motion_id_in_bank', 'global_motion_id', 'frames_60hz', 'name', 'source'], lines)

    general = {1858: 'normal', 1859: '30frame', 1860: 'weapon'}
    tot[0] += sum(1 for c in clips if c['bank_file'].endswith('general.gyu') and 'normal' in c['bank_file'] or
                  c['bank_file'].endswith(('normal/general.gyu', '30frame/general.gyu', 'weapon/general.gyu')))
    for aid, bank in general.items():
        d = out / 'Anims' / 'Clips' / 'general' / bank
        _split_bank(iso.read(aid), d, cb2, 'general/' + bank)
        index_for(d, 'tec/motion/%s/general.gyu' % bank)
    packs = rows('ppk_files.tsv')
    members = {}
    for m in rows('ppk_members.tsv'):
        members.setdefault(m['file'], []).append((int(m['member']), m['path']))
    tot[0] += sum(len(members.get(p['file'], [])) for p in packs
                  if p['file'].startswith(('pmot', 'tmot', 'demo_data')))
    for p in packs:
        stem = p['file'][:-4]
        if stem.startswith('pmot'):
            grp, rel = 'player', stem
        elif stem.startswith('tmot'):
            grp, rel = 'team', stem
        elif stem.startswith('demo_data'):
            grp, rel = 'cutscene', stem
        else:
            continue
        data = iso.read(int(p['afs_id']))
        pb = Ppk(data)
        byidx = {i: m.data for i, m in enumerate(pb.members)}
        for mi, path in members.get(p['file'], []):
            if not path.endswith('.gyu'):
                continue
            bank = path.split('/')[-2]
            d = out / 'Anims' / 'Clips' / grp / rel / bank
            _split_bank(byidx[mi], d, cb2, '%s/%s/%s' % (grp, rel, bank))
            index_for(d, path)
    d = out / 'Anims' / 'Clips' / 'debug' / 'gyu_debug'
    _split_bank(iso.read(1857), d, cb2, 'debug/gyu_debug')
    index_for(d, 'tec/motion/gyu_debug.gyu')


# ---------------------------------------------------------------- sounds
FAM = [(r'ss\d', 'system'), (r'at\d', 'attacks'), (r'co\d', 'hits'), (r'wp\d', 'weapons'),
       (r'impact|inpact', 'impacts'), (r'(dw|fs)\d', 'bodies')]


def sound_dir(bank, chars, stages):
    if bank.startswith('cv') or bank.startswith('na_vo'):
        col = 'announcer_bank' if bank.startswith('na_vo') else ('cutscene_voice_bank' if bank[-1] in 'ab' else 'voice_bank')
        return 'Character/%s/%s' % (_char_name(chars, col, bank), bank)
    m = re.match(r'stage(\d+)', bank)
    if m:
        st = stages.get(m.group(1), {})
        return 'Stages/%s/%s' % ((st.get('name') or bank).replace('/', '_'), bank)
    for pat, fam in FAM:
        if re.match(pat, bank):
            return fam + '/' + bank
    return 'misc/' + bank


def extract_sounds(iso, out, cb):
    chars = rows('characters.tsv')
    stages = {s['file_no']: s for s in rows('stages.tsv')}
    tones = {}
    for t in rows('sound-banks.tones.tsv'):
        tones[(t['bank'], str(t['tone']))] = t
    bs = rows('sound-banks.banks.tsv')
    tot = sum(len([1 for k in tones if k[0] == b['bank']]) for b in bs)
    done = [0]
    for i, b in enumerate(bs):
        bank = SoundBank(iso.read(int(b['p3d_afs0'])), iso.read(int(b['pbd_afs0'])))
        d = out / 'Sounds' / sound_dir(b['bank'], chars, stages)
        d.mkdir(parents=True, exist_ok=True)
        man = []
        for t in bank.tones:
            o, ls, rep = bank.pcm(t)
            tn = tones.get((bank.tones and b['bank'], str(t['index'])), {})
            fn = '%02d_%s.wav' % (t['index'], (tn.get('name') or 'tone%d' % t['index']).replace('/', '_').replace(' ', '_'))
            with wave.open(str(d / fn), 'wb') as w:
                w.setparams((1, 2, round(t['rate']), 0, 'NONE', ''))
                w.writeframes(struct.pack('<%dh' % len(o), *o))
            man.append('\t'.join([str(t['index']), tn.get('name', ''), str(round(t['rate'])), str(len(o)), fn]))
            done[0] += 1
            cb('Sounds/%s/%s' % (sound_dir(b['bank'], chars, stages), fn), done[0], tot)
        write_manifest(d / 'manifest.tsv', ['tone', 'name', 'rate', 'samples', 'file'], man)