"""Build the website's data/ folder from an OSRS cache.

    python tools/build.py                 # uses the cache RuneLite keeps on this PC
    python tools/build.py --cache FOLDER  # folder holding main_file_cache.dat2

The cache is only ever read.
"""
import argparse, colorsys, gzip, hashlib, json, multiprocessing as mp, os, re, shutil, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from osrscache import Buf, Cache
import attacks, icons, models, pets, skeletal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.expanduser('~/.runelite/jagexcache/oldschool/LIVE')
CONFIG, MODELS, SPRITES, TEXTURES, FRAMES, FRAMEMAPS = 2, 7, 8, 9, 0, 1
KIT, ENUM, NPC, ITEM, SEQ, SPOT, DBROW = 3, 8, 9, 10, 12, 13, 38
SHARD = 40            # models per download
ICON_COLS, ICON_ROWS = 28, 32

# The character creator's own database tables: name, body A kit, body B kit,
# and for hair the variant shown under headwear.
STYLE_TABLES = {'hair': 37, 'jaw': 38, 'torso': 65, 'arms': 66, 'legs': 67, 'feet': 68, 'hands': 69}
STYLE_PARTS = {'hair': 0, 'jaw': 1, 'torso': 2, 'arms': 3, 'hands': 4, 'legs': 5, 'feet': 6}
# Swatch colours shown by the creator (enum ids).
PALETTES = {'hair': 890, 'torso': 789, 'legs': 791, 'feet': 5290, 'skin': 998}
SKIN_ORDER = 999

# Colours the client swaps onto the models. They live in the game client, not the
# cache; each one is checked against the palettes above, and palette entries past
# the end of a list are matched to the nearest model colour.
_NEW = [8, 5281, 10438, 3650, 38214, 43691, 200, 571, 908, 21830, 28946, 49835, 51526]
_BODY = [8741, 12, 64030, 43162, 7735, 8404, 1701, 38430, 24094, 10153, 56621, 4783, 1341, 16578, 35003]
RECOLOUR = {
    'hair': [6798, 107, 10283, 16, 4797, 7744, 5799, 4634, 33697, 22433, 2983, 54193] + _NEW,
    'torso': _BODY + [25239] + _NEW,
    'legs': [25238, 8742] + _BODY[1:] + _NEW,
    'feet': [4626, 11146, 6439, 12, 4758, 10270],
    'skin': [4550, 4537, 5681, 5673, 5790, 6806, 8076, 4574],
}
# Second shades. Hair models mark theirs with the placeholder 55232, tops with 9104.
SECOND = {
    'hair': (55232, [6554, 115, 10304, 28, 5702, 7756, 5681, 4510, 33701, 22437, 2859, 54197, 16, 5157, 10446, 3658, 38222,
                     43571, 472, 580, 784, 21966, 28950, 49839, 51534]),
    'torso': (9104, [9104, 10275, 7595, 3610, 7975, 8526, 918, 38802, 24466, 10145, 58654, 5027, 1457, 16565, 34991, 25486,
                     24, 5392, 10429, 3673, 38201, 43579, 192, 687, 412, 21821, 28835, 50076, 51517]),
}

STAND, WALK, RUN = 808, 819, 824
EMOTES = [('Yes', 855, 700), ('No', 856, 701), ('Think', 857, 702), ('Bow', 858, 703), ('Angry', 859, 704),
          ('Cry', 860, 705), ('Laugh', 861, 706), ('Cheer', 862, 707), ('Wave', 863, 708), ('Beckon', 864, 709),
          ('Clap', 865, 711), ('Dance', 866, 710), ('Panic', 2105, 712), ('Jig', 2106, 713), ('Spin', 2107, 714),
          ('Headbang', 2108, 715), ('Jump for Joy', 2109, 716), ('Raspberry', 2110, 717), ('Yawn', 2111, 718),
          ('Salute', 2112, 719), ('Shrug', 2113, 720), ('Blow Kiss', 1374, 721), ('Glass Box', 1131, 722),
          ('Climb Rope', 1130, 723), ('Lean', 1129, 724), ('Glass Wall', 1128, 725), ('Idea', 4276, 732),
          ('Stamp', 4278, 730), ('Flap', 4280, 731), ('Slap Head', 4275, 729), ('Zombie Walk', 3544, 733),
          ('Zombie Dance', 3543, 734), ('Rabbit Hop', 6111, 735), ('Air Guitar', 4751, 738),
          ('Sit up', 874, 1202), ('Push up', 872, 1204), ('Star jump', 870, 1203), ('Jog', 868, 739),
          ('Flex', 8917, 2426), ('Explore', 8541, 2423), ('Party', 10031, 3606), ('Fortis Salute', 10796, 5246),
          ('Sit down', 10053, 5248)]
