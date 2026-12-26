'use strict';
const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };

/* Equipment slots, numbered as in the game, placed as on the worn-equipment tab. */
const SLOTS = [
  [0, 'Head', 156, 2, 1], [1, 'Cape', 157, 1, 2], [2, 'Neck', 158, 2, 2], [13, 'Ammo', 166, 3, 2],
  [3, 'Weapon', 159, 1, 3], [4, 'Body', 161, 2, 3], [5, 'Shield', 162, 3, 3], [7, 'Legs', 163, 2, 4],
  [9, 'Hands', 164, 1, 5], [10, 'Feet', 165, 2, 5], [12, 'Ring', 160, 3, 5], [14, 'Pet', 1523, 3, 4],
];
const SLOT_NAME = Object.fromEntries(SLOTS.map(s => [s[0], s[1]]));
/* Order and body-part slot of each style; the slot is what an item covers when it hides that part. */
const STYLES = [['hair', 'Hair', 8], ['jaw', 'Facial hair', 11], ['torso', 'Top', 4], ['arms', 'Sleeves', 6], ['hands', 'Wrists', 9], ['legs', 'Bottoms', 7], ['feet', 'Shoes', 10]];
const COLOURS = [['hair', 'Hair'], ['torso', 'Top'], ['legs', 'Bottoms'], ['feet', 'Shoes'], ['skin', 'Skin']];
const STANCE = ['Stand', 'Walk', 'Run'], STANCE_ANIM = [808, 819, 824];
const LISTS = [['emotes', 'Emotes'], ['specials', 'Special attacks'], ['spells', 'Spells']], FX = 20; // FX: slot number given to effects
const FRAMES = [['head', 'Head and shoulders'], ['full', 'Full body'], ['view', 'Current view']];
const BACKS = [['', 'None'], ['#494034', 'Stone'], ['#2b4a6b', 'Blue'], ['#3f5a2a', 'Green'], ['#6b1f1c', 'Red'], ['#4b2f63', 'Purple'], ['#0e0e0c', 'Black'], ['#e8e2d2', 'Parchment']];
const DIST = 900, PET = 14;

const state = { g: 0, s: {}, c: {}, e: {}, p: 's0', left: false }; // left: which side of the picture the pet stands on
const cam = { yaw: 0.35, pitch: 0.12, zoom: 1, cx: 0, cy: 0 };
let shot = { frame: 'head', back: '' }, slotFilter = null, limit = 90;
let poseList = 'emotes', effect = null, animId = null, pet = null, petTime = 0;
let renderer, model = null, anim = null, frame = 0, clock = 0, playing = true, last = 0, dirty = true, job = 0;

/* ------------------------------------------------------------ Build <-> link */
const style = part => Data.core.styles[part].find(s => s.k[0] === state.s[part]) || Data.core.styles[part][0];

function defaults() {
  const find = (part, name) => (Data.core.styles[part].find(s => s.n === name) || Data.core.styles[part][0]).k[0];
  state.g = 0; state.e = {}; state.p = 's0'; state.left = false;
  state.s = { hair: find('hair', 'Bald'), jaw: find('jaw', 'Goatee'), torso: find('torso', 'Plain'), arms: find('arms', 'Regular'), hands: find('hands', 'Basic'), legs: find('legs', 'Plain'), feet: find('feet', 'Basic') };
  state.c = { hair: 0, torso: 0, legs: 0, feet: 0, skin: 0 };
}
/* g . styles . colours . items . pose, e.g. #0.0-10-18-26-33-36-42.0-0-0-0-0.4151-1127.s0, then .l if the pet is on the left.
   A pet is listed with the items, as its NPC id plus 100000.
   Poses: s0-s2 stand, walk, run; e<id> emote; c<id> spell; a<n> the weapon's nth attack; x its special; y the shield's. */
