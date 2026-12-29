import * as THREE from './lib/three.module.js';

const outCanvas = document.getElementById('c');
const g = outCanvas.getContext('2d');

let CFG = { w: 1080, h: 1920, scenes: [] };
let glCanvas = null;
let renderer = null;
let scene = null;
let camera = null;
let webglOk = false;

let bgImgs = [];
let subjImgs = [];
let bgTextures = [];
let subjTextures = [];

let backdropMesh = null;
let backdropPivot = null;
let prevBackdropMesh = null;
let prevBackdropPivot = null;
let heroMesh = null;
let heroBasePos = null;
let heroShadow = null;
let waveGroup = null;
let waveMesh1 = null;
let waveMesh2 = null;
let hangingGroup = null;
let confetti = [];
let activeSceneIdx = -1;
let activeSubjIdx = -1;
let curHeroW = 1.6;
let curHeroH = 1.6;

function seedRand(seed) {
  const x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return x - Math.floor(x);
}

function easeOutBack(t) {
  const x = Math.max(0, Math.min(1, t));
  const c1 = 1.70158, c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
}

function easeOutCubic(t) {
  const x = Math.max(0, Math.min(1, t));
  return 1 - Math.pow(1 - x, 3);
}

function loadImg(url) {
  return new Promise((resolve) => {
    if (!url) return resolve(null);
    const im = new Image();
    im.crossOrigin = 'anonymous';
    im.onload = () => resolve(im);
    im.onerror = () => resolve(null);
    im.src = url;
  });
}

function makeTex(im) {
  if (!im) return null;
  const tex = new THREE.Texture(im);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.needsUpdate = true;
  return tex;
}

function makePaperGrainCanvas(base = '#f5ecd8', fleck = '#e3d5ba', seed = 17) {
  const cv = document.createElement('canvas');
  cv.width = 512;
  cv.height = 512;
  const ctx = cv.getContext('2d');
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 1800; i++) {
    ctx.fillStyle = i % 3 === 0 ? '#ffffff' : fleck;
    ctx.globalAlpha = 0.08 + seedRand(seed + i) * 0.14;
    const x = seedRand(seed + i * 3) * 512;
    const y = seedRand(seed + i * 7) * 512;
    const r = 1 + seedRand(seed + i * 11) * 3.5;
    ctx.fillRect(x, y, r, r * 0.8);
  }
  ctx.globalAlpha = 0.10;
  ctx.strokeStyle = '#9c8669';
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.moveTo(256, 0);
  ctx.lineTo(256, 512);
  ctx.stroke();
  ctx.globalAlpha = 0.03;
  for (let dx = -12; dx <= 12; dx += 4) {
    ctx.fillStyle = '#5c4632';
    ctx.fillRect(256 + dx, 0, 2, 512);
  }
  return cv;
}

function makeWoodTableCanvas() {
  const cv = document.createElement('canvas');
  cv.width = 512;
  cv.height = 512;
  const ctx = cv.getContext('2d');
  ctx.fillStyle = '#734b30';
  ctx.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 8; i++) {
    const y = i * 64;
    ctx.fillStyle = i % 2 === 0 ? 'rgba(255,235,200,0.06)' : 'rgba(25,12,4,0.09)';
    ctx.fillRect(0, y, 512, 64);
    ctx.strokeStyle = 'rgba(36,18,8,0.42)';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(512, y);
    ctx.stroke();
    for (let k = 0; k < 4; k++) {
      ctx.strokeStyle = 'rgba(40,22,12,0.14)';
      ctx.lineWidth = 2;
      const gy = y + 10 + seedRand(i * 19 + k) * 44;
      ctx.beginPath();
      ctx.moveTo(0, gy);
      ctx.bezierCurveTo(170, gy + 5, 340, gy - 5, 512, gy);
      ctx.stroke();
    }
  }
  return cv;
}

