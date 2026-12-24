"""Draw 36x32 inventory icons from item models, the way the game client does."""
import math

SIN = [int(65536 * math.sin(i * 0.0030679615)) for i in range(2048)]
COS = [int(65536 * math.cos(i * 0.0030679615)) for i in range(2048)]


def _rgb(h, l, cache={}):
    k = (h & 0xFF80) | l
    if k in cache:
        return cache[k]
    H = (h >> 10 & 63) / 64 + .0078125; S = (h >> 7 & 7) / 8 + .0625; L = l / 128
    c = (1 - abs(2 * L - 1)) * S; x = c * (1 - abs(H * 6 % 2 - 1)); lo = L - c / 2
    r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(H * 6) % 6]
    v = tuple(max(0, min(255, int(max(0, q + lo) ** .7 * 256))) for q in (r, g, b))
    cache[k] = v
    return v


def _uv(m, i):
    k = m.tc[i] if m.tc else -1
    if k < 0:
        return (0, 0), (1, 0), (0, 1)
    P = m.ta[k]
    sub = lambda v: (m.vx[v] - m.vx[P], m.vy[v] - m.vy[P], m.vz[v] - m.vz[P])
    cross = lambda a, b: (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    dot = lambda a, b: a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
    e1, e2 = sub(m.tb[k]), sub(m.tcc[k])
    n = cross(e1, e2); u, v = cross(e2, n), cross(e1, n)
    fu, fv = dot(u, e1) or 1, dot(v, e2) or 1
    return [(dot(u, d) / fu, dot(v, d) / fv) for d in map(sub, (m.a[i], m.b[i], m.c[i]))]


def draw(m, it, textures):
    """m: Model, it: item dict. Returns RGBA bytes, 36x32."""
    rec, ret = dict(it.get('rc', ())), dict(it.get('rt', ()))
    rx, ry, rz = it['rs']
    X = [int(v * rx / 128) for v in m.vx]; Y = [int(v * ry / 128) for v in m.vy]; Z = [int(v * rz / 128) for v in m.vz]
    nx, ny, nz, nn = [0] * m.nv, [0] * m.nv, [0] * m.nv, [0] * m.nv
    fn = []
    for i in range(m.nf):
        a, b, c = m.a[i], m.b[i], m.c[i]
        ax, ay, az = X[b] - X[a], Y[b] - Y[a], Z[b] - Z[a]
        bx, by, bz = X[c] - X[a], Y[c] - Y[a], Z[c] - Z[a]
        p, q, r = ay * bz - by * az, az * bx - bz * ax, ax * by - bx * ay
        l = math.sqrt(p * p + q * q + r * r) or 1
        p, q, r = p * 256 / l, q * 256 / l, r * 256 / l
        fn.append((p, q, r))
        if not m.rt or m.rt[i] == 0:
            for v in (a, b, c):
                nx[v] += p; ny[v] += q; nz[v] += r; nn[v] += 1
    amb, con = it['am'] + 64, it['ct'] + 768
    k = con * int(math.sqrt(50 * 50 + 10 * 10 + 50 * 50)) >> 8
    s, co = SIN[it['xa']], COS[it['xa']]
    miny = min(Y); height = -miny // 2
    oy = height + (it['zm'] * s >> 16) + it['yo']; oz = (it['zm'] * co >> 16) + it['yo']; ox = it['xo']
    sy, cy, sz, cz = SIN[it['ya']], COS[it['ya']], SIN[it['za']], COS[it['za']]
    px, py, pz = [], [], []
    for i in range(m.nv):
        x, y, z = X[i], Y[i], Z[i]
        x, y = (y * sz + x * cz) / 65536, (y * cz - x * sz) / 65536
        x, z = (z * sy + x * cy) / 65536, (z * cy - x * sy) / 65536
        x += ox; y += oy; z += oz
        y, z = (y * co - z * s) / 65536, (y * s + z * co) / 65536
        z = z or 1
        px.append(16 + x * 512 / z); py.append(16 + y * 512 / z); pz.append(z)
    order = []
    for i in range(m.nf):
        a, b, c = m.a[i], m.b[i], m.c[i]
        t = m.rt[i] if m.rt else 0
        al = m.alpha[i] if m.alpha else 0
        if t >= 2 or t < 0 or al >= 254 or min(pz[a], pz[b], pz[c]) < 50:
            continue
        if (px[a] - px[b]) * (py[c] - py[b]) - (py[a] - py[b]) * (px[c] - px[b]) > 0:
            order.append((int((pz[a] + pz[b] + pz[c]) / 3), i))
    order.sort(key=lambda o: -o[0])
    out = [None] * (36 * 32)
    for i in priority(order, m.pri):
        a, b, c = m.a[i], m.b[i], m.c[i]
        tex = m.tex[i] if m.tex else -1
        tex = ret.get(tex, tex)
        flat = m.rt and m.rt[i] == 1
        col = rec.get(m.col[i], m.col[i])
        base = 127 if tex >= 0 else col & 127
        ls = []
        for v in (a, b, c):
            if flat:
                n = fn[i]; li = amb + (-50 * n[0] - 10 * n[1] - 50 * n[2]) / (k + k // 2)
            else:
                li = amb + (-50 * nx[v] - 10 * ny[v] - 50 * nz[v]) / (k * (nn[v] or 1))
            ls.append(max(2, min(126, li if tex >= 0 else base * li / 128)))
        x0, y0, x1, y1, x2, y2 = px[a], py[a], px[b], py[b], px[c], py[c]
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if not area:
            continue
        al = (m.alpha[i] if m.alpha else 0) / 256
        T = textures.get(tex) if tex >= 0 else None
        if T:
            uv = _uv(m, i)
        for yy in range(max(0, int(min(y0, y1, y2))), min(31, int(max(y0, y1, y2)) + 1) + 1):
            for xx in range(max(0, int(min(x0, x1, x2))), min(35, int(max(x0, x1, x2)) + 1) + 1):
                w1 = ((xx - x0) * (y2 - y0) - (x2 - x0) * (yy - y0)) / area
                w2 = ((x1 - x0) * (yy - y0) - (xx - x0) * (y1 - y0)) / area
                if w1 < 0 or w2 < 0 or w1 + w2 > 1:
                    continue
                li = ls[0] + (ls[1] - ls[0]) * w1 + (ls[2] - ls[0]) * w2
                if T:
                    size, texels = T; w0 = 1 - w1 - w2
                    u = min(.999, max(0, uv[0][0] * w0 + uv[1][0] * w1 + uv[2][0] * w2))
                    v = (uv[0][1] * w0 + uv[1][1] * w1 + uv[2][1] * w2) % 1
                    q = (int(v * size) % size * size + int(u * size)) * 4
                    if not texels[q + 3]:
                        continue
                    f = li / 127 * 256
                    rgb = tuple(min(255, int((texels[q + e] / 256) ** .7 * f)) for e in range(3))
                else:
                    rgb = _rgb(col, int(li))
                j = yy * 36 + xx
                if al and out[j]:
                    rgb = tuple(int(o * al + n * (1 - al)) for o, n in zip(out[j], rgb))
                out[j] = rgb
    # black outline, then the client's drop shadow
    res = list(out)
    for y in range(32):
        for x in range(36):
            j = y * 36 + x
            if out[j] is None and ((x and out[j - 1]) or (y and out[j - 36]) or (x < 35 and out[j + 1]) or (y < 31 and out[j + 36])):
                res[j] = (0, 0, 1)
    fin = list(res)
    for y in range(31, 0, -1):
        for x in range(35, 0, -1):
            j = y * 36 + x
            if res[j] is None and res[j - 37]:
                fin[j] = (0x30, 0x20, 0x20)
    return b''.join(bytes(p) + b'\xff' if p else b'\0\0\0\0' for p in fin)


def priority(order, pri):
    """The client's face order: depth first, then the 0-11 priority rules."""
    if not pri:
        return [i for _, i in order]
    by = [[] for _ in range(12)]; tot = [0] * 12
    for d, i in order:
        p = min(11, pri[i]); by[p].append((d, i)); tot[p] += d
    def avg(x, y):
        n = len(by[x]) + len(by[y]); return (tot[x] + tot[y]) // n if n else 0
    lim = {0: avg(1, 2), 3: avg(3, 4), 5: avg(6, 8)}
    dyn, k, out = by[10] + by[11], 0, []
    for p in range(10):
        if p in lim:
            while k < len(dyn) and dyn[k][0] > lim[p]:
                out.append(dyn[k][1]); k += 1
        out += [i for _, i in by[p]]
    return out + [i for _, i in dyn[k:]]
