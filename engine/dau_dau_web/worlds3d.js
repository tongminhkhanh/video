// 3D Toon-Inked world builder for Đầu Đậu 2.5D (Three.js + #2e211d edge ink)
// Actor safe stage zone MUST stay 100% clear: x in [-1.6, 1.6], z in [-0.2, 1.4], y = 0.

export const INK_HEX = '#2e211d';

export const WORLD_META = {
  lop_hoc: { label: 'Lớp học Tiểu học', defaultMood: 'warm' },
  san_truong: { label: 'Sân trường & Phố phường', defaultMood: 'day' },
  phong_nha: { label: 'Góc học tập ở nhà', defaultMood: 'warm' },
  dau_truong: { label: 'Sân khấu Đấu trường', defaultMood: 'dramatic' },
  cong_vien: { label: 'Công viên & Cầu gỗ', defaultMood: 'day' },
  lai_muse: { label: 'Lai 3D + Nền Muse', defaultMood: 'warm' },
};

function makeRng(seed) {
  let s = (seed >>> 0) || 1;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function makeCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return c;
}

function makeToonGradient(THREE) {
  const data = new Uint8Array([115, 115, 115, 255, 255, 255, 255, 255]);
  const tex = new THREE.DataTexture(data, 2, 1, THREE.RGBAFormat);
  tex.minFilter = THREE.NearestFilter;
  tex.magFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

function texFromCanvas(THREE, cv, rx = 1, ry = 1) {
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(rx, ry);
  tex.needsUpdate = true;
  return tex;
}

function makeWoodPlankCanvas(base = '#c48f5a', dark = '#9a6838', light = '#d9ab74', seed = 11, vertical = false) {
  const cv = makeCanvas(512, 512);
  const g = cv.getContext('2d');
  const rng = makeRng(seed);
  g.fillStyle = base;
  g.fillRect(0, 0, 512, 512);
  const count = 8;
  const span = 512 / count;
  for (let i = 0; i < count; i++) {
    const shade = (rng() - 0.5) * 0.14;
    g.fillStyle = shade > 0 ? light : dark;
    g.globalAlpha = Math.abs(shade) * 2.2;
    if (vertical) g.fillRect(i * span, 0, span, 512);
    else g.fillRect(0, i * span, 512, span);
    g.globalAlpha = 1;
    // subtle wood grain streaks
    g.strokeStyle = 'rgba(46,33,29,0.12)';
    g.lineWidth = 2;
    for (let k = 0; k < 5; k++) {
      g.beginPath();
      if (vertical) {
        const x = i * span + 8 + rng() * (span - 16);
        g.moveTo(x, 0);
        g.bezierCurveTo(x + (rng() - 0.5) * 8, 170, x + (rng() - 0.5) * 8, 340, x, 512);
      } else {
        const y = i * span + 8 + rng() * (span - 16);
        g.moveTo(0, y);
        g.bezierCurveTo(170, y + (rng() - 0.5) * 8, 340, y + (rng() - 0.5) * 8, 512, y);
      }
      g.stroke();
    }
    // plank seam
    g.strokeStyle = 'rgba(46,33,29,0.42)';
    g.lineWidth = 3;
    g.beginPath();
    if (vertical) { g.moveTo(i * span, 0); g.lineTo(i * span, 512); }
    else { g.moveTo(0, i * span); g.lineTo(512, i * span); }
    g.stroke();
    // cross joint
    const j = Math.floor(rng() * 380) + 60;
    g.lineWidth = 2.5;
    g.beginPath();
    if (vertical) { g.moveTo(i * span, j); g.lineTo((i + 1) * span, j); }
    else { g.moveTo(j, i * span); g.lineTo(j, (i + 1) * span); }
    g.stroke();
  }
  return cv;
}

function makePlasterCanvas(base = '#f7ebd2', tint = '#eadab9', seed = 23) {
  const cv = makeCanvas(256, 256);
  const g = cv.getContext('2d');
  const rng = makeRng(seed);
  g.fillStyle = base;
  g.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 420; i++) {
    g.fillStyle = i % 2 ? tint : '#ffffff';
    g.globalAlpha = 0.08 + rng() * 0.08;
    const x = rng() * 256, y = rng() * 256, r = 4 + rng() * 16;
    g.beginPath();
    g.arc(x, y, r, 0, Math.PI * 2);
    g.fill();
  }
  g.globalAlpha = 1;
  return cv;
}

function makeChalkboardCanvas() {
  const cv = makeCanvas(512, 256);
  const g = cv.getContext('2d');
  const rng = makeRng(41);
  const gr = g.createLinearGradient(0, 0, 0, 256);
  gr.addColorStop(0, '#275743');
  gr.addColorStop(0.5, '#1f4a38');
  gr.addColorStop(1, '#1c4232');
  g.fillStyle = gr;
  g.fillRect(0, 0, 512, 256);
  // soft chalk smudges
  for (let i = 0; i < 48; i++) {
    g.fillStyle = 'rgba(240,248,244,0.035)';
    g.beginPath();
    g.ellipse(rng() * 512, rng() * 256, 25 + rng() * 55, 8 + rng() * 18, (rng() - 0.5) * 0.4, 0, Math.PI * 2);
    g.fill();
  }
  // faint decorative chalkboard lines
  g.strokeStyle = 'rgba(255,255,255,0.09)';
  g.lineWidth = 2;
  g.strokeRect(18, 18, 476, 220);
  // subtle geometric sketch (no distracting words!)
  g.strokeStyle = 'rgba(255,248,200,0.22)';
  g.lineWidth = 3;
  g.beginPath();
  g.moveTo(76, 178);
  g.lineTo(156, 178);
  g.lineTo(76, 98);
  g.closePath();
  g.stroke();
  g.beginPath();
  g.arc(388, 134, 42, 0, Math.PI * 2);
  g.stroke();
  return cv;
}