function makeWaveCanvas(topHex, botHex) {
  const cv = document.createElement('canvas');
  cv.width = 1024;
  cv.height = 256;
  const ctx = cv.getContext('2d');
  ctx.clearRect(0, 0, 1024, 256);
  const drawWave = (color, offsetY, thick) => {
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(0, 256);
    for (let x = 0; x <= 1024; x += 8) {
      const y = offsetY + Math.sin((x / 1024) * Math.PI * 8) * thick;
      ctx.lineTo(x, y);
    }
    ctx.lineTo(1024, 256);
    ctx.closePath();
    ctx.fill();
  };
  drawWave('#f8f6f0', 76, 26);
  const gr = ctx.createLinearGradient(0, 82, 0, 256);
  gr.addColorStop(0, topHex);
  gr.addColorStop(1, botHex);
  drawWave(gr, 88, 26);
  return cv;
}

function makeCloudCanvas() {
  const cv = document.createElement('canvas');
  cv.width = 256;
  cv.height = 160;
  const ctx = cv.getContext('2d');
  ctx.fillStyle = '#fffdf8';
  ctx.strokeStyle = '#d9cdb8';
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.arc(82, 92, 42, 0, Math.PI * 2);
  ctx.arc(132, 74, 52, 0, Math.PI * 2);
  ctx.arc(178, 96, 38, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillRect(72, 90, 114, 44);
  ctx.strokeStyle = '#e5dccb';
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.moveTo(56, 134);
  ctx.lineTo(202, 134);
  ctx.stroke();
  return cv;
}

function makeStarCanvas() {
  const cv = document.createElement('canvas');
  cv.width = 160;
  cv.height = 160;
  const ctx = cv.getContext('2d');
  const cx = 80, cy = 80, ro = 64, ri = 28;
  ctx.beginPath();
  for (let i = 0; i < 10; i++) {
    const a = -Math.PI / 2 + i * Math.PI / 5;
    const r = i % 2 === 0 ? ro : ri;
    const x = cx + Math.cos(a) * r;
    const y = cy + Math.sin(a) * r;
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.closePath();
  ctx.fillStyle = '#fde047';
  ctx.fill();
  ctx.lineWidth = 10;
  ctx.strokeStyle = '#fffdf6';
  ctx.stroke();
  return cv;
}

function buildWorld() {
  const hemi = new THREE.HemisphereLight('#fff7e6', '#8d6e53', 1.15);
  scene.add(hemi);
  const key = new THREE.DirectionalLight('#fff2d6', 1.35);
  key.position.set(-3.2, 5.8, 4.6);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.camera.left = -4.5;
  key.shadow.camera.right = 4.5;
  key.shadow.camera.top = 4.5;
  key.shadow.camera.bottom = -4.5;
  key.shadow.bias = -0.0008;
  scene.add(key);
  scene.background = new THREE.Color('#4d3626');
  scene.fog = new THREE.Fog('#4d3626', 10, 24);

  // Wooden craft table floor
  const tableTex = new THREE.CanvasTexture(makeWoodTableCanvas());
  tableTex.colorSpace = THREE.SRGBColorSpace;
  tableTex.wrapS = tableTex.wrapT = THREE.RepeatWrapping;
  tableTex.repeat.set(3, 3);
  const table = new THREE.Mesh(
    new THREE.PlaneGeometry(18, 16),
    new THREE.MeshStandardMaterial({ map: tableTex, roughness: 0.88 })
  );
  table.rotation.x = -Math.PI / 2;
  table.position.y = -0.10;
  table.receiveShadow = true;
  scene.add(table);

  // Thick leather/cardboard book cover beneath spread
  const cover = new THREE.Mesh(
    new THREE.BoxGeometry(6.8, 0.08, 4.5),
    new THREE.MeshStandardMaterial({ color: '#8f472e', roughness: 0.78 })
  );
  cover.position.set(0, -0.05, -0.05);
  cover.receiveShadow = true;
  scene.add(cover);

  // Open cream craft-paper pop-up spread
  const paperTex = new THREE.CanvasTexture(makePaperGrainCanvas('#f7eedb', '#e2d1b2', 21));
  paperTex.colorSpace = THREE.SRGBColorSpace;
  const pageSpread = new THREE.Mesh(
    new THREE.BoxGeometry(6.4, 0.05, 4.15),
    new THREE.MeshStandardMaterial({ map: paperTex, roughness: 0.92 })
  );
  pageSpread.position.set(0, 0.0, -0.05);
  pageSpread.receiveShadow = true;
  scene.add(pageSpread);

  // Portrait backdrop page dimensions vs landscape backdrop page
  const portrait = CFG.h > CFG.w;
  const bdW = portrait ? 4.6 : 6.0;
  const bdH = portrait ? 5.1 : 3.55;

  // Main backdrop pop-up pivot anchored along z = -1.65 so it hinges 0° -> 90°
  backdropPivot = new THREE.Group();
  backdropPivot.position.set(0, 0.03, -1.65);
  scene.add(backdropPivot);
  const bdGeo = new THREE.PlaneGeometry(bdW, bdH);
  bdGeo.translate(0, bdH / 2, 0);
  backdropMesh = new THREE.Mesh(
    bdGeo,
    new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.9, side: THREE.DoubleSide })
  );
  backdropMesh.castShadow = true;
  backdropMesh.receiveShadow = true;
  // Thin cream craft border card behind backdrop for thick die-cut book feel
  const frameBack = new THREE.Mesh(
    new THREE.BoxGeometry(bdW + 0.14, bdH + 0.14, 0.03),
    new THREE.MeshStandardMaterial({ color: '#f2e8d4', roughness: 0.95 })
  );
  frameBack.position.set(0, bdH / 2, -0.025);
  backdropMesh.add(frameBack);
  backdropPivot.add(backdropMesh);

  // Previous page pivot anchored at the LEFT spine edge so it flips cleanly like a real book page
  prevBackdropPivot = new THREE.Group();
  prevBackdropPivot.position.set(-bdW / 2, 0.04, -1.63);
  prevBackdropPivot.visible = false;
  scene.add(prevBackdropPivot);
  const pGeo = new THREE.PlaneGeometry(bdW, bdH);
  pGeo.translate(bdW / 2, bdH / 2, 0);
  prevBackdropMesh = new THREE.Mesh(
    pGeo,
    new THREE.MeshStandardMaterial({ color: '#ffffff', roughness: 0.9, side: THREE.DoubleSide })
  );
  prevBackdropPivot.add(prevBackdropMesh);

  // Hero deformable 12x12 mesh (169 vertices for wing flaps & swim waves!)
  const hGeo = new THREE.PlaneGeometry(1.6, 1.6, 12, 12);
  heroBasePos = Float32Array.from(hGeo.attributes.position.array);
  heroMesh = new THREE.Mesh(
    hGeo,
    new THREE.MeshBasicMaterial({ color: '#ffffff', transparent: true, alphaTest: 0.35, side: THREE.DoubleSide })
  );
  heroMesh.visible = false;
  heroMesh.renderOrder = 10;
  scene.add(heroMesh);

  // Soft oval shadow decal following hero on the paper page
  const shCv = document.createElement('canvas');
  shCv.width = 128;
  shCv.height = 64;
  const shG = shCv.getContext('2d');
  const shGr = shG.createRadialGradient(64, 32, 6, 64, 32, 58);
  shGr.addColorStop(0, 'rgba(38,24,14,0.44)');
  shGr.addColorStop(0.65, 'rgba(38,24,14,0.18)');
  shGr.addColorStop(1, 'rgba(38,24,14,0)');
  shG.fillStyle = shGr;
  shG.fillRect(0, 0, 128, 64);
  heroShadow = new THREE.Mesh(
    new THREE.PlaneGeometry(1.35, 0.52),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(shCv), transparent: true, depthWrite: false })
  );
  heroShadow.rotation.x = -Math.PI / 2;
  heroShadow.position.y = 0.032;
  heroShadow.visible = false;
  heroShadow.renderOrder = 4;
  scene.add(heroShadow);

  // Sliding layered paper waves (shown in boi_song scenes)
  waveGroup = new THREE.Group();
  waveGroup.visible = false;
  const wTex1 = new THREE.CanvasTexture(makeWaveCanvas('#38bdf8', '#0284c7'));
  wTex1.colorSpace = THREE.SRGBColorSpace;
  wTex1.wrapS = THREE.RepeatWrapping;
  const wTex2 = new THREE.CanvasTexture(makeWaveCanvas('#0ea5e9', '#0369a1'));
  wTex2.colorSpace = THREE.SRGBColorSpace;
  wTex2.wrapS = THREE.RepeatWrapping;
  waveMesh1 = new THREE.Mesh(
    new THREE.PlaneGeometry(7.2, 0.95),
    new THREE.MeshBasicMaterial({ map: wTex1, transparent: true, alphaTest: 0.2, side: THREE.DoubleSide })
  );
  waveMesh1.position.set(0, 0.42, 0.58);
  waveMesh2 = new THREE.Mesh(
    new THREE.PlaneGeometry(7.2, 0.85),
    new THREE.MeshBasicMaterial({ map: wTex2, transparent: true, alphaTest: 0.2, side: THREE.DoubleSide })
  );
  waveMesh2.position.set(0, 0.32, 0.88);
  waveGroup.add(waveMesh1, waveMesh2);
  scene.add(waveGroup);

  // Hanging paper clouds/stars on thin dark threads from top edge
  hangingGroup = new THREE.Group();
  const cloudTex = new THREE.CanvasTexture(makeCloudCanvas());
  cloudTex.colorSpace = THREE.SRGBColorSpace;
  const starTex = new THREE.CanvasTexture(makeStarCanvas());
  starTex.colorSpace = THREE.SRGBColorSpace;
  const stringMat = new THREE.LineBasicMaterial({ color: '#4a3728' });
  const specs = [
    { x: -1.18, y: 3.58, z: -0.75, w: 0.84, h: 0.52, star: false },
    { x: 1.24, y: 3.74, z: -0.88, w: 0.74, h: 0.46, star: false },
    { x: 0.98, y: 3.26, z: -0.60, w: 0.40, h: 0.40, star: true },
  ];
  specs.forEach((sp, i) => {
    const piv = new THREE.Group();
    piv.position.set(sp.x, 4.7, sp.z);
    piv.userData.phase = i * 2.1;
    const len = 4.7 - sp.y;
    const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, -len, 0)]);
    piv.add(new THREE.Line(geo, stringMat));
    const card = new THREE.Mesh(
      new THREE.PlaneGeometry(sp.w, sp.h),
      new THREE.MeshBasicMaterial({ map: sp.star ? starTex : cloudTex, transparent: true, alphaTest: 0.3, side: THREE.DoubleSide })
    );
    card.position.set(0, -len, 0);
    card.renderOrder = 6;
    piv.add(card);
    hangingGroup.add(piv);
  });
  scene.add(hangingGroup);

  // Rotating 3D origami paper confetti / leaf specks
  const confCols = ['#fde047', '#fb7185', '#86efac', '#7dd3fc', '#fcd34d'];
  confetti = [];
  for (let i = 0; i < 16; i++) {
    const m = new THREE.Mesh(
      new THREE.PlaneGeometry(0.11, 0.08),
      new THREE.MeshBasicMaterial({ color: confCols[i % confCols.length], side: THREE.DoubleSide })
    );
    const bx = (seedRand(i + 3) - 0.5) * 4.4;
    const by = 0.6 + seedRand(i + 41) * 3.1;
    const bz = -1.0 + seedRand(i + 89) * 2.0;
    m.userData = { bx, by, bz, sp: 0.35 + seedRand(i + 13) * 0.45, ph: seedRand(i + 71) * 6.28 };
    m.position.set(bx, by, bz);
    scene.add(m);
    confetti.push(m);
  }
}

