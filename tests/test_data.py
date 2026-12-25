"""Checks the built data/ folder is complete. Run: python -m unittest discover tests"""
import gzip, json, os, struct, unittest

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')


def load(name):
    with open(os.path.join(DATA, name), encoding='utf-8') as f:
        return json.load(f)


core, items = load('core.json'), load('items.json')


class Data(unittest.TestCase):
    def test_every_model_is_present_and_whole(self):
        shards = {}
        for i, (n, off) in core['models'].items():
            if n not in shards:
                shards[n] = gzip.open(os.path.join(DATA, 'models', f'{n}.bin')).read()
            nv, nf, nt, flags, _ = struct.unpack_from('<HHHBB', shards[n], off)
            size = 8 + nv * 6 + nf * 8 + (nf * 4 + nt * 6 if flags & 16 else 0) + (nv if flags & 1 else 0)
            size += nf * bin(flags & 0b101110).count('1')
            if flags & 64:
                for _ in range(nv):
                    size += 1 + shards[n][off + size] * 2
            self.assertLessEqual(off + size, len(shards[n]), i)
            corners = struct.unpack_from(f'<{nf * 3}H', shards[n], off + 8 + nv * 6)
            self.assertLess(max(corners, default=0), max(nv, 1), i)

    def test_items_and_styles_use_known_models(self):
        for r in items + list(core['kits'].values()):
            for m in r.get('m', []) + r.get('f', []):
                self.assertIn(str(m), core['models'], r)

    def test_styles_point_at_kits(self):
        for part, styles in core['styles'].items():
            self.assertTrue(styles, part)
            for s in styles:
                for k in s['k'] + s.get('h', []):
                    self.assertIn(str(k), core['kits'], (part, s))

    def test_every_swatch_has_a_model_colour(self):
        for k, p in core['palettes'].items():
            self.assertEqual(len(p), len(core['recolour'][k]), k)
        for k, (_, colours) in core['second'].items():
            self.assertEqual(len(colours), len(core['palettes'][k]), k)

    def test_icons_animations_and_textures_exist(self):
        cols, rows = core['icons']
        for n in range((len(items) - 1) // (cols * rows) + 1):
            self.assertTrue(os.path.exists(os.path.join(DATA, 'icons', f'{n}.webp')))
        for a in [e[1] for e in core['emotes']] + [x for s in core['stances'] for x in s] + [808, 819, 824]:
            self.assertTrue(os.path.exists(os.path.join(DATA, 'anims', f'{a}.json')), a)
        for t in core['textures']:
            self.assertTrue(os.path.exists(os.path.join(DATA, 'textures', f'{t}.png')), t)

    def test_attacks_specials_and_spells_exist(self):
        anim = lambda a: self.assertTrue(os.path.exists(os.path.join(DATA, 'anims', f'{a}.json')), a)
        self.assertTrue(core['spells'] and core['specials'])
        for a in [x for l in core['attacks'] for m in l for x in m[1:]] + [s[1] for s in core['spells']]:
            anim(a)
        used = {i['sp'] for i in items if 'sp' in i}
        for n, s in enumerate(core['specials']):
            self.assertIn(n, used, s)
            self.assertIn(s['i'], {i['i'] for i in items if i.get('sp') == n}, s)
            for a in s['a']:
                anim(a)
            for f in s.get('fx', []):
                self.assertIn(str(core['effects'][str(f)]['m']), core['models'], s)
                anim(core['effects'][str(f)]['an'])
        for i in items:
            self.assertLess(i.get('a', 0), len(core['attacks']), i)
            self.assertLess(i.get('p', 0), len(core['stances']), i)
        for i in core['held'].values():
            for m in i.get('m', []) + i.get('f', []):
                self.assertIn(str(m), core['models'], i)

    def test_pets_have_names_models_and_animations(self):
        pets = [i for i in items if i['s'] == [14]]
        self.assertGreater(len(pets), 250)
        names = [p['n'] for p in pets]
        self.assertEqual(sorted(names), sorted(set(names)), 'same-named pets need a label in tools/pets.py')
        for p in pets:
            for a in {p.get('stand'), p.get('walk')} - {None}:
                d = load(f'anims/{a}.json')
                self.assertEqual(len(d['len']), len(d['fr']), p)
                if 'bones' in d:
                    self.assertTrue(all(len(f) == 12 * len(d['bones']) for f in d['fr']), p)
                    self.assertTrue(d['bones'], p)

    def test_two_handed_weapons_cover_the_shield(self):
        by = {i['n']: i for i in items}
        self.assertEqual(by['Armadyl godsword']['s'], [3, 5])
        self.assertEqual(by['Abyssal whip']['s'], [3])


if __name__ == '__main__':
    unittest.main()
