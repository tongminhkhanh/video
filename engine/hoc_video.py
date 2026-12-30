# -*- coding: utf-8 -*-
"""Học Video Đối Thủ – Tải video công khai (Facebook Reels/Watch, fb.watch, YouTube Shorts,
TikTok, Instagram), đo nhịp cắt cảnh, trích bảng 5 màu, xuất lưới 12 khung hình,
chép lời faster-whisper và tạo Lệnh Giải Phẫu + JSON Công Thức để viết lại prompt.
KHÔNG lưu hoặc đăng lại file .mp4 của đối thủ.
Chạy: python engine/hoc_video.py job.json out_dir
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_FILE = os.path.join(HERE, 'assets', 'fonts', 'Montserrat.ttf')
FF = shutil.which('ffmpeg') or 'ffmpeg'
FP = shutil.which('ffprobe') or 'ffprobe'

CHROME_UA = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
)

SUPPORTED_HOSTS = (
    'facebook.com', 'fb.watch', 'fb.com',
    'youtube.com', 'youtu.be',
    'tiktok.com',
    'instagram.com',
)

MODE_RULES = {
    'kham_pha': (
        'Khám phá (ảnh Muse + 2.5D parallax)',
        'Định dạng: TÊN: / PHONG CÁCH: / từng cảnh gồm CẢNH: (tiếng Anh, không chữ/số/watermark), SỐ: (tùy chọn <= 10 ký tự), KỂ: (tiếng Việt, con số viết bằng chữ).',
    ),
    'kham_pha_xep_giay': (
        'Khám phá 3D Xếp giấy cử động (Pop-Up Book)',
        'Định dạng: TÊN: / CHẾ ĐỘ: xep_giay / PHONG CÁCH: / từng cảnh gồm CẢNH: (nền giấy thoáng giữa), CHỦ THỂ: <vật xếp giấy tách rời nền trắng> | DONG: bay_luon/boi_song/phong_len/lan_chay/bat_nay/xoay_vong, SỐ: (tùy chọn), KỂ:.',
    ),
    'dau_dau': (
        'Đầu Đậu 3D Toon-Inked (kiểu Ricks Clips)',
        'Định dạng: TÊN: / SÂN KHẤU: lop_hoc|san_truong|phong_nha|dau_truong|cong_vien|lai_muse / NHÂN VẬT: / từng lượt gồm DIỄN: <Tên> [bieu_cam: ..., tay: ...] | goc: toan_canh/can_mat/qua_vai/nghieng/goc_thap/hai_nguoi | nhan: ... và <Tên>: <lời thoại>.',
    ),
    'do_vui': (
        'Đố vui / Trắc nghiệm Shorts (thitong.io.vn)',
        'Định dạng: TÊN: / từng câu gồm CÂU: / A: / B: / C: / D: / ĐÁP ÁN: / GIẢI THÍCH: (ngắn gọn, dễ hiểu).',
    ),
    'so_do': (
        'Sơ đồ động & Isometric 2.5D',
        'Định dạng: TÊN: / từng cảnh gồm LOẠI: flow|chart|iso|vs / TIÊU ĐỀ: / MỤC: (các bước hoặc số liệu) / KỂ:.',
    ),
    'mat_cat': (
        'Mặt cắt 2D Lai (3 tầng trời / sân khấu cơ học / đất phụ đề)',
        'Định dạng: TÊN: / BẢNG MÀU: tan_hoa|sa_mac|dai_duong|dong_que|khoa_hoc / từng cảnh gồm TIÊU ĐỀ: / MÔ HÌNH: nha_phao|hang_dong|to_moi|gieng_nuoc|ruong_bac_thang|de_song|muse / NƯỚC: 0.2 -> 0.7 / HIỆU ỨNG: mua, khoi / CHÚ THÍCH: Nhãn @ x,y -> tx,ty / KỂ:.',
    ),
}


def log(*a):
    print(*a, flush=True)


def _font(sz, weight='Bold'):
    if os.path.exists(FONT_FILE):
        try:
            f = ImageFont.truetype(FONT_FILE, sz)
            try:
                f.set_variation_by_name(weight)
            except Exception:
                pass
            return f
        except Exception:
            pass
    return ImageFont.load_default()


def _host_matches(host):
    h = (host or '').lower().strip('.')
    if not h:
        return False
    return any(h == d or h.endswith('.' + d) for d in SUPPORTED_HOSTS)


def is_supported_url(url):
    """Chỉ chấp nhận link http/https thuộc Facebook, YouTube, TikTok hoặc Instagram."""
    s = (url or '').strip()
    if not s:
        return False
    try:
        u = urllib.parse.urlparse(s)
    except Exception:
        return False
    if u.scheme not in ('http', 'https'):
        return False
    return _host_matches(u.hostname)


def detect_platform(url):
    try:
        h = (urllib.parse.urlparse(url).hostname or '').lower()
    except Exception:
        return 'unknown'
    if h == 'fb.watch' or h.endswith('.fb.watch') or h == 'fb.com' or h.endswith('facebook.com'):
        return 'facebook'
    if h == 'youtu.be' or h.endswith('youtube.com'):
        return 'youtube'
    if h.endswith('tiktok.com'):
        return 'tiktok'
    if h.endswith('instagram.com'):
        return 'instagram'
    return 'unknown'


def resolve_redirect(url, timeout=12):
    """Mở link rút gọn fb.watch / facebook.com/share/ để lấy link video chuẩn cho yt-dlp."""
    plat = detect_platform(url)
    if plat != 'facebook' and 'vt.tiktok.com' not in url and 'vm.tiktok.com' not in url:
        return url
    try:
        req = urllib.request.Request(
            url,
            method='GET',
            headers={
                'User-Agent': CHROME_UA,
                'Accept': 'text/html,application/xhtml+xml',
                'Accept-Language': 'vi-VN,vi;q=0.9,en-US;q=0.8',
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = resp.geturl() or url
            if is_supported_url(final_url):
                return final_url
    except Exception:
        pass
    return url


def download_video(url, work_dir):
    """Tải video công khai (<= 720p, <= 80MB, <= 420s) bằng yt-dlp và trả về (mp4_path, title)."""
    if not is_supported_url(url):
        raise ValueError('Link chưa được hỗ trợ. Hãy dán link Facebook Reels/Watch, fb.watch, YouTube Shorts, TikTok hoặc Instagram.')

    real_url = resolve_redirect(url.strip())
    plat = detect_platform(real_url)
    log(f'Bóc link [{plat}]: {real_url[:110]}')

    out_tmpl = os.path.join(work_dir, 'src.%(ext)s')
    cmd = [
        sys.executable, '-m', 'yt_dlp',
        '--no-playlist',
        '--no-warnings',
        '--user-agent', CHROME_UA,
        '--add-header', 'Accept-Language: vi-VN,vi;q=0.9,en-US;q=0.8',
        '--max-filesize', '80m',
        '--match-filter', 'duration <= 420',
        '-f', 'bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720][ext=mp4]/b[ext=mp4]/b',
        '--merge-output-format', 'mp4',
        '--print-to-file', '%(title)s', os.path.join(work_dir, 'title.txt'),
        '--no-simulate',
        '-o', out_tmpl,
    ]
    cookies_b64 = os.environ.get('FB_COOKIES_B64', '').strip()
    cookie_file = ''
    if cookies_b64:
        try:
            cookie_file = os.path.join(work_dir, 'cookies.txt')
            with open(cookie_file, 'wb') as cf:
                cf.write(base64.b64decode(cookies_b64))
            cmd.extend(['--cookies', cookie_file])
            log('Đã nạp cookies tùy chọn (FB_COOKIES_B64).')
        except Exception as e:
            log(f'Bỏ qua FB_COOKIES_B64 không hợp lệ: {e}')
    cmd.append(real_url)

    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if cookie_file and os.path.exists(cookie_file):
        try:
            os.remove(cookie_file)
        except OSError:
            pass

    mp4_path = ''
    for fn in os.listdir(work_dir):
        if fn.startswith('src.') and fn.lower().endswith(('.mp4', '.mkv', '.webm', '.mov')):
            cand = os.path.join(work_dir, fn)
            if os.path.getsize(cand) > 1000:
                mp4_path = cand
                break

    if not mp4_path:
        err_tail = ((r.stderr or '') + '\n' + (r.stdout or '')).strip()[-500:]
        log(f'yt-dlp chi tiết ({r.returncode}): {err_tail[-300:]}')
        low = err_tail.lower()
        plat_name = {'facebook': 'Facebook', 'youtube': 'YouTube', 'tiktok': 'TikTok', 'instagram': 'Instagram'}.get(plat, 'mạng xã hội')
        if plat == 'facebook' or any(k in low for k in ('login', 'private', 'cookies', 'sign in', 'bot')):
            raise RuntimeError(
                f'Không tải tự động được video {plat_name} này từ máy chủ đám mây (video riêng tư, yêu cầu đăng nhập hoặc nền tảng chặn IP máy chủ). '
                'Mẹo nhanh: tải file .mp4 về máy rồi thả vào Tab 1 (Giải phẫu nhanh trên trình duyệt — 0 giây chờ, không bao giờ bị chặn).'
            )
        raise RuntimeError(f'Không tải được video {plat_name} từ link ({r.returncode}): {err_tail[:260]}')

    # Chuẩn hóa về mp4 nếu yt-dlp lưu mkv/webm
    if not mp4_path.lower().endswith('.mp4'):
        fixed = os.path.join(work_dir, 'src_fixed.mp4')
        subprocess.run([FF, '-y', '-v', 'error', '-i', mp4_path, '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', fixed], check=True)
        mp4_path = fixed

    title = ''
    tf = os.path.join(work_dir, 'title.txt')
    if os.path.exists(tf):
        title = open(tf, encoding='utf-8', errors='ignore').read().strip().splitlines()[0][:90] if os.path.getsize(tf) > 0 else ''
    return mp4_path, title or f'Phân tích video {plat}'


def probe_video(mp4_path):
    """Đọc thời lượng, kích thước và fps bằng ffprobe."""
    cmd = [
        FP, '-v', 'error', '-select_streams', 'v:0',
        '-show_entries', 'stream=width,height,r_frame_rate:format=duration',
        '-of', 'json', mp4_path,
    ]
    out = subprocess.check_output(cmd, text=True, timeout=30)
    data = json.loads(out)
    stream = (data.get('streams') or [{}])[0]
    w = int(stream.get('width') or 1080)
    h = int(stream.get('height') or 1920)
    dur = float((data.get('format') or {}).get('duration') or 0.0)
    fps_raw = str(stream.get('r_frame_rate') or '30/1')
    try:
        num, den = fps_raw.split('/')
        fps = float(num) / max(1.0, float(den))
    except Exception:
        fps = 30.0
    ratio = w / max(1.0, float(h))
    if ratio < 0.8:
        aspect = '9:16'
    elif ratio > 1.25:
        aspect = '16:9'
    else:
        aspect = '1:1'
    return {'width': w, 'height': h, 'duration': round(dur, 2), 'fps': round(fps, 2), 'aspect': aspect}


def _sample_frames_rgb(mp4_path, duration, sample_fps=4.0, tw=160, th=90):
    """Lấy mẫu khung hình RGB nhỏ bằng OpenCV (fallback FFmpeg rawvideo nếu thiếu cv2)."""
    max_samples = 480
    eff_fps = min(sample_fps, max_samples / max(1.0, duration))
    try:
        import cv2
        cap = cv2.VideoCapture(mp4_path)
        if not cap.isOpened():
            raise RuntimeError('cap open fail')
        vid_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        step = max(1, int(round(vid_fps / max(0.5, eff_fps))))
        frames, times = [], []
        idx = 0
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            if idx % step == 0:
                small = cv2.resize(bgr, (tw, th), interpolation=cv2.INTER_AREA)
                frames.append(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
                times.append(round(idx / vid_fps, 2))
                if len(frames) >= max_samples:
                    break
            idx += 1
        cap.release()
        if frames:
            return frames, times
    except Exception:
        pass

    cmd = [
        FF, '-v', 'error', '-i', mp4_path,
        '-vf', f'fps={eff_fps:.3f},scale={tw}:{th}',
        '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-',
    ]
    raw = subprocess.check_output(cmd, timeout=60)
    frame_bytes = tw * th * 3
    n = len(raw) // frame_bytes
    frames = [np.frombuffer(raw[i * frame_bytes:(i + 1) * frame_bytes], dtype=np.uint8).reshape((th, tw, 3)).copy() for i in range(n)]
    times = [round(i / max(0.5, eff_fps), 2) for i in range(n)]
    return frames, times


def detect_scene_cuts(frames, times, duration):
    """Phát hiện điểm cắt cảnh dựa trên tương quan histogram màu + sai khác MAE (tối thiểu 0.8s/cảnh)."""
    if len(frames) < 2:
        return [0.0], 1, round(duration, 2), 0.0

    cuts = [0.0]
    diffs = []
    prev_f = frames[0].astype(np.float32)
    prev_h = np.concatenate([np.histogram(prev_f[..., c], bins=16, range=(0, 256))[0] for c in range(3)]).astype(np.float32)
    prev_h /= (prev_h.sum() + 1e-6)

    for i in range(1, len(frames)):
        cur_f = frames[i].astype(np.float32)
        mae = float(np.mean(np.abs(cur_f - prev_f)))
        diffs.append(mae)
        cur_h = np.concatenate([np.histogram(cur_f[..., c], bins=16, range=(0, 256))[0] for c in range(3)]).astype(np.float32)
        cur_h /= (cur_h.sum() + 1e-6)
        hist_dist = float(0.5 * np.sum(np.abs(cur_h - prev_h)))

        t = times[i]
        if (t - cuts[-1]) >= 0.8 and (hist_dist >= 0.34 or mae >= 38.0):
            cuts.append(round(t, 2))
        prev_f = cur_f
        prev_h = cur_h

    scene_count = len(cuts)
    avg_shot = round(max(0.1, duration) / max(1, scene_count), 2)
    motion_score = round(min(100.0, (float(np.mean(diffs)) if diffs else 0.0) * 3.2), 1)
    return cuts, scene_count, avg_shot, motion_score


def pick_keyframe_times(cuts, duration, count=12):
    """Chọn 12 mốc giây đại diện (ưu tiên giữa từng cảnh đã phát hiện, bù đều cho đủ 12)."""
    dur = max(0.5, float(duration))
    mids = []
    if len(cuts) >= 2:
        edges = list(cuts) + [dur]
        for a, b in zip(edges, edges[1:]):
            if b - a >= 0.25:
                mids.append(round(min(dur - 0.05, max(0.05, (a + b) * 0.5)), 2))
    if len(mids) >= count:
        idxs = np.linspace(0, len(mids) - 1, count).round().astype(int)
        return [mids[int(i)] for i in idxs]
    even = np.linspace(0.15, max(0.2, dur - 0.15), count)
    merged = sorted(set(mids + [round(float(t), 2) for t in even]))
    if len(merged) > count:
        idxs = np.linspace(0, len(merged) - 1, count).round().astype(int)
        return [merged[int(i)] for i in idxs]
    return merged


def extract_frame_pil(mp4_path, t_sec, max_w=480):
    cmd = [
        FF, '-y', '-v', 'error', '-ss', f'{max(0.0, t_sec):.2f}',
        '-i', mp4_path, '-frames:v', '1',
        '-vf', f'scale={max_w}:-2',
        '-f', 'image2pipe', '-vcodec', 'mjpeg', '-',
    ]
    data = subprocess.check_output(cmd, timeout=20)
    import io
    return Image.open(io.BytesIO(data)).convert('RGB')


def extract_palette(pil_imgs, k=5):
    """Trích bảng 5 màu chủ đạo bằng k-means numpy cố định seed."""
    samples = []
    for im in pil_imgs:
        small = im.resize((40, 40), Image.BILINEAR)
        samples.append(np.asarray(small, dtype=np.float32).reshape(-1, 3))
    if not samples:
        return ['#2e211d', '#f5ecd8', '#38bdf8', '#fde047', '#d97706'][:k]
    px = np.concatenate(samples, axis=0)
    if len(px) > 4000:
        rng = np.random.default_rng(42)
        px = px[rng.choice(len(px), 4000, replace=False)]

    rng = np.random.default_rng(7)
    centers = px[rng.choice(len(px), min(k, len(px)), replace=False)].copy()
    for _ in range(12):
        dists = np.sum((px[:, None, :] - centers[None, :, :]) ** 2, axis=2)
        labels = np.argmin(dists, axis=1)
        for ci in range(len(centers)):
            pts = px[labels == ci]
            if len(pts) > 0:
                centers[ci] = pts.mean(axis=0)
    dists = np.sum((px[:, None, :] - centers[None, :, :]) ** 2, axis=2)
    labels = np.argmin(dists, axis=1)
    counts = [(int(np.sum(labels == ci)), centers[ci]) for ci in range(len(centers))]
    counts.sort(key=lambda x: -x[0])
    out = []
    for _cnt, rgb in counts[:k]:
        r, g, b = [int(max(0, min(255, round(float(v))))) for v in rgb]
        out.append(f'#{r:02x}{g:02x}{b:02x}')
    while len(out) < k:
        out.append('#808080')
    return out


def build_dense_scene_plan(cuts, duration, frames, times, transcript, max_scenes=12):
    """Lập kế hoạch soi dày 3 khung/cảnh (Đầu 15% · Giữa 50% · Cuối 85%), đo Δ chuyển động & gắn lời thoại."""
    dur = max(0.5, float(duration))
    edges = sorted({round(max(0.0, min(dur, float(c))), 2) for c in (cuts or [])})
    if not edges or edges[0] > 0.05:
        edges = [0.0] + edges
    if edges[-1] < dur - 0.05:
        edges.append(round(dur, 2))
    intervals = [(a, b) for a, b in zip(edges, edges[1:]) if (b - a) >= 0.2]
    if not intervals:
        intervals = [(0.0, dur)]
    if len(intervals) > max_scenes:
        idxs = np.linspace(0, len(intervals) - 1, max_scenes).round().astype(int)
        intervals = [intervals[int(i)] for i in idxs]

    t_arr = np.asarray(times, dtype=np.float32) if times else np.zeros((0,), dtype=np.float32)
    segs = (transcript or {}).get('segments') or []

    def _nearest_frame(target_t):
        if not frames or t_arr.size == 0:
            return None
        ni = int(np.argmin(np.abs(t_arr - target_t)))
        return frames[ni].astype(np.float32)

    scene_breakdown = []
    dense_entries = []
    for idx, (a, b) in enumerate(intervals, 1):
        ds = max(0.2, b - a)
        t_start = round(max(0.05, min(dur - 0.05, a + ds * 0.15)), 2)
        t_mid = round(max(0.05, min(dur - 0.05, a + ds * 0.50)), 2)
        t_end = round(max(0.05, min(dur - 0.05, a + ds * 0.85)), 2)
        f1 = _nearest_frame(t_start)
        f2 = _nearest_frame(t_mid)
        f3 = _nearest_frame(t_end)
        d12 = float(np.mean(np.abs(f2 - f1))) if (f1 is not None and f2 is not None) else 0.0
        d23 = float(np.mean(np.abs(f3 - f2))) if (f2 is not None and f3 is not None) else 0.0
        mid_change = (d12 >= 18.0 or d23 >= 18.0)

        snips = []
        for s in segs:
            smid = (float(s.get('start', 0.0)) + float(s.get('end', 0.0))) * 0.5
            if (a - 0.15) <= smid <= (b + 0.15):
                tx = str(s.get('text') or '').strip()
                if tx:
                    snips.append(tx)
        snippet = ' '.join(snips)[:160]

        scene_breakdown.append({
            'scene': idx,
            'start': round(a, 2),
            'end': round(b, 2),
            'dur': round(ds, 2),
            'delta_12': round(d12, 1),
            'delta_23': round(d23, 1),
            'mid_change': bool(mid_change),
            'times': [t_start, t_mid, t_end],
            'text': snippet,
        })
        dense_entries.append((t_start, f'C{idx} Đầu'))
        dense_entries.append((t_mid, f'C{idx} Giữa'))
        dense_entries.append((t_end, f'C{idx} Cuối'))

    return scene_breakdown, dense_entries


def make_dense_contact_sheets(mp4_path, dense_entries, out_dir, cols=3, rows=4):
    """Xuất 1–3 tờ ảnh lưới rộng ~1440px (mỗi hàng = 1 cảnh gồm 3 khung Đầu · Giữa · Cuối)."""
    if not dense_entries:
        return [], []
    per_sheet = cols * rows
    chunks = [dense_entries[i:i + per_sheet] for i in range(0, min(len(dense_entries), per_sheet * 3), per_sheet)]
    all_imgs = []
    sheet_files = []
    f_badge = _font(22, 'Bold')

    for si, chunk in enumerate(chunks):
        imgs = []
        for t, tag in chunk:
            try:
                imgs.append((t, tag, extract_frame_pil(mp4_path, t, max_w=480)))
            except Exception:
                pass
        if not imgs:
            continue
        tw, th = imgs[0][2].size
        cell_w = 1440 // cols
        cell_h = max(180, int(round(cell_w * (th / max(1.0, float(tw))))))
        used_rows = max(1, (len(imgs) + cols - 1) // cols)
        pad = 8
        W = cols * cell_w + (cols + 1) * pad
        H = used_rows * cell_h + (used_rows + 1) * pad
        sheet = Image.new('RGB', (W, H), (22, 18, 15))
        draw = ImageDraw.Draw(sheet)

        for i, (t, tag, im) in enumerate(imgs):
            r, c = divmod(i, cols)
            x = pad + c * (cell_w + pad)
            y = pad + r * (cell_h + pad)
            tile = im.resize((cell_w, cell_h), Image.LANCZOS)
            sheet.paste(tile, (x, y))
            mm, ss = divmod(int(round(t)), 60)
            label = f'{tag}  {mm:02d}:{ss:02d}'
            bbox = draw.textbbox((0, 0), label, font=f_badge)
            lw = max(80, bbox[2] - bbox[0])
            lh = max(20, bbox[3] - bbox[1])
            bx, by = x + 10, y + 10
            draw.rounded_rectangle((bx, by, bx + lw + 22, by + lh + 14), radius=9, fill=(15, 12, 10))
            draw.text((bx + 11, by + 6), label, fill=(255, 210, 58), font=f_badge)

        fn = 'contact_sheet.jpg' if si == 0 else f'contact_sheet_{si + 1}.jpg'
        out_path = os.path.join(out_dir, fn)
        sheet.save(out_path, quality=88)
        sheet_files.append(fn)
        all_imgs.extend([im for _t, _tag, im in imgs])

    return all_imgs, sheet_files


def make_contact_sheet(mp4_path, key_times, out_path, cols=4, rows=3):
    """Xuất ảnh lưới 12 khung hình (rộng 1440px) kèm mốc giây và số thứ tự cảnh."""
    imgs = []
    for t in key_times[:cols * rows]:
        try:
            imgs.append((t, extract_frame_pil(mp4_path, t, max_w=420)))
        except Exception:
            pass
    if not imgs:
        return [], False

    tw, th = imgs[0][1].size
    cell_w = 1440 // cols
    cell_h = max(180, int(round(cell_w * (th / max(1.0, float(tw))))))
    pad = 8
    W = cols * cell_w + (cols + 1) * pad
    H = rows * cell_h + (rows + 1) * pad
    sheet = Image.new('RGB', (W, H), (22, 18, 15))
    draw = ImageDraw.Draw(sheet)
    f_badge = _font(22, 'Bold')

    for i, (t, im) in enumerate(imgs):
        r, c = divmod(i, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + pad)
        tile = im.resize((cell_w, cell_h), Image.LANCZOS)
        sheet.paste(tile, (x, y))
        mm, ss = divmod(int(round(t)), 60)
        label = f'#{i + 1}  {mm:02d}:{ss:02d}'
        bx, by = x + 10, y + 10
        bw = 146
        bh = 34
        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=9, fill=(15, 12, 10))
        draw.text((bx + 12, by + 6), label, fill=(255, 210, 58), font=f_badge)

    sheet.save(out_path, quality=88)
    return [im for _t, im in imgs], True


def transcribe_video(mp4_path, work_dir):
    """Tách âm 16kHz mono và chép lời bằng faster-whisper CPU (video không tiếng vẫn trả về rỗng)."""
    wav_path = os.path.join(work_dir, 'audio16k.wav')
    try:
        r = subprocess.run([
            FF, '-y', '-v', 'error', '-i', mp4_path,
            '-vn', '-ac', '1', '-ar', '16000', '-sample_fmt', 's16', wav_path,
        ], capture_output=True, timeout=60)
        if r.returncode != 0 or not os.path.exists(wav_path) or os.path.getsize(wav_path) < 3200:
            return {'language': '', 'segments': [], 'full_text': '', 'hook_3s': '', 'word_count': 0}
    except Exception:
        return {'language': '', 'segments': [], 'full_text': '', 'hook_3s': '', 'word_count': 0}

    try:
        import wave
        from faster_whisper import WhisperModel
        with wave.open(wav_path, 'rb') as wf:
            pcm = wf.readframes(wf.getnframes())
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        if audio.size < 1600:
            return {'language': '', 'segments': [], 'full_text': '', 'hook_3s': '', 'word_count': 0}
        model_name = os.environ.get('HV_WHISPER', 'base')
        model = WhisperModel(model_name, device='cpu', compute_type='int8')
        segs_iter, info = model.transcribe(audio, language=None, beam_size=1, vad_filter=True)
        segs = []
        full_parts = []
        hook_parts = []
        for s in segs_iter:
            txt = (s.text or '').strip()
            if not txt:
                continue
            st = round(float(s.start), 2)
            en = round(float(s.end), 2)
            segs.append({'start': st, 'end': en, 'text': txt})
            full_parts.append(txt)
            if st < 3.5:
                hook_parts.append(txt)
        full_text = ' '.join(full_parts).strip()
        hook_3s = ' '.join(hook_parts).strip()[:160]
        return {
            'language': getattr(info, 'language', '') or '',
            'segments': segs,
            'full_text': full_text,
            'hook_3s': hook_3s,
            'word_count': len(full_text.split()),
        }
    except Exception as e:
        log(f'Bỏ qua faster-whisper ({e}), tiếp tục xuất phân tích hình ảnh.')
        return {'language': '', 'segments': [], 'full_text': '', 'hook_3s': '', 'word_count': 0}


def recommend_mode(target_mode, full_text, avg_shot_sec):
    if target_mode in MODE_RULES:
        return target_mode
    low = (full_text or '').lower()
    if any(k in low for k in ('đáp án', 'câu hỏi', 'chọn đáp án', 'a.', 'quiz', 'mấy giây')):
        return 'do_vui'
    if any(k in low for k in ('bước 1', 'quy trình', 'so sánh', 'phần trăm', 'biểu đồ', 'thống kê')):
        return 'so_do'
    if any(k in low for k in ('xếp giấy', 'cắt giấy', 'pop-up', 'origami', 'paper')):
        return 'kham_pha_xep_giay'
    if any(k in low for k in ('cô ơi', 'em thách', 'bất ngờ', 'khoan đã', 'cái kết', 'troll')):
        return 'dau_dau'
    return 'kham_pha' if avg_shot_sec >= 2.0 else 'dau_dau'


def _hex_to_rgb(hx):
    s = str(hx or '').strip().lstrip('#')
    if len(s) != 6:
        return (128, 128, 128)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _rgb_luma_sat(rgb):
    r, g, b = [c / 255.0 for c in rgb]
    mx, mn = max(r, g, b), min(r, g, b)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = 0.0 if mx <= 1e-6 else (mx - mn) / mx
    return lum, sat


def extract_render_dna(frames, key_imgs, palette, stats, transcript, meta):
    """Tự đo bộ tham số render_dna (layout, ground_y, sub_y, màu, grade, tts_rate, chuyển cảnh)."""
    h_ratio_default = 0.72 if (meta or {}).get('aspect') != '16:9' else 0.78
    layout = 'fullscreen'
    ground_y_ratio = 1.0
    sub_y_ratio = 0.76
    show_title = True

    if frames:
        arr = np.stack([f.astype(np.float32) for f in frames], axis=0)  # (N, H, W, 3)
        lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
        n_f, hf, _wf = lum.shape
        row_std = np.mean(np.std(lum, axis=2), axis=0)
        # Median gradient theo chiều ngang để bắt đúng đường chân trời toàn khung, miễn nhiễm chữ phụ đề ở giữa
        row_med_grad = np.zeros(hf, dtype=np.float32)
        row_med_grad[1:] = np.median(np.abs(lum[:, 1:, :] - lum[:, :-1, :]), axis=(0, 2))
        mid_a, mid_b = int(hf * 0.25), max(int(hf * 0.25) + 1, int(hf * 0.64))
        med_grad_base = float(np.median(row_med_grad[mid_a:mid_b])) + 1e-4
        mid_std = float(np.mean(row_std[mid_a:mid_b])) + 1e-4
        scan_a, scan_b = int(hf * 0.64), max(int(hf * 0.64) + 1, int(hf * 0.84))
        peak_rel = int(np.argmax(row_med_grad[scan_a:scan_b]))
        peak_y = scan_a + peak_rel
        peak_med_grad = float(row_med_grad[peak_y])
        bot_a = min(hf - 2, peak_y + 2)
        bot_b = max(bot_a + 1, int(hf * 0.92))
        bot_std_med = float(np.median(row_std[bot_a:bot_b]))

        if (peak_med_grad / med_grad_base) >= 1.55 and bot_std_med < mid_std * 0.72:
            layout = 'cutaway_3tier'
            ground_y_ratio = round(max(0.66, min(0.84, peak_y / float(hf))), 2)
            sub_y_ratio = 0.81
        else:
            layout = 'fullscreen'
            ground_y_ratio = 1.0
            sub_y_ratio = 0.76

        if n_f >= 2:
            tdiff = np.mean(np.abs(lum[1:] - lum[:-1]), axis=(0, 2))
            if tdiff.size >= 10:
                sm = np.convolve(tdiff, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode='same')
                sa_frac = (ground_y_ratio + 0.03) if layout == 'cutaway_3tier' else 0.62
                sa = int(hf * min(0.88, sa_frac))
                sb = max(sa + 1, int(hf * 0.92))
                seg = sm[sa:sb]
                if seg.size and float(seg.max()) > float(np.median(seg)) * 1.18 + 0.5:
                    sub_y_ratio = round(max(0.66, min(0.88, (sa + int(np.argmax(seg))) / float(hf))), 2)

    if key_imgs:
        edge_ratios = []
        r_vals, b_vals, lums, sats = [], [], [], []
        for im in key_imgs[:8]:
            sm = np.asarray(im.resize((120, 212) if im.height >= im.width else (212, 120), Image.BILINEAR), dtype=np.float32)
            lm = 0.299 * sm[..., 0] + 0.587 * sm[..., 1] + 0.114 * sm[..., 2]
            top_a, top_b = int(lm.shape[0] * 0.06), max(int(lm.shape[0] * 0.06) + 1, int(lm.shape[0] * 0.22))
            dx = np.abs(lm[top_a:top_b, 1:] - lm[top_a:top_b, :-1])
            edge_ratios.append(float(np.mean(dx > 28.0)))
            mx = sm.max(axis=2)
            mn = sm.min(axis=2)
            sat = np.where(mx > 1.0, (mx - mn) / np.maximum(mx, 1.0), 0.0)
            lums.append(float(np.std(lm)))
            sats.append(float(np.mean(sat)))
            r_vals.append(float(np.mean(sm[..., 0])))
            b_vals.append(float(np.mean(sm[..., 2])))
        show_title = (float(np.mean(edge_ratios)) >= 0.055) if edge_ratios else True
        grade = {
            'contrast': round(max(0.92, min(1.15, float(np.mean(lums)) / 62.0)), 2),
            'saturation': round(max(0.88, min(1.22, float(np.mean(sats)) / 0.36)), 2),
            'warmth': round(max(-0.10, min(0.10, (float(np.mean(r_vals)) - float(np.mean(b_vals))) / 255.0 * 0.35)), 2),
        }
    else:
        grade = {'contrast': 1.0, 'saturation': 1.0, 'warmth': 0.0}

    valid_pal = [c for c in (palette or []) if re.match(r'^#[0-9a-fA-F]{6}$', str(c))]
    if not valid_pal:
        valid_pal = ['#2e211d', '#5e4333', '#74c0fc', '#d9eee6', '#ffd43b']
    scored_lum = sorted(valid_pal, key=lambda hx: _rgb_luma_sat(_hex_to_rgb(hx))[0])
    vibrant = sorted(
        valid_pal,
        key=lambda hx: (
            _rgb_luma_sat(_hex_to_rgb(hx))[1] * 0.72
            + (0.35 if _rgb_luma_sat(_hex_to_rgb(hx))[0] > 0.42 else 0.0)
            + _rgb_luma_sat(_hex_to_rgb(hx))[0] * 0.15
        ),
        reverse=True,
    )
    accent = vibrant[0] if _rgb_luma_sat(_hex_to_rgb(vibrant[0]))[1] >= 0.25 else '#ffd43b'
    soil_deep = scored_lum[0]
    soil = scored_lum[1] if len(scored_lum) > 1 else soil_deep
    sky_bot = scored_lum[-1]
    sky_top = scored_lum[-2] if len(scored_lum) > 1 else sky_bot

    wps = float((stats or {}).get('words_per_sec') or 0.0)
    pct = int(round(max(-18, min(28, (wps / 3.25 - 1.0) * 85.0)))) if wps > 0.5 else 0
    tts_rate = f'{pct:+d}%'

    avg_shot = float((stats or {}).get('avg_shot_sec') or 3.5)
    if avg_shot <= 2.6:
        sub_mode, trans = 'pop', 'cat'
    elif avg_shot <= 4.2:
        sub_mode, trans = 'viral', 'cat'
    else:
        sub_mode, trans = 'viral', 'mo_dan'

    if layout == 'cutaway_3tier' and ground_y_ratio < 0.66:
        ground_y_ratio = h_ratio_default

    return {
        'layout': layout,
        'ground_y_ratio': ground_y_ratio,
        'title_y_ratio': 0.10,
        'show_title': bool(show_title),
        'sub_y_ratio': sub_y_ratio,
        'sub_active_color': accent,
        'sub_mode': sub_mode,
        'tts_rate': tts_rate,
        'transition_default': trans,
        'palette_custom': {
            'skyTop': sky_top,
            'skyBot': sky_bot,
            'soil': soil,
            'soilDeep': soil_deep,
            'accent': accent,
        },
        'grade': grade,
    }


def _format_scene_breakdown(scene_breakdown):
    if not scene_breakdown:
        return ''
    lines = []
    for sb in scene_breakdown:
        flag = ' [BIẾN ĐỔI GIỮA CẢNH]' if sb.get('mid_change') else ''
        tx = f' | "{sb["text"]}"' if sb.get('text') else ''
        lines.append(
            f"- C{sb['scene']} [{sb['start']:05.1f}s - {sb['end']:05.1f}s, {sb['dur']:.1f}s] "
            f"Δ12={sb['delta_12']:.1f} Δ23={sb['delta_23']:.1f}{flag}{tx}"
        )
    return '\n'.join(lines)


def build_analysis_prompt(meta, stats, transcript, palette, rec_mode, new_topic='', source_url='', render_dna=None, scene_breakdown=None, sheet_count=1):
    mode_label, mode_fmt = MODE_RULES.get(rec_mode, MODE_RULES['kham_pha'])
    seg_lines = []
    for s in (transcript.get('segments') or [])[:40]:
        seg_lines.append(f"[{s['start']:05.1f}s - {s['end']:05.1f}s] {s['text']}")
    tr_block = '\n'.join(seg_lines) if seg_lines else '(Video không có lời thoại rõ hoặc chỉ có nhạc nền — hãy đọc kỹ bộ ảnh lưới từng cảnh.)'
    sb_block = _format_scene_breakdown(scene_breakdown)
    sb_section = f"\nDIỄN BIẾN TỪNG CẢNH (Đầu -> Giữa -> Cuối):\n{sb_block}\n" if sb_block else ''
    sheet_note = (
        f"bộ {sheet_count} ảnh lưới contact_sheet*.jpg (mỗi hàng = 1 cảnh gồm 3 khung Đầu 15% · Giữa 50% · Cuối 85%)"
        if sheet_count > 1
        else "ảnh lưới contact_sheet.jpg (mỗi hàng = 1 cảnh gồm 3 khung Đầu 15% · Giữa 50% · Cuối 85%)"
    )
    topic_line = f'CHỦ ĐỀ MỚI MUỐN VIẾT LẠI: {new_topic.strip()}' if (new_topic or '').strip() else 'CHỦ ĐỀ MỚI: tự gợi ý 1 chủ đề mới nguyên bản cùng ngách (không sao chép nội dung gốc).'
    src_line = f'Nguồn tham khảo: {source_url}' if source_url else 'Nguồn tham khảo: file .mp4 tải lên'
    dna_json = json.dumps(render_dna, ensure_ascii=False) if render_dna else 'null'

    return (
        f"Bạn là đạo diễn biên kịch video ngắn triệu view. Hãy giải phẫu DNA của video đối thủ bên dưới (đính kèm {sheet_note}) để XÂY DỰNG BỘ SKILL / CÔNG THỨC TÁI DÙNG về nhịp điệu, diễn biến trong cảnh và hình ảnh, KHÔNG sao chép nội dung gốc.\n\n"
        f"{src_line}\n"
        f"SỐ LIỆU ĐO THẬT:\n"
        f"- Thời lượng: {meta['duration']}s | Khung hình: {meta['aspect']} ({meta['width']}x{meta['height']})\n"
        f"- Số lần cắt cảnh ước tính: {stats['scene_count']} cảnh (trung bình {stats['avg_shot_sec']}s/cảnh, mức chuyển động {stats['motion_score']}/100)\n"
        f"- Tốc độ đọc: {stats['words_per_sec']} chữ/giây | Trung bình {stats['avg_words_per_shot']} chữ/cảnh | Ngôn ngữ gốc: {transcript.get('language') or 'chưa rõ'}\n"
        f"- Hook 3 giây đầu: {transcript.get('hook_3s') or '(xem hàng C1 Đầu/Giữa/Cuối trên ảnh lưới)'}\n"
        f"- Bảng 5 màu chủ đạo: {', '.join(palette)}\n"
        f"{sb_section}\n"
        f"LỜI THOẠI GỐC THEO MỐC GIÂY:\n{tr_block}\n\n"
        f"CHẾ ĐỘ XƯỞNG ĐÍCH: {mode_label}\n"
        f"{mode_fmt}\n"
        f"{topic_line}\n\n"
        f"HÃY TRẢ VỀ ĐÚNG 2 PHẦN:\n"
        f"PHẦN 1 — KHỐI JSON SKILL BLUEPRINT ĐẦY ĐỦ (bọc trong ```json ... ``` để tôi dán 1 chạm vào Kho Công Thức trên /hoc-video — GIỮ NGUYÊN trường render_dna đo tự động bên dưới):\n"
        f"{{\n"
        f'  "name": "<Tên công thức ngắn dễ nhớ>",\n'
        f'  "mode": "{rec_mode}",\n'
        f'  "hook_rule": "<Công thức Hook 3s học được>",\n'
        f'  "pacing_rule": "<Nhịp cắt cảnh & độ dài câu theo số liệu thật>",\n'
        f'  "beat_formula": "<Khung nhịp từng cảnh 1->N, nêu rõ cảnh nào biến đổi giữa cảnh>",\n'
        f'  "part_list": ["<ten_bo_phan = English isolated white-bg description for recurring character/object/state>", "<ten_bo_phan_2 = ...>"],\n'
        f'  "visual_style": "<Chuỗi phong cách tiếng Anh chuẩn cho Muse, no text, no numbers, no watermark>",\n'
        f'  "camera_rule": "<Quy luật luân phiên góc máy / bố cục>",\n'
        f'  "caption_rule": "<Vị trí & kiểu phụ đề / thẻ số liệu>",\n'
        f'  "palette": {json.dumps(palette)},\n'
        f'  "prompt_addon": "<Lưu ý cú twist / mồi bình luận>",\n'
        f'  "render_dna": {dna_json}\n'
        f"}}\n\n"
        f"PHẦN 2 — KỊCH BẢN MỚI 100% ÁP ĐÚNG CÔNG THỨC TRÊN:\n"
        f"Viết đúng cú pháp của chế độ {mode_label} (nếu là mat_cat có nhân vật/vật thể lặp lại thì khai báo BỘ PHẬN: và DÙNG: ... | doi_sang: ..., không markdown **, mọi con số trong lời đọc viết bằng chữ)."
    )


def analyze_video(mp4_path, out_dir, target_mode='auto', new_topic='', source_url='', title=''):
    """Phân tích toàn diện 1 file video .mp4 và ghi info.json + 1-3 tờ contact_sheet*.jpg + phan_tich.txt."""
    os.makedirs(out_dir, exist_ok=True)
    meta = probe_video(mp4_path)
    frames, times = _sample_frames_rgb(mp4_path, meta['duration'])
    cuts, scene_count, avg_shot_sec, motion_score = detect_scene_cuts(frames, times, meta['duration'])

    with tempfile.TemporaryDirectory() as work_tr:
        tr = transcribe_video(mp4_path, work_tr)

    scene_breakdown, dense_entries = build_dense_scene_plan(cuts, meta['duration'], frames, times, tr, max_scenes=12)
    key_imgs, sheet_files = make_dense_contact_sheets(mp4_path, dense_entries, out_dir, cols=3, rows=4)
    has_sheet = bool(sheet_files)
    frame_count = len(key_imgs)
    if not key_imgs:
        key_times = pick_keyframe_times(cuts, meta['duration'], count=12)
        sheet_path = os.path.join(out_dir, 'contact_sheet.jpg')
        key_imgs, has_sheet = make_contact_sheet(mp4_path, key_times, sheet_path)
        sheet_files = ['contact_sheet.jpg'] if has_sheet else []
        frame_count = len(key_imgs)
    sheet_count = len(sheet_files)

    palette = extract_palette(key_imgs, k=5)
    dur = max(0.5, float(meta['duration']))
    wps = round(tr['word_count'] / dur, 2) if tr['word_count'] else 0.0
    awps = round(tr['word_count'] / max(1, scene_count), 1) if tr['word_count'] else 0.0
    stats = {
        'scene_cuts': cuts,
        'scene_count': scene_count,
        'avg_shot_sec': avg_shot_sec,
        'motion_score': motion_score,
        'words_per_sec': wps,
        'avg_words_per_shot': awps,
    }
    rec_mode = recommend_mode(target_mode, tr['full_text'], avg_shot_sec)
    render_dna = extract_render_dna(frames, key_imgs, palette, stats, tr, meta)
    analysis_prompt = build_analysis_prompt(
        meta, stats, tr, palette, rec_mode,
        new_topic=new_topic, source_url=source_url, render_dna=render_dna,
        scene_breakdown=scene_breakdown, sheet_count=max(1, sheet_count),
    )

    txt_path = os.path.join(out_dir, 'phan_tich.txt')
    report_lines = [
        f"BÁO CÁO GIẢI PHẪU VIDEO ĐỐI THỦ: {title or 'Video đối thủ'}",
        f"Nguồn: {source_url or 'file nội bộ'}",
        f"Thời lượng: {meta['duration']}s | Khung: {meta['aspect']} ({meta['width']}x{meta['height']}) | FPS: {meta['fps']}",
        f"Số cảnh ước tính: {scene_count} | TB {avg_shot_sec}s/cảnh | Chuyển động: {motion_score}/100 | Lưới soi dày: {frame_count} khung ({sheet_count} tờ)",
        f"Lời thoại: {tr['word_count']} từ ({wps} chữ/giây, TB {awps} chữ/cảnh) | Ngôn ngữ: {tr['language'] or 'chưa rõ'}",
        f"Bảng 5 màu: {', '.join(palette)}",
        f"Khuôn DNA tự động: layout={render_dna['layout']} | ground_y={render_dna['ground_y_ratio']} | sub_y={render_dna['sub_y_ratio']} | tts_rate={render_dna['tts_rate']} | accent={render_dna['sub_active_color']} | trans={render_dna['transition_default']}",
        f"Gợi ý chế độ xưởng: {rec_mode}",
        '',
        '--- DIỄN BIẾN TỪNG CẢNH (ĐẦU -> GIỮA -> CUỐI) ---',
    ]
    sb_txt = _format_scene_breakdown(scene_breakdown)
    report_lines.append(sb_txt if sb_txt else '(Chưa có bảng diễn biến cảnh.)')
    report_lines.extend(['', '--- LỜI THOẠI THEO MỐC GIÂY ---'])
    for s in tr['segments']:
        report_lines.append(f"[{s['start']:05.1f}s - {s['end']:05.1f}s] {s['text']}")
    if not tr['segments']:
        report_lines.append('(Không phát hiện lời thoại rõ.)')
    report_lines.extend(['', '--- LỆNH GIẢI PHẪU & SKILL BLUEPRINT ---', analysis_prompt])
    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(report_lines))

    info = {
        'ok': True,
        'title': title or 'Phân tích video đối thủ',
        'url': source_url,
        'platform': detect_platform(source_url) if source_url else 'local',
        'duration': meta['duration'],
        'width': meta['width'],
        'height': meta['height'],
        'aspect': meta['aspect'],
        'fps': meta['fps'],
        'scene_cuts': cuts,
        'scene_count': scene_count,
        'avg_shot_sec': avg_shot_sec,
        'motion_score': motion_score,
        'language': tr['language'],
        'word_count': tr['word_count'],
        'words_per_sec': wps,
        'avg_words_per_shot': awps,
        'hook_3s': tr['hook_3s'],
        'segments': tr['segments'][:80],
        'scene_breakdown': scene_breakdown,
        'palette': palette,
        'render_dna': render_dna,
        'recommended_mode': rec_mode,
        'has_sheet': bool(has_sheet),
        'sheet_count': sheet_count,
        'frame_count': frame_count,
        'has_txt': True,
        'analysis_prompt': analysis_prompt,
    }
    with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    log(f'HOÀN TẤT PHÂN TÍCH: {scene_count} cảnh | {frame_count} khung ({sheet_count} tờ) | {avg_shot_sec}s/cảnh | {wps} chữ/s | mode={rec_mode}')
    return info


def main():
    if len(sys.argv) < 3:
        print('Cách dùng: python engine/hoc_video.py job.json out_dir')
        sys.exit(2)
    job = json.load(open(sys.argv[1], encoding='utf-8'))
    out_dir = sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    try:
        url = str(job.get('url') or '').strip()
        target_mode = str(job.get('target_mode') or 'auto').strip()
        new_topic = str(job.get('new_topic') or '').strip()
        with tempfile.TemporaryDirectory() as work:
            mp4_path, title = download_video(url, work)
            info = analyze_video(mp4_path, out_dir, target_mode=target_mode, new_topic=new_topic, source_url=url, title=title)
            info['id'] = job.get('id', '')
            with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
                json.dump(info, f, ensure_ascii=False, indent=1)
    except Exception as e:
        log('LỖI:', e)
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump({'ok': False, 'error': str(e)[:1200]}, f, ensure_ascii=False)
        sys.exit(1)


if __name__ == '__main__':
    main()
