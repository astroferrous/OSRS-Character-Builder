/* Draws OSRS player models the way the game client does: parts are merged into one model,
   lit once in model space, moved by the game's animation frames, then painted back to front
   using the client's face-priority rules. Formats follow RuneLite (BSD-2-Clause, see THIRD-PARTY.md). */
'use strict';

const Data = {
  core: null, items: null, shards: new Map(), models: new Map(), anims: new Map(),

  async load() {
    this.core = await (await this.get('data/core.json', 'no-cache')).json();
    this.v = '?v=' + this.core.version;
    this.items = await (await this.get('data/items.json' + this.v)).json();
    this.byId = new Map(this.items.map((it, i) => { it.x = i; return [it.i, it]; }));
  },
  async get(url, cache) {
    const r = await fetch(url, cache ? { cache } : undefined);
    if (!r.ok) throw new Error(`${url} (${r.status})`);
    return r;
  },
  remember(map, key, make) {
    if (!map.has(key)) map.set(key, make().catch(e => { map.delete(key); throw e; }));
    return map.get(key);
  },
  shard(n) {
    return this.remember(this.shards, n, async () => {
      const r = await this.get(`data/models/${n}.bin${this.v}`);
      return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
    });
  },
  model(id) {
    return this.remember(this.models, id, async () => {
      const at = this.core.models[id];
      if (!at) throw new Error('No model ' + id);
      return parseModel(await this.shard(at[0]), at[1]);
    });
  },
  anim(id) {
    return this.remember(this.anims, id, async () => (await this.get(`data/anims/${id}.json${this.v}`)).json());
  },
};

function parseModel(buf, p) {
  const h = new DataView(buf, p, 8);
  const nv = h.getUint16(0, true), nf = h.getUint16(2, true), nt = h.getUint16(4, true), fl = h.getUint8(6);
  p += 8;
  const take = (T, n) => { const a = new T(buf, p, n); p += a.byteLength; return a; };
  const m = { nv, nf, prio: h.getUint8(7) };
  m.x = take(Int16Array, nv); m.y = take(Int16Array, nv); m.z = take(Int16Array, nv);
  m.a = take(Uint16Array, nf); m.b = take(Uint16Array, nf); m.c = take(Uint16Array, nf); m.col = take(Uint16Array, nf);
  if (fl & 16) {
    m.tex = take(Int16Array, nf);
    m.ta = take(Uint16Array, nt); m.tb = take(Uint16Array, nt); m.tc = take(Uint16Array, nt);
    m.coord = take(Int16Array, nf);
  }
  if (fl & 1) m.groups = take(Uint8Array, nv);
  if (fl & 2) m.type = take(Int8Array, nf);
  if (fl & 4) m.pri = take(Uint8Array, nf);
  if (fl & 8) m.alpha = take(Uint8Array, nf);
  if (fl & 32) m.agroups = take(Uint8Array, nf);
  if (fl & 64) { // for each corner point: how many bones it follows, then each bone and its share of 255
    const d = new Uint8Array(buf);
    m.skin = Array.from({ length: nv }, () => { const n = d[p], s = d.subarray(p + 1, p + 1 + n * 2); p += 1 + n * 2; return s; });
  }
  return m;
}