function updateHeroGeometry(motion, tSec, talkAmp) {
  if (!heroMesh || !heroBasePos) return;
  const pos = heroMesh.geometry.attributes.position;
  const arr = pos.array;
  const base = heroBasePos;
  const count = pos.count;

  for (let i = 0; i < count; i++) {
    const bx = base[i * 3];
    const by = base[i * 3 + 1];
    let bz = base[i * 3 + 2];
    let x = bx;
    let y = by;

    if (motion === 'bay_luon') {
      // Center-hinge 3D wing flapping!
      const u = (bx / Math.max(0.01, curHeroW)) + 0.5;
      const dist = Math.abs(u - 0.5);
      if (dist > 0.04) {
        const flapAng = Math.sin(tSec * 20.0) * 0.62;
        const arm = dist * curHeroW;
        x = Math.sign(bx) * (0.04 * curHeroW + arm * Math.cos(flapAng));
        bz += arm * Math.sin(flapAng);
      }
    } else if (motion === 'boi_song') {
      // 12x12 sinusoidal tail/body swim wave
      const u = (bx / Math.max(0.01, curHeroW)) + 0.5;
      bz += Math.sin(tSec * 6.8 - u * 5.2) * 0.16 * (1.0 - Math.min(1, u * 0.85));
      y += Math.sin(tSec * 4.2 + u * 2.4) * 0.03;
    } else if (motion === 'bat_nay') {
      const sq = talkAmp * 0.055;
      x *= 1 + sq;
      y *= 1 - sq;
    }

    arr[i * 3] = x;
    arr[i * 3 + 1] = y;
    arr[i * 3 + 2] = bz;
  }
  pos.needsUpdate = true;
}