function makeTileCanvas(c1 = '#e8dfd1', c2 = '#d7cab6', seed = 55) {
  const cv = makeCanvas(512, 512);
  const g = cv.getContext('2d');
  const rng = makeRng(seed);
  const n = 4, s = 512 / n;
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      g.fillStyle = (x + y) % 2 === 0 ? c1 : c2;
      g.fillRect(x * s, y * s, s, s);
      g.fillStyle = 'rgba(46,33,29,0.04)';
      for (let k = 0; k < 6; k++) {
        g.fillRect(x * s + rng() * (s - 18), y * s + rng() * (s - 18), 8 + rng() * 12, 6 + rng() * 10);
      }
      g.strokeStyle = 'rgba(46,33,29,0.25)';
      g.lineWidth = 4;
      g.strokeRect(x * s, y * s, s, s);
    }
  }
  return cv;
}

function makeGrassCanvas() {
  const cv = makeCanvas(256, 256);
  const g = cv.getContext('2d');
  const rng = makeRng(77);
  g.fillStyle = '#79b856';
  g.fillRect(0, 0, 256, 256);
  for (let i = 0; i < 180; i++) {
    g.fillStyle = i % 2 ? '#68a647' : '#8ec969';
    const x = rng() * 256, y = rng() * 256;
    g.beginPath();
    g.ellipse(x, y, 5 + rng() * 8, 2.5 + rng() * 4, rng() * 3.14, 0, Math.PI * 2);
    g.fill();
  }
  return cv;
}

function makeWaterCanvas() {
  const cv = makeCanvas(512, 256);
  const g = cv.getContext('2d');
  const rng = makeRng(88);
  g.fillStyle = '#3b9cc9';
  g.fillRect(0, 0, 512, 256);
  for (let i = 0; i < 42; i++) {
    g.fillStyle = i % 3 === 0 ? 'rgba(224,247,255,0.55)' : 'rgba(28,110,158,0.35)';
    const x = rng() * 512, y = rng() * 256;
    g.fillRect(x, y, 28 + rng() * 55, 6 + rng() * 5);
  }
  return cv;
}

function makeRugCanvas() {
  const cv = makeCanvas(512, 320);
  const g = cv.getContext('2d');
  g.fillStyle = '#e07a5f';
  g.fillRect(0, 0, 512, 320);
  g.strokeStyle = '#f4f1de';
  g.lineWidth = 14;
  g.strokeRect(20, 20, 472, 280);
  g.strokeStyle = '#f2cc8f';
  g.lineWidth = 8;
  g.strokeRect(42, 42, 428, 236);
  for (let i = 0; i < 5; i++) {
    g.fillStyle = i % 2 ? '#f4f1de' : '#f2cc8f';
    g.beginPath();
    g.arc(96 + i * 80, 160, 22, 0, Math.PI * 2);
    g.fill();
  }
  return cv;
}

function makeVnFlagCanvas() {
  const cv = makeCanvas(256, 170);
  const g = cv.getContext('2d');
  g.fillStyle = '#da251d';
  g.fillRect(0, 0, 256, 170);
  g.fillStyle = '#ffdf00';
  const cx = 128, cy = 86, ro = 48, ri = 19;
  g.beginPath();
  for (let i = 0; i < 10; i++) {
    const a = -Math.PI / 2 + i * Math.PI / 5;
    const r = i % 2 === 0 ? ro : ri;
    const px = cx + Math.cos(a) * r;
    const py = cy + Math.sin(a) * r;
    if (i === 0) g.moveTo(px, py);
    else g.lineTo(px, py);
  }
  g.closePath();
  g.fill();
  return cv;
}

function makeClockCanvas() {
  const cv = makeCanvas(256, 256);
  const g = cv.getContext('2d');
  g.fillStyle = '#f8f6f2';
  g.beginPath();
  g.arc(128, 128, 118, 0, Math.PI * 2);
  g.fill();
  g.strokeStyle = INK_HEX;
  g.lineWidth = 14;
  g.stroke();
  for (let i = 0; i < 12; i++) {
    const a = i * Math.PI / 6;
    g.beginPath();
    g.moveTo(128 + Math.cos(a) * 84, 128 + Math.sin(a) * 84);
    g.lineTo(128 + Math.cos(a) * 102, 128 + Math.sin(a) * 102);
    g.lineWidth = i % 3 === 0 ? 10 : 5;
    g.stroke();
  }
  g.lineCap = 'round';
  g.lineWidth = 12;
  g.beginPath(); g.moveTo(128, 128); g.lineTo(94, 86); g.stroke();
  g.lineWidth = 8;
  g.beginPath(); g.moveTo(128, 128); g.lineTo(176, 84); g.stroke();
  g.fillStyle = '#dc2626';
  g.beginPath(); g.arc(128, 128, 10, 0, Math.PI * 2); g.fill();
  return cv;
}

