import * as THREE from './lib/three.module.js';
import { buildWorld, updateWorld } from './worlds3d.js';

const CARD_W = 640;
const CARD_H = 880;
const CARD_FOOT_X = 320;
const CARD_FOOT_Y = 820;
const CARD_BEAN_SCALE = 0.94;
const PLANE_H = 2.55;
const PLANE_W = PLANE_H * (CARD_W / CARD_H);
const PLANE_BASE_Y = PLANE_H / 2 - ((CARD_H - CARD_FOOT_Y) / CARD_H) * PLANE_H;

const outCanvas = document.getElementById('c');
const g = outCanvas.getContext('2d');

let CFG = { w: 1080, h: 1920, world: 'lop_hoc', bgs: [] };
let glCanvas = null;
let renderer = null;
let scene = null;
let camera = null;
let worldHandle = null;
let actorSlots = [];
let bgImgs = [];
let webglOk = false;
let dust = [];

function seedRand(seed) {
  const x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x);
}

function makeDust(n) {
  const arr = [];
  for (let i = 0; i < n; i++) {
    arr.push({
      x: seedRand(i + 1),
      y: seedRand(i + 101),
      r: 2.0 + seedRand(i + 201) * 4.0,
      sp: 0.01 + seedRand(i + 301) * 0.02,
      ph: seedRand(i + 401) * Math.PI * 2,
      a: 0.14 + seedRand(i + 501) * 0.24,
    });
  }
  return arr;
}

function loadImg(url) {
  return new Promise((resolve) => {
    const im = new Image();
    im.crossOrigin = 'anonymous';
    im.onload = () => resolve(im);
    im.onerror = () => resolve(null);
    im.src = url;
  });
}

function createActorSlot(idx) {
  const cv = document.createElement('canvas');
  cv.width = CARD_W;
  cv.height = CARD_H;
  const ctx = cv.getContext('2d');
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;
  const mat = new THREE.MeshBasicMaterial({
    map: tex,
    transparent: true,
    alphaTest: 0.45,
    side: THREE.DoubleSide,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(PLANE_W, PLANE_H), mat);
  mesh.visible = false;
  mesh.renderOrder = 10 + idx;
  scene.add(mesh);

  // Soft oval floor contact shadow decal
  const shCv = document.createElement('canvas');
  shCv.width = 128;
  shCv.height = 64;
  const shG = shCv.getContext('2d');
  const gr = shG.createRadialGradient(64, 32, 8, 64, 32, 58);
  gr.addColorStop(0, 'rgba(20,14,12,0.48)');
  gr.addColorStop(0.65, 'rgba(20,14,12,0.22)');
  gr.addColorStop(1, 'rgba(20,14,12,0)');
  shG.fillStyle = gr;
  shG.fillRect(0, 0, 128, 64);
  const shTex = new THREE.CanvasTexture(shCv);
  const shMat = new THREE.MeshBasicMaterial({ map: shTex, transparent: true, depthWrite: false });
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1.15, 0.56), shMat);
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = 0.015;
  shadow.visible = false;
  shadow.renderOrder = 2;
  scene.add(shadow);

  return { cv, ctx, tex, mesh, shadow, lastKey: '' };
}

function drawBeanToCanvas(ctx, a) {
  ctx.clearRect(0, 0, CARD_W, CARD_H);
  ctx.save();
  ctx.translate(CARD_FOOT_X, CARD_FOOT_Y);
  ctx.scale((a.flip || 1) * CARD_BEAN_SCALE, CARD_BEAN_SCALE);
  const spec = {
    kid: !!a.kid,
    outfit: a.outfit || 'tee',
    top: a.top,
    pants: a.pants,
    shirt: a.shirt,
    tie: a.tie,
    hat: a.hat,
    hatCol: a.hatCol,
    hair: a.hair,
    hairStyle: a.hairStyle,
    glasses: a.glasses,
    scarf: a.scarf,
    backpack: a.backpack,
  };
  bean(ctx, spec, {
    pose: a.pose || 'stand',
    expr: a.expr || 'neutral',
    look: a.look || 0,
    L: a.L || 'hang',
    R: a.R || 'hang',
    propL: a.propL || null,
    propR: a.propR || null,
    headTilt: a.headTilt || 0,
    blink: !!a.blink,
    talk: a.talk || 0,
    walk: a.walk != null ? a.walk : null,
    squash: a.squash || 0,
    weight: a.weight || 1.05,
  });
  ctx.restore();
}