# Which way a weapon is held is sent by the game server, so it isn't in the cache.
# First match on the item name wins: (pattern, stand, walk, run).
STANCES = [
    (r"dinh's|bulwark", 7508, 7510, 7509),
    (r'elder maul', 7518, 7520, 7519),
    (r'abyssal bludgeon', 1652, 3293, 2847),
    (r'abyssal dagger', 3296, WALK, RUN),
    (r'chainmace', 244, 247, 248),
    (r'ballista', 7220, 7223, 7221),
    (r'barrelchest anchor', 5869, 5867, 5868),
    (r'soulreaper axe', 10169, 10170, 11170),
    (r'(ivandis|blisterwood) flail', 8009, 8011, 8016),
    (r'hallowed flail', 14248, 14245, 14246),
    (r'crimson kisten', 14251, 14252, 14254),
    (r'hallowfell', 14465, 14466, 14468),
    (r'ascension crossbow', 15110, 15111, 15112),
    (r'^obligator', 15118, 15119, 15121),
    (r"zorya's tome", 15135, 15136, 15138),
    (r'granite maul', 1662, 1663, 1664),
    (r'scythe of vitur|holy scythe|sanguine scythe', 8057, WALK, RUN),
    (r"tumeken's shadow", 9494, 1703, 1707),
    (r'venator bow', 9857, 9859, 9860),
    (r"karil's crossbow", 2074, 2076, 2077),
    (r"dharok's greataxe", 2065, 2064, RUN),
    (r"verac's flail|guthan's warspear", 2061, 2060, RUN),
    (r'nightmare staff', 4504, 1205, 1210),
    (r'zamorakian (spear|hasta)', 1713, 1703, 1707),
    (r'chinchompa', 3175, 3177, 3178),
    (r'salamander|swamp lizard', 5246, WALK, RUN),
    (r'banner', 1421, 1422, 1427),
    (r'rubber chicken', 1832, 1830, 1831),
    (r'felling axe', 10598, 10599, 10600),
    (r'godsword|2h sword|saradomin sword|blessed sword|colossal blade', 7053, 7052, 7043),
    (r'whip|tentacle', STAND, 1660, 1661),
    (r'crossbow', 4591, 4226, 4228),
    (r'staff|crozier|sceptre of|trident|battlestaff|halberd|spear|hasta|crook', 813, 1146, 1210),
]


def read_enum(d):
    b = Buf(d)
    while True:
        o = b.u8()
        if o == 0: return {}
        if o in (1, 2): b.u8()
        elif o == 3: b.string()
        elif o == 4: b.i32()
        elif o == 5: return {b.i32(): b.string() for _ in range(b.u16())}
        elif o == 6: return {b.i32(): b.i32() for _ in range(b.u16())}
        else: raise ValueError(f'enum opcode {o}')


def read_dbrow(d):
    b, cols, table = Buf(d), {}, None
    small = lambda: b.u8() if b.d[b.p] < 128 else b.u16() - 32768
    while True:
        o = b.u8()
        if o == 0: return table, cols
        if o == 3:
            b.u8()
            while (c := b.u8()) != 255:
                types = [small() for _ in range(b.u8())]
                cols[c] = [b.string() if t == 36 else b.i32() for _ in range(small()) for t in types]
        elif o == 4:
            table = 0
            while True:
                x = b.u8(); table = table << 7 | x & 127
                if x < 128: break
        else: raise ValueError(f'dbrow opcode {o}')


def read_kit(d):
    b, k = Buf(d), {'m': []}
    while True:
        o = b.u8()
        if o == 0: return k
        if o == 1: k['part'] = b.u8()
        elif o == 2: k['m'] = [b.u16() for _ in range(b.u8())]
        elif o == 3: k['hidden'] = True
        elif o == 5: k['m'] = [b.i32() for _ in range(b.u8())]
        elif o == 40: k['rc'] = [(b.u16(), b.u16()) for _ in range(b.u8())]
        elif o == 41: k['rt'] = [(b.u16(), b.u16()) for _ in range(b.u8())]
        elif 60 <= o < 70: b.u16()
        elif 70 <= o < 80: b.i32()
        else: raise ValueError(f'kit opcode {o}')