function makeArenaScreenCanvas() {
  const cv = makeCanvas(512, 256);
  const g = cv.getContext('2d');
  const gr = g.createLinearGradient(0, 0, 512, 256);
  gr.addColorStop(0, '#1e3a8a');
  gr.addColorStop(0.5, '#3b82f6');
  gr.addColorStop(1, '#1d4ed8');
  g.fillStyle = gr;
  g.fillRect(0, 0, 512, 256);
  g.strokeStyle = 'rgba(255,210,58,0.45)';
  g.lineWidth = 4;
  for (let i = -2; i <= 8; i++) {
    g.beginPath();
    g.moveTo(i * 90, 0);
    g.lineTo(i * 90 + 120, 256);
    g.stroke();
  }
  g.strokeStyle = '#ffd23a';
  g.lineWidth = 10;
  g.strokeRect(14, 14, 484, 228);
  // center star emblem
  g.fillStyle = '#ffd23a';
  for (const [sx, sy, rr] of [[96, 128, 22], [416, 128, 22], [256, 78, 16]]) {
    g.beginPath();
    for (let k = 0; k < 8; k++) {
      const a = k * Math.PI / 4;
      const r = k % 2 === 0 ? rr : rr * 0.4;
      const px = sx + Math.cos(a) * r, py = sy + Math.sin(a) * r;
      if (k === 0) g.moveTo(px, py); else g.lineTo(px, py);
    }
    g.closePath();
    g.fill();
  }
  return cv;
}

function makeSkyCanvas(top = '#4f9be8', mid = '#9ed1f7', hor = '#fff3d6') {
  const cv = makeCanvas(64, 512);
  const g = cv.getContext('2d');
  const gr = g.createLinearGradient(0, 0, 0, 512);
  gr.addColorStop(0, top);
  gr.addColorStop(0.55, mid);
  gr.addColorStop(1, hor);
  g.fillStyle = gr;
  g.fillRect(0, 0, 64, 512);
  return cv;
}

function makePainter(THREE) {
  const grad = makeToonGradient(THREE);
  const inkLineMat = new THREE.LineBasicMaterial({ color: INK_HEX });

  const toon = (opts) => new THREE.MeshToonMaterial({ gradientMap: grad, ...opts });

  const addInkedMesh = (parent, geo, mat, x = 0, y = 0, z = 0, opts = {}) => {
    const m = new THREE.Mesh(geo, mat);
    m.position.set(x, y, z);
    m.castShadow = opts.cast ?? true;
    m.receiveShadow = opts.receive ?? true;
    if (opts.rx) m.rotation.x = opts.rx;
    if (opts.ry) m.rotation.y = opts.ry;
    if (opts.rz) m.rotation.z = opts.rz;
    if (opts.ink !== false) {
      const edges = new THREE.EdgesGeometry(geo, opts.edgeAngle ?? 24);
      const lines = new THREE.LineSegments(edges, inkLineMat);
      m.add(lines);
    }
    parent.add(m);
    return m;
  };

  const addInkedBox = (parent, w, h, d, mat, x = 0, y = 0, z = 0, opts = {}) =>
    addInkedMesh(parent, new THREE.BoxGeometry(w, h, d), mat, x, y, z, opts);

  const addDesk = (parent, x, z, w, h, d, topMat, legMat) => {
    const g = new THREE.Group();
    g.position.set(x, 0, z);
    addInkedBox(g, w, 0.08, d, topMat, 0, h - 0.04, 0);
    // modest front apron panel
    addInkedBox(g, w - 0.14, h * 0.52, 0.05, legMat, 0, h - 0.08 - h * 0.26, d / 2 - 0.06);
    const lx = w / 2 - 0.07, lz = d / 2 - 0.07;
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        addInkedBox(g, 0.07, h - 0.08, 0.07, legMat, sx * lx, (h - 0.08) / 2, sz * lz);
      }
    }
    parent.add(g);
    return g;
  };

  const addTree = (parent, x, z, scale = 1, leafHex = '#4f9d4a') => {
    const g = new THREE.Group();
    g.position.set(x, 0, z);
    g.scale.setScalar(scale);
    addInkedMesh(g, new THREE.CylinderGeometry(0.14, 0.2, 1.5, 8), toon({ color: '#7a5234' }), 0, 0.75, 0, { edgeAngle: 35 });
    addInkedMesh(g, new THREE.DodecahedronGeometry(0.88, 1), toon({ color: leafHex }), 0, 1.95, 0, { edgeAngle: 32 });
    addInkedMesh(g, new THREE.DodecahedronGeometry(0.62, 1), toon({ color: '#69b85f' }), 0.42, 2.38, 0.18, { edgeAngle: 32 });
    parent.add(g);
    return g;
  };

  const addCloud = (parent, x, y, z, scale = 1) => {
    const g = new THREE.Group();
    g.position.set(x, y, z);
    g.userData.baseX = x;
    g.userData.baseY = y;
    g.scale.setScalar(scale);
    const mat = toon({ color: '#ffffff' });
    addInkedMesh(g, new THREE.SphereGeometry(0.55, 10, 8), mat, 0, 0, 0, { cast: false, ink: false });
    addInkedMesh(g, new THREE.SphereGeometry(0.42, 10, 8), mat, -0.52, -0.1, 0, { cast: false, ink: false });
    addInkedMesh(g, new THREE.SphereGeometry(0.46, 10, 8), mat, 0.54, -0.06, 0, { cast: false, ink: false });
    parent.add(g);
    return g;
  };

  const addBookStack = (parent, x, y, z) => {
    const cols = ['#ef4444', '#3b82f6', '#facc15', '#10b981'];
    let curY = y;
    cols.forEach((hex, idx) => {
      const h = 0.065;
      addInkedBox(parent, 0.34 - idx * 0.02, h, 0.24, toon({ color: hex }), x + (idx % 2 ? 0.015 : -0.01), curY + h / 2, z, { ry: idx * 0.12 - 0.12 });
      curY += h;
    });
  };

  const addScale = (parent, x, y, z) => {
    const g = new THREE.Group();
    g.position.set(x, y, z);
    const brass = toon({ color: '#d9a441' });
    const wood = toon({ color: '#6b4226' });
    addInkedBox(g, 0.36, 0.04, 0.18, wood, 0, 0.02, 0);
    addInkedMesh(g, new THREE.CylinderGeometry(0.022, 0.028, 0.42, 8), brass, 0, 0.25, 0, { edgeAngle: 35 });
    addInkedBox(g, 0.52, 0.025, 0.025, brass, 0, 0.44, 0);
    for (const s of [-1, 1]) {
      addInkedMesh(g, new THREE.CylinderGeometry(0.008, 0.008, 0.18, 6), brass, s * 0.24, 0.35, 0, { ink: false });
      addInkedMesh(g, new THREE.CylinderGeometry(0.095, 0.075, 0.025, 12), brass, s * 0.24, 0.26, 0, { edgeAngle: 35 });
    }
    parent.add(g);
    return g;
  };

  const addPottedPlant = (parent, x, z, s = 1) => {
    const g = new THREE.Group();
    g.position.set(x, 0, z);
    g.scale.setScalar(s);
    addInkedMesh(g, new THREE.CylinderGeometry(0.24, 0.17, 0.38, 10), toon({ color: '#c25938' }), 0, 0.19, 0, { edgeAngle: 30 });
    for (let i = 0; i < 4; i++) {
      const a = i * Math.PI / 2 + 0.3;
      addInkedMesh(g, new THREE.ConeGeometry(0.14, 0.52, 6), toon({ color: i % 2 ? '#3d8b40' : '#58a84e' }), Math.cos(a) * 0.09, 0.56, Math.sin(a) * 0.09, { rx: Math.sin(a) * 0.35, rz: -Math.cos(a) * 0.35, edgeAngle: 30 });
    }
    parent.add(g);
    return g;
  };

  return { grad, inkLineMat, toon, addInkedMesh, addInkedBox, addDesk, addTree, addCloud, addBookStack, addScale, addPottedPlant };
}

