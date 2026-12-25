"""Decode OSRS models, frames, textures and sprites. Ported from RuneLite's cache library (BSD-2-Clause)."""
import math, struct
from osrscache import Buf


class Model:
    __slots__ = ('nv', 'nf', 'vx', 'vy', 'vz', 'a', 'b', 'c', 'col', 'rt', 'pri', 'prio', 'alpha',
                 'tex', 'tc', 'ta', 'tb', 'tcc', 'groups', 'agroups', 'maya', 'skin')


def _verts(d, m, flags, xo, yo, zo, go):
    f, x, y, z = Buf(d, flags), Buf(d, xo), Buf(d, yo), Buf(d, zo)
    px = py = pz = 0
    for _ in range(m.nv):
        k = f.u8()
        if k & 1: px += x.smart()
        if k & 2: py += y.smart()
        if k & 4: pz += z.smart()
        m.vx.append(px); m.vy.append(py); m.vz.append(pz)
    if go is not None:
        m.groups = list(d[go:go + m.nv])


def _skin(d, m, o):
    """Which bones each vertex follows, and how much of 255: [[(bone, weight), ...], ...]."""
    m.skin = []
    for _ in range(m.nv):
        n = d[o]; m.skin.append([(d[o + 1 + k * 2], d[o + 2 + k * 2]) for k in range(n)]); o += 1 + n * 2


def _faces(d, m, idx, types):
    s, last, a, b, c = Buf(d, idx), 0, 0, 0, 0
    for k in d[types:types + m.nf]:
        if k == 1:
            a = s.smart() + last; b = s.smart() + a; c = s.smart() + b
        elif k == 2:
            b = c; c = s.smart() + last
        elif k == 3:
            a = c; c = s.smart() + last
        elif k == 4:
            a, b = b, a; c = s.smart() + last
        last = c
        m.a.append(a); m.b.append(b); m.c.append(c)


def _u16s(d, o, n):
    return list(struct.unpack_from('>%dH' % n, d, o))


def _s8s(d, o, n):
    return list(struct.unpack_from('>%db' % n, d, o))


def decode(d):
    m = Model()
    for k in Model.__slots__:
        setattr(m, k, None)
    m.vx, m.vy, m.vz, m.a, m.b, m.c = [], [], [], [], [], []
    m.prio, m.maya = 0, False
    tail = d[-2:]
    kind = {b'\xff\xfd': 3, b'\xff\xfe': 2, b'\xff\xff': 1}.get(bytes(tail), 0)
    return (_new if kind in (1, 3) else _old)(d, m, kind)


def _new(d, m, kind):
    h = Buf(d, len(d) - (26 if kind == 3 else 23))
    m.nv, m.nf = h.u16(), h.u16()
    nt, rt, pr, al, ag, tx, vg = (h.u8() for _ in range(7))
    maya = h.u8() if kind == 3 else 0
    lx, ly, lz, li, ltc = (h.u16() for _ in range(5))
    lg = h.u16() if kind == 3 else (m.nv if vg == 1 else 0)
    nv, nf = m.nv, m.nf
    ttypes = d[:nt]
    simple = sum(1 for t in ttypes if t == 0)
    p = nt
    def take(n):
        nonlocal p
        o = p; p += n; return o
    vflag = take(nv)
    o_rt = take(nf if rt == 1 else 0)
    o_type = take(nf)
    o_pr = take(nf if pr == 255 else 0)
    o_ag = take(nf if ag == 1 else 0)
    o_vg = take(lg)
    o_al = take(nf if al == 1 else 0)
    o_idx = take(li)
    o_tex = take(nf * 2 if tx == 1 else 0)
    o_tc = take(ltc)
    o_col = take(nf * 2)
    o_x, o_y, o_z = take(lx), take(ly), take(lz)
    o_tri = take(simple * 6)
    _verts(d, m, vflag, o_x, o_y, o_z, o_vg if vg == 1 else None)
    m.maya = maya == 1
    if m.maya: _skin(d, m, o_vg + (nv if vg == 1 else 0))
    m.col = _u16s(d, o_col, nf)
    if rt == 1: m.rt = _s8s(d, o_rt, nf)
    if pr == 255: m.pri = list(d[o_pr:o_pr + nf])
    else: m.prio = pr
    if al == 1: m.alpha = list(d[o_al:o_al + nf])
    if ag == 1: m.agroups = list(d[o_ag:o_ag + nf])
    if tx == 1:
        m.tex = [t - 1 for t in _u16s(d, o_tex, nf)]
        m.tc = [-1] * nf
        if nt:
            q = o_tc
            for i, t in enumerate(m.tex):
                if t != -1:
                    m.tc[i] = d[q] - 1; q += 1
    _faces(d, m, o_idx, o_type)
    tri = _u16s(d, o_tri, simple * 3)
    m.ta, m.tb, m.tcc, k = [], [], [], 0
    for t in ttypes:
        if t == 0:
            m.ta.append(tri[k]); m.tb.append(tri[k + 1]); m.tcc.append(tri[k + 2]); k += 3
        else:
            m.ta.append(0); m.tb.append(0); m.tcc.append(0)
    if m.tc:  # complex projection types are not used by the game client
        m.tc = [-1 if c >= 0 and (c >= nt or ttypes[c] != 0) else c for c in m.tc]
    return m


