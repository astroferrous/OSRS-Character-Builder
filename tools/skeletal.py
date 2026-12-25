"""Newer skeletal animations: bones moved by curves, and vertices that follow several bones at once.
Ported from dennisdev/rs-map-viewer (BSD-2-Clause, see THIRD-PARTY.md)."""
import math, struct
from osrscache import Buf

CURVES = 22       # cache index
STEP = 3          # game ticks of 20 ms between the frames we keep
BIG = 3.4028234663852886e38
SLOT = [-1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 0, 1, 2, 3, 4, 5, 0]     # curve type: rotate xyz, move xyz, scale xyz, ..., transparency
IDENTITY = [1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1., 0., 0., 0., 0., 1.]

# Matrices are 16 numbers, column by column.
def mul(a, b):
    return [a[r] * b[c] + a[4 + r] * b[c + 1] + a[8 + r] * b[c + 2] + a[12 + r] * b[c + 3] for c in (0, 4, 8, 12) for r in range(4)]


def invert(m):
    """Inverse of a matrix whose last row is 0 0 0 1."""
    a, b, c, d, e, f, g, h, i = m[0], m[4], m[8], m[1], m[5], m[9], m[2], m[6], m[10]
    A, B, C = e * i - f * h, f * g - d * i, d * h - e * g
    det = a * A + b * B + c * C
    if not det: return IDENTITY[:]
    q = [A, B, C, c * h - b * i, a * i - c * g, b * g - a * h, b * f - c * e, c * d - a * f, a * e - b * d]
    q = [v / det for v in q]
    t = [-(q[r] * m[12] + q[r + 3] * m[13] + q[r + 6] * m[14]) for r in range(3)]
    return [q[0], q[1], q[2], 0, q[3], q[4], q[5], 0, q[6], q[7], q[8], 0, *t, 1]


def turn(axis, a):
    s, c = math.sin(a), math.cos(a)
    return {'x': [1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1], 'y': [c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1],
            'z': [c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]}[axis]


def angles(m):
    x = -math.asin(max(-1, min(1, m[6])))
    if abs(math.cos(x)) > .005: return [x, math.atan2(m[2], m[10]), math.atan2(m[4], m[5])]
    y = math.atan2(m[1], m[0])
    return [x, y if m[6] < 0 else -y, 0]


def skeleton(d):
    """(labels of each slot, bones) from a framemap; bones are (parent, matrix per pose)."""
    b = Buf(d); n = b.u8(); b.p += n
    lens = [b.u8() for _ in range(n)]
    labels = [[b.u8() for _ in range(k)] for k in lens]
    bones = []
    if b.p < len(d):
        count = b.u16(); poses = b.u8() if count else 0
        for _ in range(count):
            parent, ms = b.s16(), []
            for _ in range(poses):
                ms.append(list(struct.unpack_from('>16f', d, b.p))); b.p += 64 + 12
            bones.append((parent, ms))
    return labels, bones


class Curve:
    def __init__(self, b):
        n = b.u16(); b.p += 3   # its type, and how it continues past either end (the game uses 0 there)
        self.bezier = b.u8() != 0
        self.points = []
        for _ in range(n):
            self.points.append(struct.unpack_from('>h5f', b.d, b.p)); b.p += 22

    def at(self, t):
        ps = self.points
        if not ps or t < ps[0][0] or t > ps[-1][0]: return 0.
        i = max(k for k, p in enumerate(ps) if p[0] <= t)
        x0, y0, _, _, ox, oy = ps[i]
        if (ox == 0 and oy == 0) or i + 1 == len(ps): return y0
        x1, y1, ix, iy, _, _ = ps[i + 1]
        if ox >= BIG and oy >= BIG: return y0 if x0 == t else y1
        w = x1 - x0
        if not self.bezier:
            m0, m1, h, u = (oy / ox if ox else 0) * w, (iy / ix if ix else 0) * w, y1 - y0, (t - x0) / w
            return y0 + u * (m0 + u * ((3 * h - 2 * m0 - m1) + u * (m0 + m1 - 2 * h)))
        # A Bezier curve through (x0, y0) and (x1, y1): find how far along it x reaches t.
        a, b = ox / 3 / w, 1 - ix / 3 / w
        ya, yb = y0 + oy / 3, y1 - iy / 3
        a2, b2 = max(0, a), min(1, b)
        if a2 != a and a: ya = y0 + (ya - y0) * a2 / a
        if b2 != b and b != 1: yb = y1 - (1 - b2) * (y1 - yb) / (1 - b)
        u, lo, hi = (t - x0) / w, 0., 1.
        for _ in range(40):
            s = (lo + hi) / 2
            if 3 * a2 * s * (1 - s) ** 2 + 3 * b2 * s * s * (1 - s) + s ** 3 < u: lo = s
            else: hi = s
        s = (lo + hi) / 2
        return y0 * (1 - s) ** 3 + 3 * ya * s * (1 - s) ** 2 + 3 * yb * s * s * (1 - s) + y1 * s ** 3