const MOOD_PRESETS = {
  day: { hemiSky: '#d4e8ff', hemiGnd: '#8c8068', hemiI: 1.05, sunCol: '#fff6e0', sunI: 1.55, fogCol: '#d5ebff', fogNear: 12, fogFar: 36, bgHex: '#92c9f7' },
  warm: { hemiSky: '#fff0d1', hemiGnd: '#8f6c50', hemiI: 1.12, sunCol: '#ffdca8', sunI: 1.48, fogCol: '#fae5c4', fogNear: 14, fogFar: 36, bgHex: '#f5dfc0' },
  dramatic: { hemiSky: '#c7d2fe', hemiGnd: '#3f3854', hemiI: 0.92, sunCol: '#ffe8a8', sunI: 1.75, fogCol: '#242f59', fogNear: 11, fogFar: 32, bgHex: '#1b264f' },
};

function setupLighting(THREE, scene, moodName) {
  const m = MOOD_PRESETS[moodName] || MOOD_PRESETS.warm;
  const hemi = new THREE.HemisphereLight(m.hemiSky, m.hemiGnd, m.hemiI);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(m.sunCol, m.sunI);
  sun.position.set(-4.5, 7.2, 5.2);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.camera.left = -5.8;
  sun.shadow.camera.right = 5.8;
  sun.shadow.camera.top = 5.8;
  sun.shadow.camera.bottom = -5.8;
  sun.shadow.camera.near = 1.0;
  sun.shadow.camera.far = 22.0;
  sun.shadow.bias = -0.0008;
  scene.add(sun);
  scene.fog = new THREE.Fog(m.fogCol, m.fogNear, m.fogFar);
  scene.background = new THREE.Color(m.bgHex);
  return { hemi, sun, baseMood: moodName };
}