/* parts: [{model, dy, rc, rt, slot}]; colours: [[find, replace], ...] applied to the whole player. */
function mergeModels(parts, colours, ambient = 0, contrast = 0) {
  const X = [], Y = [], Z = [], G = [], S = [], skin = [], seen = new Map();
  const nf = parts.reduce((n, p) => n + p.model.nf, 0);
  const o = {
    nf, a: new Uint16Array(nf), b: new Uint16Array(nf), c: new Uint16Array(nf), col: new Uint16Array(nf),
    type: new Int8Array(nf), pri: new Uint8Array(nf), alpha: new Uint8Array(nf), tex: new Int16Array(nf).fill(-1),
    ag: new Int16Array(nf).fill(-1), uv: new Float32Array(nf * 6), layered: false,
  };
  const all = new Map(colours);
  let f = 0;
  for (const { model: m, dy = 0, rc, rt, slot } of parts) {
    const own = new Map(rc), ownTex = new Map(rt), ids = new Int32Array(m.nv).fill(-1);
    const vert = i => {
      if (ids[i] >= 0) return ids[i];
      const x = m.x[i], y = m.y[i] + dy, z = m.z[i], key = (x + 32768) * 4294967296 + (y + 32768) * 65536 + z + 32768;
      let v = seen.get(key);
      if (v === undefined) {
        v = X.length; seen.set(key, v);
        X.push(x); Y.push(y); Z.push(z); G.push(m.groups ? m.groups[i] : -1); S.push(slot);
        skin.push(m.skin ? m.skin[i] : []);
      }
      return (ids[i] = v);
    };
    if (m.pri || m.prio !== parts[0].model.prio) o.layered = true;
    for (let i = 0; i < m.nf; i++, f++) {
      o.a[f] = vert(m.a[i]); o.b[f] = vert(m.b[i]); o.c[f] = vert(m.c[i]);
      const c = own.get(m.col[i]) ?? m.col[i];
      o.col[f] = all.get(c) ?? c;
      o.type[f] = m.type ? m.type[i] : 0;
      o.pri[f] = Math.min(11, m.pri ? m.pri[i] : m.prio);
      o.alpha[f] = m.alpha ? m.alpha[i] : 0;
      if (m.agroups) o.ag[f] = m.agroups[i];
      if (m.tex && m.tex[i] >= 0) {
        o.tex[f] = ownTex.get(m.tex[i]) ?? m.tex[i];
        textureUV(m, i, o.uv, f * 6);
      }
    }
  }
  o.x = Float32Array.from(X); o.y = Float32Array.from(Y); o.z = Float32Array.from(Z);
  o.slot = Uint8Array.from(S); o.nv = X.length;
  o.skin = skin;
  o.groups = Array.from({ length: 256 }, () => []);
  G.forEach((g, i) => { if (g >= 0) o.groups[g].push(i); });
  o.agroups = Array.from({ length: 256 }, () => []);
  o.ag.forEach((g, i) => { if (g >= 0) o.agroups[g].push(i); });
  lightModel(o, ambient, contrast);
  return o;
}

/* A player and a spot effect as one model, so their faces are sorted together as in the client. */
function joinModels(a, b) {
  const cat = (T, x, y, shift = 0) => { const r = new T(x.length + y.length); r.set(x); r.set(shift ? y.map(v => v + shift) : y, x.length); return r; };
  const o = { nf: a.nf + b.nf, nv: a.nv + b.nv, layered: a.layered || b.layered || a.pri[0] !== b.pri[0] };
  for (const k of ['a', 'b', 'c']) o[k] = cat(Uint16Array, a[k], b[k], a.nv);
  o.col = cat(Uint16Array, a.col, b.col); o.type = cat(Int8Array, a.type, b.type); o.pri = cat(Uint8Array, a.pri, b.pri);
  o.tex = cat(Int16Array, a.tex, b.tex); o.uv = cat(Float32Array, a.uv, b.uv); o.lum = cat(Float32Array, a.lum, b.lum);
  o.slot = cat(Uint8Array, a.slot, b.slot);
  return o;
}
function joinPoses(a, b, up, w, h) {
  const cat = (T, x, y, f) => { const r = new T(x.length + y.length); r.set(x); r.set(y.map(f), x.length); return r; };
  return {
    x: cat(Float32Array, a.x, b.x, v => v * w), y: cat(Float32Array, a.y, b.y, v => v * h - up),
    z: cat(Float32Array, a.z, b.z, v => v * w), alpha: cat(Int16Array, a.alpha, b.alpha, v => v),
  };
}

