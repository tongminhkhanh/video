// Vietnamese school & storytelling extensions for bean.js (adapted from bean-toon-shorts-kit MIT)
OUTFIT.dong_phuc_hs = (g, b, o) => {
  const shirt = o.top ?? '#ffffff';
  const pants = o.pants ?? '#1f3a6d';
  g.fillStyle = shirt;
  g.fillRect(b.x0 - 20, b.y0 - 20, b.w + 40, b.h + 40);
  // Quần/váy xanh tím than phía dưới
  g.fillStyle = pants;
  g.fillRect(b.x0 - 20, b.y0 + 126, b.w + 40, b.h);
  line(g, [[b.x0 - 20, b.y0 + 126], [b.x1 + 20, b.y0 + 126]], 3, LINE);
  // Cổ áo sơ mi trắng
  for (const s of [-1, 1]) {
    P(g, [[b.cx, b.y0 + 8], [b.cx + s * 40, b.y0 - 6], [b.cx + s * 28, b.y0 + 26]]);
    fillLine(g, '#f8fafc', 3);
  }
  // Hàng cúc áo
  for (const ky of [78, 102]) ell(g, b.cx, b.y0 + ky, 4, 4, '#64748b', 2);
  // Khăn quàng đỏ Đội viên
  const sc = o.scarf ?? '#dc2626';
  if (o.scarf !== false) {
    P(g, [
      [b.cx - 46, b.y0 + 4],
      [b.cx + 46, b.y0 + 4],
      [b.cx + 18, b.y0 + 42],
      [b.cx, b.y0 + 54],
      [b.cx - 18, b.y0 + 42],
    ]);
    fillLine(g, sc, 3.2, LINE);
    // Hai vạt khăn rủ xuống
    P(g, [[b.cx - 10, b.y0 + 46], [b.cx - 26, b.y0 + 96], [b.cx - 8, b.y0 + 88], [b.cx, b.y0 + 50]]);
    fillLine(g, mulc(sc, 0.92), 3, LINE);
    P(g, [[b.cx + 10, b.y0 + 46], [b.cx + 26, b.y0 + 100], [b.cx + 8, b.y0 + 92], [b.cx, b.y0 + 50]]);
    fillLine(g, mulc(sc, 1.05), 3, LINE);
    ell(g, b.cx, b.y0 + 46, 11, 9, mulc(sc, 0.85), 3);
  }
  // Phù hiệu tên nhỏ bên ngực trái
  P(g, [[b.cx + 18, b.y0 + 62], [b.cx + 44, b.y0 + 62], [b.cx + 44, b.y0 + 76], [b.cx + 18, b.y0 + 76]]);
  fillLine(g, '#fef08a', 2.2, LINE);
};

OUTFIT.ao_dai = (g, b, o) => {
  const c = o.top ?? '#db2777';
  const pants = o.pants ?? '#f8fafc';
  g.fillStyle = pants;
  g.fillRect(b.x0 - 20, b.y0 - 20, b.w + 40, b.h + 40);
  // Tà áo dài
  P(g, [
    [b.x0 - 20, b.y0 - 20],
    [b.x1 + 20, b.y0 - 20],
    [b.x1 + 18, b.y1 + 20],
    [b.cx + 14, b.y1 + 20],
    [b.cx + 8, b.y0 + 126],
    [b.cx - 8, b.y0 + 126],
    [b.cx - 14, b.y1 + 20],
    [b.x0 - 18, b.y1 + 20],
  ]);
  fillLine(g, c, 3.2, LINE);
  // Cổ tàu cao + đường chéo khuy áo
  P(g, [[b.cx - 24, b.y0 - 10], [b.cx + 24, b.y0 - 10], [b.cx + 22, b.y0 + 16], [b.cx - 22, b.y0 + 16]]);
  fillLine(g, mulc(c, 1.08), 3, LINE);
  line(g, [[b.cx + 6, b.y0 + 16], [b.cx + 46, b.y0 + 48], [b.cx + 46, b.y0 + 114]], 2.5, mulc(c, 0.72));
  for (const [bx, by] of [[18, 26], [34, 38], [46, 56]]) ell(g, b.cx + bx, b.y0 + by, 4, 4, '#fde68a', 1.8);
  // Họa tiết hoa sen nhỏ ở giữa ngực
  ell(g, b.cx - 14, b.y0 + 82, 8, 5, '#fef3c7', 1.8, -0.4);
  ell(g, b.cx - 6, b.y0 + 80, 6, 9, '#fef3c7', 1.8, 0);
  ell(g, b.cx + 2, b.y0 + 82, 8, 5, '#fef3c7', 1.8, 0.4);
};

OUTFIT.bo_do_the_thao = (g, b, o) => {
  const c = o.top ?? '#0284c7';
  const stripe = o.trim ?? '#f8fafc';
  g.fillStyle = c;
  g.fillRect(b.x0 - 20, b.y0 - 20, b.w + 40, b.h + 40);
  // Sọc thể thao hai bên hông
  for (const s of [-1, 1]) {
    line(g, [[b.cx + s * 46, b.y0 - 6], [b.cx + s * 52, b.y1 + 20]], 9, stripe);
    line(g, [[b.cx + s * 46, b.y0 - 6], [b.cx + s * 52, b.y1 + 20]], 2.2, mulc(c, 0.65));
  }
  // Khóa kéo giữa & cổ đứng
  line(g, [[b.cx, b.y0 + 6], [b.cx, b.y1 + 10]], 3.5, '#e2e8f0');
  P(g, [[b.cx - 28, b.y0 - 10], [b.cx + 28, b.y0 - 10], [b.cx + 22, b.y0 + 18], [b.cx - 22, b.y0 + 18]]);
  fillLine(g, mulc(c, 0.82), 3, LINE);
  // Logo vạch vàng ngực
  ell(g, b.cx + 26, b.y0 + 54, 11, 11, '#facc15', 2.4);
};