function buildLopHoc(THREE, root, P) {
  const floorTex = texFromCanvas(THREE, makeWoodPlankCanvas('#c8935d', '#a26e3c', '#dfa971', 12), 4, 4);
  const wallTex = texFromCanvas(THREE, makePlasterCanvas('#fbf0d6', '#eedcb6', 24), 2, 1);
  const woodDark = P.toon({ color: '#8f5a30' });
  const deskTop = P.toon({ color: '#c48342' });
  const deskLeg = P.toon({ color: '#7a4923' });

  // Floor extends well past camera bounds
  P.addInkedMesh(root, new THREE.PlaneGeometry(12, 13), P.toon({ map: floorTex }), 0, 0, 1.5, { rx: -Math.PI / 2, cast: false, ink: false });
  // Back wall + left/right walls + subtle wainscoting
  P.addInkedBox(root, 11.2, 5.2, 0.2, P.toon({ map: wallTex }), 0, 2.6, -3.7, { cast: false });
  P.addInkedBox(root, 11.2, 1.12, 0.24, woodDark, 0, 0.56, -3.65, { cast: false });
  P.addInkedBox(root, 0.2, 5.2, 13.0, P.toon({ map: wallTex }), -4.8, 2.6, 1.8, { cast: false });
  P.addInkedBox(root, 0.24, 1.12, 13.0, woodDark, -4.75, 0.56, 1.8, { cast: false });
  P.addInkedBox(root, 0.2, 5.2, 13.0, P.toon({ map: wallTex }), 4.8, 2.6, 1.8, { cast: false });
  P.addInkedBox(root, 0.24, 1.12, 13.0, woodDark, 4.75, 0.56, 1.8, { cast: false });
  // Ceiling
  P.addInkedMesh(root, new THREE.PlaneGeometry(12, 13), P.toon({ color: '#fff8ea' }), 0, 5.1, 1.5, { rx: Math.PI / 2, cast: false, receive: false, ink: false });

  // Green framed chalkboard
  const cbTex = texFromCanvas(THREE, makeChalkboardCanvas(), 1, 1);
  P.addInkedBox(root, 4.5, 1.95, 0.08, P.toon({ color: '#6b4226' }), 0, 2.15, -3.55, { cast: false });
  P.addInkedMesh(root, new THREE.PlaneGeometry(4.2, 1.65), P.toon({ map: cbTex }), 0, 2.15, -3.5, { cast: false, receive: false, ink: false });
  // Chalk tray + chalk sticks + eraser
  P.addInkedBox(root, 4.35, 0.08, 0.18, P.toon({ color: '#6b4226' }), 0, 1.21, -3.44, { cast: false });
  P.addInkedBox(root, 0.18, 0.06, 0.08, P.toon({ color: '#f59e0b' }), -0.8, 1.28, -3.42, { cast: false });
  P.addInkedBox(root, 0.12, 0.03, 0.03, P.toon({ color: '#ffffff' }), 0.65, 1.26, -3.42, { cast: false, ink: false });

  // Flag & clock above chalkboard
  const flagTex = texFromCanvas(THREE, makeVnFlagCanvas(), 1, 1);
  P.addInkedBox(root, 1.02, 0.72, 0.05, P.toon({ color: '#6b4226' }), 0, 3.68, -3.54, { cast: false });
  P.addInkedMesh(root, new THREE.PlaneGeometry(0.92, 0.62), P.toon({ map: flagTex }), 0, 3.68, -3.5, { cast: false, receive: false, ink: false });
  const clockTex = texFromCanvas(THREE, makeClockCanvas(), 1, 1);
  P.addInkedMesh(root, new THREE.CircleGeometry(0.32, 20), P.toon({ map: clockTex }), 2.35, 3.62, -3.53, { cast: false, receive: false, ink: false });

  // Sunlit window on left wall + sunbeams
  const skyTex = texFromCanvas(THREE, makeSkyCanvas('#6cb4f7', '#b7e2ff', '#fff7d4'), 1, 1);
  P.addInkedBox(root, 0.08, 2.2, 2.6, P.toon({ color: '#8f5a30' }), -4.64, 2.5, -0.9, { cast: false });
  P.addInkedMesh(root, new THREE.PlaneGeometry(2.3, 1.9), P.toon({ map: skyTex }), -4.58, 2.5, -0.9, { ry: Math.PI / 2, cast: false, receive: false, ink: false });
  // window mullions
  P.addInkedBox(root, 0.09, 2.0, 0.07, P.toon({ color: '#6b4226' }), -4.56, 2.5, -0.9, { cast: false });
  P.addInkedBox(root, 0.09, 0.07, 2.4, P.toon({ color: '#6b4226' }), -4.56, 2.5, -0.9, { cast: false });

  const sunbeams = [];
  const beamMat = new THREE.MeshBasicMaterial({ color: '#fff3be', transparent: true, opacity: 0.14, side: THREE.DoubleSide, depthWrite: false });
  for (let i = 0; i < 2; i++) {
    const bm = new THREE.Mesh(new THREE.PlaneGeometry(1.4, 5.2), beamMat.clone());
    bm.position.set(-2.3 + i * 1.15, 1.8, -0.6 - i * 0.85);
    bm.rotation.set(0.18, 0.25, -0.58);
    root.add(bm);
    sunbeams.push(bm);
  }

  // Teacher's desk behind actor zone (front edge z = -1.175, actor zone starts at z = -0.2)
  P.addDesk(root, 0, -1.55, 1.9, 0.82, 0.75, deskTop, deskLeg);
  P.addBookStack(root, -0.62, 0.82, -1.58);
  P.addScale(root, 0.36, 0.82, -1.52);

  // Side potted plant + wall bookshelf far right
  P.addPottedPlant(root, 3.6, -2.5, 1.2);
  P.addPottedPlant(root, -3.5, -2.5, 1.1);

  // Student desks cleanly outside actor lane (|x| >= 2.6)
  for (const sx of [-1, 1]) {
    for (const sz of [0.65, 2.35]) {
      P.addDesk(root, sx * 3.15, sz, 1.05, 0.68, 0.62, P.toon({ color: '#d49a5a' }), P.toon({ color: '#475569' }));
    }
  }
  return { sunbeams, clouds: [], waterTex: null, spotlights: [] };
}