function roundRectPath(x, y, w, h, r) {
  const rr = Math.min(r, w / 2, h / 2);
  g.beginPath();
  g.moveTo(x + rr, y);
  g.lineTo(x + w - rr, y);
  g.quadraticCurveTo(x + w, y, x + w, y + rr);
  g.lineTo(x + w, y + h - rr);
  g.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
  g.lineTo(x + rr, y + h);
  g.quadraticCurveTo(x, y + h, x, y + h - rr);
  g.lineTo(x, y + rr);
  g.quadraticCurveTo(x, y, x + rr, y);
  g.closePath();
}

function projectToScreen(wx, wy, wz, w, h) {
  const v = new THREE.Vector3(wx, wy, wz);
  v.project(camera);
  return {
    x: (v.x * 0.5 + 0.5) * w,
    y: (-v.y * 0.5 + 0.5) * h,
    z: v.z,
  };
}

function easeOutBack(t) {
  const x = Math.max(0, Math.min(1, t));
  const c1 = 1.70158, c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
}

function drawSpeedlines(cx, cy, w, h, amt, tSec) {
  if (amt <= 0.01) return;
  const maxR = Math.hypot(w, h) * 0.72;
  const innerR = Math.min(w, h) * (0.28 + 0.04 * (1 - amt));
  g.save();
  g.globalAlpha = Math.min(0.85, amt * 0.72);
  g.translate(cx, cy);
  const count = 34;
  for (let i = 0; i < count; i++) {
    const a = (i / count) * Math.PI * 2 + Math.floor(tSec * 12) * 0.17;
    const thick = (i % 3 === 0 ? 0.042 : 0.020) * (0.8 + 0.4 * seedRand(i + 7));
    const r0 = innerR * (0.88 + 0.25 * seedRand(i + 31 + Math.floor(tSec * 10)));
    g.fillStyle = i % 4 === 0 ? '#fef08a' : '#ffffff';
    g.beginPath();
    g.moveTo(Math.cos(a) * r0, Math.sin(a) * r0);
    g.lineTo(Math.cos(a - thick) * maxR, Math.sin(a - thick) * maxR);
    g.lineTo(Math.cos(a + thick) * maxR, Math.sin(a + thick) * maxR);
    g.closePath();
    g.fill();
  }
  g.restore();
}

function drawSparkle(x, y, r, fill) {
  g.fillStyle = fill;
  g.strokeStyle = '#2e211d';
  g.lineWidth = 3;
  g.beginPath();
  g.moveTo(x, y - r);
  g.quadraticCurveTo(x + r * 0.18, y - r * 0.18, x + r, y);
  g.quadraticCurveTo(x + r * 0.18, y + r * 0.18, x, y + r);
  g.quadraticCurveTo(x - r * 0.18, y + r * 0.18, x - r, y);
  g.quadraticCurveTo(x - r * 0.18, y - r * 0.18, x, y - r);
  g.closePath();
  g.fill();
  g.stroke();
}

