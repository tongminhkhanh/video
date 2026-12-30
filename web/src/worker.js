// Xưởng Video – Cloudflare Worker.
// Trang web chỉ nhận kịch bản và chuyển lệnh; video được dựng trên GitHub Actions và lưu ở mục Releases.
import PAGE from './page.html';
import KC_PAGE from './ke_chuyen.html';
import PH_PAGE from './phim_hay.html';
import KT_PAGE from './kich_tinh.html';
import AM_PAGE from './anime.html';
import KP_PAGE from './kham_pha.html';
import DV_PAGE from './do_vui.html';
import DT_PAGE from './doi_thoai.html';
import MN_PAGE from './toan_manim.html';
import LT_PAGE from './long_tieng.html';
import DD_PAGE from './dau_dau.html';
import SD_PAGE from './so_do.html';
import TK_PAGE from './tong_ket.html';
import HV_PAGE from './hoc_video.html';
import MC_PAGE from './mat_cat.html';
import SUA_CANH from './sua_canh.html';     // bảng sửa từng cảnh
import CHUNG from './chung.html';           // thanh chuyển phần mềm, lưu vào Ảnh, xem phim trong trang: dùng chung cho mọi trang

const WF = 'render.yml';
const MUSE_WF = 'muse-kho.yml';
const KP_WF = 'kham-pha.yml';         // phim tài liệu / thiên nhiên đa chủ đề bằng Muse + Ken Burns / 2.5D
const DV_WF = 'do-vui.yml';           // video đố vui / trắc nghiệm gắn thitong.io.vn
const DT_WF = 'doi-thoai.yml';        // podcast đối thoại 2 giọng kiểu NotebookLM
const MN_WF = 'toan-manim.yml';       // video hoạt hình Toán học bằng Manim CE
const LT_WF = 'long-tieng.yml';       // lồng tiếng Việt khớp phụ đề .srt
const DD_WF = 'dau-dau.yml';          // hoạt hình nhân vật Đầu Đậu 2.5D trên nền Muse
const SD_WF = 'so-do.yml';            // sơ đồ động & khối tầng Isometric 2.5D
const TK_WF = 'tong-ket.yml';         // video tổng kết Wrapped & xuất CSV hàng loạt
const HV_WF = 'hoc-video.yml';        // phân tích video đối thủ (FB/YT/TikTok/IG) & trích công thức
const MC_WF = 'mat-cat.yml';          // hoạt hình Mặt cắt 2D lai (vector + Muse + 3 tầng)
const KC_WF = 'ke-chuyen.yml';        // phim người que (kênh Chuyện du học)
const PH_WF = 'phim-hay.yml';         // phim hoạt hình 2D, máy dựng ở kho kenhgt247/Phim-hay
const AM_WF = 'anime.yml';            // phim anime vẽ bằng code, máy dựng ở anime/
const KT_WF = 'kich-tinh.yml';        // phim kịch tính (tổng tài, thần y, xuyên không), máy dựng ở tong_tai/
const enc = new TextEncoder();

async function sha256(s) {
  const d = await crypto.subtle.digest('SHA-256', enc.encode(s));
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, '0')).join('');
}
function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), {
    status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', ...extra },
  });
}
const err = (msg, status = 400) => json({ error: msg }, status);
function cookieVal(req, name) {
  const m = (req.headers.get('cookie') || '').match(new RegExp('(?:^|;\\s*)' + name + '=([^;]+)'));
  return m ? m[1] : null;
}
async function authed(req, env) {
  return !!env.APP_PASSWORD && cookieVal(req, 'hdvt') === await sha256(env.APP_PASSWORD + '|hdvetay');
}

function gh(env, path, opt = {}) {
  return fetch(`https://api.github.com/repos/${env.REPO}${path}`, {
    ...opt,
    headers: {
      authorization: `Bearer ${env.GH_TOKEN}`, 'user-agent': 'hdvetay', 'x-github-api-version': '2022-11-28',
      accept: 'application/vnd.github+json', ...(opt.headers || {}),
    },
  });
}
async function ghJson(env, path) {
  const r = await gh(env, path);
  return r.ok ? r.json() : null;
}
function b64utf8(s) {
  const bytes = enc.encode(s); let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}
// AI miễn phí của Cloudflare: thử lần lượt từng mô hình, chỉ nhận câu trả lời đúng dạng
async function goiAI(env, lenh, dung) {
  let loi = '';
  for (const [m, o] of [['@cf/openai/gpt-oss-120b', { input: lenh, reasoning: { effort: 'medium' } }], ['@cf/meta/llama-3.3-70b-instruct-fp8-fast', { messages: [{ role: 'user', content: lenh }], max_tokens: 3000 }]]) {
    try {
      const r = await env.AI.run(m, o);
      const t = String((typeof r === 'string' ? r : typeof r.response === 'string' ? r.response : r.output_text || r.choices?.[0]?.message?.content || (r.output || []).filter(x => x.type === 'message' || !x.type).flatMap(x => x.content || []).map(x => x.text || '').join('\n')) || '').normalize('NFC');
      if (dung(t)) return { t };
      loi = 'AI trả lời sai dạng';
    } catch (e) { loi = String(e && e.message || e).slice(0, 160); }
  }
  return { loi };
}
async function rawFile(env, path) {
  return gh(env, `/contents/${path}`, { headers: { accept: 'application/vnd.github.raw' } });
}

// ---------- Claude viết kịch bản (cần CLAUDE_KEY) ----------
// Claude không nhận yêu cầu từ vài nơi (vd máy chủ Hồng Kông gần Việt Nam) -> gọi qua Durable Object đặt ở Mỹ
export class AiProxy {
  constructor(state, env) { this.env = env; }
  async fetch(req) {
    const { body } = await req.json();
    const r = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST', body,
      headers: { 'content-type': 'application/json', 'x-api-key': this.env.CLAUDE_KEY, 'anthropic-version': '2023-06-01' },
    });
    return new Response(await r.text(), { status: r.status, headers: { 'content-type': 'application/json' } });
  }
}
function claudeFetch(env, body) {
  if (env.AIPROXY) {
    const stub = env.AIPROXY.get(env.AIPROXY.idFromName('ai-wnam'), { locationHint: 'wnam' });
    return stub.fetch('https://proxy/', { method: 'POST', body: JSON.stringify({ body: JSON.stringify(body) }) });
  }
  return fetch('https://api.anthropic.com/v1/messages', {
    method: 'POST', body: JSON.stringify(body),
    headers: { 'content-type': 'application/json', 'x-api-key': env.CLAUDE_KEY, 'anthropic-version': '2023-06-01' },
  });
}
const OFFICIAL = ['roc-taiwan.org', 'studyintaiwan.org', 'edu.tw', 'gov.tw', 'go.kr', 'ac.kr', 'gov.vn', 'mofa.go.kr', 'studyinkorea.go.kr', 'hikorea.go.kr'];
async function claudeWrite(env, system, user) {
  const tool = { type: 'web_search_20250305', name: 'web_search', max_uses: 6 };
  let domains = true;
  const blocks = [];
  const call = async (messages, extra = {}) => {
    for (let k = 0; k < 2; k++) {
      const r = await claudeFetch(env, { model: 'claude-sonnet-5-5', max_tokens: 12000, system, messages,
        tools: [domains ? { ...tool, allowed_domains: OFFICIAL } : tool], ...extra });
      const d = await r.json().catch(() => ({}));
      if (r.ok) return d;
      const msg = (d.error && d.error.message) || ('Claude lỗi ' + r.status);
      if (r.status === 400 && domains && /domain/i.test(msg)) { domains = false; continue; }
      if (/credit|balance/i.test(msg)) throw new Error('Tài khoản Claude API đã hết tiền nạp (Claude Console → Billing).');
      if (/web search/i.test(msg)) throw new Error('Cần bật Web search trong Claude Console → Settings.');
      throw new Error(msg);
    }
    throw new Error('Claude từ chối danh sách trang chính thức');
  };
  for (let step = 0; step < 5; step++) {
    const msgs = blocks.length ? [{ role: 'user', content: user }, { role: 'assistant', content: blocks }] : [{ role: 'user', content: user }];
    const d = await call(msgs);
    blocks.push(...(d.content || []));
    if (d.stop_reason !== 'pause_turn') break;
  }
  const textOf = () => blocks.filter(b => b.type === 'text').map(b => b.text).join('');
  if (!/```/.test(textOf())) {
    const d = await call([{ role: 'user', content: user }, { role: 'assistant', content: blocks },
      { role: 'user', content: 'Bạn đã tra đủ. Viết NGAY kịch bản trong một khối ``` theo đúng định dạng, không tìm thêm.' }], { tool_choice: { type: 'none' } });
    blocks.push(...(d.content || []));
  }
  const text = textOf();
  const m = text.match(/```[a-z]*\n?([\s\S]*?)```/);
  const script = (m ? m[1] : text).trim();
  const sources = [];
  for (const b of blocks) if (b.type === 'text') for (const c of (b.citations || [])) if (c.url && !sources.includes(c.url)) sources.push(c.url);
  return { script, sources };
}

// ---------- danh sách video: chỉ hiện video làm trong 2 ngày gần đây, video cũ tự ẩn (không xoá). Thêm ?het=1 để xem hết. ----------
// Dùng published_at (lúc dựng xong). created_at của GitHub là ngày của bản mã nguồn, không phải ngày làm video.
const GIU_NGAY = 2;
async function dsPhim(env, url, dau, mon) {
  const het = url.searchParams.get('het') === '1', han = Date.now() - GIU_NGAY * 864e5, items = []; let an = 0;
  for (let trang = 1; trang <= (het ? 5 : 1); trang++) {
    const rels = await ghJson(env, `/releases?per_page=100&page=${trang}`) || [];
    for (const r of rels) {
      if (!r.tag_name.startsWith(dau)) continue;
      let info = {}; try { info = JSON.parse(r.body || '{}'); } catch (e) { /* bỏ qua */ }
      if (!info.ok) continue;
      const at = r.published_at || r.created_at;
      if (!het && Date.parse(at) < han) { an++; continue; }
      items.push({ id: r.tag_name.slice(dau.length), title: info.title, seconds: info.seconds, at, script: info.script || '', ...mon(info) });
    }
    if (rels.length < 100) break;
  }
  items.sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
  return { items, an };
}

// ---------- chép lời video (TikTok / Facebook / YouTube) qua Supadata (cần SUPADATA_KEY) ----------
// Video dài: Supadata trả mã việc, trang web tự hỏi lại vài giây một lần nên không bị giới hạn thời gian chờ của máy chủ.
const supadata = (env, path) => fetch('https://api.supadata.ai/v1/transcript' + path, { headers: { 'x-api-key': env.SUPADATA_KEY } });
function loiSupadata(ma, d) {
  if (ma === 404) return 'Không tìm thấy video (riêng tư hoặc đã xoá).';
  if (ma === 403) return 'Video bị giới hạn, cần đăng nhập mới xem được.';
  if (ma === 206) return 'Video này không có lời nói để lấy.';
  if (ma === 401) return 'Khoá Supadata sai.';
  if (ma === 402 || ma === 429) return 'Hết lượt lấy lời miễn phí tháng này, hoặc bấm quá nhanh (Supadata).';
  const m = d && (d.message || d.details || (d.error && d.error.message) || d.error);
  return 'Không lấy được lời video này' + (m ? ': ' + (typeof m === 'string' ? m : JSON.stringify(m)).slice(0, 200) : ' (lỗi ' + ma + ').');
}
function gonLoi(c) {
  const text = (Array.isArray(c) ? c.map(x => x.text).join(' ') : String(c || '')).replace(/\s+/g, ' ').trim();
  if (text.length < 20) throw new Error('Video này gần như không có lời nói.');
  return { text: text.slice(0, 60000) };
}
async function getTranscript(env, link) {
  const r = await supadata(env, '?text=true&mode=auto&lang=vi&url=' + encodeURIComponent(link));
  const d = await r.json().catch(() => ({}));
  if (r.status === 202 && d.jobId) return { job: String(d.jobId) };
  if (!r.ok || r.status === 206) throw new Error(loiSupadata(r.status, d));
  return gonLoi(d.content);
}
async function hoiTranscript(env, job) {
  const r = await supadata(env, '/' + encodeURIComponent(job));
  const d = await r.json().catch(() => ({}));
  if (r.status === 429 || r.status >= 500) return { job };          // bận tạm thời: lát hỏi lại
  if (!r.ok) throw new Error(loiSupadata(r.status, d));
  if (d.status === 'failed') throw new Error(loiSupadata(500, d));
  if (d.status && d.status !== 'completed') return { job };
  return gonLoi(d.content);
}