U16 = {1: 'inv', 4: 'zm', 5: 'xa', 6: 'ya', 95: 'za', 24: 'm1', 26: 'f1', 78: 'm2', 79: 'f2', 94: 'cat'}
I32 = {44: 'inv', 46: 'm1', 47: 'm2', 49: 'f1', 50: 'f2'}
SKIP = {15: 0, 16: 0, 11: 0, 65: 0, 160: 0, 251: 0, 12: 4, 42: 1, 51: 4, 52: 4, 53: 4, 54: 4, 75: 2, 90: 2, 91: 2,
        92: 2, 93: 2, 97: 2, 98: 2, 99: 2, 115: 1, 139: 2, 140: 2, 148: 2, 149: 2}


def read_item(d):
    b = Buf(d)
    t = {'zm': 2000, 'xa': 0, 'ya': 0, 'za': 0, 'xo': 0, 'yo': 0, 'rs': [128, 128, 128], 'am': 0, 'ct': 0}
    while True:
        o = b.u8()
        if o == 0: return t
        if o in U16: t[U16[o]] = b.u16()
        elif o in I32: t[I32[o]] = b.i32()
        elif o in SKIP: b.p += SKIP[o]
        elif o == 2: t['name'] = b.string()
        elif o in (3, 9) or 30 <= o < 40: b.string()
        elif o == 7: t['xo'] = b.s16()
        elif o == 8: t['yo'] = b.s16()
        elif o == 13: t['s1'] = b.s8()
        elif o == 14: t['s2'] = b.s8()
        elif o == 27: t['s3'] = b.s8()
        elif o in (23, 45): t['m0'] = b.u16() if o == 23 else b.i32(); t['mo'] = b.u8()
        elif o in (25, 48): t['f0'] = b.u16() if o == 25 else b.i32(); t['fo'] = b.u8()
        elif o == 40: t['rc'] = [(b.u16(), b.u16()) for _ in range(b.u8())]
        elif o == 41: t['rt'] = [(b.u16(), b.u16()) for _ in range(b.u8())]
        elif o == 43:
            b.u8()
            while b.u8(): b.string()
        elif 100 <= o < 110: b.p += 4
        elif 110 <= o <= 112: t['rs'][o - 110] = b.u16()
        elif o == 113: t['am'] = b.s8()
        elif o == 114: t['ct'] = b.s8() * 5
        elif o == 161: n = b.u16(); b.p += 2 * n
        elif o == 200: b.p += 2; b.string()
        elif o == 201: b.p += 13; b.string()
        elif o == 202: b.p += 15; b.string()
        elif o == 249:
            for _ in range(b.u8()):
                s = b.u8(); b.u24()
                b.string() if s else b.i32()
        else: raise ValueError(f'item opcode {o}')


def read_seq(d):
    b, s = Buf(d), {'step': -1, 'l': -1, 'r': -1}
    while True:
        o = b.u8()
        if o == 0: return s
        if o == 1:
            n = b.u16(); s['len'] = [b.u16() for _ in range(n)]
            lo = [b.u16() for _ in range(n)]
            s['fr'] = [(b.u16(), x) for x in lo]
        elif o == 2: s['step'] = b.u16()
        elif o == 3: n = b.u8(); b.p += n
        elif o in (4, 19): pass
        elif o in (5, 8, 9, 10, 11, 16): b.u8()
        elif o == 6: s['l'] = b.u16()
        elif o == 7: s['r'] = b.u16()
        elif o == 12: n = b.u8(); b.p += 4 * n
        elif o == 13: s['maya'] = b.i32()
        elif o == 14: n = b.u16(); b.p += 8 * n
        elif o == 15: s['from'], s['to'] = b.u16(), b.u16()
        elif o == 17: n = b.u8(); b.p += n
        elif o == 18: b.string()
        else: raise ValueError(f'seq opcode {o}')