def _old(d, m, kind):
    h = Buf(d, len(d) - (23 if kind == 2 else 18))
    m.nv, m.nf = h.u16(), h.u16()
    nt, tx, pr, al, ag, vg = (h.u8() for _ in range(6))
    maya = h.u8() if kind == 2 else 0
    lx, ly, lz, li = (h.u16() for _ in range(4))
    lg = h.u16() if kind == 2 else (m.nv if vg == 1 else 0)
    nv, nf, p = m.nv, m.nf, 0
    def take(n):
        nonlocal p
        o = p; p += n; return o
    vflag, o_type = take(nv), take(nf)
    o_pr = take(nf if pr == 255 else 0)
    o_ag = take(nf if ag == 1 else 0)
    o_tf = take(nf if tx == 1 else 0)
    o_vg = take(lg)
    o_al = take(nf if al == 1 else 0)
    o_idx = take(li)
    o_col = take(nf * 2)
    o_tri = take(nt * 6)
    o_x, o_y, o_z = take(lx), take(ly), take(lz)
    _verts(d, m, vflag, o_x, o_y, o_z, o_vg if vg == 1 else None)
    m.maya = maya == 1
    if m.maya: _skin(d, m, o_vg + (nv if vg == 1 else 0))
    m.col = _u16s(d, o_col, nf)
    if pr == 255: m.pri = list(d[o_pr:o_pr + nf])
    else: m.prio = pr
    if al == 1: m.alpha = list(d[o_al:o_al + nf])
    if ag == 1: m.agroups = list(d[o_ag:o_ag + nf])
    _faces(d, m, o_idx, o_type)
    tri = _u16s(d, o_tri, nt * 3)
    m.ta, m.tb, m.tcc = tri[0::3], tri[1::3], tri[2::3]
    if tx == 1:
        m.rt, m.tex, m.tc = [0] * nf, [-1] * nf, [-1] * nf
        for i in range(nf):
            f = d[o_tf + i]
            m.rt[i] = f & 1
            if f & 2:
                c = f >> 2
                m.tex[i] = m.col[i] if m.col[i] != 65535 else -1
                m.col[i] = 127
                if c < nt and (m.a[i], m.b[i], m.c[i]) != (m.ta[c], m.tb[c], m.tcc[c]):
                    m.tc[i] = c
        if not any(m.rt): m.rt = None
        if all(t == -1 for t in m.tex): m.tex = m.tc = None
    return m


def pack(m, skin=False):
    """Compact little-endian model for the web viewer (see parseModel in js/engine.js)."""
    skin = skin and m.skin
    fl = ((m.groups is not None) | (m.rt is not None) << 1 | (m.pri is not None) << 2 |
          (m.alpha is not None) << 3 | (m.tex is not None) << 4 | (m.agroups is not None) << 5 | bool(skin) << 6)
    nt = len(m.ta) if m.tex else 0
    o = [struct.pack('<HHHBB', m.nv, m.nf, nt, fl, m.prio & 255)]
    for v in (m.vx, m.vy, m.vz):
        o.append(struct.pack('<%dh' % m.nv, *v))
    for v in (m.a, m.b, m.c, m.col):
        o.append(struct.pack('<%dH' % m.nf, *v))
    if m.tex:
        o.append(struct.pack('<%dh' % m.nf, *m.tex))
        for v in (m.ta, m.tb, m.tcc):
            o.append(struct.pack('<%dH' % nt, *v))
        o.append(struct.pack('<%dh' % m.nf, *m.tc))
    if m.groups is not None: o.append(bytes(m.groups))
    if m.rt is not None: o.append(struct.pack('<%db' % m.nf, *m.rt))
    if m.pri is not None: o.append(bytes(m.pri))
    if m.alpha is not None: o.append(bytes(m.alpha))
    if m.agroups is not None: o.append(bytes(m.agroups))
    if skin: o.append(bytes(q for s in m.skin for q in (len(s), *(x for p in s for x in p))))
    b = b''.join(o)
    return b + b'\0' * (-len(b) % 4)


