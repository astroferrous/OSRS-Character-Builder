"""Pets: which NPCs are followers, what tells same-named ones apart, and their pictures.

A pet is any NPC the game marks as a follower that can be picked up. Names of the colours and
forms come from RuneLite's gameval NpcID list (credits in THIRD-PARTY.md)."""
import re
import icons, models, skeletal
from osrscache import Buf

SLOT, OFFSET = 14, 100000     # our own equipment slot, and what is added to an NPC id to keep it apart from item ids
EXTRA = [6657]                # the pet rock doesn't follow, so it isn't marked as a follower

# First NPC id: names in id order. None means the usual one, which needs no label.
_CAT = ['light', 'brown', 'black', 'brown-grey', 'blue-grey']
_RUNS = {
    1619: ['grey'] + _CAT, 1626: ['light', 'grey'] + _CAT[1:], 5584: ['light', 'grey'] + _CAT[1:],
    5591: ['grey'] + _CAT, 5598: ['grey'] + _CAT,
    2130: ['green', 'orange', 'blue'], 3081: ['green', 'blue', 'white', 'purple'], 11159: ['orange', 'blue'],
    5559: ['purple', 'orange'], 11987: ['purple, old', 'orange, old'], 11985: ['old', 'old'], 8483: ['old'],
    6637: ['flying', 'walking'], 6756: ['red', 'grey', 'black', 'gold'],
    9497: ['crystal', 'dragonfruit', 'herb', 'white lily', 'redwood'],
    7354: ['fire', 'air', 'mind', 'water', 'earth', 'body', 'cosmic', 'chaos', 'nature', 'law', 'death', 'soul', 'astral', 'blood'],
    8028: ['wrath'],
    7452: ['tin', 'copper', 'iron', 'blurite'], 7642: ['silver', 'coal', 'gold', 'mithril', 'granite', 'adamantite', 'runite'],
    7711: ['amethyst'], 7739: ['lovakite', 'elemental', 'daeyalt'], 14923: ['lead', 'rubium', 'nickel'],
    16632: ['second form'], 8493: ['electric', 'fire', 'extinguished'], 12015: ['melee', 'shielded'],
    12182: ['oak', 'willow', 'maple', 'yew', 'magic', 'redwood', 'teak', 'mahogany', 'arctic'],
    14926: ['camphor', 'ironwood', 'jatoba', 'rosewood'],
    16361: ['yellow', 'brown', 'black', 'tan', 'white', 'toasted', 'chocolate', 'merle', 'black and white', 'tan', 'yellow', 'toasted',
            'tan', 'grey', 'cream', 'black and white', 'grey', 'chocolate', 'fawn', 'brown', 'black', 'white', 'yellow', 'black',
            'chocolate', 'merle', 'toasted', 'tan', 'white', 'toasted', 'red', 'white', 'black', 'brown', 'white', 'yellow'],
    16433: ['yellow', 'chocolate', 'black', 'black and white', 'grey', 'chocolate', 'tan', 'white', 'toasted', 'chocolate', 'merle',
            'black and white', 'tan', 'yellow', 'toasted', 'tan', 'grey', 'cream', 'fawn', 'brown', 'black', 'white', 'yellow', 'black',
            'chocolate', 'merle', 'toasted', 'tan', 'white', 'toasted', 'red', 'white', 'black', 'brown', 'white', 'yellow'],
}
LABELS = {first + n: name for first, l in _RUNS.items() for n, name in enumerate(l)}

SKIP = {12: 1, 15: 2, 16: 2, 18: 2, 42: 2, 74: 2, 75: 2, 76: 2, 77: 2, 78: 2, 79: 2, 93: 0, 95: 2, 99: 0, 103: 2, 107: 0, 109: 0,
        111: 0, 114: 2, 115: 8, 116: 2, 117: 8, 123: 0, 124: 2, 126: 2, 129: 0, 130: 0, 145: 0, 146: 2, 147: 0}