function drawUnflippedFX(expr, sx, sy, age, tSec, sizeScale) {
  const s = Math.max(0.62, Math.min(1.35, sizeScale));
  const pop = age < 0.22 ? easeOutBack(age / 0.22) : 1.0;
  g.save();
  g.translate(sx, sy);
  g.scale(s * pop, s * pop);

  if (expr === 'shock') {
    const bob = Math.sin(tSec * 13.0) * 5;
    g.translate(0, bob);
    g.font = '900 96px BeanMont, sans-serif';
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.lineJoin = 'round';
    g.lineWidth = 10;
    g.strokeStyle = '#2e211d';
    g.strokeText('!', 0, 0);
    g.fillStyle = '#ef4444';
    g.fillText('!', 0, 0);
    // Double accent dashes
    g.strokeStyle = '#facc15';
    g.lineWidth = 7;
    g.lineCap = 'round';
    g.beginPath();
    g.moveTo(34, -22); g.lineTo(54, -38);
    g.moveTo(-34, -22); g.lineTo(-54, -38);
    g.stroke();
  } else if (expr === 'nervous') {
    // Gravity-falling sweat drops
    for (let i = 0; i < 2; i++) {
      const ph = ((tSec * 1.45 + i * 0.5) % 1);
      const dy = ph * ph * 56;
      const dx = (i === 0 ? 18 : -16) + i * 4;
      g.globalAlpha = 1 - ph * 0.7;
      g.fillStyle = '#7dd3fc';
      g.strokeStyle = '#2e211d';
      g.lineWidth = 4;
      g.beginPath();
      g.moveTo(dx, dy - 18);
      g.quadraticCurveTo(dx + 14, dy + 2, dx, dy + 16);
      g.quadraticCurveTo(dx - 14, dy + 2, dx, dy - 18);
      g.closePath();
      g.fill();
      g.stroke();
    }
  } else if (expr === 'think') {
    const bob = Math.sin(tSec * 5.0) * 6;
    g.translate(0, bob);
    g.font = '900 88px BeanMont, sans-serif';
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.lineJoin = 'round';
    g.lineWidth = 10;
    g.strokeStyle = '#2e211d';
    g.strokeText('?', 0, 0);
    g.fillStyle = '#facc15';
    g.fillText('?', 0, 0);
  } else if (expr === 'beam') {
    // Idea lightbulb pop
    g.translate(0, -10 + Math.sin(tSec * 7.0) * 4);
    g.fillStyle = '#fde047';
    g.strokeStyle = '#2e211d';
    g.lineWidth = 5;
    g.beginPath();
    g.arc(0, 0, 26, 0, Math.PI * 2);
    g.fill();
    g.stroke();
    g.fillStyle = '#94a3b8';
    roundRectPath(-11, 20, 22, 16, 5);
    g.fill();
    g.stroke();
    g.strokeStyle = '#f59e0b';
    g.lineWidth = 6;
    g.lineCap = 'round';
    for (let i = 0; i < 5; i++) {
      const a = -Math.PI + (i / 4) * Math.PI;
      g.beginPath();
      g.moveTo(Math.cos(a) * 36, Math.sin(a) * 36);
      g.lineTo(Math.cos(a) * 50, Math.sin(a) * 50);
      g.stroke();
    }
  } else if (expr === 'laugh') {
    // ALWAYS upright, never mirrored!
    const bob = Math.sin(tSec * 10.0) * 7;
    g.translate(0, bob);
    g.rotate(-0.14);
    g.font = '900 58px BeanMont, sans-serif';
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.lineJoin = 'round';
    g.lineWidth = 9;
    g.strokeStyle = '#2e211d';
    g.strokeText('Ha!', 0, 0);
    g.fillStyle = '#fde047';
    g.fillText('Ha!', 0, 0);
  } else if (expr === 'angry') {
    const pulse = 1 + 0.14 * Math.sin(tSec * 18.0);
    g.scale(pulse, pulse);
    g.strokeStyle = '#dc2626';
    g.lineWidth = 9;
    g.lineCap = 'round';
    for (let i = 0; i < 4; i++) {
      g.save();
      g.rotate(i * Math.PI / 2 + 0.25);
      g.beginPath();
      g.moveTo(9, -24);
      g.quadraticCurveTo(5, -6, 24, -10);
      g.stroke();
      g.restore();
    }
    // Rising steam puff
    const py = -((tSec * 40) % 28);
    g.globalAlpha = 0.7;
    g.fillStyle = '#ffffff';
    g.beginPath();
    g.arc(-28, -26 + py, 10, 0, Math.PI * 2);
    g.arc(28, -32 + py * 0.8, 8, 0, Math.PI * 2);
    g.fill();
  } else if (expr === 'smugsmile' || expr === 'wink') {
    const tw = 0.7 + 0.35 * Math.sin(tSec * 8.0);
    drawSparkle(24, -10, 18 * tw, '#fde047');
    drawSparkle(-24, 14, 12 * (1.4 - tw * 0.5), '#ffffff');
  }

  g.restore();
}