function buildSanTruong(THREE, root, P) {
  const tileTex = texFromCanvas(THREE, makeTileCanvas('#e7dfcf', '#d5c8b2', 52), 8, 8);
  const skyTex = texFromCanvas(THREE, makeSkyCanvas('#4d9ef0', '#99d1ff', '#fffae3'), 1, 1);
  P.addInkedMesh(root, new THREE.PlaneGeometry(34, 24), P.toon({ map: tileTex }), 0, 0, -2, { rx: -Math.PI / 2, cast: false, ink: false });
  // Asphalt strip far behind
  P.addInkedMesh(root, new THREE.PlaneGeometry(34, 3.2), P.toon({ color: '#64748b' }), 0, 0.01, -4.6, { rx: -Math.PI / 2, cast: false, ink: false });
  // Grass strip
  P.addInkedMesh(root, new THREE.PlaneGeometry(34, 8), P.toon({ map: texFromCanvas(THREE, makeGrassCanvas(), 8, 2) }), 0, 0.005, -9.8, { rx: -Math.PI / 2, cast: false, ink: false });
  // Sky backdrop wall
  P.addInkedMesh(root, new THREE.PlaneGeometry(46, 22), new THREE.MeshBasicMaterial({ map: skyTex }), 0, 8.5, -16, { cast: false, receive: false, ink: false });

  // Pastel school buildings / houses at z = -8.2
  const houses = [
    [-7.8, 3.8, 3.6, '#fde68a', '#c2410c'],
    [-3.6, 4.2, 4.4, '#bae6fd', '#b91c1c'],
    [0.9, 3.9, 3.8, '#bbf7d0', '#c2410c'],
    [5.2, 4.1, 4.2, '#fbcfe8', '#9f1239'],
    [9.4, 3.8, 3.6, '#fed7aa', '#b45309'],
  ];
  houses.forEach(([x, w, h, wallHex, roofHex]) => {
    P.addInkedBox(root, w, h, 2.8, P.toon({ color: wallHex }), x, h / 2, -8.4, { cast: false });
    P.addInkedMesh(root, new THREE.ConeGeometry(w * 0.78, 1.45, 4), P.toon({ color: roofHex }), x, h + 0.72, -8.4, { ry: Math.PI / 4, cast: false });
    for (const wx of [-w * 0.25, w * 0.25]) {
      P.addInkedBox(root, 0.75, 0.85, 0.08, P.toon({ color: '#fef9c3' }), x + wx, h * 0.62, -6.98, { cast: false });
    }
    P.addInkedBox(root, 0.9, 1.55, 0.08, P.toon({ color: '#78350f' }), x, 0.78, -6.98, { cast: false });
  });

  // Park bench centered behind actor lane
  P.addInkedBox(root, 2.1, 0.1, 0.55, P.toon({ color: '#b46f38' }), 0, 0.48, -1.9);
  P.addInkedBox(root, 2.1, 0.45, 0.08, P.toon({ color: '#b46f38' }), 0, 0.82, -2.14);
  for (const sx of [-0.85, 0.85]) {
    P.addInkedBox(root, 0.1, 0.48, 0.5, P.toon({ color: '#334155' }), sx, 0.24, -1.9);
  }
  // Flanking trees & lamps
  P.addTree(root, -3.5, -2.6, 1.25, '#4f9d4a');
  P.addTree(root, 3.6, -2.5, 1.32, '#3d8b40');
  for (const lx of [-2.9, 2.9]) {
    P.addInkedMesh(root, new THREE.CylinderGeometry(0.06, 0.08, 3.4, 8), P.toon({ color: '#334155' }), lx, 1.7, -3.4, { edgeAngle: 40 });
    P.addInkedMesh(root, new THREE.SphereGeometry(0.24, 10, 8), new THREE.MeshBasicMaterial({ color: '#fef9c3' }), lx, 3.48, -3.4, { cast: false, ink: false });
  }
  const clouds = [
    P.addCloud(root, -4.5, 6.2, -13, 1.35),
    P.addCloud(root, 1.8, 7.0, -14, 1.55),
    P.addCloud(root, 6.6, 5.8, -12.5, 1.15),
  ];
  return { sunbeams: [], clouds, waterTex: null, spotlights: [] };
}

function buildPhongNha(THREE, root, P) {
  const floorTex = texFromCanvas(THREE, makeWoodPlankCanvas('#d29f66', '#b07b42', '#e4b882', 64), 4, 4);
  const wallTex = texFromCanvas(THREE, makePlasterCanvas('#f5ece0', '#e6d8c5', 31), 2, 1);
  const rugTex = texFromCanvas(THREE, makeRugCanvas(), 1, 1);

  P.addInkedMesh(root, new THREE.PlaneGeometry(11, 12), P.toon({ map: floorTex }), 0, 0, 1.4, { rx: -Math.PI / 2, cast: false, ink: false });
  // Woven rug cleanly under actor zone
  P.addInkedMesh(root, new THREE.PlaneGeometry(3.8, 2.3), P.toon({ map: rugTex }), 0, 0.008, 0.45, { rx: -Math.PI / 2, cast: false, ink: false });

  P.addInkedBox(root, 10.6, 5.0, 0.2, P.toon({ map: wallTex }), 0, 2.5, -3.5, { cast: false });
  P.addInkedBox(root, 0.2, 5.0, 12.0, P.toon({ map: wallTex }), -4.6, 2.5, 1.4, { cast: false });
  P.addInkedBox(root, 0.2, 5.0, 12.0, P.toon({ map: wallTex }), 4.6, 2.5, 1.4, { cast: false });
  P.addInkedMesh(root, new THREE.PlaneGeometry(11, 12), P.toon({ color: '#fffaf2' }), 0, 4.9, 1.4, { rx: Math.PI / 2, cast: false, receive: false, ink: false });
  // Baseboards
  P.addInkedBox(root, 10.4, 0.18, 0.24, P.toon({ color: '#7a4923' }), 0, 0.09, -3.45, { cast: false });

  // Tall bookshelves flanking back wall
  const shelfCols = ['#ef4444', '#f59e0b', '#3b82f6', '#10b981', '#8b5cf6'];
  for (const bx of [-2.75, 2.75]) {
    P.addInkedBox(root, 1.35, 2.8, 0.46, P.toon({ color: '#7a4923' }), bx, 1.4, -3.1, { cast: false });
    for (let r = 0; r < 4; r++) {
      const sy = 0.48 + r * 0.62;
      P.addInkedBox(root, 1.22, 0.06, 0.48, P.toon({ color: '#5c361a' }), bx, sy, -3.08, { cast: false });
      for (let b = 0; b < 5; b++) {
        const bh = 0.28 + ((r + b) % 3) * 0.07;
        P.addInkedBox(root, 0.14, bh, 0.26, P.toon({ color: shelfCols[(r + b) % shelfCols.length] }), bx - 0.42 + b * 0.21, sy + 0.03 + bh / 2, -3.02, { cast: false });
      }
    }
  }

  // Study desk & warm lamp centered far back
  P.addDesk(root, 0, -2.2, 1.85, 0.80, 0.72, P.toon({ color: '#c48342' }), P.toon({ color: '#6b4226' }));
  P.addBookStack(root, -0.5, 0.80, -2.22);
  P.addInkedMesh(root, new THREE.CylinderGeometry(0.04, 0.12, 0.36, 8), P.toon({ color: '#334155' }), 0.56, 0.98, -2.2, { edgeAngle: 35 });
  P.addInkedMesh(root, new THREE.ConeGeometry(0.22, 0.24, 12), new THREE.MeshBasicMaterial({ color: '#fef08a' }), 0.56, 1.22, -2.2, { ink: false });

  // Framed window above study desk
  const skyTex = texFromCanvas(THREE, makeSkyCanvas('#69b3f5', '#bde4ff', '#fff7d4'), 1, 1);
  P.addInkedBox(root, 2.25, 1.75, 0.08, P.toon({ color: '#7a4923' }), 0, 2.75, -3.38, { cast: false });
  P.addInkedMesh(root, new THREE.PlaneGeometry(2.0, 1.5), P.toon({ map: skyTex }), 0, 2.75, -3.32, { cast: false, receive: false, ink: false });
  P.addInkedBox(root, 0.07, 1.55, 0.09, P.toon({ color: '#7a4923' }), 0, 2.75, -3.31, { cast: false });
  P.addInkedBox(root, 2.05, 0.07, 0.09, P.toon({ color: '#7a4923' }), 0, 2.75, -3.31, { cast: false });

  return { sunbeams: [], clouds: [], waterTex: null, spotlights: [] };
}