def read_spot(d):
    """A spot effect: a model with its own animation, drawn on top of the player."""
    b, s = Buf(d), {}
    while True:
        o = b.u8()
        if o == 0: return s
        if o in (1, 3): s['m'] = b.u16() if o == 1 else b.i32()
        elif o == 2: s['an'] = b.u16()
        elif o in (4, 5): s['w' if o == 4 else 'h'] = b.u16()
        elif o == 6: b.u16()
        elif o in (7, 8): s['am' if o == 7 else 'ct'] = b.u8()
        elif o == 9: b.string()
        elif o in (40, 41): s['rc' if o == 40 else 'rt'] = [(b.u16(), b.u16()) for _ in range(b.u8())]
        else: raise ValueError(f'spot effect opcode {o}')


def both(a):
    """An animation or effect id as [body A, body B]."""
    return list(a) if isinstance(a, tuple) else [a, a]


def hsl_rgb(h, gamma):
    H = (h >> 10) / 64 + .0078125; S = (h >> 7 & 7) / 8 + .0625
    return [max(0, min(255, int(v ** gamma * 256))) for v in colorsys.hls_to_rgb(H, (h & 127) / 128, S)]


def match_colours(palette, known):
    """Extend `known` model colours to cover the whole palette, by nearest colour."""
    rgb = [((c >> 16) & 255, c >> 8 & 255, c & 255) for c in palette]
    err = lambda a, b: sum((x - y) ** 2 for x, y in zip(a, b))
    known = known[:len(palette)]
    gamma = min((g / 100 for g in range(50, 121, 5)), key=lambda g: sum(err(hsl_rgb(h, g), c) for h, c in zip(known, rgb)))
    worst = max((err(hsl_rgb(h, gamma), c) ** .5, i) for i, (h, c) in enumerate(zip(known, rgb)))
    if len(known) < len(rgb):
        table = [(h, hsl_rgb(h, gamma)) for h in range(65536)]
        known = known + [min(table, key=lambda t: err(t[1], c))[0] for c in rgb[len(known):]]
    return known, gamma, worst


_c = _tex = None


def _init(folder, tex):
    global _c, _tex
    _c, _tex = Cache(folder), tex


def job_model(a):
    i, skin = a
    d = _c.group(MODELS, i)
    if d is None:
        return i, None, None, False
    m = models.decode(d)
    return i, models.pack(m, skin), sorted(set(m.tex) - {-1}) if m.tex else [], m.groups is None and not (skin and m.skin)


def job_icon(a):
    k, t = a
    if 'pet' in t:
        return k, pets.picture([models.decode(_c.group(MODELS, i)) for i in t['m']], t, t['pet'], _tex)
    d = _c.group(MODELS, t['inv']) if 'inv' in t else None
    try:
        return k, icons.draw(models.decode(d), t, _tex) if d else None
    except (ValueError, IndexError, ZeroDivisionError):
        return k, None