def animate(d, framemap, ticks, used):
    """An animation as {bones, len, fr, ag, al}. Each frame holds 12 numbers per bone listed in bones: a 3x3 matrix,
    column by column, in thousandths, then a move in tenths, in model space (y down). ag and al are groups of faces and how much each frame changes their transparency."""
    b = Buf(d); b.u8()
    labels, bones = skeleton(framemap(b.u16()))
    b.p += 4; pose = b.u8()
    move, fade = {}, {}
    for _ in range(b.u16()):
        kind = b.u8(); bone = b.smart(); slot = b.u8(); c = Curve(b)
        if kind == 1: move.setdefault(bone, {})[SLOT[slot]] = c
        elif kind == 4: fade[bone] = c
    rest, model = [], []
    for parent, ms in bones:
        m = ms[pose]
        rest.append([*angles(invert(m)), *m[12:15], *(math.sqrt(sum(v * v for v in m[k:k + 3])) for k in (0, 4, 8))])
        model.append(m)
    def world(l):
        done = {}
        def get(i):
            if i not in done:
                p = bones[i][0]; done[i] = mul(get(p), l[i]) if p >= 0 else l[i]
            return done[i]
        return [get(i) for i in range(len(l))]
    undo = [invert(m) for m in world(model)]
    at = list(range(0, max(1, ticks), STEP))
    keep = [i for i in range(len(bones)) if i in used]
    out = {'bones': keep, 'len': [min(STEP, max(1, ticks) - t) for t in at], 'fr': [], 'ag': [labels[i] for i in fade], 'al': []}
    for t in at:
        local = []
        for i in range(len(bones)):
            v = list(rest[i])
            for k, c in move.get(i, {}).items(): v[k] = c.at(t)
            m = mul(turn('y', v[1]), mul(turn('x', v[0]), turn('z', v[2])))
            local.append([m[r] * v[6 + r % 4] if r % 4 < 3 else 0. for r in range(12)] + v[3:6] + [1.])
        fr = []
        now = world(local)
        for m in (mul(now[i], undo[i]) for i in keep):
            flip = (1, -1, -1)
            fr += [round(m[c * 4 + r] * flip[c] * flip[r] * 1000) for c in range(3) for r in range(3)] + [round(m[12 + r] * flip[r] * 10) for r in range(3)]
        out['fr'].append(fr)
        out['al'].append([round(c.at(t) * 255) for c in fade.values()])
    if not fade: del out['ag'], out['al']
    return out


def pose(m, a, n):
    """Apply frame n to a joined model, the same way as poseModel in js/engine.js."""
    fr, at = a['fr'][n], {b: i * 12 for i, b in enumerate(a['bones'])}
    for v, skin in enumerate(m.skin):
        if not skin: continue
        x, y, z, out = m.vx[v], m.vy[v], m.vz[v], [0, 0, 0]
        for bone, weight in skin:
            if bone not in at: continue
            q = fr[at[bone]:at[bone] + 12]
            for r in range(3): out[r] += ((q[r] * x + q[3 + r] * y + q[6 + r] * z) / 1000 + q[9 + r] / 10) * weight / 255
        m.vx[v], m.vy[v], m.vz[v] = out
    for labels, d in zip(a.get('ag', ()), a['al'][n] if 'al' in a else ()):
        for f, g in enumerate(m.agroups):
            if g in labels: m.alpha[f] = max(0, min(255, m.alpha[f] + d))