function buildDauTruong(THREE, root, P) {
  // Glossy dark-navy & gold arena stage floor
  P.addInkedMesh(root, new THREE.PlaneGeometry(16, 16), P.toon({ color: '#162044' }), 0, 0, 1.0, { rx: -Math.PI / 2, cast: false, ink: false });
  P.addInkedMesh(root, new THREE.CylinderGeometry(3.0, 3.25, 0.04, 32), P.toon({ color: '#243a7a' }), 0, 0.02, 0.1, { cast: false, edgeAngle: 40 });
  P.addInkedMesh(root, new THREE.RingGeometry(2.75, 2.95, 36), new THREE.MeshBasicMaterial({ color: '#ffd23a', side: THREE.DoubleSide }), 0, 0.045, 0.1, { rx: -Math.PI / 2, cast: false, ink: false });

  // Central quiz backdrop screen
  const scrTex = texFromCanvas(THREE, makeArenaScreenCanvas(), 1, 1);
  P.addInkedBox(root, 5.4, 3.0, 0.22, P.toon({ color: '#f59e0b' }), 0, 2.15, -3.55, { cast: false });
  P.addInkedMesh(root, new THREE.PlaneGeometry(5.0, 2.6), new THREE.MeshBasicMaterial({ map: scrTex }), 0, 2.15, -3.42, { cast: false, receive: false, ink: false });

  // Side pillars cleanly outside actor lane
  for (const sx of [-1, 1]) {
    P.addInkedBox(root, 0.72, 4.6, 0.72, P.toon({ color: '#1e3a8a' }), sx * 3.1, 2.3, -2.1, { cast: false });
    P.addInkedBox(root, 0.86, 0.18, 0.86, P.toon({ color: '#ffd23a' }), sx * 3.1, 0.09, -2.1, { cast: false });
    P.addInkedBox(root, 0.86, 0.18, 0.86, P.toon({ color: '#ffd23a' }), sx * 3.1, 4.55, -2.1, { cast: false });
  }

  // Translucent angled ceiling spotlight cones
  const spotlights = [];
  for (let i = -1; i <= 1; i++) {
    const sm = new THREE.MeshBasicMaterial({ color: i === 0 ? '#fff4b8' : '#93c5fd', transparent: true, opacity: 0.12, side: THREE.DoubleSide, depthWrite: false });
    const cone = new THREE.Mesh(new THREE.ConeGeometry(1.55, 6.2, 16, 1, true), sm);
    cone.position.set(i * 1.45, 2.9, -0.4);
    cone.rotation.z = i * 0.22;
    root.add(cone);
    spotlights.push(cone);
  }
  return { sunbeams: [], clouds: [], waterTex: null, spotlights };
}