function setHeroAsset(idx) {
  if (idx === activeSubjIdx) return;
  activeSubjIdx = idx;
  const tex = subjTextures[idx] || null;
  const im = subjImgs[idx] || null;
  if (!tex || !im) {
    heroMesh.visible = false;
    heroShadow.visible = false;
    return;
  }
  const aspect = Math.max(0.35, Math.min(2.8, (im.naturalWidth || 1) / Math.max(1, im.naturalHeight || 1)));
  const maxDim = CFG.h > CFG.w ? 1.85 : 2.15;
  if (aspect >= 1) {
    curHeroW = maxDim;
    curHeroH = maxDim / aspect;
  } else {
    curHeroH = maxDim;
    curHeroW = maxDim * aspect;
  }
  const geo = new THREE.PlaneGeometry(curHeroW, curHeroH, 12, 12);
  heroMesh.geometry.dispose();
  heroMesh.geometry = geo;
  heroBasePos = Float32Array.from(geo.attributes.position.array);
  heroMesh.material.map = tex;
  heroMesh.material.needsUpdate = true;
  heroMesh.visible = true;
  heroShadow.visible = true;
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

function drawTitleCard(title, tSec, w, h) {
  if (!title || tSec >= 2.2) return;
  const op = tSec < 0.25 ? tSec / 0.25 : (tSec > 1.75 ? Math.max(0, (2.2 - tSec) / 0.45) : 1);
  const portrait = h > w;
  const fs = portrait ? 46 : 46;
  g.save();
  g.globalAlpha = op;
  g.font = `900 ${fs}px PaperMont, sans-serif`;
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
  const lh = fs * 1.24;
  const bw = Math.min(w * 0.90, Math.max(...showLines.map((l) => g.measureText(l).width)) + 68);
  const bh = lh * showLines.length + 34;
  const x = (w - bw) / 2;
  const y = h * (portrait ? 0.055 : 0.045);
  roundRectPath(x + 6, y + 8, bw, bh, 18);
  g.fillStyle = 'rgba(40,24,14,0.38)';
  g.fill();
  roundRectPath(x, y, bw, bh, 18);
  g.fillStyle = '#fbf4e2';
  g.fill();
  g.lineWidth = 5;
  g.strokeStyle = '#6b4226';
  g.stroke();
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  showLines.forEach((ln, i) => {
    const ly = y + 17 + lh * (i + 0.5);
    g.fillStyle = i % 2 === 1 ? '#b45309' : '#2e211d';
    g.fillText(ln, w / 2, ly);
  });
  g.restore();
}

function drawPaperStatCard(statText, age, titleVisible, w, h) {
  if (!statText) return;
  const portrait = h > w;
  const pop = age < 0.25 ? easeOutBack(age / 0.25) : 1.0;
  const fs = portrait ? 62 : 56;
  g.save();
  g.font = `900 ${fs}px PaperMont, sans-serif`;
  const tw = Math.min(w * 0.72, g.measureText(statText).width);
  const pw = tw + 74, ph = fs + 42;
  const cx = w / 2;
  const cy = h * (titleVisible ? (portrait ? 0.22 : 0.23) : (portrait ? 0.13 : 0.12));
  g.translate(cx, cy);
  g.scale(pop, pop);
  g.rotate(-0.03);
  // Drop shadow on page
  roundRectPath(-pw / 2 + 8, -ph / 2 + 10, pw, ph, 12);
  g.fillStyle = 'rgba(40,24,14,0.34)';
  g.fill();
  // Folded kraft/yellow paper tag
  roundRectPath(-pw / 2, -ph / 2, pw, ph, 12);
  g.fillStyle = '#fef08a';
  g.fill();
  g.lineWidth = 7;
  g.strokeStyle = '#fffdf8';
  g.stroke();
  g.lineWidth = 3;
  g.strokeStyle = '#78350f';
  g.stroke();
  // Red craft pushpin at top center
  g.fillStyle = '#dc2626';
  g.beginPath();
  g.arc(0, -ph / 2 + 4, 11, 0, Math.PI * 2);
  g.fill();
  g.lineWidth = 3;
  g.strokeStyle = '#fffdf8';
  g.stroke();
  g.fillStyle = '#451a03';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(statText, 0, 6, w * 0.68);
  g.restore();
}

function drawCaption(sub, w, h) {
  if (!sub || !sub.text) return;
  const portrait = h > w;
  g.save();
  if (sub.mode === 'pill') {
    const fs = portrait ? 44 : 40;
    g.font = `800 ${fs}px PaperMont, sans-serif`;
    const words = sub.text.split(/\s+/);
    const activeIdx = Math.max(0, Math.min(words.length - 1, sub.activeIdx || 0));
    const totalW = words.reduce((acc, wd, i) => acc + g.measureText(wd + (i < words.length - 1 ? ' ' : '')).width, 0);
    const bw = Math.min(w * 0.90, totalW + 64);
    const bh = fs + 38;
    const cx = w / 2, cy = h * (portrait ? 0.77 : 0.84);
    roundRectPath(cx - bw / 2, cy - bh / 2, bw, bh, 22);
    g.fillStyle = 'rgba(28,18,12,0.78)';
    g.fill();
    g.lineWidth = 3;
    g.strokeStyle = '#fde68a';
    g.stroke();
    let x = cx - totalW / 2;
    g.textAlign = 'left';
    g.textBaseline = 'middle';
    words.forEach((wd, i) => {
      const piece = wd + (i < words.length - 1 ? ' ' : '');
      g.fillStyle = i === activeIdx ? '#ffd23a' : '#ffffff';
      g.fillText(piece, x, cy + 2);
      x += g.measureText(piece).width;
    });
  } else {
    let fsz = sub.mode === 'pop' ? (portrait ? 104 : 84) : (portrait ? 74 : 64);
    g.font = `900 ${fsz}px PaperMont, sans-serif`;
    const maxW = w * 0.86;
    while (fsz > 44 && g.measureText(sub.text).width > maxW) {
      fsz -= 4;
      g.font = `900 ${fsz}px PaperMont, sans-serif`;
    }
    const cx = w / 2, cy = h * (portrait ? 0.77 : 0.84);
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
    g.strokeStyle = '#17110d';
    g.strokeText(sub.text, 0, 0);
    g.fillStyle = sub.accent ? '#ffd23a' : '#ffffff';
    g.fillText(sub.text, 0, 0);
  }
  g.restore();
}

function drawFallback2D(st, w, h) {
  const gr = g.createLinearGradient(0, 0, 0, h);
  gr.addColorStop(0, '#f5ecd8');
  gr.addColorStop(1, '#d6c19e');
  g.fillStyle = gr;
  g.fillRect(0, 0, w, h);
  const bg = bgImgs[st.sceneIdx || 0];
  if (bg) {
    const sc = Math.max(w / bg.naturalWidth, h / bg.naturalHeight);
    g.drawImage(bg, (w - bg.naturalWidth * sc) / 2, (h - bg.naturalHeight * sc) / 2, bg.naturalWidth * sc, bg.naturalHeight * sc);
  }
  const sj = subjImgs[st.sceneIdx || 0];
  if (sj) {
    const sc = Math.min((w * 0.55) / sj.naturalWidth, (h * 0.45) / sj.naturalHeight);
    const dw = sj.naturalWidth * sc, dh = sj.naturalHeight * sc;
    const dx = (w - dw) / 2 + Math.sin(st.t || 0) * 60;
    const dy = h * 0.42 - dh / 2;
    g.drawImage(sj, dx, dy, dw, dh);
  }
}

window.initStage = async function (cfg) {
  CFG = { ...CFG, ...cfg };
  outCanvas.width = CFG.w;
  outCanvas.height = CFG.h;

  if (document.fonts && document.fonts.ready) {
    try { await document.fonts.ready; } catch (e) {}
  }

  const scList = CFG.scenes || [];
  bgImgs = await Promise.all(scList.map((sc) => loadImg(sc.bgUrl)));
  subjImgs = await Promise.all(scList.map((sc) => loadImg(sc.subjUrl)));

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

    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(40, CFG.w / CFG.h, 0.1, 60);
    bgTextures = bgImgs.map(makeTex);
    subjTextures = subjImgs.map(makeTex);
    buildWorld();
    webglOk = true;
  } catch (err) {
    console.warn('Papercraft WebGL init failed, using 2D fallback:', err && err.message ? err.message : err);
    webglOk = false;
  }

  window.ready = true;
  return { ok: true, webgl: webglOk };
};