function encode() {
  return [state.g, STYLES.map(s => state.s[s[0]]).join('-'), COLOURS.map(c => state.c[c[0]]).join('-'), Object.values(state.e).join('-'), state.p, ...(state.left && state.e[PET] ? ['l'] : [])].join('.');
}
function decode(text) {
  defaults();
  const [g, s, c, e, p, side] = text.replace(/^#/, '').split('.');
  if (p === undefined) return false;
  state.g = g === '1' ? 1 : 0;
  s.split('-').forEach((v, i) => { if (STYLES[i] && Data.core.styles[STYLES[i][0]].some(x => x.k[0] === +v)) state.s[STYLES[i][0]] = +v; });
  c.split('-').forEach((v, i) => { if (COLOURS[i] && Data.core.palettes[COLOURS[i][0]][+v] !== undefined) state.c[COLOURS[i][0]] = +v; });
  for (const id of e.split('-')) if (Data.byId.has(+id)) wear(Data.byId.get(+id));
  if (/^(s[0-2]|a\d|x|y)$/.test(p) || Data.core.emotes.some(x => 'e' + x[1] === p) || Data.core.spells.some(x => 'c' + x[1] === p)) state.p = p;
  state.left = side === 'l';
  fixPose();
  return true;
}

/* ------------------------------------------------------------ Equipment rules */
function wear(item) {
  for (const [slot, id] of Object.entries(state.e)) {
    const other = Data.byId.get(id);
    // Same slot, a two-handed weapon against a shield, or the other way round.
    if (other.s[0] === item.s[0] || item.s.includes(other.s[0]) || other.s.includes(item.s[0])) delete state.e[slot];
  }
  state.e[item.s[0]] = item.i;
}

/* ------------------------------------------------------------ Attacks */
const wearing = slot => Data.byId.get(state.e[slot]);
const attacks = () => Data.core.attacks[wearing(3)?.a || 0];
const special = p => Data.core.specials[wearing(p === 'x' ? 3 : 5)?.sp];
/* A new weapon keeps you attacking, with whatever attacks it has. */
function fixPose() {
  if (/^[xy]$/.test(state.p) && !special(state.p)) state.p = 'a0';
  if (state.p[0] === 'a' && !attacks()[state.p.slice(1)]) state.p = 'a0';
}
function poseAnim() {
  const k = state.p[0], n = +state.p.slice(1);
  if (k === 's') return { id: stanceAnim(n) };
  if (k === 'a') return { id: attacks()[n][1 + state.g], once: true };
  if (k === 'x' || k === 'y') { const s = special(k); return { id: s.a[state.g], fx: s.fx && s.fx[state.g], up: s.h, once: true }; }
  return { id: n, once: k === 'c' };
}
const total = a => a.len.reduce((x, y) => x + Math.max(1, y), 0);
/* An attack plays once, then the character stands ready until the effect is over. */
function thenStand(a, stand, wait) {
  const o = { ...a, len: a.len.slice(), fr: a.fr.slice() };
  for (let i = 0; wait > 0; i = (i + 1) % stand.fr.length) {
    const n = Math.min(wait, Math.max(1, stand.len[i]));
    o.fr.push(stand.fr[i]); o.len.push(n); wait -= n;
  }
  return o;
}
async function loadEffect(id, up) {
  const e = Data.core.effects[id];
  const [m, a] = await Promise.all([Data.model(e.m), Data.anim(e.an)]);
  return { model: mergeModels([{ model: m, slot: FX, rc: e.rc, rt: e.rt }], [], e.am, e.ct), anim: a, up, w: (e.w ?? 128) / 128, h: (e.h ?? 128) / 128 };
}

/* A pet stands beside you, or walks with you. */
async function loadPet() {
  const it = wearing(PET);
  if (!it) return null;
  const [stand, walk, ...models] = await Promise.all([it.stand, it.walk].map(a => a === undefined ? null : Data.anim(a)).concat(it.m.map(id => Data.model(id))));
  const o = mergeModels(models.map(m => ({ model: m, slot: PET, rc: it.rc, rt: it.rt })), [], it.am, it.ct);
  const p = { id: it.i, model: o, stand, walk: walk || stand, w: (it.w ?? 128) / 128, h: (it.h ?? 128) / 128 }, rest = poseModel(o, stand, 0);
  // Room it needs: from the character's middle to its middle, and from there to its far edge.
  p.half = Math.max(...rest.x.map(Math.abs)) * p.w; p.away = 50 + p.half; p.tall = -Math.min(...rest.y) * p.h;
  return p;
}
const petAnim = () => /^s[12]$/.test(state.p) ? pet.walk : pet.stand;
function petFrame() {
  const a = petAnim();
  if (!a) return 0;
  let t = petTime / 20 % total(a), i = 0;
  while (i < a.len.length - 1 && t >= Math.max(1, a.len[i])) t -= Math.max(1, a.len[i++]);
  return i;
}

async function buildModel() {
  const mine = ++job, core = Data.core, g = state.g, key = g ? 'f' : 'm', worn = {}, hidden = new Set();
  const p = poseAnim();
  const [act, stand, nextEffect, nextPet] = await Promise.all([Data.anim(p.id), Data.anim(stanceAnim(0)), p.fx ? loadEffect(p.fx, p.up) : null, loadPet()]);
  const nextAnim = p.once ? thenStand(act, stand, Math.max(40, nextEffect ? total(nextEffect.anim) - total(act) : 0)) : act;
  for (const [slot, id] of Object.entries(state.e)) {
    const it = Data.byId.get(id);
    worn[slot] = it; it.s.slice(1).forEach(s => hidden.add(s));
  }
  // Some animations put the shield or weapon away, or swap in the version of it they were made for.
  for (const [slot, n] of [[5, act.l], [3, act.r]]) {
    if (n === 0) delete worn[slot];
    else if (n >= 512) worn[slot] = Data.byId.get(n - 512) || core.held[n - 512] || worn[slot];
  }
  const kits = {};
  for (const [part, , slot] of STYLES) {
    const s = style(part);
    kits[slot] = core.kits[(part === 'hair' && worn[0] && s.h ? s.h : s.k)[g]];
  }
  const wanted = [];
  for (let slot = 0; slot < 12; slot++) {
    const it = worn[slot];
    if (it) (it[key] || []).forEach(id => wanted.push({ id, slot, dy: it[key + 'o'] || 0, rc: it.rc, rt: it.rt }));
    else if (kits[slot] && !hidden.has(slot)) kits[slot].m.forEach(id => wanted.push({ id, slot, rc: kits[slot].rc, rt: kits[slot].rt }));
  }
  const models = await Promise.all(wanted.map(w => Data.model(w.id)));
  if (mine !== job) return;
  wanted.forEach((w, i) => { w.model = models[i]; });
  const r = core.recolour, swap = [];
  for (const [k] of COLOURS) if (state.c[k]) swap.push([r[k][0], r[k][state.c[k]]]);
  for (const k in core.second) swap.push([core.second[k][0], core.second[k][1][state.c[k]]]);
  model = mergeModels(wanted, swap); effect = nextEffect;
  if (nextPet?.id !== pet?.id) petTime = 0;
  pet = nextPet;
  if (effect) effect.joined = joinModels(model, effect.model);
  const nextId = state.p + ':' + p.id;
  if (animId !== nextId || anim.fr.length !== nextAnim.fr.length) { animId = nextId; anim = nextAnim; frame = 0; clock = 0; $('frame').max = anim.fr.length - 1; }
  $('loading').hidden = true;
  dirty = true; shotSoon();
}
function stanceAnim(n) {
  const w = Data.byId.get(state.e[3]);
  return w && w.p !== undefined ? Data.core.stances[w.p][n] : STANCE_ANIM[n];
}
function changed() {
  fixPose();
  history.replaceState(null, '', '#' + encode());
  paint();
  buildModel().catch(fail);
}
function fail(e) {
  console.error(e);
  $('loading').hidden = false;
  $('loading').textContent = "Couldn't load part of the character. Check your connection and try again.";
}

/* ------------------------------------------------------------ 3D view */
function bounds(pose, camera, slots, b = { x0: 1e9, x1: -1e9, y0: 1e9, y1: -1e9 }) {
  const { px, py } = renderer.project(pose, camera);
  for (let i = 0; i < px.length; i++) if (!slots || slots.includes(model.slot[i])) {
    b.x0 = Math.min(b.x0, px[i]); b.x1 = Math.max(b.x1, px[i]); b.y0 = Math.min(b.y0, py[i]); b.y1 = Math.max(b.y1, py[i]);
  }
  return b;
}
/* With a pet, the view turns around the middle of the pair and is wide enough for both. */
const span = () => pet ? pet.away + pet.half - 35 : 0;
const fit = () => Math.min(renderer.canvas.height / Math.max(265, pet ? pet.tall + 65 : 0), renderer.canvas.width / (190 + span()));
const viewCam = () => ({ yaw: cam.yaw, pitch: cam.pitch, dist: DIST, cx: cam.cx, cy: cam.cy, scale: fit() * cam.zoom });
/* Everything in the picture, as [model, pose] pairs. */
function scene() {
  const you = character();
  if (!pet) return [you];
  const side = state.left ? -1 : 1, mid = span() / 2, beside = poseModel(pet.model, petAnim(), petFrame());
  you[1].x = you[1].x.map(x => x - mid * side);
  beside.x = beside.x.map(x => x * pet.w + (pet.away - mid) * side); beside.y = beside.y.map(y => y * pet.h); beside.z = beside.z.map(z => z * pet.w);
  return [you, [pet.model, beside]];
}
/* The character, with the effect if one is showing at this moment. */
function character() {
  const pose = poseModel(model, anim, frame);
  if (effect) {
    let t = clock / 20, i = 0;
    for (let f = 0; f < frame; f++) t += Math.max(1, anim.len[f]);
    while (i < effect.anim.fr.length && t >= effect.anim.len[i]) t -= effect.anim.len[i++];
    if (i < effect.anim.fr.length) return [effect.joined, joinPoses(pose, poseModel(effect.model, effect.anim, i), effect.up, effect.w, effect.h)];
  }
  return [model, pose];
}
function drawScene(camera, now, alone) {
  renderer.draw(!model ? [] : alone ? [character()] : scene(), camera, now);
}
const drawView = now => drawScene(viewCam(), now);
const moving = () => [model, pet && pet.model].some(m => m && m.tex.some(t => t >= 0 && Data.core.textures[t] && Data.core.textures[t][2]));
function tick(now) {
  requestAnimationFrame(tick);
  const dt = Math.min(200, now - last); last = now;
  if (playing && anim) {
    clock += dt;
    let len = Math.max(1, anim.len[frame]) * 20;
    while (clock >= len) { clock -= len; frame = (frame + 1) % anim.fr.length; len = Math.max(1, anim.len[frame]) * 20; dirty = true; }
    if (dirty) $('frame').value = frame;
    if (effect) dirty = true;
    if (pet) { const f = petFrame(); petTime += dt; if (petFrame() !== f) dirty = true; }
  }
  if (dirty || (playing && moving())) { drawView(now); dirty = false; }
}
function resize() {
  const c = renderer.canvas, r = c.getBoundingClientRect(), d = Math.min(2, devicePixelRatio || 1);
  const w = Math.round(r.width * d), h = Math.round(r.height * d);
  if (w && h && (c.width !== w || c.height !== h)) { c.width = w; c.height = h; drawView(last); shotSoon(); }
}
/* at: a mouse or finger position; the part of the character under it stays put while the zoom changes. */
function setZoom(z, at) {
  const from = 1 / (fit() * cam.zoom);
  cam.zoom = Math.max(0.5, Math.min(6, z));
  if (at) {
    const c = renderer.canvas, r = c.getBoundingClientRect(), k = c.width / r.width * (from - 1 / (fit() * cam.zoom));
    cam.cx += (at.clientX - r.left - r.width / 2) * k; cam.cy += (at.clientY - r.top - r.height / 2) * k;
  }
  dirty = true; shotSoon();
}
function turn(d) { cam.yaw += d; dirty = true; shotSoon(); }
function bindView() {
  const c = renderer.canvas, pts = new Map();
  let gap = 0;
  c.addEventListener('pointerdown', e => { c.setPointerCapture(e.pointerId); pts.set(e.pointerId, e); gap = 0; });
  c.addEventListener('pointermove', e => {
    const p = pts.get(e.pointerId);
    if (!p) return;
    const dx = e.clientX - p.clientX, dy = e.clientY - p.clientY, unit = (devicePixelRatio > 1 ? Math.min(2, devicePixelRatio) : 1) / (fit() * cam.zoom);
    pts.set(e.pointerId, e);
    if (pts.size === 2) {
      const [a, b] = [...pts.values()], d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
      if (gap) setZoom(cam.zoom * d / gap, { clientX: (a.clientX + b.clientX) / 2, clientY: (a.clientY + b.clientY) / 2 });
      gap = d; cam.cx -= dx * unit / 2; cam.cy -= dy * unit / 2;
    } else if (e.shiftKey || e.buttons & 6) { cam.cx -= dx * unit; cam.cy -= dy * unit; }
    else { cam.yaw -= dx * 0.01; cam.pitch = Math.max(-0.6, Math.min(1.2, cam.pitch + dy * 0.006)); }
    dirty = true; shotSoon();
  });
  for (const t of ['pointerup', 'pointercancel']) c.addEventListener(t, e => { pts.delete(e.pointerId); gap = 0; });
  c.addEventListener('contextmenu', e => e.preventDefault());
  c.addEventListener('wheel', e => { e.preventDefault(); setZoom(cam.zoom * Math.exp(-e.deltaY * 0.0012), e); }, { passive: false });
  c.addEventListener('keydown', e => {
    const k = { ArrowLeft: () => turn(-0.15), ArrowRight: () => turn(0.15), ArrowUp: () => { cam.pitch = Math.min(1.2, cam.pitch + 0.08); turn(0); }, ArrowDown: () => { cam.pitch = Math.max(-0.6, cam.pitch - 0.08); turn(0); }, '+': () => setZoom(cam.zoom * 1.15), '=': () => setZoom(cam.zoom * 1.15), '-': () => setZoom(cam.zoom / 1.15) }[e.key];
    if (k) { e.preventDefault(); k(); }
  });
  $('turn-left').onclick = () => turn(-Math.PI / 4);
  $('turn-right').onclick = () => turn(Math.PI / 4);
  $('zoom-in').onclick = () => setZoom(cam.zoom * 1.25);
  $('zoom-out').onclick = () => setZoom(cam.zoom / 1.25);
  $('recentre').onclick = () => { Object.assign(cam, { yaw: 0.35, pitch: 0.12, zoom: 1, cx: 0, cy: 0 }); turn(0); };
  $('play').onclick = () => setPlaying(!playing);
  $('frame').oninput = e => { setPlaying(false); frame = +e.target.value; petTime = anim.len.slice(0, frame).reduce((t, n) => t + Math.max(1, n) * 20, 0); dirty = true; shotSoon(); };
  new ResizeObserver(resize).observe(c);
}
function setPlaying(on) { playing = on; $('play').textContent = on ? 'Pause' : 'Play'; clock = 0; if (!on) shotSoon(); }

/* ------------------------------------------------------------ Pictures */
function shotCam(size) {
  const c = viewCam();
  if (shot.frame === 'view') { c.scale *= size / Math.min(renderer.canvas.width, renderer.canvas.height); return c; }
  const pose = poseModel(model, anim, frame);
  if (shot.frame === 'full') {
    const b = scene().reduce((b, [, p]) => bounds(p, c, null, b), undefined);
    c.cx = (b.x0 + b.x1) / 2; c.cy = (b.y0 + b.y1) / 2; c.scale = size * 0.92 / Math.max(b.x1 - b.x0, b.y1 - b.y0);
    return c;
  }
  // Head: centre on the head itself, then widen enough for hats and hair.
  const b = bounds(pose, c, [0, 8, 11]), body = bounds(pose, c, [4, 6]);
  const neck = body.y0, top = Math.min(b.y0, neck - 20), h = Math.max(64, (neck - top) * 1.75);
  c.cx = (Math.max(b.x0, -60) + Math.min(b.x1, 60)) / 2; c.cy = top - h * 0.06 + h / 2; c.scale = size / h;
  return c;
}
function takePicture(size) {
  const c = renderer.canvas, w = c.width, h = c.height, big = Math.min(4096, size * 2);
  const camera = shotCam(big);
  c.width = c.height = big;
  drawScene(camera, last, shot.frame === 'head');
  const out = el('canvas', { width: size, height: size }), g = out.getContext('2d');
  if (shot.back) { g.fillStyle = shot.back; g.fillRect(0, 0, size, size); }
  g.imageSmoothingQuality = 'high';
  g.drawImage(c, 0, 0, size, size);
  c.width = w; c.height = h; drawView(last);
  return out;
}
let shotTimer = 0;
function shotSoon() {
  clearTimeout(shotTimer);
  shotTimer = setTimeout(() => { if (model && $('save').offsetParent) $('shot').src = takePicture(256).toDataURL(); }, 150);
}
const blob = canvas => new Promise((ok, no) => canvas.toBlob(b => b ? ok(b) : no(new Error('empty picture')), 'image/png'));
function bindSave() {
  $('download').onclick = async () => {
    if (!model) return;
    const url = URL.createObjectURL(await blob(takePicture(+$('size').value)));
    el('a', { href: url, download: `osrs-character-${shot.frame}.png` }).click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast('Picture downloaded');
  };
  $('copy').onclick = async () => {
    try {
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob(takePicture(+$('size').value)) })]);
      toast('Picture copied');
    } catch { toast("This browser can't copy pictures. Use Download picture."); }
  };
  $('link').onclick = async () => {
    try { await navigator.clipboard.writeText(location.href); toast('Link copied'); }
    catch { toast('Copy the link from the address bar.'); }
  };
  $('keep').onclick = () => {
    const kept = shot, list = savedBuilds();
    shot = { frame: 'head', back: '' };
    list.unshift({ b: encode(), t: takePicture(96).toDataURL() });
    shot = kept;
    try { localStorage.setItem('osrs-character-builds', JSON.stringify(list.slice(0, MOST_SAVED))); toast('Saved on this device'); }
    catch { toast("This browser isn't letting the page save. Copy the link instead."); }
    paintSaved();
  };
  $('backup').onclick = $('moving-backup').onclick = backUp;
  $('restore').onclick = () => $('backup-file').click();
  $('backup-file').onchange = async e => {
    const file = e.target.files[0];
    e.target.value = ''; // So the same file can be picked again
    if (file) loadBackup(file);
  };
}