def read_npc(d):
    b, t = Buf(d), {'w': 128, 'h': 128, 'am': 0, 'ct': 0, 'ops': []}
    while True:
        o = b.u8()
        if o == 0: return t
        if o in (1, 61): t['m'] = [b.u16() if o == 1 else b.i32() for _ in range(b.u8())]
        elif o in (60, 62): n = b.u8(); b.p += n * (2 if o == 60 else 4)
        elif o == 2: t['name'] = b.string()
        elif o in (13, 14): t['stand' if o == 13 else 'walk'] = b.u16()
        elif o == 17: t['walk'] = b.u16(); b.p += 6
        elif 30 <= o < 35: t['ops'].append(b.string())
        elif o in (40, 41): t['rc' if o == 40 else 'rt'] = [(b.u16(), b.u16()) for _ in range(b.u8())]
        elif o in (97, 98): t['w' if o == 97 else 'h'] = b.u16()
        elif o == 100: t['am'] = b.s8()
        elif o == 101: t['ct'] = b.s8() * 5
        elif o == 102:
            bits = b.u8()
            for i in range(bits.bit_length()):
                if bits >> i & 1: b.bigsmart(); b.p += 1 if b.d[b.p] < 128 else 2
        elif o in (106, 118): b.p += 4 if o == 106 else 6; n = b.u8(); b.p += 2 * (n + 1)
        elif o == 122: t['follower'] = True
        elif o == 249:
            for _ in range(b.u8()):
                s = b.u8(); b.u24()
                b.string() if s else b.i32()
        elif o == 251: b.p += 2; t['ops'].append(b.string())
        elif o == 252: b.p += 13; t['ops'].append(b.string())
        elif o == 253: b.p += 15; t['ops'].append(b.string())
        elif o in SKIP: b.p += SKIP[o]
        else: raise ValueError(f'npc opcode {o}')


def find(files):
    """[(id, npc)] for every distinct pet, in name order, with same-named ones labelled."""
    out, seen = [], set()
    for i, d in sorted(files.items()):
        t = read_npc(d)
        if i not in EXTRA and not (t.get('follower') and any(re.match('pick-?up', o, re.I) for o in t['ops'])): continue
        key = repr([t.get(k) for k in ('name', 'm', 'rc', 'rt', 'w', 'h')])
        if not t.get('m') or key in seen: continue
        seen.add(key)
        if i in LABELS: t['name'] += f' ({LABELS[i]})'
        out.append((i, t))
    return sorted(out, key=lambda p: (re.sub(r' \(.*', '', p[1]['name'].lower()), p[0]))


def picture(ms, t, pose, textures):
    """A 36x32 inventory-style icon of a pet. ms: decoded models, pose: (types, groups, first frame), a skeletal animation or None."""
    m = models.join(ms)
    if isinstance(pose, dict): skeletal.pose(m, pose, 0)
    elif pose: models.pose(m, *pose)
    # Turn it a little, stand it on the ground, then step back until it fits.
    w, h, c, s = t['w'] / 128, t['h'] / 128, .82, .57
    m.vx, m.vz = [(x * c + z * s) * w for x, z in zip(m.vx, m.vz)], [(z * c - x * s) * w for x, z in zip(m.vx, m.vz)]
    m.vy = [y * h for y in m.vy]
    used = {v for i in range(m.nf) if not m.alpha or m.alpha[i] < 254 for v in (m.a[i], m.b[i], m.c[i])}
    lo, hi = zip(*((min(v[i] for i in used), max(v[i] for i in used)) for v in (m.vx, m.vy, m.vz)))
    size = max((hi[0] - lo[0]) / 30, (hi[1] - lo[1] + (hi[2] - lo[2]) * .3) / 26, .1)
    big = 200 / (size * 26)   # tiny models lose detail to rounding, so draw them all at one size
    mid = [(lo[0] + hi[0]) / 2, hi[1], (lo[2] + hi[2]) / 2]
    m.vx, m.vy, m.vz = ([(q - o) * big for q in v] for v, o in zip((m.vx, m.vy, m.vz), mid))
    return icons.draw(m, {'rs': [128] * 3, 'zm': int(512 * size * big), 'xa': 100, 'ya': 0, 'za': 0, 'xo': 0, 'yo': 0,
                          'am': t['am'], 'ct': t['ct'], 'rc': t.get('rc', ()), 'rt': t.get('rt', ())}, textures)