window.renderFrame = function (st) {
  const w = CFG.w, h = CFG.h;
  const tSec = st.t || 0;
  const sIdx = st.sceneIdx || 0;
  const prog = Math.max(0, Math.min(1, st.prog || 0));
  const motion = st.motion || 'bat_nay';
  const travel = st.travelScale != null ? st.travelScale : 1.0;

  g.clearRect(0, 0, w, h);

  if (webglOk && renderer && scene && camera) {
    const cam = st.cam3d || { pos: [0, 2.35, 5.4], look: [0, 1.35, -0.4], fov: 40 };
    camera.position.set(cam.pos[0], cam.pos[1], cam.pos[2]);
    camera.up.set(0, 1, 0);
    camera.lookAt(cam.look[0], cam.look[1], cam.look[2]);
    camera.fov = cam.fov || 40;
    camera.updateProjectionMatrix();

    // Update backdrop textures & 3D page-turn/unfold hinge
    if (sIdx !== activeSceneIdx) {
      activeSceneIdx = sIdx;
      const bTex = bgTextures[sIdx] || null;
      backdropMesh.material.map = bTex;
      backdropMesh.material.color.set(bTex ? '#ffffff' : '#ede1c8');
      backdropMesh.material.needsUpdate = true;
    }
    const unfold = easeOutBack(st.unfold ?? 1);
    backdropPivot.rotation.x = -(1 - unfold) * (Math.PI * 0.46);

    const turn = st.turn ?? 0;
    if (turn > 0.001 && turn < 0.98 && st.prevIdx != null && bgTextures[st.prevIdx]) {
      prevBackdropPivot.visible = true;
      prevBackdropMesh.material.map = bgTextures[st.prevIdx];
      prevBackdropMesh.material.needsUpdate = true;
      prevBackdropPivot.rotation.y = -easeOutCubic(turn) * (Math.PI * 0.92);
      prevBackdropPivot.rotation.x = 0;
    } else {
      prevBackdropPivot.visible = false;
    }

    // Show/hide themed paper props
    const showWaves = motion === 'boi_song';
    waveGroup.visible = showWaves;
    if (showWaves) {
      waveMesh1.material.map.offset.x = (tSec * 0.12) % 1;
      waveMesh2.material.map.offset.x = -(tSec * 0.18) % 1;
      waveMesh1.position.y = 0.42 + Math.sin(tSec * 2.5) * 0.04;
      waveMesh2.position.y = 0.30 + Math.cos(tSec * 2.9) * 0.05;
    }
    hangingGroup.visible = motion === 'bay_luon' || motion === 'phong_len' || motion === 'xoay_vong' || motion === 'bat_nay';
    hangingGroup.children.forEach((piv) => {
      piv.rotation.z = Math.sin(tSec * 1.45 + piv.userData.phase) * 0.06;
    });
    confetti.forEach((cf) => {
      const u = cf.userData;
      cf.position.x = u.bx + Math.sin(tSec * u.sp + u.ph) * 0.25;
      cf.position.y = ((u.by - tSec * u.sp * 0.28) % 3.2 + 3.2) % 3.2 + 0.4;
      cf.rotation.x = tSec * 1.5 + u.ph;
      cf.rotation.y = tSec * 2.1 + u.ph;
    });

    // Moving Hero Paper Cutout Rig
    setHeroAsset(sIdx);
    if (heroMesh.visible) {
      const e = prog;
      const portrait = h > w;
      let hx = 0, hy = 1.45, hz = 0.02, rx = 0, ry = 0, rz = 0;
      const popLift = easeOutBack(Math.min(1, st.unfold ?? 1));

      if (motion === 'bay_luon') {
        const spanX = portrait ? 0.78 : 1.15;
        hx = (-spanX + 2 * spanX * e) * travel;
        hy = 1.85 + Math.sin(e * Math.PI) * 0.45 + Math.sin(tSec * 4.5) * 0.10;
        hz = 0.10 + Math.sin(e * Math.PI * 2) * 0.22 * travel;
        rz = Math.sin(tSec * 3.0) * 0.12;
        ry = Math.sin(e * Math.PI) * 0.24 * travel;
      } else if (motion === 'boi_song') {
        const spanX = portrait ? 0.75 : 1.05;
        hx = (-spanX + 2 * spanX * e) * travel;
        hy = 1.18 + Math.sin(tSec * 3.2) * 0.14;
        hz = 0.20;
        rz = Math.cos(tSec * 3.2) * 0.09;
      } else if (motion === 'phong_len') {
        hx = (-0.55 + 1.10 * e) * travel + Math.sin(tSec * 32) * 0.02;
        hy = (0.85 + 1.85 * easeOutCubic(e)) * (0.45 + 0.55 * travel);
        hz = 0.14;
        rz = -0.22 + 0.10 * Math.sin(tSec * 4.0);
      } else if (motion === 'lan_chay') {
        const spanX = portrait ? 0.80 : 1.20;
        hx = (-spanX + 2 * spanX * e) * travel;
        hy = curHeroH * 0.50 + 0.08 + Math.abs(Math.sin(tSec * 8.0)) * 0.08;
        hz = 0.18;
        rz = Math.sin(tSec * 8.0) * 0.05;
      } else if (motion === 'xoay_vong') {
        hx = Math.sin(tSec * 1.1) * 0.22 * travel;
        hy = 1.65 + Math.sin(tSec * 2.2) * 0.12;
        hz = 0.08;
        ry = Math.sin(tSec * 1.8) * 0.38;
        rz = tSec * 0.55;
      } else {
        // bat_nay: bottom-hinge pop-up unfold + sway + voice bounce
        hx = Math.sin(tSec * 2.1) * 0.08 * travel;
        hy = curHeroH * 0.48 + 0.12 + (st.talkAmp || 0) * 0.08 + Math.abs(Math.sin(tSec * 3.2)) * 0.05;
        hz = 0.08;
        rx = -(1 - popLift) * (Math.PI * 0.45);
        rz = Math.sin(tSec * 2.6) * 0.055;
      }

      heroMesh.position.set(hx, hy, hz);
      heroMesh.rotation.set(rx, ry, rz);
      updateHeroGeometry(motion, tSec, st.talkAmp || 0);

      heroShadow.position.set(hx, 0.032, hz);
      const shSc = Math.max(0.45, 1.0 - (hy - 0.8) * 0.22);
      heroShadow.scale.set(shSc * (curHeroW / 1.5), shSc, 1);
    }

    renderer.render(scene, camera);
    g.drawImage(glCanvas, 0, 0, w, h);
  } else {
    drawFallback2D(st, w, h);
  }

  // Subtle lower gradient strictly below hero face for crisp caption legibility
  const vg = g.createLinearGradient(0, h * 0.66, 0, h);
  vg.addColorStop(0, 'rgba(20,12,8,0)');
  vg.addColorStop(1, 'rgba(20,12,8,0.42)');
  g.fillStyle = vg;
  g.fillRect(0, h * 0.66, w, h * 0.34);

  if (!st.isThumb) {
    const titleVisible = !!(st.title && tSec < 2.2);
    if (titleVisible) drawTitleCard(st.title, tSec, w, h);
    if (st.stat) drawPaperStatCard(st.stat, st.statAge || 0, titleVisible, w, h);
    drawCaption(st.sub, w, h);

    const barY = h - 18;
    g.fillStyle = 'rgba(255,255,255,0.22)';
    g.fillRect(48, barY, w - 96, 8);
    g.fillStyle = '#fde047';
    g.fillRect(48, barY, Math.max(12, (w - 96) * Math.max(0, Math.min(1, st.overall || 0))), 8);
  }

  return outCanvas.toDataURL('image/jpeg', st.quality || 0.90);
};