function buildCongVien(THREE, root, P) {
  const plankTex = texFromCanvas(THREE, makeWoodPlankCanvas('#b87f49', '#8e5d31', '#cfa06b', 91, true), 5, 2);
  const waterTex = texFromCanvas(THREE, makeWaterCanvas(), 6, 3);
  const skyTex = texFromCanvas(THREE, makeSkyCanvas('#4d9ef0', '#9ad4ff', '#fff7d4'), 1, 1);

  // Wooden bridge boardwalk deck
  P.addInkedMesh(root, new THREE.PlaneGeometry(16, 6.2), P.toon({ map: plankTex }), 0, 0, 0.9, { rx: -Math.PI / 2, cast: false, ink: false });
  // Wooden railing behind actor lane
  P.addInkedBox(root, 16, 0.12, 0.16, P.toon({ color: '#7a4923' }), 0, 1.05, -2.05, { cast: false });
  P.addInkedBox(root, 16, 0.08, 0.12, P.toon({ color: '#7a4923' }), 0, 0.56, -2.05, { cast: false });
  for (let x = -7; x <= 7; x += 2.0) {
    P.addInkedBox(root, 0.16, 1.15, 0.16, P.toon({ color: '#6b4226' }), x, 0.575, -2.05, { cast: false });
  }
  // Shimmering river below & behind
  P.addInkedMesh(root, new THREE.PlaneGeometry(42, 16), P.toon({ map: waterTex }), 0, -0.75, -10.2, { rx: -Math.PI / 2, cast: false, ink: false });
  // Rolling green hills far away
  const hillMat = P.toon({ color: '#6eb44f' });
  P.addInkedMesh(root, new THREE.SphereGeometry(6.8, 16, 12), hillMat, -7.5, -2.6, -15.5, { cast: false, ink: false });
  P.addInkedMesh(root, new THREE.SphereGeometry(8.2, 16, 12), P.toon({ color: '#5ca342' }), 5.2, -3.2, -16.8, { cast: false, ink: false });
  P.addInkedMesh(root, new THREE.PlaneGeometry(46, 22), new THREE.MeshBasicMaterial({ map: skyTex }), 0, 8.5, -21, { cast: false, receive: false, ink: false });

  P.addTree(root, -4.4, -4.6, 1.4, '#4f9d4a');
  P.addTree(root, 4.6, -4.8, 1.35, '#3d8b40');
  const clouds = [
    P.addCloud(root, -5.2, 6.4, -18, 1.4),
    P.addCloud(root, 1.2, 7.2, -18.5, 1.6),
    P.addCloud(root, 6.5, 6.1, -17.5, 1.2),
  ];
  return { sunbeams: [], clouds, waterTex, spotlights: [] };
}

function buildLaiMuse(THREE, root, P, backdropTex) {
  const floorTex = texFromCanvas(THREE, makeWoodPlankCanvas('#c99d6b', '#a87d4e', '#ddb585', 105), 5, 4);
  P.addInkedMesh(root, new THREE.PlaneGeometry(16, 12), P.toon({ map: floorTex }), 0, 0, 1.0, { rx: -Math.PI / 2, cast: false, ink: false });

  // Blurred Muse backdrop plane placed far back with generous bleed for camera pans
  if (backdropTex) {
    backdropTex.colorSpace = THREE.SRGBColorSpace;
    const mat = new THREE.MeshBasicMaterial({ map: backdropTex });
    const bg = new THREE.Mesh(new THREE.PlaneGeometry(24, 15.5), mat);
    bg.position.set(0, 4.8, -6.5);
    root.add(bg);
  } else {
    const skyTex = texFromCanvas(THREE, makeSkyCanvas('#ffe6b8', '#ffd394', '#fff5de'), 1, 1);
    const bg = new THREE.Mesh(new THREE.PlaneGeometry(24, 15.5), new THREE.MeshBasicMaterial({ map: skyTex }));
    bg.position.set(0, 4.8, -6.5);
    root.add(bg);
  }

  // Subtle flanking 3D potted plants far from actor lane for parallax depth
  P.addPottedPlant(root, -3.25, -1.9, 1.3);
  P.addPottedPlant(root, 3.25, -1.9, 1.3);
  return { sunbeams: [], clouds: [], waterTex: null, spotlights: [] };
}

export function buildWorld(THREE, scene, worldId, backdropTex = null) {
  const id = WORLD_META[worldId] ? worldId : 'lop_hoc';
  const P = makePainter(THREE);
  const root = new THREE.Group();
  scene.add(root);

  const lighting = setupLighting(THREE, scene, WORLD_META[id].defaultMood);
  let anim = { sunbeams: [], clouds: [], waterTex: null, spotlights: [] };
  if (id === 'lop_hoc') anim = buildLopHoc(THREE, root, P);
  else if (id === 'san_truong') anim = buildSanTruong(THREE, root, P);
  else if (id === 'phong_nha') anim = buildPhongNha(THREE, root, P);
  else if (id === 'dau_truong') anim = buildDauTruong(THREE, root, P);
  else if (id === 'cong_vien') anim = buildCongVien(THREE, root, P);
  else anim = buildLaiMuse(THREE, root, P, backdropTex);

  return { id, root, lighting, anim, THREE };
}

export function updateWorld(worldHandle, tSec, mood = null) {
  if (!worldHandle) return;
  const { lighting, anim } = worldHandle;
  const targetMood = mood && MOOD_PRESETS[mood] ? mood : lighting.baseMood;
  const m = MOOD_PRESETS[targetMood] || MOOD_PRESETS.warm;
  lighting.hemi.color.set(m.hemiSky);
  lighting.hemi.groundColor.set(m.hemiGnd);
  lighting.hemi.intensity = m.hemiI;
  lighting.sun.color.set(m.sunCol);
  lighting.sun.intensity = m.sunI;

  anim.clouds.forEach((cl, i) => {
    cl.position.x = (cl.userData.baseX ?? cl.position.x) + Math.sin(tSec * 0.28 + i * 2.1) * 0.6;
    cl.position.y = (cl.userData.baseY ?? cl.position.y) + Math.cos(tSec * 0.42 + i) * 0.14;
  });
  anim.sunbeams.forEach((bm, i) => {
    bm.material.opacity = 0.11 + 0.05 * Math.sin(tSec * 1.1 + i * 1.7);
  });
  anim.spotlights.forEach((sp, i) => {
    sp.rotation.z = (i - 1) * 0.22 + 0.06 * Math.sin(tSec * 1.6 + i * 1.9);
    sp.material.opacity = 0.10 + 0.04 * Math.sin(tSec * 2.2 + i);
  });
  if (anim.waterTex) {
    anim.waterTex.offset.x = (tSec * 0.045) % 1;
  }
}