/* ------------------------------------------------------------ Backups */
/* A browser keeps saved characters for one web address only, so a file carries
   them to another address, browser or device. */
const MOST_SAVED = 40;
const codes = list => list.map(s => s.b).join();
function backUp() {
  const list = savedBuilds();
  const url = URL.createObjectURL(new Blob([JSON.stringify({ builds: list })], { type: 'application/json' }));
  el('a', { href: url, download: 'osrs-characters.json' }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  try { localStorage.setItem('osrs-character-backup', codes(list)); } catch { /* The reminder just stays */ }
  toast(`Backed up ${list.length} character${list.length === 1 ? '' : 's'}`);
  paintSaved();
}
async function loadBackup(file) {
  let found;
  try { found = JSON.parse(await file.text()).builds; } catch { /* Handled below */ }
  // Anyone can make a file, so take only what this page would have saved.
  found = (Array.isArray(found) ? found : []).filter(s => typeof s?.b === 'string' && typeof s.t === 'string' && /^[\w.-]{1,600}$/.test(s.b) && /^data:image\/png;base64,[\w+/=]{1,100000}$/.test(s.t));
  if (!found.length) return toast("That file isn't a character backup");
  const list = savedBuilds(), had = new Set(list.map(s => s.b));
  const fresh = found.filter(s => !had.has(s.b) && had.add(s.b)).map(({ b, t }) => ({ b, t }));
  const room = Math.max(0, MOST_SAVED - list.length), added = Math.min(fresh.length, room);
  try { localStorage.setItem('osrs-character-builds', JSON.stringify([...list, ...fresh.slice(0, room)])); }
  catch { return toast("This browser isn't letting the page save"); }
  paintSaved();
  toast(!fresh.length ? 'You already have all of those' : added < fresh.length ? `Added ${added} of ${fresh.length}. You can keep ${MOST_SAVED}, so delete some to add the rest.` : `Added ${added} character${added === 1 ? '' : 's'}`);
}
/* The old address forwards to the new one after the move, so this is the last
   chance to back up there. It stays until every saved character is backed up. */
function paintMoving(list) {
  let done = '';
  try { done = localStorage.getItem('osrs-character-backup'); } catch { /* Not backed up */ }
  $('moving').hidden = !location.hostname.endsWith('.github.io') || !list.length || done === codes(list);
}
function savedBuilds() {
  try { const l = JSON.parse(localStorage.getItem('osrs-character-builds')); return Array.isArray(l) ? l : []; } catch { return []; }
}
let toastTimer = 0;
function toast(text) {
  $('toast').textContent = text; $('toast').classList.add('on');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').classList.remove('on'), 2500);
}

/* ------------------------------------------------------------ Panels */
const press = (b, on) => { b.setAttribute('aria-pressed', on); return b; };
const hex = n => '#' + n.toString(16).padStart(6, '0');
function icon(item) {
  const [cols, rows] = Data.core.icons, per = cols * rows, k = item.x % per;
  const i = el('i', { className: 'icon' });
  i.style.backgroundImage = `url(data/icons/${Math.floor(item.x / per)}.webp${Data.v})`;
  i.style.backgroundPosition = `${-(k % cols) * 36}px ${-Math.floor(k / cols) * 32}px`;
  return i;
}
function setup() {
  const core = Data.core;
  ['A', 'B'].forEach((n, g) => $('body-types').append(el('button', { className: 'stone', textContent: 'Body type ' + n, onclick: () => { state.g = g; changed(); } })));
  for (const [part, name] of STYLES) {
    const list = core.styles[part], pick = el('select', { id: 'style-' + part, onchange: e => { state.s[part] = +e.target.value; changed(); } });
    pick.setAttribute('aria-label', name);
    list.forEach(s => pick.append(el('option', { value: s.k[0], textContent: s.n })));
    const step = d => () => { state.s[part] = list[(list.indexOf(style(part)) + d + list.length) % list.length].k[0]; changed(); };
    const arrow = (d, img, label) => { const b = el('button', { className: 'arrow', onclick: step(d) }, el('img', { src: `data/ui/${img}.png`, alt: '' })); b.setAttribute('aria-label', label + ' ' + name.toLowerCase()); return b; };
    $('styles').append(el('div', { className: 'style' }, el('span', { textContent: name }), arrow(-1, 308, 'Previous'), pick, arrow(1, 309, 'Next')));
  }
  for (const [k, name] of COLOURS) {
    const row = el('div', { className: 'swatches', id: 'colour-' + k });
    row.setAttribute('role', 'group'); row.setAttribute('aria-label', name + ' colour');
    const order = k === 'skin' ? core.skinOrder : core.palettes[k].map((_, i) => i);
    order.forEach((i, n) => {
      const b = el('button', { title: `${name} ${n + 1}`, onclick: () => { state.c[k] = i; changed(); } });
      b.dataset.i = i; b.style.background = hex(core.palettes[k][i]); b.setAttribute('aria-label', `${name} colour ${n + 1}`);
      row.append(b);
    });
    $('colours').append(el('h3', { textContent: name }), row);
  }
  for (const [slot, name, art, x, y] of SLOTS) {
    const b = el('button', { className: 'slot', onclick: () => { slotFilter = slotFilter === slot ? null : slot; limit = 90; $('results').scrollTop = 0; paint(); } });
    b.dataset.slot = slot; b.dataset.art = art; b.style.gridArea = `${y} / ${x}`; b.title = name;
    $('slots').append(b);
  }
  $('q').oninput = () => { limit = 90; $('results').scrollTop = 0; paintResults(); };
  $('all-slots').onclick = () => { slotFilter = null; limit = 90; paint(); };
  STANCE.forEach((n, i) => { const b = el('button', { className: 'stone', textContent: n, onclick: () => pose('s' + i) }); b.dataset.p = 's' + i; $('stances').append(b); });
  LISTS.forEach(([k, n]) => { const b = el('button', { className: 'stone', textContent: n, onclick: () => { poseList = k; paint(); } }); b.dataset.k = k; $('pose-lists').append(b); });
  core.specials.forEach((s, i) => {
    const it = Data.byId.get(s.i);
    if (!it) return;
    const b = el('button', { className: 'emote', title: s.n ? `${it.n}: ${s.n}` : it.n, onclick: () => { if (wearing(it.s[0])?.sp !== i) wear(it); pose(it.s[0] === 3 ? 'x' : 'y'); } }, icon(it), el('span', { textContent: it.n }));
    b.dataset.x = i; $('specials').append(b);
  });
  for (const [name, id] of core.spells) { const b = el('button', { className: 'stone', textContent: name, onclick: () => pose('c' + id) }); b.dataset.p = 'c' + id; $('spells').append(b); }
  for (const [name, id, art] of core.emotes) {
    const b = el('button', { className: 'emote', title: name, onclick: () => pose('e' + id) }, el('img', { src: `data/ui/${art}.png`, alt: '', loading: 'lazy' }), el('span', { textContent: name }));
    b.dataset.p = 'e' + id; $('emotes').append(b);
  }
  FRAMES.forEach(([k, n]) => { const b = el('button', { className: 'stone', textContent: n, onclick: () => { shot.frame = k; paint(); shotSoon(); } }); b.dataset.k = k; $('framing').append(b); });
  BACKS.forEach(([c, n]) => { const b = el('button', { className: 'back' + (c ? '' : ' none'), title: n, onclick: () => { shot.back = c; paint(); shotSoon(); } }); b.style.background = c; b.dataset.k = c; b.setAttribute('aria-label', (c ? n : 'Transparent') + ' background'); $('backgrounds').append(b); });
  const own = el('input', { type: 'color', value: '#c9973f', title: 'Any colour', oninput: e => { shot.back = e.target.value; paint(); shotSoon(); } });
  own.setAttribute('aria-label', 'Choose any background colour'); $('backgrounds').append(own);
  document.querySelectorAll('.tabs button').forEach(b => { b.onclick = () => { document.body.dataset.tab = b.dataset.tab; tabs(); shotSoon(); }; });
  $('reset').onclick = () => { defaults(); changed(); };
  $('random').onclick = randomise;
  $('date').textContent = `Game data from ${new Date(core.cacheDate + 'T12:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })}.`;
  tabs();
}
function tabs() { document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === document.body.dataset.tab)); }
function pose(p) { state.p = p; animId = ''; setPlaying(true); changed(); }
function randomise() {
  const any = l => l[Math.floor(Math.random() * l.length)];
  state.g = Math.random() < 0.5 ? 0 : 1; state.e = {};
  for (const [part] of STYLES) state.s[part] = any(Data.core.styles[part]).k[0];
  for (const [k] of COLOURS) state.c[k] = k === 'skin' ? Math.floor(Math.random() * 8) : Math.floor(Math.random() * Data.core.palettes[k].length);
  for (const slot of [0, 1, 3, 4, 5, 7, 9, 10]) if (Math.random() < 0.6) wear(any(Data.items.filter(i => i.s[0] === slot && i.m)));
  changed();
}