def main():
    from PIL import Image
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cache', default=DEFAULT)
    ap.add_argument('--out', default=os.path.join(ROOT, 'data'))
    a = ap.parse_args()
    if not os.path.exists(os.path.join(a.cache, 'main_file_cache.dat2')):
        sys.exit(f'No OSRS cache in {a.cache}. Open RuneLite once, or pass --cache.')
    t0 = time.time()
    log = lambda s: print(f'[{time.time() - t0:5.1f}s] {s}', flush=True)
    c = Cache(a.cache)
    out = tempfile.mkdtemp(prefix='osrs-build-')
    for s in ('models', 'anims', 'icons', 'textures', 'ui'):
        os.makedirs(os.path.join(out, s))
    dump = lambda p, v: open(os.path.join(out, p), 'w', encoding='utf-8').write(json.dumps(v, separators=(',', ':'), ensure_ascii=False))

    # --- character creator
    enums = c.files(CONFIG, ENUM)
    palettes = {}
    for k, e in PALETTES.items():
        v = read_enum(enums[e]); palettes[k] = [v[i] for i in range(len(v))]
    recol = {}
    for k, known in RECOLOUR.items():
        recol[k], g, w = match_colours(palettes[k], known)
        log(f'{k}: {len(palettes[k])} colours, {len(palettes[k]) - len(known)} matched to nearest, gamma {g}, worst known difference {w[0]:.0f} (#{w[1]})')
    second = {}
    for k, (find, l) in SECOND.items():  # colours newer than the list get a slightly lighter first shade
        second[k] = [find, l + [(h & 0xFF80) | min(126, (h & 127) + 8) for h in recol[k][len(l):]]]
        far = max(sum(abs(x - y) for x, y in zip(hsl_rgb(p, 1), hsl_rgb(q, 1))) for p, q in zip(recol[k], second[k][1]))
        log(f'{k}: second shade, largest step from the first {far}/765')
    order = read_enum(enums[SKIN_ORDER])
    kits = {i: read_kit(d) for i, d in c.files(CONFIG, KIT).items()}
    styles = {k: [] for k in STYLE_TABLES}
    tables = {v: k for k, v in STYLE_TABLES.items()}
    for i, d in sorted(c.files(CONFIG, DBROW).items()):
        try: t, col = read_dbrow(d)
        except (ValueError, IndexError): continue
        if t in tables:
            part = tables[t]
            s = {'n': col[0][0], 'k': [col[1][0], col[2][0]]}
            if part == 'hair' and 4 in col: s['h'] = [col[4][0], col[5][0]]
            for g in (0, 1):
                assert kits[s['k'][g]]['part'] == STYLE_PARTS[part] + 7 * g, (part, s)
            styles[part].append(s)
    for part, l in styles.items():
        l.sort(key=lambda s: min(s['k'][0], 999))
        log(f'{part}: {len(l)} styles')
    used = {k for l in styles.values() for s in l for k in s['k'] + s.get('h', [])}
    kits = {i: {k: v for k, v in kits[i].items() if k in ('m', 'rc', 'rt')} for i in sorted(used)}

    # --- items
    items, seen, bad = [], {}, 0
    for i, d in sorted(c.files(CONFIG, ITEM).items()):
        t = read_item(d)
        name = re.sub(r'<[^>]*>', '', t.get('name', 'null'))
        # Slot 11 holds minigame-only icons, repeated once per beard; players can't equip them.
        if t.get('s1', -1) in (-1, 11) or name.lower() == 'null': continue
        key = json.dumps([name] + [t.get(k) for k in ('s1', 's2', 's3', 'm0', 'm1', 'm2', 'mo', 'f0', 'f1', 'f2', 'fo', 'rc', 'rt', 'inv')])
        if key in seen: continue
        seen[key] = 1; t['id'], t['name'] = i, name; items.append(t)
    log(f'{len(items)} equippable items')
    def record(t):
        r = {}
        for g, ks in (('m', ('m0', 'm1', 'm2')), ('f', ('f0', 'f1', 'f2'))):
            ms = [t[k] for k in ks if k in t]
            if ms: r[g] = ms
        for k in ('mo', 'fo', 'rc', 'rt'):
            if t.get(k): r[k] = t[k]
        return r
    rec, lists = [], [attacks.UNARMED]
    for t in items:
        r = {'i': t['id'], 'n': t['name'], 's': [t[k] for k in ('s1', 's2', 's3') if t.get(k, -1) >= 0], **record(t)}
        if t['s1'] == 3:
            for pat, l in attacks.BY_NAME:
                if re.search(pat, t['name'], re.I): break
            else: l = attacks.BY_CATEGORY.get(t.get('cat'), attacks.UNARMED)
            if l not in lists: lists.append(l)
            if l is not attacks.UNARMED: r['a'] = lists.index(l)
            for n, st in enumerate(STANCES):
                if re.search(st[0], t['name'], re.I): r['p'] = n; break
        if t['s1'] in (3, 5):
            for n, sp in enumerate(attacks.SPECIALS):
                if re.search(sp[1], t['name'], re.I): r['sp'] = n; break
        rec.append(r)

    # --- attacks and special attacks
    seqs, spots = {i: read_seq(d) for i, d in c.files(CONFIG, SEQ).items()}, c.files(CONFIG, SPOT)
    by_name = {}
    for r in rec: by_name.setdefault(r['n'], r['i'])
    specials = []
    for name, _, item, anim, fx, height in attacks.SPECIALS:
        s = {'n': name, 'i': by_name.get(item), 'a': both(anim)}
        if s['i'] is None: log(f'WARNING: no item called {item}; its special attack is left out of the list')
        if fx: s['fx'] = both(fx); s['h'] = height
        specials.append(s)
    lists = [[[n, *both(x)] for n, x in l] for l in lists]
    effects = {x: read_spot(spots[x]) for s in specials for x in s.get('fx', ())}
    wanted = ({STAND, WALK, RUN} | {e[1] for e in EMOTES} | {x for s in STANCES for x in s[1:]} | {x[1] for x in attacks.SPELLS} |
              {i for l in lists for x in l for i in x[1:]} | {i for s in specials for i in s['a']} | {e['an'] for e in effects.values()})
    # Some animations put a particular item in a hand, such as a bow with its string drawn.
    known, held, raw = {r['i'] for r in rec}, {}, c.files(CONFIG, ITEM)
    for i in wanted:
        for x in (seqs[i]['l'] - 512, seqs[i]['r'] - 512):
            if x >= 0 and x not in known and x in raw: held[x] = record(read_item(raw[x]))
    log(f'{len(lists)} attack styles, {len(specials)} special attacks, {len(effects)} effects, {len(held)} held items')

    # --- pets, listed after the items and worn in a slot of their own
    followers = pets.find(c.files(CONFIG, NPC))
    for i, t in followers:
        r = {'i': pets.OFFSET + i, 'n': t['name'], 's': [pets.SLOT], 'm': t['m']}
        for k, usual in (('rc', None), ('rt', None), ('w', 128), ('h', 128), ('am', 0), ('ct', 0), ('stand', None), ('walk', None)):
            if t.get(k, usual) != usual: r[k] = t[k]
        wanted |= {t[k] for k in ('stand', 'walk') if k in t}
        rec.append(r)
    log(f'{len(followers)} pets')

    # --- textures
    tex, texels = {}, {}
    for i, d in c.files(TEXTURES, 0).items():
        b = Buf(d); sp = b.u16(); b.u16(); b.u8(); tex[i] = (sp, b.u8(), b.u8())
        _, _, ox, oy, w, h, px = models.sprites(c.group(SPRITES, sp))[0]
        im = Image.frombytes('RGBA', (w, h), px)
        full = Image.new('RGBA', (max(w + ox, h + oy),) * 2); full.paste(im, (ox, oy)); im = full
        texels[i] = (im.width, im.tobytes())
        tex[i] += (im,)

    # --- models and icons, in parallel
    want, order_m = set(), []
    for l in [k['m'] for k in kits.values()] + [r.get('m', []) + r.get('f', []) for r in rec + list(held.values())] + [[e['m'] for e in effects.values()]]:
        for m in l:
            if m not in want: want.add(m); order_m.append(m)
    skinned, used = set(), {}     # models that need their bones, and the bones each skeletal animation has to move
    for _, t in followers:
        moves = [t[k] for k in ('stand', 'walk') if k in t and 'maya' in seqs[t[k]]]
        if moves:
            skinned.update(t['m'])
            bones = {b for m in t['m'] for v in models.decode(c.group(MODELS, m)).skin or () for b, _ in v}
            for i in moves: used.setdefault(i, set()).update(bones)
    maps, frames, done = {}, {}, {}
    def read_anim(i):
        """(bone types, bone groups, frames) of an animation, or a dict for the newer skeletal kind."""
        s = seqs[i]
        if 'maya' in s:
            if i not in done:
                done[i] = skeletal.animate(c.files(skeletal.CURVES, s['maya'] >> 16)[s['maya'] & 0xffff], lambda k: c.group(FRAMEMAPS, k), s['to'] - s['from'], used[i])
            return done[i]
        fr, fm = [], None
        for g, f in s['fr']:
            if g not in frames: frames[g] = c.files(FRAMES, g)
            d = frames[g].get(f)
            if d is None: fr.append([]); continue
            k = d[0] << 8 | d[1]
            if k not in maps: maps[k] = models.framemap(c.group(FRAMEMAPS, k))
            fm = k; fr.append(models.frame(d, maps[k][0]))
        return *maps[fm], fr
    def pet_job(t):
        a = read_anim(t['stand']) if 'stand' in t else None
        return {**t, 'pet': a if isinstance(a, dict) else a and (a[0], a[1], a[2][0])}
    index, blobs, texused, nogroup = {}, [], set(), 0
    shard, n, size, off = [], 0, 0, 0
    def flush():
        nonlocal shard, n, size, off
        z = gzip.compress(b''.join(shard), 9, mtime=0); size += len(z)
        open(os.path.join(out, 'models', f'{n}.bin'), 'wb').write(z)
        shard, n, off = [], n + 1, 0
    with mp.Pool(initializer=_init, initargs=(a.cache, texels)) as pool:
        for i, blob, tx, maya in pool.imap(job_model, [(m, m in skinned) for m in order_m], 32):
            if blob is None: bad += 1; continue
            index[i] = [n, off]; off += len(blob); shard.append(blob); texused.update(tx); nogroup += maya
            if len(shard) == SHARD: flush()
        if shard: flush()
        log(f'{len(index)} models in {n} files, {size / 1e6:.1f} MB ({bad} missing, {nogroup} without bones)')
        per, atl, miss = ICON_COLS * ICON_ROWS, None, 0
        keep = ('inv', 'zm', 'xa', 'ya', 'za', 'xo', 'yo', 'rs', 'am', 'ct', 'rc', 'rt')
        def save(k):
            atl.save(os.path.join(out, 'icons', f'{k}.webp'), lossless=True, method=4, exact=False)
        pics = [{x: t[x] for x in keep if x in t} for t in items] + [pet_job(t) for _, t in followers]
        for k, px in pool.imap(job_icon, enumerate(pics), 16):
            if k % per == 0:
                if atl: save(k // per - 1)
                atl = Image.new('RGBA', (ICON_COLS * 36, ICON_ROWS * 32))
            if px: atl.paste(Image.frombytes('RGBA', (36, 32), px), (k % per % ICON_COLS * 36, k % per // ICON_COLS * 32))
            else: miss += 1
        save((len(pics) - 1) // per)
    log(f'{len(pics)} icons ({miss} blank)')
    for r in list(kits.values()) + rec + list(held.values()):
        texused.update(b for _, b in r.get('rt', ()))
    texinfo = {}
    for i in sorted(texused):
        if i in tex:
            tex[i][3].save(os.path.join(out, 'textures', f'{i}.png')); texinfo[i] = [tex[i][3].width, tex[i][1], tex[i][2]]

    if bad:
        log(f'WARNING: {bad} models are not in this cache yet. Leave RuneLite open a few minutes and rebuild.')
        for r in list(kits.values()) + rec + list(held.values()):
            for g in ('m', 'f'):
                if g in r: r[g] = [x for x in r[g] if x in index]

    # --- animations
    anims = {}
    for i in sorted(wanted):
        s, got = seqs[i], read_anim(i)
        if isinstance(got, dict):
            dump(f'anims/{i}.json', got); anims[i] = len(got['fr']); continue
        types, groups, fr = got
        dump(f'anims/{i}.json', {'t': types, 'g': groups, 'len': s['len'], 'step': s['step'], 'l': s['l'], 'r': s['r'], 'fr': fr})
        anims[i] = len(fr)
    log(f'{len(anims)} animations, {len(done)} of them skeletal')

    # --- interface art
    ui = [1523, 156, 157, 158, 159, 160, 161, 162, 163, 164, 165, 166, 170, 174, 179, 297, 308, 309, 310, 311, 312, 313, 314, 315, 172, 535, 899] + [e[2] for e in EMOTES]
    for i in ui:
        mw, mh, ox, oy, w, h, px = models.sprites(c.group(SPRITES, i))[0]
        Image.frombytes('RGBA', (w, h), px).save(os.path.join(out, 'ui', f'{i}.png'))

    stamp = time.strftime('%Y-%m-%d', time.gmtime(os.path.getmtime(os.path.join(a.cache, 'main_file_cache.dat2'))))
    dump('items.json', rec)
    h = hashlib.sha256()
    for p, ds, fs in os.walk(out):
        ds.sort()
        for f in sorted(fs): h.update(open(os.path.join(p, f), 'rb').read())
    dump('core.json', {
        'cacheDate': stamp, 'version': h.hexdigest()[:10], 'styles': styles, 'kits': kits, 'palettes': palettes, 'recolour': recol, 'second': second,
        'skinOrder': [i for i, _ in sorted(order.items(), key=lambda x: x[1])], 'textures': texinfo, 'models': index,
        'emotes': [e for e in EMOTES if e[1] in anims],
        'stances': [[x if x in anims else d for x, d in zip(s[1:], (STAND, WALK, RUN))] for s in STANCES],
        'attacks': lists, 'specials': specials, 'effects': effects, 'held': held, 'spells': attacks.SPELLS,
        'icons': [ICON_COLS, ICON_ROWS]})
    if os.path.isdir(a.out): shutil.rmtree(a.out)
    shutil.copytree(out, a.out); shutil.rmtree(out)
    tot = sum(os.path.getsize(os.path.join(p, f)) for p, _, fs in os.walk(a.out) for f in fs)
    log(f'done: {a.out}, {tot / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