function drawTitleCard(title, tSec, w, h) {
  if (!title || tSec >= 2.2) return;
  const op = tSec < 0.22 ? tSec / 0.22 : (tSec > 1.75 ? Math.max(0, (2.2 - tSec) / 0.45) : 1);
  const portrait = h > w;
  const fs = portrait ? 48 : 48;
  g.save();
  g.globalAlpha = op;
  g.font = `900 ${fs}px BeanMont, sans-serif`;
  const maxW = w * (portrait ? 0.82 : 0.68);
  const words = title.split(/\s+/);
  const lines = [];
  let cur = '';
  for (const wd of words) {
    const test = cur ? cur + ' ' + wd : wd;
    if (cur && g.measureText(test).width > maxW) { lines.push(cur); cur = wd; }
    else cur = test;
  }
  if (cur) lines.push(cur);
  const showLines = lines.slice(0, 2);
  const lh = fs * 1.22;
  const bw = Math.min(w * 0.90, Math.max(...showLines.map((l) => g.measureText(l).width)) + 68);
  const bh = lh * showLines.length + 34;
  const x = (w - bw) / 2;
  const y = h * (portrait ? 0.055 : 0.045);
  roundRectPath(x, y, bw, bh, 24);
  g.fillStyle = 'rgba(15, 23, 42, 0.84)';
  g.fill();
  g.lineWidth = 4;
  g.strokeStyle = '#ffd23a';
  g.stroke();
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  showLines.forEach((ln, i) => {
    const ly = y + 17 + lh * (i + 0.5);
    g.fillStyle = i % 2 === 1 ? '#ffd23a' : '#ffffff';
    g.fillText(ln, w / 2, ly);
  });
  g.restore();
}

function drawPlacard(text, age, titleVisible, w, h) {
  if (!text) return;
  const portrait = h > w;
  const pop = age < 0.22 ? easeOutBack(age / 0.22) : 1.0;
  const fs = portrait ? 46 : 42;
  g.save();
  g.font = `900 ${fs}px BeanMont, sans-serif`;
  const tw = Math.min(w * 0.78, g.measureText(text).width);
  const pw = tw + 60, ph = fs + 34;
  const cx = w / 2;
  // Separate cleanly below title card so they NEVER overlap!
  const cy = h * (titleVisible ? (portrait ? 0.205 : 0.215) : (portrait ? 0.115 : 0.105));
  g.translate(cx, cy);
  g.scale(pop, pop);
  g.rotate(-0.025);
  roundRectPath(-pw / 2 + 6, -ph / 2 + 8, pw, ph, 18);
  g.fillStyle = 'rgba(15,23,42,0.38)';
  g.fill();
  roundRectPath(-pw / 2, -ph / 2, pw, ph, 18);
  g.fillStyle = '#fef08a';
  g.fill();
  g.lineWidth = 7;
  g.strokeStyle = '#2e211d';
  g.stroke();
  g.fillStyle = '#1e1b18';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(text, 0, 2, w * 0.74);
  g.restore();
}