function paint() {
  [...$('body-types').children].forEach((b, g) => press(b, state.g === g));
  for (const [part] of STYLES) $('style-' + part).value = style(part).k[0];
  for (const [k] of COLOURS) for (const b of $('colour-' + k).children) press(b, +b.dataset.i === state.c[k]);
  for (const b of $('slots').children) {
    const slot = +b.dataset.slot, it = Data.byId.get(state.e[slot]);
    b.replaceChildren(it ? icon(it) : el('img', { src: `data/ui/${b.dataset.art}.png`, alt: '' }));
    b.setAttribute('aria-label', `${SLOT_NAME[slot]}: ${it ? it.n : 'empty'}`);
    press(b, slot === slotFilter);
  }
  const list = SLOTS.filter(s => state.e[s[0]]).map(([slot]) => {
    const it = Data.byId.get(state.e[slot]);
    const x = el('button', { className: 'take-off', textContent: '×', onclick: () => { delete state.e[slot]; changed(); } });
    x.setAttribute('aria-label', 'Take off ' + it.n);
    return el('li', {}, el('span', { textContent: it.n }), x);
  });
  if (state.e[PET]) list.push(el('li', {}, el('button', { className: 'stone', textContent: 'Move pet to the ' + (state.left ? 'right' : 'left'), onclick: () => { state.left = !state.left; changed(); } })));
  $('slot-info').replaceChildren(list.length ? el('ul', {}, ...list) : el('p', { textContent: 'Pick a slot or search, then choose an item to put it on.' }));
  const moves = attacks().map(([n], i) => [n, 'a' + i]);
  for (const p of ['x', 'y']) if (special(p)) moves.push(['Special' + (special(p).n ? ': ' + special(p).n : ' attack'), p]);
  $('attacks').replaceChildren(...moves.map(([n, p]) => { const b = el('button', { className: 'stone', textContent: n, onclick: () => pose(p) }); b.dataset.p = p; return b; }));
  document.querySelectorAll('#stances button, #attacks button, #spells button, #emotes button').forEach(b => press(b, b.dataset.p === state.p));
  const now = wearing(state.p === 'x' ? 3 : 5)?.sp;
  for (const b of $('specials').children) press(b, /^[xy]$/.test(state.p) && +b.dataset.x === now);
  for (const b of $('pose-lists').children) press(b, b.dataset.k === poseList);
  for (const [k] of LISTS) $(k).hidden = k !== poseList;
  for (const b of $('framing').children) press(b, b.dataset.k === shot.frame);
  for (const b of $('backgrounds').querySelectorAll('button')) press(b, b.dataset.k === shot.back);
  $('shot-box').style.background = shot.back;
  $('all-slots').hidden = slotFilter === null;
  $('q').placeholder = slotFilter === null ? 'Search all items and pets' : slotFilter === PET ? 'Search pets' : `Search ${SLOT_NAME[slotFilter].toLowerCase()} items`;
  paintResults(); paintSaved();
}
function paintResults() {
  const words = $('q').value.toLowerCase().replace(/['’]/g, '').split(/\s+/).filter(Boolean), first = words.join(' ');
  let found = Data.items.filter(i => (slotFilter === null || i.s[0] === slotFilter) && SLOT_NAME[i.s[0]]);
  if (words.length) {
    for (const i of found) i.l ??= i.n.toLowerCase().replace(/['’]/g, '');
    found = found.filter(i => words.every(w => i.l.includes(w)));
    found.sort((a, b) => (b.l === first) - (a.l === first) || b.l.startsWith(first) - a.l.startsWith(first) || a.x - b.x);
  }
  const names = new Map();
  found.forEach(i => names.set(i.n, (names.get(i.n) || 0) + 1));
  const note = slotFilter === 12 || slotFilter === 13 ? ' These don\'t show on your character, the same as in game.' : '';
  $('count').textContent = (found.length ? `${found.length.toLocaleString('en-GB')} ${slotFilter === PET ? 'pet' : 'item'}${found.length === 1 ? '' : 's'}.` : `No ${slotFilter === PET ? 'pets' : 'items'} match. Try fewer words.`) + note;
  $('results').replaceChildren(...found.slice(0, limit).map(i => {
    const on = state.e[i.s[0]] === i.i;
    const b = el('button', { className: 'item', onclick: () => { if (on) delete state.e[i.s[0]]; else wear(i); changed(); } }, icon(i), el('span', { textContent: i.n }));
    if (names.get(i.n) > 1 && i.s[0] !== PET) b.append(el('small', { textContent: 'ID ' + i.i }));
    return press(b, on);
  }));
  if (found.length > limit) $('results').append(el('button', { className: 'stone more', textContent: 'Show more', onclick: () => { limit += 180; paintResults(); } }));
}
function paintSaved() {
  $('backup').disabled = !savedBuilds().length;
  paintMoving(savedBuilds());
  $('saved').replaceChildren(...savedBuilds().map((s, i) => {
    const open = el('button', { className: 'build', onclick: () => { decode(s.b); changed(); } }, el('img', { src: s.t, alt: '' }));
    open.setAttribute('aria-label', `Open saved character ${i + 1}`);
    const x = el('button', { className: 'take-off', textContent: '×', onclick: () => { const l = savedBuilds(); l.splice(i, 1); localStorage.setItem('osrs-character-builds', JSON.stringify(l)); paintSaved(); } });
    x.setAttribute('aria-label', `Delete saved character ${i + 1}`);
    return el('div', {}, open, x);
  }));
}

(async () => {
  try {
    renderer = new Renderer($('view'));
    renderer.onrestore = () => { dirty = true; };
    await Data.load();
    await renderer.loadTextures(Data.core.textures, Data.v);
    decode(location.hash);
    setup(); bindView(); bindSave(); resize(); changed();
    addEventListener('hashchange', () => { if (location.hash.slice(1) !== encode()) { decode(location.hash); changed(); } });
    requestAnimationFrame(tick);
  } catch (e) {
    console.error(e);
    $('loading').textContent = location.protocol === 'file:' ? 'Open this page through a web server. The README shows how.' : e.message;
  }
})();