HATS.non_la = (g, cx, cy, o) => {
  const c = o.hatCol ?? '#ebd18a';
  g.save();
  g.translate(cx, cy - 34);
  const cone = [[-136, -34], [0, -148], [136, -34], ...qc([136, -34], [0, -14], [-136, -34])];
  softShade(g, cone, 0, -90, 130, '#f4e0a3', mulc(c, 0.78));
  clip(g, cone, () => {
    for (let k = 1; k <= 5; k++) {
      const y = -148 + k * 21;
      const hw = k * 27;
      line(g, qc([-hw, y], [0, y + 10], [hw, y]), 2.0, mulc(c, 0.68));
    }
    for (let i = -3; i <= 3; i++) line(g, [[0, -148], [i * 38, -22]], 1.4, mulc(c, 0.72));
  });
  inkRing(g, cone, 8.5, 0.25, Math.PI * 0.5, FC);
  // Quai nón lụa đỏ/hồng rủ nhẹ
  line(g, qc([-66, -32], [-58, 12], [-28, 34]), 3.5, o.band ?? '#e11d48');
  line(g, qc([66, -32], [58, 12], [28, 34]), 3.5, o.band ?? '#e11d48');
  g.restore();
};

HATS.mu_luoi_trai = (g, cx, cy, o) => {
  const c = o.hatCol ?? '#2563eb';
  g.save();
  g.translate(cx, cy - 18);
  const dome = [[-82, -56], ...qc([-82, -56], [-84, -148], [0, -148]), ...qc([0, -148], [84, -148], [82, -56])];
  softShade(g, dome, 0, -104, 90, c, mulc(c, 0.68));
  inkRing(g, dome, 9, 0.3, Math.PI * 0.5, FC);
  ell(g, 0, -148, 9, 6, '#facc15', 3);
  ell(g, 0, -96, 18, 18, '#f8fafc', 3);
  const brim = [...qc([-78, -56], [10, -72], [116, -48]), ...qc([116, -48], [26, -32], [-78, -56])];
  softShade(g, brim, 16, -50, 90, mulc(c, 0.88), mulc(c, 0.58));
  inkRing(g, brim, 8, 0.3, Math.PI * 0.5, FC);
  g.restore();
};

PROPS.bang_diem = (g, x, y) => {
  P(g, [[x - 38, y - 48], [x + 38, y - 48], [x + 38, y + 48], [x - 38, y + 48]]);
  fillLine(g, '#fefce8', 4, FC);
  for (let i = 0; i < 4; i++) {
    line(g, [[x - 24, y - 28 + i * 16], [x + 24, y - 28 + i * 16]], 3, '#94a3b8');
  }
  ell(g, x + 8, y - 22, 18, 18, null, 3.5);
  g.save();
  g.fillStyle = '#dc2626';
  g.font = '900 28px sans-serif';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText('10', x + 8, y - 21);
  g.restore();
};

PROPS.sach_vo = (g, x, y) => {
  P(g, [[x - 40, y - 28], [x, y - 20], [x + 40, y - 28], [x + 40, y + 26], [x, y + 34], [x - 40, y + 26]]);
  fillLine(g, '#2563eb', 4, FC);
  P(g, [[x - 34, y - 22], [x, y - 16], [x, y + 28], [x - 34, y + 22]]);
  fillLine(g, '#f8fafc', 2.8, FC);
  P(g, [[x, y - 16], [x + 34, y - 22], [x + 34, y + 22], [x, y + 28]]);
  fillLine(g, '#f8fafc', 2.8, FC);
  for (let i = 0; i < 3; i++) {
    line(g, [[x - 26, y - 6 + i * 10], [x - 8, y - 2 + i * 10]], 2.2, '#64748b');
    line(g, [[x + 8, y - 2 + i * 10], [x + 26, y - 6 + i * 10]], 2.2, '#64748b');
  }
};

PROPS.dien_thoai = (g, x, y) => {
  P(g, sup(x, y, 18, 32, 4, 4));
  fillLine(g, '#0f172a', 4, FC);
  P(g, sup(x, y - 2, 13, 24, 4, 4));
  fillLine(g, '#38bdf8', 0);
  ell(g, x, y + 26, 2.5, 2.5, '#cbd5e1', 0);
};

PROPS.loa_tay = (g, x, y) => {
  g.save();
  g.translate(x, y);
  g.rotate(-0.22);
  P(g, [[0, -10], [52, -32], [52, 26], [0, 8]]);
  fillLine(g, '#f59e0b', 4, FC);
  P(g, [[0, -10], [-14, -8], [-14, 10], [0, 8]]);
  fillLine(g, '#ef4444', 3.5, FC);
  P(g, [[-4, 8], [-10, 34], [2, 34], [8, 8]]);
  fillLine(g, '#334155', 3.5, FC);
  ell(g, 52, -3, 7, 29, '#fde68a', 3.5);
  g.restore();
};