function textureUV(m, i, uv, at) {
  const k = m.coord[i];
  if (k < 0) { uv.set([0, 0, 1, 0, 0, 1], at); return; }
  const P = m.ta[k], M = m.tb[k], N = m.tc[k];
  const sub = v => [m.x[v] - m.x[P], m.y[v] - m.y[P], m.z[v] - m.z[P]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const e1 = sub(M), e2 = sub(N), n = cross(e1, e2), u = cross(e2, n), v = cross(e1, n);
  const fu = 1 / dot(u, e1), fv = 1 / dot(v, e2);
  [m.a[i], m.b[i], m.c[i]].forEach((q, j) => {
    const d = sub(q);
    uv[at + j * 2] = dot(u, d) * fu || 0; uv[at + j * 2 + 1] = dot(v, d) * fv || 0;
  });
}

function lightModel(o, ambient, contrast) {
  const LX = -30, LY = -50, LZ = -30, AMBIENT = 64 + ambient, K = ((850 + contrast) * 65) >> 8;
  const n = new Float32Array(o.nv * 4), face = new Float32Array(o.nf);
  for (let f = 0; f < o.nf; f++) {
    const a = o.a[f], b = o.b[f], c = o.c[f];
    const ax = o.x[b] - o.x[a], ay = o.y[b] - o.y[a], az = o.z[b] - o.z[a];
    const bx = o.x[c] - o.x[a], by = o.y[c] - o.y[a], bz = o.z[c] - o.z[a];
    let x = ay * bz - by * az, y = az * bx - bz * ax, z = ax * by - bx * ay;
    const l = 256 / (Math.hypot(x, y, z) || 1);
    x *= l; y *= l; z *= l;
    if (o.type[f] === 0) for (const v of [a, b, c]) { n[v * 4] += x; n[v * 4 + 1] += y; n[v * 4 + 2] += z; n[v * 4 + 3]++; }
    else face[f] = AMBIENT + (LX * x + LY * y + LZ * z) / (K + (K >> 1));
  }
  o.lum = new Float32Array(o.nf * 3);
  for (let f = 0; f < o.nf; f++) {
    [o.a[f], o.b[f], o.c[f]].forEach((v, j) => {
      let l = o.type[f] === 0
        ? AMBIENT + (LX * n[v * 4] + LY * n[v * 4 + 1] + LZ * n[v * 4 + 2]) / (K * (n[v * 4 + 3] || 1))
        : face[f];
      if (o.tex[f] < 0) l = (o.col[f] & 127) * l / 128;
      o.lum[f * 3 + j] = Math.max(2, Math.min(126, l));
    });
  }
}

/* The newer skeletal animations: the build has already worked out where each bone goes (see tools/skeletal.py). */
function poseSkeletal(o, anim, frame) {
  const x = o.x.slice(), y = o.y.slice(), z = o.z.slice(), alpha = Int16Array.from(o.alpha), m = anim.fr[frame];
  const at = new Map(anim.bones.map((b, i) => [b, i * 12]));
  o.skin.forEach((s, v) => {
    if (!s.length) return;
    const a = o.x[v], b = o.y[v], c = o.z[v], out = [0, 0, 0];
    for (let i = 0; i < s.length; i += 2) {
      const k = at.get(s[i]), w = s[i + 1] / 255;
      if (k !== undefined) for (let r = 0; r < 3; r++) out[r] += ((m[k + r] * a + m[k + 3 + r] * b + m[k + 6 + r] * c) / 1000 + m[k + 9 + r] / 10) * w;
    }
    [x[v], y[v], z[v]] = out;
  });
  if (anim.al) anim.ag.forEach((groups, i) => {
    for (const g of groups) for (const f of o.agroups[g]) alpha[f] = Math.max(0, Math.min(255, alpha[f] + anim.al[frame][i]));
  });
  return { x, y, z, alpha };
}

/* Applies one animation frame. Returns moved vertex positions and face transparency. */
function poseModel(o, anim, frame) {
  if (anim && anim.bones) return poseSkeletal(o, anim, frame);
  const x = o.x.slice(), y = o.y.slice(), z = o.z.slice(), alpha = Int16Array.from(o.alpha);
  let ox = 0, oy = 0, oz = 0;
  const steps = anim && anim.fr[frame];
  if (steps) for (const [t, dx, dy, dz] of steps) {
    const type = anim.t[t], groups = anim.g[t];
    if (type === 0) {
      let n = 0; ox = oy = oz = 0;
      for (const g of groups) for (const v of o.groups[g]) { ox += x[v]; oy += y[v]; oz += z[v]; n++; }
      if (n) { ox /= n; oy /= n; oz /= n; }
      ox += dx; oy += dy; oz += dz;
    } else if (type === 1) {
      for (const g of groups) for (const v of o.groups[g]) { x[v] += dx; y[v] += dy; z[v] += dz; }
    } else if (type === 2) {
      const r = Math.PI / 128, sx = Math.sin(dx * r), cx = Math.cos(dx * r), sy = Math.sin(dy * r), cy = Math.cos(dy * r), sz = Math.sin(dz * r), cz = Math.cos(dz * r);
      for (const g of groups) for (const v of o.groups[g]) {
        let a = x[v] - ox, b = y[v] - oy, c = z[v] - oz, q;
        q = b * sz + a * cz; b = b * cz - a * sz; a = q;
        q = b * cx - c * sx; c = b * sx + c * cx; b = q;
        q = c * sy + a * cy; c = c * cy - a * sy; a = q;
        x[v] = a + ox; y[v] = b + oy; z[v] = c + oz;
      }
    } else if (type === 3) {
      for (const g of groups) for (const v of o.groups[g]) {
        x[v] = (x[v] - ox) * dx / 128 + ox; y[v] = (y[v] - oy) * dy / 128 + oy; z[v] = (z[v] - oz) * dz / 128 + oz;
      }
    } else if (type === 5) {
      for (const g of groups) for (const f of o.agroups[g]) alpha[f] = Math.max(0, Math.min(255, alpha[f] + dx * 8));
    }
  }
  return { x, y, z, alpha };
}

const VERT = `#version 300 es
in vec4 pos; in vec4 hsla; in vec3 tex;
out vec4 c; out vec2 uv; flat out float layer;
void main() { gl_Position = pos; c = hsla; uv = tex.xy; layer = tex.z; }`;
const FRAG = `#version 300 es
precision highp float; precision highp sampler2DArray;
in vec4 c; in vec2 uv; flat in float layer; out vec4 o;
uniform sampler2DArray textures; uniform vec2 scroll[64];
const float GAMMA = 0.8; // the game's default brightness
void main() {
  vec3 rgb;
  if (layer >= 0.0) {
    vec2 t = uv + scroll[int(layer)];
    vec4 s = texture(textures, vec3(clamp(t.x, 0.004, 0.996), t.y, layer));
    if (s.a < 0.5) discard;
    rgb = pow(s.rgb, vec3(GAMMA)) * c.z / 127.0;
  } else {
    float l = c.z / 128.0, ch = (1.0 - abs(2.0 * l - 1.0)) * c.y;
    vec3 k = clamp(abs(mod(c.x * 6.0 + vec3(0.0, 4.0, 2.0), 6.0) - 3.0) - 1.0, 0.0, 1.0);
    rgb = pow(max(vec3(0.0), l + ch * (k - 0.5)), vec3(GAMMA));
  }
  o = vec4(rgb * c.w, c.w);
}`;

class Renderer {
  constructor(canvas) {
    this.canvas = canvas;
    const gl = this.gl = canvas.getContext('webgl2', { alpha: true, antialias: true, premultipliedAlpha: true, preserveDrawingBuffer: true });
    if (!gl) throw new Error('This browser has WebGL 2 turned off, which the 3D view needs.');
    canvas.addEventListener('webglcontextlost', e => e.preventDefault());
    canvas.addEventListener('webglcontextrestored', () => { this.setup(); this.onrestore && this.onrestore(); });
    this.setup();
  }
  setup() {
    const gl = this.gl, prog = gl.createProgram();
    for (const [t, src] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]]) {
      const s = gl.createShader(t);
      gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(prog, s);
    }
    ['pos', 'hsla', 'tex'].forEach((n, i) => gl.bindAttribLocation(prog, i, n));
    gl.linkProgram(prog); gl.useProgram(prog);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    [[4, 0], [4, 16], [3, 32]].forEach(([n, off], i) => { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, n, gl.FLOAT, false, 44, off); });
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    this.scroll = gl.getUniformLocation(prog, 'scroll');
    this.layers = new Map();
    if (this.images) this.uploadTextures();
  }
  async loadTextures(info, version) {
    this.info = info;
    this.images = await Promise.all(Object.keys(info).map(async id => {
      const r = await Data.get(`data/textures/${id}.png${version}`);
      return [+id, await createImageBitmap(await r.blob())];
    }));
    this.uploadTextures();
  }
  uploadTextures() {
    const gl = this.gl, c = document.createElement('canvas'), g = c.getContext('2d', { willReadFrequently: true });
    c.width = c.height = 128; g.imageSmoothingEnabled = false;
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, gl.createTexture());
    gl.texStorage3D(gl.TEXTURE_2D_ARRAY, 1, gl.RGBA8, 128, 128, Math.max(1, this.images.length));
    this.images.forEach(([id, img], i) => {
      g.clearRect(0, 0, 128, 128); g.drawImage(img, 0, 0, 128, 128);
      gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, i, 128, 128, 1, gl.RGBA, gl.UNSIGNED_BYTE, g.getImageData(0, 0, 128, 128));
      this.layers.set(id, i);
    });
    const p = (k, v) => gl.texParameteri(gl.TEXTURE_2D_ARRAY, k, v);
    p(gl.TEXTURE_MIN_FILTER, gl.LINEAR); p(gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    p(gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); p(gl.TEXTURE_WRAP_T, gl.REPEAT);
  }

  /* cam: {yaw, pitch, dist, cx, cy, scale}; scale is pixels per screen unit, cx/cy the unit point at the centre. */
  project(pose, cam) {
    const n = pose.x.length, sy = Math.sin(cam.yaw), cy = Math.cos(cam.yaw), sp = Math.sin(cam.pitch), cp = Math.cos(cam.pitch);
    const px = new Float32Array(n), py = new Float32Array(n), pz = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const x = pose.x[i] * cy + pose.z[i] * sy, z = pose.z[i] * cy - pose.x[i] * sy, y = pose.y[i] + 95;
      const d = Math.max(20, y * sp + z * cp + cam.dist);
      px[i] = x * cam.dist / d; py[i] = (y * cp - z * sp) * cam.dist / d; pz[i] = d;
    }
    return { px, py, pz };
  }

  /* things: [[model, pose], ...]. Each is painted whole, the farthest first, as the client does. */
  draw(things, cam, time = 0) {
    const gl = this.gl;
    gl.viewport(0, 0, this.canvas.width, this.canvas.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    if (this.layers.size) {
      const s = new Float32Array(128);
      for (const [id, i] of this.layers) {
        const [, dir, speed] = this.info[id], t = (time / 20 * speed / 128) % 1;
        if (dir === 1) s[i * 2 + 1] = -t; else if (dir === 3) s[i * 2 + 1] = t;
        else if (dir === 2) s[i * 2] = -t; else if (dir === 4) s[i * 2] = t;
      }
      gl.uniform2fv(this.scroll, s);
    }
    const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
    things.map(([o, pose]) => { const at = this.project(pose, cam); return [mean(at.pz), o, pose, at]; })
      .sort((a, b) => b[0] - a[0]).forEach(([, o, pose, at]) => this.paint(o, pose, at, cam));
  }
  paint(o, pose, { px, py, pz }, cam) {
    const gl = this.gl, W = this.canvas.width, H = this.canvas.height;
    const faces = [];
    for (let f = 0; f < o.nf; f++) {
      const a = o.a[f], b = o.b[f], c = o.c[f];
      if (o.type[f] < 0 || o.type[f] > 1 || pose.alpha[f] >= 254) continue;
      if ((px[a] - px[b]) * (py[c] - py[b]) - (py[a] - py[b]) * (px[c] - px[b]) > 0)
        faces.push([(pz[a] + pz[b] + pz[c]) / 3, f]);
    }
    faces.sort((p, q) => q[0] - p[0]);
    const order = o.layered ? priorityOrder(faces, o.pri) : faces.map(p => p[1]);
    const v = new Float32Array(order.length * 33), kx = 2 * cam.scale / W, ky = 2 * cam.scale / H;
    let k = 0;
    for (const f of order) {
      const h = o.col[f], hue = (h >> 10) / 64 + 1 / 128, sat = (h >> 7 & 7) / 8 + 1 / 16, al = 1 - pose.alpha[f] / 255;
      const layer = o.tex[f] < 0 ? -1 : this.layers.get(o.tex[f]) ?? -1;
      for (let j = 0; j < 3; j++) {
        const i = j === 0 ? o.a[f] : j === 1 ? o.b[f] : o.c[f], w = pz[i] / cam.dist;
        v[k++] = (px[i] - cam.cx) * kx * w; v[k++] = -(py[i] - cam.cy) * ky * w; v[k++] = 0; v[k++] = w;
        v[k++] = hue; v[k++] = sat; v[k++] = o.lum[f * 3 + j]; v[k++] = al;
        v[k++] = o.uv[f * 6 + j * 2]; v[k++] = o.uv[f * 6 + j * 2 + 1]; v[k++] = layer;
      }
    }
    gl.bufferData(gl.ARRAY_BUFFER, v, gl.DYNAMIC_DRAW);
    gl.drawArrays(gl.TRIANGLES, 0, order.length * 3);
  }
}

/* The client's draw order: layers 0-9 in turn, with layers 10 and 11 slotted in by depth. */
function priorityOrder(faces, pri) {
  const by = Array.from({ length: 12 }, () => []), sum = new Float64Array(12), out = [];
  for (const p of faces) { by[pri[p[1]]].push(p); sum[pri[p[1]]] += p[0]; }
  const avg = (a, b) => { const n = by[a].length + by[b].length; return n ? (sum[a] + sum[b]) / n : 0; };
  const limit = { 0: avg(1, 2), 3: avg(3, 4), 5: avg(6, 8) }, float = by[10].concat(by[11]);
  let k = 0;
  for (let p = 0; p < 10; p++) {
    if (p in limit) while (k < float.length && float[k][0] > limit[p]) out.push(float[k++][1]);
    for (const q of by[p]) out.push(q[1]);
  }
  while (k < float.length) out.push(float[k++][1]);
  return out;
}