// ---------- dữ liệu cho trang: danh sách hình + từ khoá + từ điển phát âm ----------
let KHO_MEMO = null;
async function khoData(env) {
  if (KHO_MEMO && Date.now() - KHO_MEMO.t < 300000) return KHO_MEMO.d;
  const [list, kw] = await Promise.all([ghJson(env, '/contents/engine/assets/kho'), rawFile(env, 'engine/assets/kho/_tu_khoa.json')]);
  const names = (list || []).map(f => f.name).filter(n => n.endsWith('.png')).map(n => n.slice(0, -4));
  const dirs = (await ghJson(env, '/contents/engine/assets/truong') || []).filter(f => f.type === 'dir').map(f => f.name);
  const truong = {};
  await Promise.all(dirs.map(async id => {
    const files = await ghJson(env, `/contents/engine/assets/truong/${id}`) || [];
    truong[id] = files.map(f => f.name).filter(n => /\.(jpe?g|png|webp)$/i.test(n));
  }));
  const d = { names, meta: kw.ok ? await kw.json() : {}, truong };
  KHO_MEMO = { t: Date.now(), d };
  return d;
}
async function phatAm(env) {
  const r = await gh(env, '/contents/engine/phat_am.json');
  if (!r.ok) return { map: {}, sha: null };
  const j = await r.json();
  const txt = new TextDecoder().decode(Uint8Array.from(atob(j.content.replace(/\n/g, '')), c => c.charCodeAt(0)));
  return { map: JSON.parse(txt), sha: j.sha };
}


// ---------- PHIM HAY (phim hoạt hình 2D) ----------
// Máy dựng, ảnh nhân vật có sẵn và bối cảnh nằm ở kho công khai kenhgt247/Phim-hay (thư mục phim3).
// Nhân vật anh tự thêm trên trang web lưu ở phim_hay/nhan_vat trong kho này.
const PH_POSES = ['bình thường', 'vẫy tay', 'chỉ tay', 'tức giận', 'lo lắng', 'ngạc nhiên', 'cười', 'điện thoại', 'suy nghĩ'];
const PH_MOTIONS = ['nhẹ nhàng', 'gật đầu', 'lắc đầu', 'nghiêng đầu', 'giật mình', 'nhún vai', 'cúi đầu', 'nhấn mạnh'];
const PH_SCENES = ['Sân bay B7', 'Sân nhà', 'Phòng khách', 'Bếp nhà', 'Phòng ngủ', 'Băng chuyền hành lý', 'Máy bay', 'Đại học', 'Lớp học',
  'Thư viện', 'Ký túc xá', 'Văn phòng du học', 'Căng tin', 'Chợ đêm', 'Nhà hàng', 'Bếp nhà hàng', 'Cửa hàng tiện lợi', 'Tàu điện',
  'Đường phố', 'Bệnh viện', 'Ngân hàng', 'Công viên', 'Đón taxi', 'Lễ tốt nghiệp', 'Chợ Tết'];
const PH_BRAND = 'BÙI VĂN BẮC / CHUYỆN DU HỌC';
const PH_USER = 'phim_hay/nhan_vat';
function phRaw(env, path) {
  return fetch(`https://raw.githubusercontent.com/kenhgt247/Phim-hay/${env.PH_REF || 'main'}/phim3/${path}`, { cf: { cacheTtl: 300 } });
}
function phSlug(name) {
  return String(name).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D')
    .toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 40) || 'nhan_vat';
}
async function phUserList(env) {
  const r = await gh(env, `/contents/${PH_USER}/nhan_vat.json`);
  if (!r.ok) return { list: [], sha: null };
  const j = await r.json();
  try {
    const txt = new TextDecoder().decode(Uint8Array.from(atob(j.content.replace(/\n/g, '')), c => c.charCodeAt(0)));
    const list = JSON.parse(txt);
    return { list: Array.isArray(list) ? list : [], sha: j.sha };
  } catch (e) { return { list: [], sha: j.sha }; }
}
// Cùng thứ tự với kho.py: nhân vật có sẵn trước, rồi nhân vật tự thêm, bỏ tên trùng.
async function phCatalog(env) {
  const [r, user] = await Promise.all([phRaw(env, 'nhan_vat.json'), phUserList(env)]);
  if (!r.ok) throw new Error('Không đọc được nhan_vat.json từ kho Phim-hay (' + r.status + '). Hãy gộp yêu cầu Phim Hay 4.1 vào nhánh chính.');
  const base = await r.json();
  const voices = base.giong.map(g => g.vieneu), seen = new Set(), items = [];
  const vIndex = g => typeof g === 'string' ? Math.max(0, voices.findIndex(v => v.toLowerCase() === g.toLowerCase())) : Math.min(Math.max(+g || 0, 0), voices.length - 1);
  for (const nv of base.nhan_vat) items.push({ ...nv, tu_them: false });
  for (const nv of user.list) if (nv && nv.ten && nv.anh && Array.isArray(nv.mieng) && nv.mieng.length === 9) items.push({ ...nv, tu_them: true });
  const list = items.filter(nv => !seen.has(nv.ten) && seen.add(nv.ten)).map(nv => ({ ...nv, giong: vIndex(nv.giong) }));
  return { base, user, list, voices };
}
async function phSaveUser(env, list, sha, message) {
  const r = await gh(env, `/contents/${PH_USER}/nhan_vat.json`, { method: 'PUT', body: JSON.stringify({ message, content: b64utf8(JSON.stringify(list, null, 1)), sha: sha || undefined }) });
  if (!r.ok) throw new Error('Không lưu được danh sách nhân vật: ' + r.status);
}

// ---------- trạng thái một video ----------
async function status(env, id, loai = 'job', wf = WF) {
  const rel = await ghJson(env, `/releases/tags/${loai}-${id}`);
  if (rel) {
    let info = {};
    try { info = JSON.parse(rel.body || '{}'); } catch (e) { info = {}; }
    const mp4 = (rel.assets || []).find(a => a.name.endsWith('.mp4'));
    if (info.ok && mp4) return { state: 'xong', info, name: mp4.name };
    return { state: 'loi', error: info.error || 'Máy dựng báo lỗi.' };
  }
  const runs = await ghJson(env, `/actions/workflows/${wf}/runs?per_page=20`);
  const run = (runs && runs.workflow_runs || []).find(r => (r.display_title || '') === `${loai} ${id}`);
  if (!run) return { state: 'cho' };
  if (run.status === 'completed' && run.conclusion !== 'success') {
    // máy chưa chạy bước nào = GitHub chặn tài khoản (thường do thanh toán), không phải lỗi phần mềm
    const js = await ghJson(env, `/actions/runs/${run.id}/jobs`);
    if (js && js.jobs && js.jobs.length && js.jobs.every(j => j.conclusion === 'failure' && !(j.steps || []).length))
      return { state: 'loi', error: 'GitHub chưa cho máy dựng chạy, thường do thẻ thanh toán bị từ chối. Kịch bản của anh không sai. Mở mục Billing trên GitHub để xử lý rồi dựng lại.', url: 'https://github.com/settings/billing' };
    return { state: 'loi', error: run.conclusion === 'startup_failure' || run.conclusion === 'failure' && !run.run_started_at
      ? 'GitHub Actions không chạy được (kho riêng tư cần thanh toán, hãy đặt kho ở chế độ Public).'
      : 'Máy dựng gặp lỗi. Mở mục Actions trên GitHub để xem chi tiết.', url: run.html_url };
  }
  return { state: run.status === 'queued' ? 'cho' : 'dang', url: run.html_url, since: run.run_started_at || run.created_at };
}

async function videoProxy(req, env, id, dl, loai = 'job') {
  const rel = await ghJson(env, `/releases/tags/${loai}-${id}`);
  const ngang = String(dl).startsWith('ngang'), la169 = a => a.name.endsWith('_ngang_16x9.mp4');
  const assets = (rel && rel.assets) || [];
  let asset = null;
  if (dl === 'audio') asset = assets.find(a => a.name.endsWith('.mp3'));
  else if (dl === 'zip') asset = assets.find(a => a.name.endsWith('.zip'));
  else if (dl === 'sheet') asset = assets.find(a => a.name === 'contact_sheet.jpg');
  else if (dl === 'qa_scenes') asset = assets.find(a => a.name === 'qa_scenes.jpg');
  else if (dl === 'kenh') asset = assets.find(a => a.name === 'dang_kenh.txt');
  else if (dl === 'bia_ngang') asset = assets.find(a => a.name === 'bia_ngang.jpg');
  else if (dl === 'bia') asset = assets.find(a => a.name === 'bia.jpg') || assets.find(a => a.name.endsWith('.jpg') && a.name !== 'contact_sheet.jpg' && a.name !== 'qa_scenes.jpg' && a.name !== 'bia_ngang.jpg');
  else asset = assets.find(a => a.name.endsWith('.mp4') && la169(a) === ngang);
  if (!asset) return new Response('Chưa có tệp', { status: 404 });
  const r = await gh(env, `/releases/assets/${asset.id}`, { headers: { accept: 'application/octet-stream' }, redirect: 'manual' });
  const loc = r.headers.get('location');
  const range = req.headers.get('range');
  const src = loc ? await fetch(loc, { headers: range ? { range } : {} }) : r;
  const ct = dl === 'audio' ? 'audio/mpeg' : (dl === 'zip' ? 'application/zip' : (dl === 'kenh' ? 'text/plain; charset=utf-8' : ((String(dl).startsWith('bia') || dl === 'sheet' || dl === 'qa_scenes') ? 'image/jpeg' : 'video/mp4')));
  const h = new Headers({ 'content-type': ct, 'accept-ranges': 'bytes', 'cache-control': 'private, max-age=86400' });
  for (const k of ['content-length', 'content-range', 'etag', 'last-modified']) { const v = src.headers.get(k); if (v) h.set(k, v); }
  if (dl === '1' || dl === 'ngang_tai' || dl === 'audio' || dl === 'kenh' || dl === 'zip') h.set('content-disposition', `attachment; filename="${asset.name.replace(/[^A-Za-z0-9_.-]/g, '_')}"`);
  return new Response(src.body, { status: src.status === 206 ? 206 : 200, headers: h });
}