def sprites(d):
    """[(maxw, maxh, offx, offy, w, h, rgba bytes)] for a sprite group."""
    n = Buf(d, len(d) - 2).u16()
    h = Buf(d, len(d) - 7 - n * 8)
    mw, mh, pl = h.u16(), h.u16(), h.u8() + 1
    ox, oy, ws, hs = ([h.u16() for _ in range(n)] for _ in range(4))
    p = Buf(d, len(d) - 7 - n * 8 - (pl - 1) * 3)
    pal = [0] + [p.u24() or 1 for _ in range(pl - 1)]
    b, out = Buf(d), []
    for i in range(n):
        w, hh = ws[i], hs[i]; size = w * hh
        fl = b.u8()
        def plane():
            raw = b.d[b.p:b.p + size]; b.p += size
            if not fl & 1:
                return raw
            r = bytearray(size)
            for x in range(w):
                r[x::w] = raw[x * hh:(x + 1) * hh]
            return bytes(r)
        idx = plane()
        al = plane() if fl & 2 else None
        px = bytearray(size * 4)
        for j, k in enumerate(idx):
            if k:
                c = pal[k]
                px[j * 4:j * 4 + 4] = bytes((c >> 16, c >> 8 & 255, c & 255, al[j] if al else 255))
        out.append((mw, mh, ox[i], oy[i], w, hh, bytes(px)))
    return out


def framemap(d):
    b = Buf(d); n = b.u8()
    types = [b.u8() for _ in range(n)]
    lens = [b.u8() for _ in range(n)]
    return types, [[b.u8() for _ in range(k)] for k in lens]


def frame(d, types):
    """[[slot, x, y, z], ...] transforms for one animation frame."""
    h = Buf(d, 2); n = h.u8(); v = Buf(d, 3 + n)
    out, last = [], -1
    for i in range(n):
        f = h.u8()
        if not f:
            continue
        if types[i] != 0:
            for j in range(i - 1, last, -1):
                if types[j] == 0:
                    out.append([j, 0, 0, 0]); break
        z = 128 if types[i] == 3 else 0
        out.append([i, v.smart() if f & 1 else z, v.smart() if f & 2 else z, v.smart() if f & 4 else z])
        last = i
    return out


def join(ms):
    """Several decoded models as one, with every optional list filled in."""
    o = Model()
    for k in Model.__slots__: setattr(o, k, [])
    o.nv = o.nf = 0; o.prio, o.maya = 0, False
    for m in ms:
        o.vx += m.vx; o.vy += m.vy; o.vz += m.vz
        for k in ('a', 'b', 'c'): getattr(o, k).extend(v + o.nv for v in getattr(m, k))
        textured, first = bool(m.tex), len(o.ta)
        o.col += m.col; o.rt += m.rt or [0] * m.nf; o.alpha += m.alpha or [0] * m.nf
        o.pri += m.pri or [min(11, max(0, m.prio))] * m.nf
        o.tex += m.tex if textured else [-1] * m.nf
        o.tc += [k + first if k >= 0 else k for k in m.tc] if textured else [-1] * m.nf
        if textured:
            for k in ('ta', 'tb', 'tcc'): getattr(o, k).extend(v + o.nv for v in getattr(m, k))
        o.skin += m.skin or [()] * m.nv
        o.groups += m.groups or [-1] * m.nv; o.agroups += m.agroups or [-1] * m.nf
        o.nv += m.nv; o.nf += m.nf
    return o


def pose(m, types, groups, steps):
    """Apply one animation frame, the same way as poseModel in js/engine.js."""
    by, faces = {}, {}
    for i, g in enumerate(m.groups): by.setdefault(g, []).append(i)
    for i, g in enumerate(m.agroups): faces.setdefault(g, []).append(i)
    x, y, z = m.vx, m.vy, m.vz
    ox = oy = oz = 0
    for t, dx, dy, dz in steps:
        kind, vs = types[t], [v for g in groups[t] for v in by.get(g, ())]
        if kind == 0:
            n = len(vs) or 1
            ox, oy, oz = sum(x[v] for v in vs) / n + dx, sum(y[v] for v in vs) / n + dy, sum(z[v] for v in vs) / n + dz
        elif kind == 1:
            for v in vs: x[v] += dx; y[v] += dy; z[v] += dz
        elif kind == 2:
            (sx, cx), (sy, cy), (sz, cz) = ((math.sin(a * math.pi / 128), math.cos(a * math.pi / 128)) for a in (dx, dy, dz))
            for v in vs:
                a, b, c = x[v] - ox, y[v] - oy, z[v] - oz
                a, b = b * sz + a * cz, b * cz - a * sz
                b, c = b * cx - c * sx, b * sx + c * cx
                a, c = c * sy + a * cy, c * cy - a * sy
                x[v], y[v], z[v] = a + ox, b + oy, c + oz
        elif kind == 3:
            for v in vs:
                x[v] = (x[v] - ox) * dx / 128 + ox; y[v] = (y[v] - oy) * dy / 128 + oy; z[v] = (z[v] - oz) * dz / 128 + oz
        elif kind == 5:
            for g in groups[t]:
                for f in faces.get(g, ()): m.alpha[f] = max(0, min(255, m.alpha[f] + dx * 8))