function drawCaption(sub, w, h) {
  if (!sub || !sub.text) return;
  const portrait = h > w;
  const fs = sub.mode === 'pop' ? (portrait ? 106 : 86) : (portrait ? 78 : 68);
  g.save();
  let fsz = fs;
  g.font = `900 ${fsz}px BeanMont, sans-serif`;
  const maxW = w * 0.86;
  while (fsz > 46 && g.measureText(sub.text).width > maxW) {
    fsz -= 4;
    g.font = `900 ${fsz}px BeanMont, sans-serif`;
  }
  const cx = w / 2;
  // Safe lower zone: NEVER overlaps faces!
  const cy = h * (portrait ? 0.77 : 0.84);
  const sc = sub.scale || 1;
  g.translate(cx, cy);
  g.scale(sc, sc);
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.lineJoin = 'round';
  g.miterLimit = 2;
  g.lineWidth = 15;
  g.strokeStyle = 'rgba(0,0,0,0.72)';
  g.strokeText(sub.text, 4, 7);
  g.lineWidth = 14;
  g.strokeStyle = '#0c0c10';
  g.strokeText(sub.text, 0, 0);
  g.fillStyle = sub.accent ? '#ffd23a' : '#ffffff';
  g.fillText(sub.text, 0, 0);
  g.restore();
}

function drawNamePill(name, sx, sy, speaking) {
  if (!name) return;
  g.save();
  g.font = '800 28px BeanMont, sans-serif';
  const nw = g.measureText(name).width + 32;
  roundRectPath(sx - nw / 2, sy + 16, nw, 40, 20);
  g.fillStyle = speaking ? '#ffd23a' : 'rgba(15,23,42,0.76)';
  g.fill();
  g.lineWidth = 3;
  g.strokeStyle = '#2e211d';
  g.stroke();
  g.fillStyle = speaking ? '#17130f' : '#ffffff';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(name, sx, sy + 37);
  g.restore();
}

function drawFallback2D(st, w, h) {
  const portrait = h > w;
  const gr = g.createLinearGradient(0, 0, 0, h);
  gr.addColorStop(0, '#fef3c7');
  gr.addColorStop(0.66, '#fde68a');
  gr.addColorStop(1, '#d97706');
  g.fillStyle = gr;
  g.fillRect(0, 0, w, h);
  if (bgImgs[0]) {
    const im = bgImgs[0];
    const sc = Math.max(w / im.naturalWidth, h / im.naturalHeight);
    g.drawImage(im, (w - im.naturalWidth * sc) / 2, (h - im.naturalHeight * sc) / 2, im.naturalWidth * sc, im.naturalHeight * sc);
  }
  const actors = st.actors || [];
  actors.forEach((a) => {
    const sx = w * 0.5 + (a.x || 0) * (portrait ? 260 : 380);
    const sy = h * 0.68 - (a.jumpY || 0) * 160;
    g.save();
    g.translate(sx, sy);
    const s = (portrait ? 0.78 : 0.72) * (a.scale || 1);
    g.scale((a.flip || 1) * s, s);
    bean(g, a, a);
    g.restore();
    if (a.showFX && ['shock', 'nervous', 'think', 'beam', 'laugh', 'angry', 'smugsmile', 'wink'].includes(a.expr)) {
      drawUnflippedFX(a.expr, sx + (a.flip || 1) * 76, sy - (a.kid ? 410 : 510) * s, st.beatAge || 0.3, st.t || 0, 1.0);
    }
  });
}