const trang = h => new Response(h.replace(/(<\/body>\s*)?<\/html>\s*$/, () => CHUNG + SUA_CANH + '</body></html>'), { headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' } });
export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const p = url.pathname;
    if (p === '/' || p === '/index.html') {
      return trang(PAGE);
    }
    if (p === '/phim-hay' || p === '/phim-hay/') {
      return trang(PH_PAGE);
    }
    if (p === '/anime' || p === '/anime/') {
      return trang(AM_PAGE);
    }
    if (p === '/kich-tinh' || p === '/kich-tinh/') {
      return trang(KT_PAGE);
    }
    if (p === '/ke-chuyen/mot-nguoi' || p === '/ke-chuyen/mot-nguoi/') {   // chuyện du học, một người kể: dùng máy của Kịch tính, câu lệnh riêng
      return trang(KT_PAGE.replace('<style>', '<script>window.DH=1</script><style>'));
    }
    if (p === '/ke-chuyen' || p === '/ke-chuyen/') {
      return trang(KC_PAGE);
    }
    if (p === '/kham-pha' || p === '/kham-pha/') {
      return trang(KP_PAGE);
    }
    if (p === '/do-vui' || p === '/do-vui/') {
      return trang(DV_PAGE);
    }
    if (p === '/doi-thoai' || p === '/doi-thoai/') {
      return trang(DT_PAGE);
    }
    if (p === '/toan-manim' || p === '/toan-manim/') {
      return trang(MN_PAGE);
    }
    if (p === '/long-tieng' || p === '/long-tieng/') {
      return trang(LT_PAGE);
    }
    if (p === '/dau-dau' || p === '/dau-dau/') {
      return trang(DD_PAGE);
    }
    if (p === '/so-do' || p === '/so-do/') {
      return trang(SD_PAGE);
    }
    if (p === '/tong-ket' || p === '/tong-ket/') {
      return trang(TK_PAGE);
    }
    if (p === '/hoc-video' || p === '/hoc-video/') {
      return trang(HV_PAGE);
    }
    if (p === '/mat-cat' || p === '/mat-cat/') {
      return trang(MC_PAGE);
    }
    // ---------- biểu tượng ứng dụng (thêm vào màn hình chính) ----------
    if (p === '/apple-touch-icon.png' || p === '/apple-touch-icon-precomposed.png' || p === '/icon-180.png' || p === '/icon-512.png' || p === '/favicon.ico') {
      const r = await rawFile(env, `engine/assets/app_icon_${p === '/icon-512.png' ? 512 : 180}.png`);
      return new Response(r.body, { headers: { 'content-type': 'image/png', 'cache-control': 'public, max-age=86400' } });
    }
    if (p === '/manifest.webmanifest') {
      return new Response(JSON.stringify({
        name: 'Vẽ Tay Studio', short_name: 'Vẽ Tay', start_url: '/', scope: '/', display: 'standalone',
        background_color: '#f7f3e9', theme_color: '#2046aa', lang: 'vi',
        icons: [{ src: '/icon-180.png', sizes: '180x180', type: 'image/png' }, { src: '/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any maskable' }],
      }), { headers: { 'content-type': 'application/manifest+json', 'cache-control': 'public, max-age=3600' } });
    }
    if (p === '/api/login' && req.method === 'POST') {
      const { pw } = await req.json().catch(() => ({}));
      if (!env.APP_PASSWORD || pw !== env.APP_PASSWORD) return err('Sai mật khẩu', 401);
      const v = await sha256(env.APP_PASSWORD + '|hdvetay');
      return json({ ok: true }, 200, { 'set-cookie': `hdvt=${v}; Path=/; Max-Age=31536000; HttpOnly; Secure; SameSite=Lax` });
    }
    if (!await authed(req, env)) {
      if (p.startsWith('/api/') || p.startsWith('/img/')) return err('Cần đăng nhập', 401);
      return new Response('Không tìm thấy', { status: 404 });
    }
    try {
      // ---------- PHIM HAY ----------
      if (p === '/api/ph/catalog') {
        const { base, list, voices } = await phCatalog(env);
        const teller = Math.max(0, list.findIndex(nv => nv.nguoi_ke));
        return json({
          actor: list.map(nv => nv.ten), voices, piper: base.giong.map(g => g.piper), default_cast: list.map(nv => nv.giong),
          added: list.filter(nv => nv.tu_them).map(nv => nv.ten), teller, walker: list.map(nv => !!nv.di_bo),
          pose: PH_POSES, motion: PH_MOTIONS, scene: PH_SCENES, brand: PH_BRAND,
        });
      }
      let ph = p.match(/^\/ph\/nv\/(\d{1,3})\.png$/);
      if (ph) {
        const { list } = await phCatalog(env);
        const nv = list[+ph[1]];
        if (!nv) return new Response('Không có', { status: 404 });
        const r = nv.tu_them ? await rawFile(env, `${PH_USER}/${nv.anh}`) : await phRaw(env, 'assets/' + nv.anh);
        if (!r.ok) return new Response('Không có', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': 'image/png', 'cache-control': 'private, max-age=600' } });
      }
      ph = p.match(/^\/ph\/canh\/(\d{1,2})\.jpg$/);
      if (ph && +ph[1] < PH_SCENES.length) {
        const r = await phRaw(env, `assets/canh/${+ph[1]}.jpg`);
        if (!r.ok) return new Response('Không có', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': 'image/jpeg', 'cache-control': 'private, max-age=604800' } });
      }
      if (p === '/ph/mau.txt') {
        const r = await phRaw(env, 'MAU.txt');
        return new Response(r.ok ? r.body : '', { headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'private, max-age=300' } });
      }
      if (p === '/api/ph/tao' && req.method === 'POST') {
        const d = await req.json();
        const script = String(d.script || '');
        if (script.trim().length < 10) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài.');
        const giong = {};
        for (const [k, v] of Object.entries(d.giong || {}).slice(0, 60)) giong[String(k).slice(0, 30)] = String(v).slice(0, 40);
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({
          id, script, voice: d.voice === 'piper' ? 'piper' : 'vieneu', khung: ['doc', 'ngang', 'ca_hai'].includes(d.khung) ? d.khung : 'doc',
          hd: d.hd !== false, music: ['tắt', 'ấm áp', 'căng thẳng', 'bí ẩn', 'buồn'].includes(d.music) ? d.music : 'ấm áp',
          intro: !!d.intro, subs: d.subs !== false, kenh: String(d.kenh ?? '').slice(0, 60), giong,
        });
        if (job.length > 60000) return err('Kịch bản quá dài.');
        const r = await gh(env, `/actions/workflows/${PH_WF}/dispatches`, { method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job, ph_ref: env.PH_REF || 'main' } }) });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      ph = p.match(/^\/api\/ph\/trangthai\/([a-z0-9]+)$/);
      if (ph) return json(await status(env, ph[1], 'ph', PH_WF));
      ph = p.match(/^\/ph\/v\/([a-z0-9]+)(?:\/(tai|ngang|ngang_tai))?$/);
      if (ph) return videoProxy(req, env, ph[1], ph[2] === 'tai' ? '1' : ph[2] || '', 'ph');
      if (p === '/api/ph/ds') return json(await dsPhim(env, new URL(req.url), 'ph-', i => ({ ngang: !!i.file_ngang, khung: i.khung })));
      if (p === '/api/ph/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/ph-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/ph-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      if (p === '/api/ph/them-nv' && req.method === 'POST') {
        const d = await req.json();
        const ten = String(d.ten || '').split(/\s+/).join(' ').trim();
        if (!/^[\p{L}\p{N} ]{1,20}$/u.test(ten)) return err('Tên nhân vật 1–20 chữ, không dùng ký hiệu.');
        const { base, user, voices } = await phCatalog(env);
        const taken = base.nhan_vat.flatMap(nv => [nv.ten, ...(nv.goi_khac || [])]).map(n => n.toLowerCase());
        if (taken.includes(ten.toLowerCase())) return err('Tên này trùng nhân vật có sẵn.');
        if (!voices.includes(d.giong)) return err('Chọn giọng cho nhân vật.');
        const pts = (v, n) => Array.isArray(v) && v.length === n && v.every(q => Array.isArray(q) && q.length === 2 && q.every(x => typeof x === 'number' && x >= 0 && x <= 1))
          ? v.map(q => [Math.round(q[0] * 418), Math.round(q[1] * 418)]) : null;
        const mieng = pts(d.mieng, 9), mat = pts(d.mat, 2);
        if (!mieng || !mat) return err('Chưa bấm đủ điểm miệng và mắt.');
        const b64 = String(d.anh || '').split(',').pop();
        if (!/^[A-Za-z0-9+/=]+$/.test(b64) || b64.length < 1000 || b64.length > 9_000_000) return err('Ảnh không hợp lệ hoặc quá lớn.');
        const head = atob(b64.slice(0, 16));
        if (!head.startsWith('\x89PNG')) return err('Ảnh phải gửi dạng PNG.');
        const file = phSlug(ten) + '.png';
        const old = await ghJson(env, `/contents/${PH_USER}/${file}`);
        const up = await gh(env, `/contents/${PH_USER}/${file}`, { method: 'PUT', body: JSON.stringify({ message: 'Phim Hay: ảnh nhân vật ' + ten, content: b64, sha: old && old.sha }) });
        if (!up.ok) return err('Không lưu được ảnh: ' + up.status, 500);
        const gap = Math.abs(mat[1][0] - mat[0][0]);
        const entry = { ten, anh: file, giong: d.giong, mieng, mat: { 0: { diem: mat, co: [Math.max(6, Math.round(gap * 0.22)), Math.max(4, Math.round(gap * 0.14))] } } };
        const fresh = await phUserList(env);
        await phSaveUser(env, [...fresh.list.filter(nv => nv.ten !== ten), entry], fresh.sha, 'Phim Hay: thêm nhân vật ' + ten);
        return json({ ok: true });
      }
      if (p === '/api/ph/xoa-nv' && req.method === 'POST') {
        const ten = String((await req.json()).ten || '');
        const { list, sha } = await phUserList(env);
        const keep = list.filter(nv => nv.ten !== ten);
        if (keep.length === list.length) return err('Chỉ xóa được nhân vật anh tự thêm.');
        await phSaveUser(env, keep, sha, 'Phim Hay: xóa nhân vật ' + ten);
        return json({ ok: true });
      }
      // ---------- PHIM ANIME (vẽ bằng code) ----------
      let am = p.match(/^\/am\/(?:([a-z0-9_]+)\.js|mau\/([a-z_]+)\.txt)$/);
      if (am) {
        const r = await rawFile(env, am[1] ? `anime/${am[1]}.js` : `anime/mau/${am[2]}.txt`);
        if (!r.ok) return new Response('Không có', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': (am[1] ? 'text/javascript' : 'text/plain') + '; charset=utf-8', 'cache-control': 'private, max-age=300' } });
      }
      if (p === '/api/am/tao' && req.method === 'POST') {
        const d = await req.json(), script = String(d.script || '');
        if (script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 40000 || script.split(/^VẼ (?:ĐỒ|CẢNH|NGƯỜI)/m)[0].length > 16000) return err('Kịch bản quá dài. Kiểu này dựng tối đa khoảng 8 phút, hãy chia thành nhiều phần.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({ id, script, che: ['ke', 'duhoc', 'cotich'].includes(d.che) ? d.che : 'ke', nhac: String(d.nhac || '').replace(/[^a-z0-9_]/g, '').slice(0, 50), nhac_vol: 50, giong_ke: String(d.giong_ke || '').slice(0, 30) });
        const r = await gh(env, `/actions/workflows/${AM_WF}/dispatches`, { method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }) });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      // vẽ thử trên máy chủ, cho máy tính yếu
      if (p === '/api/am/xemthu' && req.method === 'POST') {
        const d = await req.json(), script = String(d.script || '');
        if (script.trim().length < 20 || script.length > 40000) return err('Kịch bản quá ngắn hoặc quá dài.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({ script, che: ['ke', 'duhoc', 'cotich'].includes(d.che) ? d.che : 'ke' });
        const r = await gh(env, '/actions/workflows/xem-thu.yml/dispatches', { method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }) });
        if (!r.ok) return err('GitHub không nhận lệnh vẽ thử (' + r.status + ').', 502);
        return json({ ok: true, id });
      }
      am = p.match(/^\/api\/am\/xemthu\/([a-z0-9]+)$/);
      if (am) {
        const rel = await ghJson(env, `/releases/tags/axt-${am[1]}`);
        if (!rel) { const s = await status(env, am[1], 'axt', 'xem-thu.yml'); return json(s); }
        let info = {}; try { info = JSON.parse(rel.body || '{}'); } catch (e) { /* bỏ qua */ }
        return json(info.ok ? { state: 'xong', info } : { state: 'loi', error: info.error || 'Máy chủ chưa vẽ được.' });
      }
      am = p.match(/^\/am\/x\/([a-z0-9]+)$/);
      if (am) return videoProxy(req, env, am[1], 'bia', 'axt');
      // máy tự vẽ thứ còn thiếu: AI chỉ trả về danh sách khối hình (dữ liệu), trang web kiểm tra rồi mới dùng
      if (p === '/api/am/ve' && req.method === 'POST') {
        const lenh = String((await req.json()).lenh || '');
        if (lenh.length < 200 || lenh.length > 9000) return err('Câu lệnh vẽ không hợp lệ.');
        if (!env.AI) return err('Chưa bật máy tự vẽ.', 503);
        const { t, loi } = await goiAI(env, lenh, x => /VẼ\s+(ĐỒ|CẢNH|NGƯỜI)/iu.test(x));
        if (t) return json({ ok: true, ve: t });
        return err('Máy tự vẽ đang bận hoặc hết lượt miễn phí hôm nay (' + loi + ').', 503);
      }
      am = p.match(/^\/api\/am\/trangthai\/([a-z0-9]+)$/);
      if (am) return json(await status(env, am[1], 'am', AM_WF));
      am = p.match(/^\/am\/v\/([a-z0-9]+)(?:\/(tai|bia))?$/);
      if (am) return videoProxy(req, env, am[1], am[2] === 'tai' ? '1' : am[2] || '', 'am');
      if (p === '/api/am/ds') return json(await dsPhim(env, new URL(req.url), 'am-', i => ({ che: i.che, bai: i.bai || '', doc_chua_ro: i.doc_chua_ro || [], cau_mat_tieng: i.cau_mat_tieng || [], chua_kiem_giong: !!i.chua_kiem_giong })));
      if (p === '/api/am/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/am-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/am-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- PHIM KỊCH TÍNH ----------
      let kt = p.match(/^\/kt\/(nhan_vat|kho|do_vat|ghep|may)\.js$/);
      if (kt || p === '/kt/mau.txt' || p === '/kt/mau_ke.txt' || p === '/kt/mau_du_hoc.txt') {
        const r = await rawFile(env, kt ? `tong_tai/${kt[1]}.js` : p === '/kt/mau_du_hoc.txt' ? 'tong_tai/phim/du_hoc_mot_nguoi_ke.txt' : p === '/kt/mau_ke.txt' ? 'tong_tai/phim/hon_le_mot_nguoi_ke.txt' : 'tong_tai/phim/trong_sinh_thu.txt');
        if (!r.ok) return new Response('Không có', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': (kt ? 'text/javascript' : 'text/plain') + '; charset=utf-8', 'cache-control': 'private, max-age=60' } });
      }
      kt = p.match(/^\/kt\/nen\/(cu\/)?([a-z0-9_]+\.jpg)$/);
      if (kt) {
        const r = await rawFile(env, `${kt[1] ? 'ke_chuyen' : 'tong_tai'}/nen/${kt[2]}`);
        if (!r.ok) return new Response('Không có', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': 'image/jpeg', 'cache-control': 'private, max-age=604800' } });
      }
      if (p === '/api/kt/tao' && req.method === 'POST') {
        const d = await req.json(), script = String(d.script || '');
        if (script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài (tối đa khoảng 20 phút). Hãy chia thành nhiều tập.');
        const id = (d.che === 'duhoc' ? 'dh' : '') + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({ id, script, khung: ['doc', 'ngang'].includes(d.khung) ? d.khung : 'ca', nhac: String(d.nhac || 'tram_lang').replace(/[^a-z0-9_]/g, '').slice(0, 50), nhac_vol: 50 });
        const r = await gh(env, `/actions/workflows/${KT_WF}/dispatches`, { method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }) });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      kt = p.match(/^\/api\/kt\/trangthai\/([a-z0-9]+)$/);
      if (kt) return json(await status(env, kt[1], 'kt', KT_WF));
      kt = p.match(/^\/kt\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|ngang|ngang_tai))?$/);
      if (kt) return videoProxy(req, env, kt[1], kt[2] === 'tai' ? '1' : kt[2] || '', 'kt');
      if (p === '/api/kt/ds') return json(await dsPhim(env, new URL(req.url), 'kt-', i => ({ file_ngang: i.file_ngang, co_doc: i.co_doc, bai: i.bai || '', doc_chua_ro: i.doc_chua_ro || [], cau_mat_tieng: i.cau_mat_tieng || [], chua_kiem_giong: !!i.chua_kiem_giong })));
      if (p === '/api/kt/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/kt-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/kt-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- KỂ CHUYỆN (phim người que) ----------
      if (p === '/kc/may_dien.js' || p === '/kc/mau.txt' || p === '/kc/mau_yt.txt' || p === '/kc/mau_chuyen.txt' || p === '/kc/mau_phim.txt' || p === '/kc/mau_phim_han.txt' || p === '/kc/cau_lenh_nen.txt' || p === '/kc/tay.ttf' || p === '/kc/chu.ttf' || /^\/kc\/than-(500|700|800)\.otf$/.test(p)) {
        const [f, ct, age] = { '/kc/may_dien.js': ['ke_chuyen/may_dien.js', 'text/javascript; charset=utf-8', 300], '/kc/mau.txt': ['ke_chuyen/MAU_HU_RUOC.txt', 'text/plain; charset=utf-8', 300], '/kc/mau_yt.txt': ['ke_chuyen/LANG_TAP_1.txt', 'text/plain; charset=utf-8', 300], '/kc/mau_chuyen.txt': ['ke_chuyen/PHO_TAP_1.txt', 'text/plain; charset=utf-8', 300], '/kc/mau_phim_han.txt': ['ke_chuyen/MAU_PHIM_HAN.txt', 'text/plain; charset=utf-8', 300], '/kc/mau_phim.txt': ['ke_chuyen/MAU_PHIM.txt', 'text/plain; charset=utf-8', 300], '/kc/cau_lenh_nen.txt': ['ke_chuyen/CAU_LENH_NEN.txt', 'text/plain; charset=utf-8', 300], '/kc/tay.ttf': ['engine/assets/PatrickHand-Regular.ttf', 'font/ttf', 604800], '/kc/chu.ttf': ['engine/assets/fonts/Montserrat.ttf', 'font/ttf', 604800] }[p] || ['ke_chuyen/chu/' + p.slice(4), 'font/otf', 604800];
        const r = await rawFile(env, f);
        if (!r.ok) return new Response('Không có', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': ct, 'cache-control': 'private, max-age=' + age } });
      }
      // kho nền của kiểu phim: xem đã có hình nào, tải hình lên, thêm nơi mới, xóa
      if (p === '/api/kc/nen' && req.method === 'GET') {
        const ds = await ghJson(env, '/contents/ke_chuyen/nen') || [];
        const r = await rawFile(env, 'ke_chuyen/nen/_them.json');
        return json({ co: ds.filter(f => /\.jpg$/.test(f.name)).map(f => f.name.slice(0, -4)), them: r.ok ? await r.json().catch(() => []) : [] });
      }
      if (p === '/api/kc/nen' && req.method === 'POST') {
        const b = await req.json();
        const id = String(b.id || '');
        if (!/^[a-z0-9_]{2,40}$/.test(id)) return err('Mã nơi không đúng.');
        const b64 = String(b.b64 || '').replace(/^data:image\/jpeg;base64,/, '');
        if (b64.length < 2000 || b64.length > 9e6 || !/^\/9j\//.test(b64)) return err('Ảnh không đúng dạng JPG hoặc quá nặng.');
        if (b.moi) { // nơi anh tự đặt tên
          const ten = String(b.moi.ten || '').trim().slice(0, 40), tu = String(b.moi.k || '').trim().slice(0, 200), amb = String(b.moi.amb || 'phong').replace(/[^a-z]/g, '');
          if (ten.length < 3) return err('Tên nơi quá ngắn.');
          const cu = await ghJson(env, '/contents/ke_chuyen/nen/_them.json');
          const ds = cu ? JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(cu.content.replace(/\n/g, '')), c => c.charCodeAt(0)))) : [];
          const r = await gh(env, '/contents/ke_chuyen/nen/_them.json', { method: 'PUT', body: JSON.stringify({ message: `Nền: thêm nơi ${ten}`, content: b64utf8(JSON.stringify([...ds.filter(x => x.id !== id), { id, ten, k: tu, amb }], null, 1)), sha: cu && cu.sha || undefined }) });
          if (!r.ok) return err('Không lưu được tên nơi: ' + r.status, 502);
        }
        const old = await ghJson(env, `/contents/ke_chuyen/nen/${id}.jpg`);
        const r = await gh(env, `/contents/ke_chuyen/nen/${id}.jpg`, { method: 'PUT', body: JSON.stringify({ message: `Nền: ${old ? 'thay' : 'thêm'} ${id}`, content: b64, sha: old && old.sha || undefined }) });
        if (!r.ok) return err('Không lưu được ảnh: ' + r.status, 502);
        return json({ ok: true });
      }
      let k = p.match(/^\/kc\/nen\/([a-z0-9_]+\.jpg)$/);
      if (k) {
        const r = await rawFile(env, `ke_chuyen/nen/${k[1]}`);
        if (!r.ok) return new Response('Không có', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': 'image/jpeg', 'cache-control': 'private, max-age=600' } });
      }
      if (p === '/api/kc/tao' && req.method === 'POST') {
        const { script, nhac, nhac_vol, kenh, ghichu, bia, che, khung } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài (tối đa khoảng 20 phút).');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({ id, script, nhac: String(nhac || '').replace(/[^a-z0-9_]/g, '').slice(0, 50), nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 50) || 0)),
          kenh: String(kenh ?? '').slice(0, 60), ghichu: String(ghichu ?? '').slice(0, 80), che: ['yt','doi','sankhau','phim'].includes(che) ? che : 'duhoc', khung: ['doc', 'ngang', 'ca_hai'].includes(khung) ? khung : 'ca_hai',
          bia: bia ? { k: Number(bia.k) || 0, d1: String(bia.d1 ?? '').slice(0, 60), d2: String(bia.d2 ?? '').slice(0, 60) } : undefined });
        const r = await gh(env, `/actions/workflows/${KC_WF}/dispatches`, { method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }) });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/kc\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'kc', KC_WF));
      k = p.match(/^\/kc\/v\/([a-z0-9]+)(?:\/(tai|bia|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'kc');
      if (p === '/api/kc/ds') return json(await dsPhim(env, new URL(req.url), 'kc-', i => ({ ngang: !!i.file_ngang, khung: i.khung || (i.file_ngang ? 'ca_hai' : 'doc'), che: i.che || 'duhoc', chuong: i.chuong || [] })));
      if (p === '/api/kc/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/kc-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/kc-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- KHÁM PHÁ (video thiên nhiên / tài liệu đa chủ đề bằng Muse + Ken Burns / 2.5D) ----------
      function cleanRenderDna(raw) {
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
        const hexOk = (v) => /^#[0-9a-fA-F]{6}$/.test(String(v || '').trim());
        const num = (v, lo, hi, fb) => {
          const x = Number(v);
          return Number.isFinite(x) ? Math.round(Math.max(lo, Math.min(hi, x)) * 100) / 100 : fb;
        };
        const out = {};
        if (['cutaway_3tier', 'fullscreen'].includes(raw.layout)) out.layout = raw.layout;
        if (raw.ground_y_ratio != null) out.ground_y_ratio = num(raw.ground_y_ratio, 0.62, 1.0, 0.72);
        if (raw.title_y_ratio != null) out.title_y_ratio = num(raw.title_y_ratio, 0.05, 0.22, 0.10);
        if (typeof raw.show_title === 'boolean') out.show_title = raw.show_title;
        if (raw.sub_y_ratio != null) out.sub_y_ratio = num(raw.sub_y_ratio, 0.62, 0.90, 0.80);
        if (hexOk(raw.sub_active_color)) out.sub_active_color = String(raw.sub_active_color).trim();
        if (['pop', 'viral', 'pill', 'off'].includes(raw.sub_mode)) out.sub_mode = raw.sub_mode;
        if (raw.tts_rate != null) {
          const m = String(raw.tts_rate).trim().match(/^([+-]?\d{1,2})%?$/);
          if (m) {
            const pct = Math.max(-25, Math.min(35, parseInt(m[1], 10)));
            out.tts_rate = (pct >= 0 ? '+' : '') + pct + '%';
          }
        }
        if (['cat', 'mo_dan', 'truot_ngang', 'zoom_xuyen'].includes(raw.transition_default)) out.transition_default = raw.transition_default;
        if (raw.palette_custom && typeof raw.palette_custom === 'object') {
          const pc = {};
          for (const k of ['skyTop', 'skyBot', 'soil', 'soilDeep', 'accent']) {
            if (hexOk(raw.palette_custom[k])) pc[k] = String(raw.palette_custom[k]).trim();
          }
          if (Object.keys(pc).length) out.palette_custom = pc;
        }
        if (raw.grade && typeof raw.grade === 'object') {
          out.grade = {
            contrast: num(raw.grade.contrast, 0.9, 1.2, 1.0),
            saturation: num(raw.grade.saturation, 0.8, 1.3, 1.0),
            warmth: num(raw.grade.warmth, -0.15, 0.15, 0.0),
          };
        }
        return Object.keys(out).length ? out : null;
      }
      if (p === '/api/kp/tao' && req.method === 'POST') {
        const { script, khung, voice, nhac, nhac_vol, subs, sub_style, foley, depth_25d, tighten, papercraft_3d, render_dna, style_override } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const dna = cleanRenderDna(render_dna);
        const jobObj = {
          id,
          script,
          khung: ['doc', 'ngang', 'ca_hai'].includes(khung) ? khung : 'doc',
          voice: String(voice || 'auto:nam').slice(0, 60),
          nhac: String(nhac ?? 'nhe_nhang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 45) || 0)),
          subs: subs !== false,
          sub_style: ['pop', 'viral', 'pill'].includes(sub_style) ? sub_style : 'viral',
          depth_25d: depth_25d !== false,
          papercraft_3d: Boolean(papercraft_3d),
          foley: foley !== false,
          tighten: tighten !== false,
        };
        if (dna) jobObj.render_dna = dna;
        const stOv = String(style_override || '').trim().slice(0, 600);
        if (stOv) jobObj.style_override = stOv;
        const job = JSON.stringify(jobObj);
        const r = await gh(env, `/actions/workflows/${KP_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/kp\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'kp', KP_WF));
      k = p.match(/^\/kp\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|sheet|kenh|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'kp');
      if (p === '/api/kp/ds') return json(await dsPhim(env, new URL(req.url), 'kp-', i => ({ ngang: !!i.file_ngang, khung: i.khung || (i.file_ngang ? 'ca_hai' : 'doc'), scenes: i.scenes || 0, has_sheet: !!i.has_sheet, has_kenh: !!i.has_kenh, qa: i.qa || null, qa_audio: i.qa_audio || null, dang_kenh: i.dang_kenh || '' })));
      if (p === '/api/kp/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/kp-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/kp-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- ĐỐ VUI / TRẮC NGHIỆM (thitong.io.vn) ----------
      if (p === '/api/dv/tao' && req.method === 'POST') {
        const { script, khung, countdown, voice, nhac, nhac_vol, read_opts, bilingual, en_voice, use_muse, foley, tighten } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({
          id,
          script,
          khung: ['doc', 'ngang', 'ca_hai'].includes(khung) ? khung : 'doc',
          countdown: Math.max(2, Math.min(8, Number(countdown ?? 3) || 3)),
          voice: String(voice || 'edge:vi-VN-HoaiMyNeural').slice(0, 60),
          nhac: String(nhac ?? 'tuoi_sang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 35) || 0)),
          read_opts: read_opts !== false,
          bilingual: bilingual !== false,
          en_voice: String(en_voice || 'en-US-AriaNeural').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 40) || 'en-US-AriaNeural',
          use_muse: use_muse !== false,
          foley: foley !== false,
          tighten: tighten !== false,
        });
        const r = await gh(env, `/actions/workflows/${DV_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/dv\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'dv', DV_WF));
      k = p.match(/^\/dv\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|sheet|kenh|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'dv');
      if (p === '/api/dv/ds') return json(await dsPhim(env, new URL(req.url), 'dv-', i => ({ ngang: !!i.file_ngang, khung: i.khung || (i.file_ngang ? 'ca_hai' : 'doc'), questions: i.questions || 0, has_sheet: !!i.has_sheet, has_kenh: !!i.has_kenh, qa: i.qa || null, qa_audio: i.qa_audio || null, dang_kenh: i.dang_kenh || '' })));
      if (p === '/api/dv/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/dv-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/dv-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- ĐỐI THOẠI / PODCAST 2 GIỌNG ----------
      if (p === '/api/dt/tao' && req.method === 'POST') {
        const { script, khung, voice_a, voice_b, nhac, nhac_vol, subs, sub_style, foley, tighten } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({
          id,
          script,
          khung: ['doc', 'ngang', 'ca_hai'].includes(khung) ? khung : 'doc',
          voice_a: String(voice_a || 'edge:vi-VN-NamMinhNeural').slice(0, 60),
          voice_b: String(voice_b || 'edge:vi-VN-HoaiMyNeural').slice(0, 60),
          nhac: String(nhac ?? 'nhe_nhang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 35) || 0)),
          subs: subs !== false,
          sub_style: sub_style === 'pop' ? 'pop' : 'chunk',
          foley: foley !== false,
          tighten: tighten !== false,
        });
        const r = await gh(env, `/actions/workflows/${DT_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/dt\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'dt', DT_WF));
      k = p.match(/^\/dt\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|sheet|kenh|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'dt');
      if (p === '/api/dt/ds') return json(await dsPhim(env, new URL(req.url), 'dt-', i => ({ ngang: !!i.file_ngang, khung: i.khung || (i.file_ngang ? 'ca_hai' : 'doc'), turns: i.turns || 0, has_sheet: !!i.has_sheet, has_kenh: !!i.has_kenh, qa: i.qa || null, qa_audio: i.qa_audio || null, dang_kenh: i.dang_kenh || '' })));
      if (p === '/api/dt/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/dt-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/dt-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- TOÁN MANIM (3Blue1Brown, không cần TeXLive) ----------
      if (p === '/api/mn/tao' && req.method === 'POST') {
        const { script, khung, voice, nhac, nhac_vol, subs, sub_style } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({
          id,
          script,
          khung: ['doc', 'ngang', 'ca_hai'].includes(khung) ? khung : 'doc',
          voice: String(voice || 'edge:vi-VN-HoaiMyNeural').slice(0, 60),
          nhac: String(nhac ?? 'nhe_nhang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 30) || 0)),
          subs: subs !== false,
          sub_style: sub_style === 'pill' ? 'pill' : 'viral',
        });
        const r = await gh(env, `/actions/workflows/${MN_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/mn\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'mn', MN_WF));
      k = p.match(/^\/mn\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'mn');
      if (p === '/api/mn/ds') return json(await dsPhim(env, new URL(req.url), 'mn-', i => ({ ngang: !!i.file_ngang, khung: i.khung || (i.file_ngang ? 'ca_hai' : 'doc'), steps: i.steps || 0 })));
      if (p === '/api/mn/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/mn-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/mn-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- LỒNG TIẾNG VIỆT THEO PHỤ ĐỀ SRT ----------
      if (p === '/api/lt/tao' && req.method === 'POST') {
        const { title, srt, video_url, khung, voice, max_speed, orig_vol, nhac, nhac_vol, burn_subs } = await req.json();
        if (!srt || !String(srt).includes('-->')) return err('Phụ đề SRT không hợp lệ (thiếu mốc thời gian -->).');
        if (String(srt).length > 50000) return err('File phụ đề quá lớn.');
        const vurl = String(video_url || '').trim();
        if (vurl && !/^https?:\/\//i.test(vurl)) return err('Link video gốc phải bắt đầu bằng http:// hoặc https://.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({
          id,
          title: String(title || '').trim().slice(0, 80),
          srt: String(srt),
          video_url: vurl.slice(0, 500),
          khung: khung === 'doc' ? 'doc' : 'ngang',
          voice: String(voice || 'edge:vi-VN-HoaiMyNeural').slice(0, 60),
          max_speed: Math.max(1.0, Math.min(2.0, Number(max_speed ?? 1.35) || 1.35)),
          orig_vol: Math.max(0, Math.min(100, Number(orig_vol ?? 15) || 0)),
          nhac: String(nhac ?? 'tat').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 20) || 0)),
          burn_subs: burn_subs !== false,
        });
        const r = await gh(env, `/actions/workflows/${LT_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh lồng tiếng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/lt\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'lt', LT_WF));
      k = p.match(/^\/lt\/v\/([a-z0-9]+)(?:\/(tai|bia|audio))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'lt');
      if (p === '/api/lt/ds') return json(await dsPhim(env, new URL(req.url), 'lt-', i => ({ cues: i.cues || 0, has_source_video: !!i.has_source_video })));
      if (p === '/api/lt/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/lt-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/lt-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- ĐẦU ĐẬU 2.5D (nhân vật Đầu Đậu + nền Muse + Pop từng từ) ----------
      if (p === '/api/dd/tao' && req.method === 'POST') {
        const { script, khung, voice, sub_style, stage_3d, nhac, nhac_vol, tighten, use_muse, foley } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const VALID_STAGES = ['auto', 'lop_hoc', 'san_truong', 'phong_nha', 'dau_truong', 'cong_vien', 'lai_muse'];
        const job = JSON.stringify({
          id,
          script,
          khung: ['doc', 'ngang', 'ca_hai'].includes(khung) ? khung : 'doc',
          voice: String(voice || 'edge:vi-VN-HoaiMyNeural').slice(0, 60),
          sub_style: ['pop', 'viral', 'off'].includes(sub_style) ? sub_style : 'pop',
          stage_3d: VALID_STAGES.includes(stage_3d) ? stage_3d : 'auto',
          nhac: String(nhac ?? 'nhe_nhang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 35) || 0)),
          tighten: tighten !== false,
          use_muse: use_muse !== false,
          foley: foley !== false,
        });
        const r = await gh(env, `/actions/workflows/${DD_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng Đầu Đậu (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/dd\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'dd', DD_WF));
      k = p.match(/^\/dd\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|sheet|kenh|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'dd');
      if (p === '/api/dd/ds') return json(await dsPhim(env, new URL(req.url), 'dd-', i => ({ ngang: !!i.file_ngang, khung: i.khung || (i.file_ngang ? 'ca_hai' : 'doc'), beats: i.beats || 0, has_sheet: !!i.has_sheet, has_kenh: !!i.has_kenh, qa: i.qa || null, qa_audio: i.qa_audio || null, dang_kenh: i.dang_kenh || '' })));
      if (p === '/api/dd/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/dd-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/dd-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- BRAND KIT DÙNG CHUNG ----------
      if (p === '/api/brand' && req.method === 'GET') {
        const def = { name: 'THITONG.IO.VN', tagline: 'Cổng Luyện Thi Tiểu Học Miễn Phí', primary: '#f59e0b', accent: '#1d4ed8', cta: 'Luyện miễn phí tại thitong.io.vn', handle: '@thitong.io.vn' };
        const r = await rawFile(env, 'engine/brand_kit.json');
        if (!r.ok) return json(def);
        try { return json({ ...def, ...(await r.json()) }); } catch (e) { return json(def); }
      }
      if (p === '/api/brand' && req.method === 'POST') {
        const b = await req.json();
        const hexOk = (s, fb) => /^#[0-9a-fA-F]{6}$/.test(String(s || '')) ? String(s) : fb;
        const bk = {
          name: String(b.name || 'THITONG.IO.VN').trim().slice(0, 40),
          tagline: String(b.tagline || '').trim().slice(0, 80),
          primary: hexOk(b.primary, '#f59e0b'),
          accent: hexOk(b.accent, '#1d4ed8'),
          cta: String(b.cta || '').trim().slice(0, 80),
          handle: String(b.handle || '').trim().slice(0, 40),
        };
        const cur = await ghJson(env, '/contents/engine/brand_kit.json');
        const r = await gh(env, '/contents/engine/brand_kit.json', {
          method: 'PUT',
          body: JSON.stringify({ message: 'Brand Kit: cập nhật', content: b64utf8(JSON.stringify(bk, null, 2) + '\n'), sha: cur && cur.sha }),
        });
        if (!r.ok) return err('Không lưu được Brand Kit: ' + r.status, 500);
        return json({ ok: true, brand: bk });
      }
      // ---------- KHO CÔNG THỨC ĐỐI THỦ (STYLE PRESETS) ----------
      if (p === '/api/presets' && req.method === 'GET') {
        const r = await rawFile(env, 'engine/style_presets.json');
        if (!r.ok) return json({ items: [] });
        try {
          const d = await r.json();
          return json({ items: Array.isArray(d.items) ? d.items : [] });
        } catch (e) {
          return json({ items: [] });
        }
      }
      if (p === '/api/presets' && req.method === 'POST') {
        const b = await req.json();
        const name = String(b.name || '').trim().slice(0, 80);
        if (name.length < 2) return err('Tên công thức quá ngắn.');
        const slugId = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase().replace(/[^a-z0-9_]+/g, '_').replace(/^_|_$/g, '').slice(0, 42) || ('preset_' + Date.now().toString(36));
        const validModes = ['kham_pha', 'kham_pha_xep_giay', 'dau_dau', 'do_vui', 'so_do', 'mat_cat'];
        const palette = Array.isArray(b.palette)
          ? b.palette.map(x => String(x || '').trim()).filter(x => /^#[0-9a-fA-F]{6}$/.test(x)).slice(0, 5)
          : [];
        const entry = {
          id: slugId(b.id || name),
          name,
          mode: validModes.includes(b.mode) ? b.mode : 'kham_pha',
          source: String(b.source || 'Học từ đối thủ').trim().slice(0, 120),
          hook_rule: String(b.hook_rule || '').trim().slice(0, 400),
          pacing_rule: String(b.pacing_rule || '').trim().slice(0, 400),
          visual_style: String(b.visual_style || '').trim().slice(0, 600),
          camera_rule: String(b.camera_rule || '').trim().slice(0, 400),
          caption_rule: String(b.caption_rule || '').trim().slice(0, 300),
          palette,
          part_list: Array.isArray(b.part_list) ? b.part_list.map(x => String(x || '').trim().slice(0, 180)).filter(Boolean).slice(0, 12) : [],
          beat_formula: String(b.beat_formula || '').trim().slice(0, 600),
          prompt_addon: String(b.prompt_addon || '').trim().slice(0, 400),
          render_dna: cleanRenderDna(b.render_dna),
        };
        const cur = await ghJson(env, '/contents/engine/style_presets.json');
        let list = [];
        if (cur && cur.content) {
          try {
            const parsed = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(cur.content.replace(/\n/g, '')), c => c.charCodeAt(0))));
            list = Array.isArray(parsed.items) ? parsed.items : [];
          } catch (e) { list = []; }
        }
        const next = [entry, ...list.filter(x => x && x.id !== entry.id)].slice(0, 40);
        const r = await gh(env, '/contents/engine/style_presets.json', {
          method: 'PUT',
          body: JSON.stringify({ message: 'Style presets: lưu ' + entry.id, content: b64utf8(JSON.stringify({ items: next }, null, 2) + '\n'), sha: cur && cur.sha }),
        });
        if (!r.ok) return err('Không lưu được công thức: ' + r.status, 500);
        return json({ ok: true, item: entry, items: next });
      }
      if (p === '/api/presets/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9_]/g, '');
        if (!id) return err('Thiếu mã công thức.');
        const cur = await ghJson(env, '/contents/engine/style_presets.json');
        if (!cur || !cur.content) return json({ ok: true, items: [] });
        let list = [];
        try {
          const parsed = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(cur.content.replace(/\n/g, '')), c => c.charCodeAt(0))));
          list = Array.isArray(parsed.items) ? parsed.items : [];
        } catch (e) { list = []; }
        const next = list.filter(x => x && x.id !== id);
        const r = await gh(env, '/contents/engine/style_presets.json', {
          method: 'PUT',
          body: JSON.stringify({ message: 'Style presets: xóa ' + id, content: b64utf8(JSON.stringify({ items: next }, null, 2) + '\n'), sha: cur.sha }),
        });
        if (!r.ok) return err('Không xóa được công thức: ' + r.status, 500);
        return json({ ok: true, items: next });
      }
      // ---------- HỌC VIDEO ĐỐI THỦ (FB / YT / TikTok / IG -> DNA & Prompt) ----------
      if (p === '/api/hv/tao' && req.method === 'POST') {
        const { url, target_mode, new_topic } = await req.json();
        const link = String(url || '').trim();
        let okUrl = false;
        try {
          const u = new URL(link);
          const h = u.hostname.toLowerCase();
          const allow = ['facebook.com', 'fb.watch', 'fb.com', 'youtube.com', 'youtu.be', 'tiktok.com', 'instagram.com'];
          okUrl = (u.protocol === 'http:' || u.protocol === 'https:') && allow.some(d => h === d || h.endsWith('.' + d));
        } catch (e) { okUrl = false; }
        if (!okUrl) return err('Hãy dán link hợp lệ từ Facebook (Reels/Watch/fb.watch), YouTube Shorts, TikTok hoặc Instagram.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const validModes = ['auto', 'kham_pha', 'kham_pha_xep_giay', 'dau_dau', 'do_vui', 'so_do', 'mat_cat'];
        const job = JSON.stringify({
          id,
          url: link.slice(0, 800),
          target_mode: validModes.includes(target_mode) ? target_mode : 'auto',
          new_topic: String(new_topic || '').trim().slice(0, 300),
        });
        const r = await gh(env, `/actions/workflows/${HV_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh phân tích (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/hv\/trangthai\/([a-z0-9]+)$/);
      if (k) {
        const rel = await ghJson(env, `/releases/tags/hv-${k[1]}`);
        if (rel) {
          let info = {};
          try { info = JSON.parse(rel.body || '{}'); } catch (e) { info = {}; }
          return json(info.ok ? { state: 'xong', info } : { state: 'loi', error: info.error || 'Không phân tích được video.' });
        }
        return json(await status(env, k[1], 'hv', HV_WF));
      }
      k = p.match(/^\/hv\/v\/([a-z0-9]+)\/(sheet|sheet2|sheet3|txt)$/);
      if (k) {
        const rel = await ghJson(env, `/releases/tags/hv-${k[1]}`);
        const targetMap = { sheet: 'contact_sheet.jpg', sheet2: 'contact_sheet_2.jpg', sheet3: 'contact_sheet_3.jpg', txt: 'phan_tich.txt' };
        const target = targetMap[k[2]];
        const asset = ((rel && rel.assets) || []).find(a => a.name === target);
        if (!asset) return new Response('Chưa có tệp', { status: 404 });
        const r = await gh(env, `/releases/assets/${asset.id}`, { headers: { accept: 'application/octet-stream' } });
        const ct = k[2] === 'txt' ? 'text/plain; charset=utf-8' : 'image/jpeg';
        return new Response(r.body, { headers: { 'content-type': ct, 'cache-control': 'private, max-age=3600' } });
      }
      if (p === '/api/hv/ds') {
        return json(await dsPhim(env, new URL(req.url), 'hv-', i => ({
          url: i.url || '',
          platform: i.platform || '',
          duration: i.duration || 0,
          aspect: i.aspect || '',
          scene_count: i.scene_count || 0,
          avg_shot_sec: i.avg_shot_sec || 0,
          words_per_sec: i.words_per_sec || 0,
          motion_score: i.motion_score || 0,
          recommended_mode: i.recommended_mode || 'kham_pha',
          palette: i.palette || [],
          render_dna: i.render_dna || null,
          hook_3s: i.hook_3s || '',
          has_sheet: !!i.has_sheet,
          sheet_count: i.sheet_count || (i.has_sheet ? 1 : 0),
          frame_count: i.frame_count || 0,
          scene_breakdown: Array.isArray(i.scene_breakdown) ? i.scene_breakdown : [],
          has_txt: !!i.has_txt,
          analysis_prompt: i.analysis_prompt || '',
        })));
      }
      if (p === '/api/hv/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/hv-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/hv-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- SƠ ĐỒ ĐỘNG & ISOMETRIC 2.5D ----------
      if (p === '/api/sd/tao' && req.method === 'POST') {
        const { script, khung, sub_style, voice, nhac, nhac_vol, tighten, foley } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({
          id, script,
          khung: ['doc', 'ngang', 'ca_hai'].includes(khung) ? khung : 'doc',
          sub_style: ['pop', 'viral', 'off'].includes(sub_style) ? sub_style : 'pop',
          voice: String(voice || 'edge:vi-VN-HoaiMyNeural').slice(0, 60),
          nhac: String(nhac ?? 'nhe_nhang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 32) || 0)),
          tighten: tighten !== false,
          foley: foley !== false,
        });
        const r = await gh(env, `/actions/workflows/${SD_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng Sơ đồ (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/sd\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'sd', SD_WF));
      k = p.match(/^\/sd\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|sheet|kenh|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'sd');
      if (p === '/api/sd/ds') return json(await dsPhim(env, new URL(req.url), 'sd-', i => ({ ngang: !!i.file_ngang, khung: i.khung || 'doc', scenes: i.scenes || 0, has_sheet: !!i.has_sheet, has_kenh: !!i.has_kenh, qa: i.qa || null, qa_audio: i.qa_audio || null, dang_kenh: i.dang_kenh || '' })));
      if (p === '/api/sd/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/sd-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/sd-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- HOẠT HÌNH MẶT CẮT 2D LAI (VECTOR + MUSE + 3 TẦNG) ----------
      if (p === '/api/mc/tao' && req.method === 'POST') {
        const { script, khung, sub_style, palette, day, voice, nhac, nhac_vol, tighten, use_muse, foley, render_dna, style_override, reuse_from } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 45000) return err('Kịch bản quá dài.');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const validPals = ['tan_hoa', 'sa_mac', 'dai_duong', 'dong_que', 'khoa_hoc'];
        const validDays = ['dat', 'bien', 'co_the', 'ky_thuat', 'hoc_duong'];
        const dna = cleanRenderDna(render_dna);
        const jobObj = {
          id, script,
          khung: ['doc', 'ngang', 'ca_hai'].includes(khung) ? khung : 'doc',
          sub_style: ['viral', 'pop', 'off'].includes(sub_style) ? sub_style : 'viral',
          palette: validPals.includes(palette) ? palette : 'tan_hoa',
          day: validDays.includes(day) ? day : 'dat',
          voice: String(voice || 'edge:vi-VN-HoaiMyNeural').slice(0, 60),
          nhac: String(nhac ?? 'nhe_nhang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 30) || 0)),
          tighten: tighten !== false,
          use_muse: use_muse !== false,
          foley: foley !== false,
        };
        if (dna) jobObj.render_dna = dna;
        const stOv = String(style_override || '').trim().slice(0, 600);
        if (stOv) jobObj.style_override = stOv;
        const reuseId = String(reuse_from || '').trim().toLowerCase();
        if (/^[a-z0-9]{4,32}$/.test(reuseId)) jobObj.reuse_from = reuseId;
        const job = JSON.stringify(jobObj);
        const r = await gh(env, `/actions/workflows/${MC_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng Mặt cắt 2D (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/mc\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'mc', MC_WF));
      k = p.match(/^\/mc\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|sheet|qa_scenes|kenh|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'mc');
      if (p === '/api/mc/ds') return json(await dsPhim(env, new URL(req.url), 'mc-', i => ({ ngang: !!i.file_ngang, khung: i.khung || 'doc', day: i.day || 'dat', scenes: i.scenes || 0, muse_ok: i.muse_ok || 0, subjects_ok: i.subjects_ok || 0, puppets_ok: i.puppets_ok || 0, parts_ok: i.parts_ok || 0, reused_ok: i.reused_ok || 0, reuse_from: i.reuse_from || '', has_sheet: !!i.has_sheet, has_qa_scenes: !!i.has_qa_scenes, has_kenh: !!i.has_kenh, qa: i.qa || null, qa_audio: i.qa_audio || null, dang_kenh: i.dang_kenh || '' })));
      if (p === '/api/mc/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/mc-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/mc-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      // ---------- TỔNG KẾT WRAPPED & CSV HÀNG LOẠT ----------
      if (p === '/api/tk/tao' && req.method === 'POST') {
        const b = await req.json();
        const batch_csv = String(b.batch_csv || '').slice(0, 12000);
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({
          id,
          data: b.data || null,
          batch_csv,
          khung: b.khung === 'ngang' ? 'ngang' : 'doc',
          theme: ['tuoi_sang', 'vu_tru', 'vang_kim'].includes(b.theme) ? b.theme : 'tuoi_sang',
          voice: String(b.voice || 'edge:vi-VN-HoaiMyNeural').slice(0, 60),
          use_voice: b.use_voice !== false && b.voice !== 'none',
          nhac: String(b.nhac ?? 'tuoi_sang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat',
          nhac_vol: Math.max(0, Math.min(100, Number(b.nhac_vol ?? 40) || 0)),
          tighten: b.tighten !== false,
          foley: b.foley !== false,
        });
        const r = await gh(env, `/actions/workflows/${TK_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng Wrapped (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      k = p.match(/^\/api\/tk\/trangthai\/([a-z0-9]+)$/);
      if (k) return json(await status(env, k[1], 'tk', TK_WF));
      k = p.match(/^\/tk\/v\/([a-z0-9]+)(?:\/(tai|bia|bia_ngang|sheet|kenh|zip|ngang|ngang_tai))?$/);
      if (k) return videoProxy(req, env, k[1], k[2] === 'tai' ? '1' : k[2] || '', 'tk');
      if (p === '/api/tk/ds') return json(await dsPhim(env, new URL(req.url), 'tk-', i => ({ khung: i.khung || 'doc', batch_count: i.batch_count || 1, has_zip: !!i.has_zip, has_sheet: !!i.has_sheet, has_kenh: !!i.has_kenh, qa: i.qa || null, qa_audio: i.qa_audio || null, dang_kenh: i.dang_kenh || '' })));
      if (p === '/api/tk/xoa' && req.method === 'POST') {
        const id = String((await req.json()).id || '').replace(/[^a-z0-9]/g, '');
        const rel = id && await ghJson(env, `/releases/tags/tk-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/tk-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      if (p === '/api/kho') return json({ ...(await khoData(env)), ai: !!env.CLAUDE_KEY, link: !!env.SUPADATA_KEY });
      let m = p.match(/^\/img\/a\/truong\/([a-z0-9_]+)\/([a-z0-9_]+\.(jpe?g|png|webp))$/i);
      if (m) {
        const r = await rawFile(env, `engine/assets/truong/${m[1]}/${m[2]}`);
        if (!r.ok) return new Response('Không có ảnh', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': m[3].toLowerCase() === 'png' ? 'image/png' : 'image/jpeg', 'cache-control': 'private, max-age=604800' } });
      }
      m = p.match(/^\/api\/truong\/([a-z0-9_]+)$/);
      if (m && req.method === 'GET') {
        const r = await rawFile(env, `truong_data/${m[1]}.json`);
        return json(r.ok ? await r.json() : {});
      }
      if (p === '/api/truong-anh' && req.method === 'POST') {
        const { school, name, b64 } = await req.json();
        const sid = String(school || '').toLowerCase().replace(/[^a-z0-9_]/g, '_').slice(0, 40);
        const nm = String(name || '').toLowerCase().replace(/[^a-z0-9_]/g, '_').slice(0, 40);
        if (!sid || !nm || !b64) return err('Thiếu trường, tên ảnh hoặc ảnh.');
        const path = `engine/assets/truong/${sid}/${nm}.jpg`;
        const old = await ghJson(env, `/contents/${path}`);
        const r = await gh(env, `/contents/${path}`, { method: 'PUT', body: JSON.stringify({ message: `Ảnh trường ${sid}: ${nm}`, content: b64, sha: old && old.sha }) });
        if (!r.ok) return err('Không lưu được ảnh: ' + r.status, 500);
        KHO_MEMO = null;
        return json({ ok: true, file: `${nm}.jpg` });
      }
      // ---------- nhạc nền: danh sách, nghe thử, tải nhạc của mình lên ----------
      if (p === '/api/nhac' && req.method === 'GET') {
        const [dir, ds] = await Promise.all([ghJson(env, '/contents/engine/assets/nhac'), rawFile(env, 'engine/assets/nhac/_danh_sach.json')]);
        const meta = ds.ok ? await ds.json().catch(() => ({})) : {};
        const files = (dir || []).map(f => f.name).filter(n => /\.(m4a|mp3|aac|wav|ogg)$/i.test(n));
        const list = files.map(f => { const k = f.replace(/\.[^.]+$/, ''); const m = meta[k] || {}; return { key: k, file: f, ten: m.ten || k.replace(/_/g, ' '), mo_ta: m.mo_ta || 'Nhạc tải lên', tu_soan: !!m.tu_soan }; })
          .sort((a, b) => (b.tu_soan - a.tu_soan) || (a.key === 'nhe_nhang' ? -1 : 0));
        return json({ list });
      }
      m = p.match(/^\/a\/nhac\/([a-z0-9_]+\.(m4a|mp3|aac|wav|ogg))$/i);
      if (m) {
        const r = await rawFile(env, `engine/assets/nhac/${m[1]}`);
        if (!r.ok) return new Response('Không có', { status: 404 });
        const ct = { m4a: 'audio/mp4', mp3: 'audio/mpeg', aac: 'audio/aac', wav: 'audio/wav', ogg: 'audio/ogg' }[m[2].toLowerCase()];
        return new Response(r.body, { headers: { 'content-type': ct, 'cache-control': 'private, max-age=86400' } });
      }
      if (p === '/api/nhac' && req.method === 'POST') {
        const b = await req.json();
        const ext = String(b.ext || '').toLowerCase().replace(/[^a-z0-9]/g, '');
        if (!['m4a', 'mp3', 'aac', 'wav', 'ogg'].includes(ext)) return err('Chỉ nhận file nhạc mp3, m4a, aac, wav, ogg.');
        const ten = String(b.ten || '').trim().slice(0, 50);
        const key = 'tl_' + ten.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 40);
        if (key === 'tl_') return err('Đặt tên cho bài nhạc.');
        if (!b.b64 || b.b64.length > 20e6) return err('File trống hoặc quá lớn (tối đa khoảng 14 MB).');
        let r = await gh(env, `/contents/engine/assets/nhac/${key}.${ext}`, { method: 'PUT', body: JSON.stringify({ message: `Nhạc nền: thêm ${ten}`, content: b.b64 }) });
        if (!r.ok) return err('Không lưu được nhạc: ' + r.status, 500);
        const cur = await ghJson(env, '/contents/engine/assets/nhac/_danh_sach.json');
        const meta = cur ? JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(cur.content.replace(/\n/g, '')), c => c.charCodeAt(0)))) : {};
        meta[key] = { ten, mo_ta: String(b.nguon || 'Nhạc tải lên').slice(0, 120) };
        await gh(env, '/contents/engine/assets/nhac/_danh_sach.json', { method: 'PUT', body: JSON.stringify({ message: `Nhạc nền: ghi tên ${ten}`, content: b64utf8(JSON.stringify(meta, null, 1)), sha: cur && cur.sha }) });
        return json({ ok: true, key });
      }
      // ---------- kho hình: thêm ảnh (1 hình hoặc lưới 2x2), xoá ảnh, xem ảnh đang xử lý ----------
      if (p === '/api/kho-them' && req.method === 'POST') {
        const b = await req.json();
        const ext = String(b.ext || 'png').toLowerCase().replace(/[^a-z]/g, '');
        if (!['png', 'jpg', 'jpeg', 'webp'].includes(ext)) return err('Chỉ nhận ảnh png, jpg, webp.');
        const names = (Array.isArray(b.names) ? b.names : []).map(x => String(x || '').trim().slice(0, 60));
        if (!b.b64) return err('Chưa có ảnh.');
        if (b.b64.length > 14e6) return err('Ảnh quá lớn (tối đa khoảng 10 MB).');
        if (!names.some(x => x && x !== '-')) return err('Hãy đặt tên cho hình (VD: phỏng vấn visa).');
        const tu_khoa = (Array.isArray(b.tu_khoa) ? b.tu_khoa : []).map(a => (Array.isArray(a) ? a : String(a || '').split(',')).map(x => String(x).trim()).filter(Boolean).slice(0, 8));
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const meta = { names, grid: !!b.grid, tu_khoa };
        // ghi file mô tả trước, ảnh sau (ảnh lên mới chạy xử lý)
        let r = await gh(env, `/contents/engine/assets/kho_moi/${id}.json`, { method: 'PUT', body: JSON.stringify({ message: `Kho: mô tả ${id}`, content: b64utf8(JSON.stringify(meta)) }) });
        if (!r.ok) return err('Không lưu được: ' + r.status, 500);
        r = await gh(env, `/contents/engine/assets/kho_moi/${id}.${ext}`, { method: 'PUT', body: JSON.stringify({ message: `Kho: thêm ${names.filter(x => x && x !== '-').join(', ')}`, content: b.b64 }) });
        if (!r.ok) return err('Không lưu được ảnh: ' + r.status, 500);
        KHO_MEMO = null;
        return json({ ok: true, id });
      }
      // ---------- ô chưa có hình hợp: AI chọn trong kho hoặc chọn đồ vật để trang tự ghép; hình ghép lưu thẳng vào kho ----------
      if (p === '/api/kho-chon' && req.method === 'POST') {
        const lenh = String((await req.json()).lenh || '');
        if (lenh.length < 200 || lenh.length > 40000) return err('Câu lệnh chọn hình không hợp lệ.');
        if (!env.AI) return err('Chưa bật máy tự chọn hình.', 503);
        const { t, loi } = await goiAI(env, lenh, x => /^\W*Ô\s*\d+\s*[:=]/imu.test(x));
        return t ? json({ ok: true, chon: t }) : err('Máy chọn hình đang bận hoặc hết lượt miễn phí hôm nay (' + loi + ').', 503);
      }
      if (p === '/api/kho-ve' && req.method === 'POST') {
        const b = await req.json(), nm = String(b.name || '').toLowerCase().replace(/[^a-z0-9_]/g, '').slice(0, 60), im = String(b.b64 || '');
        if (!/^ve_[a-z0-9]/.test(nm) || !im.startsWith('iVBOR')) return err('Hình không hợp lệ.');
        if (im.length > 4e6) return err('Hình quá lớn.');
        const path = `/contents/engine/assets/kho/${nm}.png`, old = await ghJson(env, path);
        if (!old) {
          const r = await gh(env, path, { method: 'PUT', body: JSON.stringify({ message: `Kho: máy vẽ ${nm}`, content: im }) });
          if (!r.ok) return err('Không lưu được hình: ' + r.status, 500);
          for (let k = 0; k < 3; k++) {          // hai người cùng ghi thì đọc lại rồi ghi tiếp
            const mj = await ghJson(env, '/contents/engine/assets/kho/_tu_khoa.json'); if (!mj) break;
            const meta = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(mj.content.replace(/\n/g, '')), c => c.charCodeAt(0))));
            meta[nm] = { ten: String(b.ten || nm).slice(0, 80), tu_khoa: (Array.isArray(b.tu_khoa) ? b.tu_khoa : []).map(x => String(x).trim().slice(0, 40)).filter(Boolean).slice(0, 8), may_ve: 1 };
            if ((await gh(env, '/contents/engine/assets/kho/_tu_khoa.json', { method: 'PUT', body: JSON.stringify({ message: `Kho: từ khoá ${nm}`, content: b64utf8(JSON.stringify(meta, null, 1)), sha: mj.sha }) })).ok) break;
          }
        }
        KHO_MEMO = null;
        return json({ ok: true, name: nm });
      }
      if (p === '/api/kho-muse' && req.method === 'POST') {
        const b = await req.json();
        const raw = Array.isArray(b.items) ? b.items : [];
        const clean = raw.map(it => ({
          t: String((it && it.t) || '').trim().slice(0, 60),
          y: String((it && it.y) || '').trim().slice(0, 200),
        })).filter(it => it.t).slice(0, 10);
        if (!clean.length) return err('Chưa có hình nào cần vẽ.');
        const style = String(b.style || '').trim().slice(0, 240);
        const r = await gh(env, `/actions/workflows/${MUSE_WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { items: JSON.stringify(clean), style } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh vẽ Muse (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        KHO_MEMO = null;
        return json({ ok: true, n: clean.length });
      }
      if (p === '/api/kho-cho') {
        const [list, runs] = await Promise.all([
          ghJson(env, '/contents/engine/assets/kho_moi'),
          ghJson(env, `/actions/workflows/${MUSE_WF}/runs?per_page=5`),
        ]);
        const n = (list || []).filter(f => /\.(png|jpe?g|webp)$/i.test(f.name)).length;
        const muse = ((runs && runs.workflow_runs) || []).filter(r => r.status === 'queued' || r.status === 'in_progress').length;
        return json({ n, muse });
      }
      if (p === '/api/kho-xoa' && req.method === 'POST') {
        const { name } = await req.json();
        const nm = String(name || '').replace(/[^a-z0-9_]/g, '');
        const cur = await ghJson(env, `/contents/engine/assets/kho/${nm}.png`);
        if (!cur) return err('Không thấy hình này.', 404);
        await gh(env, `/contents/engine/assets/kho/${nm}.png`, { method: 'DELETE', body: JSON.stringify({ message: `Kho: xoá ${nm}`, sha: cur.sha }) });
        const mj = await ghJson(env, '/contents/engine/assets/kho/_tu_khoa.json');
        if (mj) {
          const meta = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(mj.content.replace(/\n/g, '')), c => c.charCodeAt(0))));
          if (meta[nm]) {
            delete meta[nm];
            await gh(env, '/contents/engine/assets/kho/_tu_khoa.json', { method: 'PUT', body: JSON.stringify({ message: `Kho: xoá từ khoá ${nm}`, content: b64utf8(JSON.stringify(meta, null, 1)), sha: mj.sha }) });
          }
        }
        KHO_MEMO = null;
        return json({ ok: true });
      }
      m = p.match(/^\/img\/kho\/([a-z0-9_]+)\.png$/);
      if (m) {
        const r = await rawFile(env, `engine/assets/kho/${m[1]}.png`);
        if (!r.ok) return new Response('Không có hình', { status: 404 });
        return new Response(r.body, { headers: { 'content-type': 'image/png', 'cache-control': 'private, max-age=604800' } });
      }
      if (p === '/api/giong' && req.method === 'GET') {
        const [rels, dir] = await Promise.all([ghJson(env, '/releases?per_page=100'), ghJson(env, '/contents/engine/assets/giong')]);
        let voices = [];
        for (const r of rels || []) {
          let info = {}; try { info = JSON.parse(r.body || '{}'); } catch (e) { /* bỏ qua */ }
          if (Array.isArray(info.voices) && info.voices.length) { voices = info.voices; break; }
        }
        const clones = (dir || []).map(f => f.name).filter(n => /\.(wav|mp3|m4a|aac|ogg|webm|mp4)$/i.test(n));
        return json({ voices, clones });
      }
      if (p === '/api/giong' && req.method === 'POST') {
        const { name, b64, ext } = await req.json();
        const safe = String(name || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D')
          .toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 40);
        const e = String(ext || 'm4a').toLowerCase().replace(/[^a-z0-9]/g, '');
        if (!safe || !b64) return err('Thiếu tên hoặc file ghi âm.');
        if (b64.length > 6_000_000) return err('File quá lớn, hãy ghi âm 10–15 giây thôi.');
        const path = `engine/assets/giong/${safe}.${e}`;
        const old = await ghJson(env, `/contents/${path}`);
        const r = await gh(env, `/contents/${path}`, { method: 'PUT', body: JSON.stringify({ message: 'Giọng mẫu: ' + safe, content: b64, sha: old && old.sha }) });
        if (!r.ok) return err('Không lưu được giọng: ' + r.status, 500);
        return json({ ok: true, file: `${safe}.${e}` });
      }
      if (p === '/api/viet' && req.method === 'POST') {
        if (!env.CLAUDE_KEY) return err('Chưa có khoá Claude API (CLAUDE_KEY). Tạm thời anh nhắn chủ đề cho Claude trong khung chat, hoặc dùng nút "Chép câu lệnh" với ChatGPT/Gemini.', 400);
        const { system, user } = await req.json();
        if (!system || !user) return err('Thiếu nội dung.');
        const kho = await khoData(env);
        const list = kho.names.map(n => `${n}: ${(kho.meta[n] && kho.meta[n].ten) || n.replace(/_/g, ' ')}`).join('\n');
        const sys = system + `\n\nKHO HÌNH (chọn hình hợp nhất cho mỗi Ô, ghi "@tên_hình" ở cuối dòng chữ to | chữ nhỏ; không lặp hình; Ô cuối dùng @logo):\n` + list +
          '\n\nTrả kịch bản (kể cả phần KIỂM TRA) trong MỘT khối ``` duy nhất.';
        return json(await claudeWrite(env, sys, user));
      }
      if (p === '/api/nghethu' && req.method === 'GET') {
        const rel = await ghJson(env, '/releases/tags/giong-mau');
        if (!rel) {
          const runs = await ghJson(env, '/actions/workflows/nghe-thu.yml/runs?per_page=1');
          const run = runs && runs.workflow_runs && runs.workflow_runs[0];
          return json({ items: [], running: !!(run && run.status !== 'completed'), at: null });
        }
        const meta = (rel.assets || []).find(a => a.name === 'giong.json');
        let list = [];
        if (meta) {
          const r = await gh(env, `/releases/assets/${meta.id}`, { headers: { accept: 'application/octet-stream' } });
          try { list = await r.json(); } catch (e) { list = []; }
        }
        const ids = Object.fromEntries((rel.assets || []).map(a => [a.name, a.id]));
        const runs = await ghJson(env, '/actions/workflows/nghe-thu.yml/runs?per_page=1');
        const run = runs && runs.workflow_runs && runs.workflow_runs[0];
        return json({ items: list.filter(x => ids[x.file]).map(x => ({ label: x.label, id: ids[x.file] })), at: rel.created_at,
          running: !!(run && run.status !== 'completed') });
      }
      if (p === '/api/nghethu' && req.method === 'POST') {
        const r = await gh(env, '/actions/workflows/nghe-thu.yml/dispatches', { method: 'POST', body: JSON.stringify({ ref: 'main' }) });
        if (!r.ok) return err('GitHub không nhận lệnh (' + r.status + ')', 502);
        return json({ ok: true });
      }
      m = p.match(/^\/a\/giong\/(\d+)$/);
      if (m) {
        const r = await gh(env, `/releases/assets/${m[1]}`, { headers: { accept: 'application/octet-stream' }, redirect: 'manual' });
        const loc = r.headers.get('location');
        const range = req.headers.get('range');
        const src = loc ? await fetch(loc, { headers: range ? { range } : {} }) : r;
        const h = new Headers({ 'content-type': 'audio/mp4', 'accept-ranges': 'bytes', 'cache-control': 'private, max-age=86400' });
        for (const k of ['content-length', 'content-range']) { const v = src.headers.get(k); if (v) h.set(k, v); }
        return new Response(src.body, { status: src.status === 206 ? 206 : 200, headers: h });
      }
      if (p === '/api/chep-loi' && req.method === 'POST') {
        const { url } = await req.json();
        const link = String(url || '').trim();
        if (!/^https?:\/\/([a-z0-9-]+\.)*(tiktok\.com|facebook\.com|fb\.watch|youtube\.com|youtu\.be|instagram\.com)\//i.test(link))
          return err('Hãy dán link video TikTok, Facebook, YouTube hoặc Instagram.');
        if (!env.SUPADATA_KEY) return err('Chưa gắn khoá lấy lời video (SUPADATA_KEY). Tạm thời anh tự dán lời video vào ô bên dưới (hoặc nhờ Claude trong chat chép lời từ file video).');
        try { return json(await getTranscript(env, link)); } catch (e) { return err(String(e.message || e), 502); }
      }
      m = p.match(/^\/api\/chep-loi\/([A-Za-z0-9_-]{4,80})$/);
      if (m) {
        if (!env.SUPADATA_KEY) return err('Chưa gắn khoá lấy lời video.');
        try { return json(await hoiTranscript(env, m[1])); } catch (e) { return err(String(e.message || e), 422); }
      }
      if (p === '/api/mau-truong') {
        const r = await rawFile(env, 'KICH_BAN_TRUONG_MAU.txt');
        return new Response(r.ok ? await r.text() : '', { headers: { 'content-type': 'text/plain; charset=utf-8' } });
      }
      if (p === '/api/phatam' && req.method === 'GET') return json((await phatAm(env)).map);
      if (p === '/api/phatam' && req.method === 'POST') {
        const body = await req.json();
        const { map, sha } = await phatAm(env);
        for (const [k, v] of Object.entries(body.add || {})) {
          const kk = String(k).trim(), vv = String(v).trim();
          if (kk && vv) map[kk] = vv;
        }
        for (const k of body.remove || []) delete map[k];
        const r = await gh(env, '/contents/engine/phat_am.json', {
          method: 'PUT',
          body: JSON.stringify({ message: 'Từ điển phát âm: cập nhật', content: b64utf8(JSON.stringify(map, null, 2) + '\n'), sha }),
        });
        if (!r.ok) return err('Không lưu được từ điển: ' + r.status, 500);
        return json({ ok: true, map });
      }
      if (p === '/api/tao' && req.method === 'POST') {
        const { script, voice, phone, cta, nhac, nhac_vol, mau, muse_auto, muse_mode, foley, tighten } = await req.json();
        if (!script || script.trim().length < 20) return err('Kịch bản quá ngắn.');
        if (script.length > 60000) return err('Kịch bản quá dài (tối đa khoảng 15 phút).');
        const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
        const job = JSON.stringify({ id, script, voice: voice || 'auto:nam', phone: String(phone || '').slice(0, 60), cta: cta !== false,
          nhac: String(nhac ?? 'nhe_nhang').replace(/[^a-z0-9_]/g, '').slice(0, 50) || 'tat', nhac_vol: Math.max(0, Math.min(100, Number(nhac_vol ?? 50) || 0)),
          mau: mau === 'het' ? 'het' : 'it', muse_mode: ['off', 'auto', 'all'].includes(muse_mode) ? muse_mode : (muse_auto ? 'auto' : 'off'), foley: foley !== false, tighten: tighten !== false });
        const r = await gh(env, `/actions/workflows/${WF}/dispatches`, {
          method: 'POST', body: JSON.stringify({ ref: 'main', inputs: { job_id: id, job } }),
        });
        if (!r.ok) return err('GitHub không nhận lệnh dựng (' + r.status + '): ' + (await r.text()).slice(0, 200), 502);
        return json({ ok: true, id });
      }
      m = p.match(/^\/api\/trangthai\/([a-z0-9]+)$/);
      if (m) return json(await status(env, m[1]));
      m = p.match(/^\/v\/([a-z0-9]+)(?:\/(tai|bia|sheet|kenh))?$/);
      if (m) return videoProxy(req, env, m[1], m[2] === 'tai' ? '1' : (m[2] || ''));
      if (p === '/api/ds') return json(await dsPhim(env, new URL(req.url), 'job-', i => ({ has_sheet: !!i.has_sheet, has_kenh: !!i.has_kenh, qa: i.qa_motion || null, dang_kenh: i.dang_kenh || '' })));
      if (p === '/api/xoa' && req.method === 'POST') {
        const { id } = await req.json();
        const rel = await ghJson(env, `/releases/tags/job-${id}`);
        if (rel) {
          await gh(env, `/releases/${rel.id}`, { method: 'DELETE' });
          await gh(env, `/git/refs/tags/job-${id}`, { method: 'DELETE' });
        }
        return json({ ok: true });
      }
      return err('Không tìm thấy', 404);
    } catch (e) {
      return err('Lỗi máy chủ: ' + (e && e.message || e), 500);
    }
  },
};