window.initStage = async function (cfg) {
  CFG = { ...CFG, ...cfg };
  outCanvas.width = CFG.w;
  outCanvas.height = CFG.h;
  dust = makeDust(22);

  if (document.fonts && document.fonts.ready) {
    try { await document.fonts.ready; } catch (e) {}
  }

  bgImgs = [];
  for (const url of (CFG.bgs || [])) {
    if (url) bgImgs.push(await loadImg(url));
  }

  try {
    const portrait = CFG.h > CFG.w;
    const glW = portrait ? 720 : 1280;
    const glH = portrait ? 1280 : 720;
    glCanvas = document.createElement('canvas');
    glCanvas.width = glW;
    glCanvas.height = glH;

    renderer = new THREE.WebGLRenderer({
      canvas: glCanvas,
      antialias: true,
      alpha: false,
      preserveDrawingBuffer: true,
      powerPreference: 'high-performance',
    });
    renderer.setPixelRatio(1);
    renderer.setSize(glW, glH, false);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.NoToneMapping;

    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(36, CFG.w / CFG.h, 0.1, 100);

    let bgTex = null;
    if (bgImgs[0]) {
      bgTex = new THREE.Texture(bgImgs[0]);
      bgTex.colorSpace = THREE.SRGBColorSpace;
      bgTex.needsUpdate = true;
    }
    worldHandle = buildWorld(THREE, scene, CFG.world || 'lop_hoc', bgTex);
    actorSlots = [createActorSlot(0), createActorSlot(1), createActorSlot(2)];
    webglOk = true;
  } catch (err) {
    console.warn('WebGL init failed, falling back to 2D:', err && err.message ? err.message : err);
    webglOk = false;
  }

  window.ready = true;
  return { ok: true, webgl: webglOk };
};

window.renderFrame = function (st) {
  const w = CFG.w, h = CFG.h;
  const tSec = st.t || 0;
  const actors = st.actors || [];

  g.clearRect(0, 0, w, h);

  let fxAnchors = [];
  let speakerHeadScreen = { x: w * 0.5, y: h * 0.42 };

  if (webglOk && renderer && scene && camera) {
    const cam = st.cam3d || { pos: [0, 1.55, 4.4], look: [0, 1.25, 0.2], fov: 36, roll: 0 };
    camera.position.set(cam.pos[0], cam.pos[1], cam.pos[2]);
    camera.up.set(0, 1, 0);
    camera.lookAt(cam.look[0], cam.look[1], cam.look[2]);
    if (cam.roll) camera.rotateZ((cam.roll * Math.PI) / 180);
    camera.fov = cam.fov || 36;
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();

    updateWorld(worldHandle, tSec, st.mood || null);

    // Update 3D actor billboards
    actorSlots.forEach((slot) => {
      slot.mesh.visible = false;
      slot.shadow.visible = false;
    });
    for (let i = 0; i < Math.min(3, actors.length); i++) {
      const a = actors[i];
      const slot = actorSlots[i];
      const drawKey = JSON.stringify([
        a.kid, a.outfit, a.top, a.pants, a.hat, a.hatCol, a.hair, a.hairStyle, a.glasses,
        a.flip, a.pose, a.expr, a.look, a.L, a.R, a.propL, a.propR, a.headTilt, a.blink, a.talk, a.walk, a.squash,
      ]);
      if (slot.lastKey !== drawKey) {
        drawBeanToCanvas(slot.ctx, a);
        slot.tex.needsUpdate = true;
        slot.lastKey = drawKey;
      }

      const ax = a.x || 0;
      const az = a.z || 0.3;
      const sc = a.scale || 1.0;
      const jumpY = a.jumpY || 0;

      slot.mesh.visible = true;
      slot.mesh.position.set(ax, PLANE_BASE_Y * sc + jumpY, az);
      slot.mesh.scale.set(sc, sc, 1);
      slot.mesh.rotation.set(0, Math.atan2(camera.position.x - ax, camera.position.z - az), 0);

      slot.shadow.visible = true;
      slot.shadow.position.set(ax, 0.015, az);
      const shScale = sc * Math.max(0.55, 1.0 - jumpY * 0.9);
      slot.shadow.scale.set(shScale, shScale, 1);

      const headCenterY = (a.kid ? 1.12 : 1.48) * sc + jumpY;
      const headTopY = (a.kid ? 1.48 : 1.84) * sc + jumpY;
      const dist = camera.position.distanceTo(new THREE.Vector3(ax, headCenterY, az));
      const fxOff = (a.flip || 1) * 0.38 * sc;
      const fxPt = projectToScreen(ax + fxOff, headTopY, az, w, h);
      const footPt = projectToScreen(ax, 0.0, az, w, h);
      const headPt = projectToScreen(ax, headCenterY, az, w, h);

      if (a.speaking && headPt.z < 1) {
        speakerHeadScreen = { x: headPt.x, y: headPt.y };
      }
      fxAnchors.push({ a, fxPt, headPt, footPt, dist });
    }

    renderer.render(scene, camera);
    g.drawImage(glCanvas, 0, 0, w, h);
  } else {
    drawFallback2D(st, w, h);
  }

  // Subtle ambient dust motes
  if (!st.isThumb) {
    g.save();
    for (const d of dust) {
      const px = ((d.x + Math.sin(tSec * 0.55 + d.ph) * 0.015) % 1 + 1) % 1;
      const py = ((d.y - tSec * d.sp) % 1 + 1) % 1;
      g.fillStyle = `rgba(255, 250, 224, ${d.a * (0.65 + 0.35 * Math.sin(tSec * 2.2 + d.ph))})`;
      g.beginPath();
      g.arc(px * w, py * h, d.r, 0, Math.PI * 2);
      g.fill();
    }
    g.restore();
  }

  // Lower readability gradient strictly below faces so captions pop
  const vg = g.createLinearGradient(0, h * 0.66, 0, h);
  vg.addColorStop(0, 'rgba(15,23,42,0)');
  vg.addColorStop(1, 'rgba(15,23,42,0.40)');
  g.fillStyle = vg;
  g.fillRect(0, h * 0.66, w, h * 0.34);

  // Speedlines burst behind shock / dutch punch beats
  if ((st.speedlines || 0) > 0.01) {
    drawSpeedlines(speakerHeadScreen.x, speakerHeadScreen.y, w, h, st.speedlines, tSec);
  }

  // Unflipped 2D Comic FX projected cleanly from 3D head coordinates
  for (const it of fxAnchors) {
    const { a, fxPt, headPt, footPt, dist } = it;
    const headOnScreen = headPt.z > -1 && headPt.z < 1 && headPt.x >= -20 && headPt.x <= w + 20 && headPt.y >= -40 && headPt.y <= h + 40;
    if (headOnScreen && fxPt.z > -1 && fxPt.z < 1) {
      if (a.showFX && ['shock', 'nervous', 'think', 'beam', 'laugh', 'angry', 'smugsmile', 'wink'].includes(a.expr)) {
        const sizeScale = 3.2 / Math.max(2.0, dist);
        const clampedX = Math.max(82, Math.min(w - 82, fxPt.x));
        const clampedY = Math.max(150, Math.min(h * 0.66, fxPt.y));
        drawUnflippedFX(a.expr, clampedX, clampedY, a.fxAge ?? st.beatAge ?? 0.3, tSec, sizeScale);
      }
      if (a.showName && !st.isThumb && dist > 3.1 && footPt.y < h * 0.72) {
        drawNamePill(a.name, Math.max(96, Math.min(w - 96, footPt.x)), footPt.y, !!a.speaking);
      }
    }
  }

  // Impact white flash on dramatic cuts
  if ((st.flash || 0) > 0.01) {
    g.fillStyle = `rgba(255,255,255,${Math.min(0.85, st.flash)})`;
    g.fillRect(0, 0, w, h);
  }

  // HUD layers omitted on clean hero thumbnail frame
  if (!st.isThumb) {
    const titleVisible = !!(st.title && tSec < 2.2);
    if (titleVisible) drawTitleCard(st.title, tSec, w, h);
    if (st.placard) drawPlacard(st.placard, st.placardAge || 0, titleVisible, w, h);
    drawCaption(st.sub, w, h);

    // Bottom progress bar
    const barY = h - 18;
    g.fillStyle = 'rgba(255,255,255,0.22)';
    g.fillRect(48, barY, w - 96, 8);
    g.fillStyle = '#ffd23a';
    g.fillRect(48, barY, Math.max(12, (w - 96) * Math.max(0, Math.min(1, st.overall || 0))), 8);
  }

  return outCanvas.toDataURL('image/jpeg', st.quality || 0.90);
};
