# -*- coding: utf-8 -*-
"""Khám phá 3D Xếp giấy cử động – tách chủ thể die-cut (nền trắng / rembg+inpaint),
diễn hoạt 6 kiểu rối giấy 3D trên sách Pop-Up Three.js, Foley giấy ASMR và render song song 4 luồng.
"""
import base64
import http.server
import math
import multiprocessing
import os
import re
import shutil
import subprocess
import threading
import unicodedata

import cv2
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PAPER_WEB_DIR = os.path.join(HERE, 'papercraft_web')
THREE_SRC = os.path.join(HERE, 'dau_dau_web', 'lib', 'three.module.js')
FONT_FILE = os.path.join(HERE, 'assets', 'fonts', 'Montserrat.ttf')

FPS = 24
VALID_MOTIONS = ('bay_luon', 'boi_song', 'phong_len', 'lan_chay', 'bat_nay', 'xoay_vong')
_REMBG_SESSION = None


def _norm_key(s):
    s = unicodedata.normalize('NFD', (s or '').replace('đ', 'd').replace('Đ', 'D'))
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn').lower()
    return re.sub(r'[^a-z0-9]+', '_', s).strip('_')


def infer_paper_motion(explicit_motion='', subject='', scene=''):
    """Chọn 1 trong 6 kiểu cử động rối giấy 3D, ưu tiên chỉ định tường minh rồi mới khớp nguyên từ."""
    exp = _norm_key(explicit_motion)
    if exp in VALID_MOTIONS:
        return exp
    alias = {
        'fly': 'bay_luon', 'bay': 'bay_luon', 'flap': 'bay_luon', 'hover': 'bay_luon',
        'swim': 'boi_song', 'boi': 'boi_song', 'wave': 'boi_song', 'sail': 'boi_song',
        'launch': 'phong_len', 'phong': 'phong_len', 'rise': 'phong_len', 'erupt': 'phong_len', 'grow': 'phong_len',
        'run': 'lan_chay', 'walk': 'lan_chay', 'chay': 'lan_chay', 'crawl': 'lan_chay', 'roll': 'lan_chay', 'drive': 'lan_chay',
        'spin': 'xoay_vong', 'rotate': 'xoay_vong', 'orbit': 'xoay_vong', 'xoay': 'xoay_vong', 'cycle': 'xoay_vong',
        'bounce': 'bat_nay', 'pop': 'bat_nay', 'sway': 'bat_nay', 'nhay': 'bat_nay',
    }
    if exp in alias:
        return alias[exp]

    rules = [
        ('bay_luon', ('butterfly', 'buom', 'bird', 'chim', 'bee', 'ong', 'dragonfly', 'airplane', 'plane', 'may_bay', 'eagle', 'owl', 'bat', 'wing', 'flying')),
        ('boi_song', ('fish', 'clownfish', 'goldfish', 'starfish', 'coral', 'reef', 'ocean', 'sea', 'underwater', 'ca', 'mudskipper', 'thoi_loi', 'whale', 'ca_voi', 'shark', 'ca_map', 'dolphin', 'boat', 'thuyen', 'ship', 'submarine', 'jellyfish', 'sua', 'turtle', 'rua_bien', 'swimming')),
        ('phong_len', ('rocket', 'ten_lua', 'volcano', 'nui_lua', 'erupt', 'launch', 'geyser', 'sprout', 'seedling', 'nay_mam', 'bamboo')),
        ('lan_chay', ('car', 'o_to', 'train', 'tau_hoa', 'bicycle', 'xe_dap', 'ant', 'kien', 'caterpillar', 'sau_buom', 'sau', 'snail', 'oc_sen', 'crab', 'cua', 'beetle')),
        ('xoay_vong', ('planet', 'hanh_tinh', 'earth', 'trai_dat', 'sun', 'mat_troi', 'moon', 'mat_trang', 'galaxy', 'gear', 'banh_rang', 'chrysalis', 'cocoon', 'ken', 'atom', 'clock')),
    ]
    for source in (subject, scene):
        blob = _norm_key(source)
        if not blob:
            continue
        for motion, kws in rules:
            if any(re.search(r'(?:^|_)' + re.escape(kw) + r'(?:_|$)', blob) for kw in kws):
                return motion
    return 'bat_nay'


def _make_diecut_rgba(rgb, fg_mask, border_px=10):
    """Cắt sát theo chủ thể + thêm viền giấy thủ công trắng dày (die-cut) và mép giấy ấm."""
    ys, xs = np.where(fg_mask > 0)
    if len(xs) < 20:
        return None
    h, w = fg_mask.shape
    pad = int(border_px) + 12
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(w, int(xs.max()) + pad + 1)
    y1 = min(h, int(ys.max()) + pad + 1)

    rgb_c = rgb[y0:y1, x0:x1]
    fg_c = fg_mask[y0:y1, x0:x1]

    k_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(3, border_px * 2 + 1), max(3, border_px * 2 + 1)))
    k_rim = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (max(5, border_px * 2 + 5), max(5, border_px * 2 + 5)))
    white_m = cv2.dilate(fg_c, k_in)
    rim_m = cv2.dilate(fg_c, k_rim)

    alpha_rim = cv2.GaussianBlur(rim_m, (3, 3), 0.8)
    alpha_white = cv2.GaussianBlur(white_m, (3, 3), 0.8)
    alpha_fg = cv2.GaussianBlur(fg_c, (3, 3), 0.8)

    ch, cw = rgb_c.shape[:2]
    out_rgb = np.zeros((ch, cw, 3), dtype=np.float32)
    # 1) Mép giấy kraft ấm mỏng ngoài cùng
    out_rgb[:] = np.array([204.0, 191.0, 168.0], dtype=np.float32)
    # 2) Viền giấy trắng cắt tay (die-cut)
    aw = (alpha_white.astype(np.float32) / 255.0)[..., None]
    out_rgb = out_rgb * (1.0 - aw) + np.array([252.0, 249.0, 242.0], dtype=np.float32) * aw
    # 3) Ảnh chủ thể gốc sắc nét bên trong
    af = (alpha_fg.astype(np.float32) / 255.0)[..., None]
    out_rgb = out_rgb * (1.0 - af) + rgb_c.astype(np.float32) * af

    rgba = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8), alpha_rim])
    return Image.fromarray(rgba, mode='RGBA')


def extract_white_bg_cutout(im, border_px=10):
    """Tách nền trắng nối biên (không đục lỗ các mảng trắng bên trong chủ thể) + viền die-cut."""
    rgb = np.asarray(im.convert('RGB'))
    max_ch = rgb.max(axis=2)
    min_ch = rgb.min(axis=2)
    near_white = (min_ch >= 208) & ((max_ch - min_ch) <= 36)

    num_labels, labels = cv2.connectedComponents(near_white.astype(np.uint8), connectivity=4)
    border_labels = set()
    border_labels.update(np.unique(labels[0, :]).tolist())
    border_labels.update(np.unique(labels[-1, :]).tolist())
    border_labels.update(np.unique(labels[:, 0]).tolist())
    border_labels.update(np.unique(labels[:, -1]).tolist())
    border_labels.discard(0)

    if border_labels:
        bg_mask = np.isin(labels, list(border_labels))
    else:
        bg_mask = np.zeros(near_white.shape, dtype=bool)

    fg_mask = (~bg_mask).astype(np.uint8) * 255
    k_clean = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, k_clean)
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, k_clean)

    frac = float((fg_mask > 0).mean())
    if frac < 0.01 or frac > 0.96:
        return None
    return _make_diecut_rgba(rgb, fg_mask, border_px=border_px)


def _get_rembg_session():
    global _REMBG_SESSION
    if _REMBG_SESSION is not None:
        return _REMBG_SESSION
    import rembg
    _REMBG_SESSION = rembg.new_session('u2netp')
    return _REMBG_SESSION


def extract_auto_cutout_and_inpaint(im, depth_map=None, border_px=8):
    """Tự tách chủ thể từ 1 ảnh duy nhất (rembg u2netp -> fallback depth map) + vá nền cv2.inpaint."""
    rgb = np.asarray(im.convert('RGB'))
    h, w = rgb.shape[:2]
    fg_mask = None

    try:
        sess = _get_rembg_session()
        import rembg
        raw_m = rembg.remove(im.convert('RGB'), session=sess, only_mask=True)
        m_arr = np.asarray(raw_m.convert('L'))
        if m_arr.shape != (h, w):
            m_arr = cv2.resize(m_arr, (w, h), interpolation=cv2.INTER_LINEAR)
        cand = (m_arr >= 128).astype(np.uint8) * 255
        frac = float((cand > 0).mean())
        if 0.02 <= frac <= 0.72:
            fg_mask = cand
    except Exception:
        fg_mask = None

    if fg_mask is None and depth_map is not None:
        dm = depth_map.astype(np.float32)
        if dm.shape[:2] != (h, w):
            dm = cv2.resize(dm, (w, h), interpolation=cv2.INTER_LINEAR)
        lo, hi = float(dm.min()), float(dm.max())
        if hi - lo > 1e-4:
            dn = (dm - lo) / (hi - lo)
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            cx = (xx - w * 0.5) / (w * 0.42)
            cy = (yy - h * 0.48) / (h * 0.42)
            gauss = np.exp(-0.5 * (cx * cx + cy * cy))
            score = dn * (0.55 + 0.45 * gauss)
            cand = (score >= 0.58).astype(np.uint8) * 255
            k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
            cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, k)
            frac = float((cand > 0).mean())
            if 0.04 <= frac <= 0.68:
                fg_mask = cand

    if fg_mask is None:
        return im.convert('RGB'), None, 0.0

    # Vá nền nhẹ sau chủ thể bằng OpenCV inpaint
    k_dil = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    hole = cv2.dilate(fg_mask, k_dil)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    inpainted_bgr = cv2.inpaint(bgr, hole, 7, cv2.INPAINT_TELEA)
    bg_pil = Image.fromarray(cv2.cvtColor(inpainted_bgr, cv2.COLOR_BGR2RGB), mode='RGB')
    subj_rgba = _make_diecut_rgba(rgb, fg_mask, border_px=border_px)
    if subj_rgba is None:
        return im.convert('RGB'), None, 0.0
    return bg_pil, subj_rgba, 0.30


def synth_paper_flip(sr=44100):
    """Tiếng lật trang giấy sột soạt nhẹ (0.22s)."""
    dur = 0.22
    n = int(round(dur * sr))
    rng = np.random.default_rng(17)
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    # Lọc thông dải mềm tạo cảm giác ma sát giấy thật
    win = max(3, int(sr * 0.0007))
    smooth = np.convolve(noise, np.ones(win, np.float32) / win, mode='same')
    hp = noise - smooth
    t = np.linspace(0.0, 1.0, n, dtype=np.float32)
    env = np.maximum(0.0, np.sin(np.pi * t)) ** 1.4
    sig = hp * env
    mx = float(np.abs(sig).max()) or 1.0
    return (sig / mx * 0.85).astype(np.float32)


def synth_paper_pop(sr=44100):
    """Tiếng bật bìa cứng pop-up êm tai (0.11s)."""
    dur = 0.11
    n = int(round(dur * sr))
    t = np.linspace(0.0, dur, n, dtype=np.float32)
    freq = 160.0 + 290.0 * np.exp(-t * 28.0)
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    env = np.exp(-t * 32.0) * np.minimum(1.0, t / 0.005)
    sig = np.sin(phase) * env
    mx = float(np.abs(sig).max()) or 1.0
    return (sig / mx * 0.85).astype(np.float32)


def _compute_mouth_env(voice_sig, total_sec, fps=FPS, sr=44100):
    n_frames = max(1, int(round(total_sec * fps)))
    if voice_sig is None or len(voice_sig) == 0:
        return np.zeros(n_frames, dtype=np.float32)
    hop = max(1, int(round(sr / fps)))
    env = np.zeros(n_frames, dtype=np.float32)
    for fi in range(n_frames):
        a = fi * hop
        b = min(len(voice_sig), a + hop)
        if b > a:
            env[fi] = float(np.sqrt(np.mean(voice_sig[a:b] ** 2) + 1e-12))
    p95 = float(np.percentile(env, 95)) if len(env) else 1.0
    if p95 < 1e-4:
        return np.zeros(n_frames, dtype=np.float32)
    return np.clip((env / p95 - 0.15) / 0.85, 0.0, 1.0)


def _smoothstep(x):
    x = max(0.0, min(1.0, float(x)))
    return x * x * (3.0 - 2.0 * x)


def _cam_for_scene(idx, e, portrait):
    m = idx % 4
    if portrait:
        z_base = 6.25
        y_base = 2.15
        look_y = 1.45
        fov = 44.0
        if m == 0:
            pos = [-0.25 + 0.50 * e, y_base - 0.15 * e, z_base - 0.45 * e]
        elif m == 1:
            pos = [0.35 - 0.70 * e, y_base + 0.12 * math.sin(e * math.pi), z_base - 0.25]
        elif m == 2:
            pos = [-0.30 + 0.60 * e, y_base + 0.18 - 0.22 * e, z_base - 0.35]
        else:
            pos = [0.22 * math.cos(e * math.pi), y_base - 0.10 + 0.20 * e, z_base - 0.55 + 0.35 * e]
    else:
        z_base = 5.10
        y_base = 2.05
        look_y = 1.38
        fov = 41.0
        if m == 0:
            pos = [-0.35 + 0.70 * e, y_base - 0.12 * e, z_base - 0.35 * e]
        elif m == 1:
            pos = [0.45 - 0.90 * e, y_base + 0.10 * math.sin(e * math.pi), z_base - 0.20]
        elif m == 2:
            pos = [-0.35 + 0.70 * e, y_base + 0.16 - 0.20 * e, z_base - 0.25]
        else:
            pos = [0.30 * math.cos(e * math.pi), y_base - 0.08 + 0.18 * e, z_base - 0.45 + 0.30 * e]
    return {'pos': [round(v, 4) for v in pos], 'look': [0.0, look_y, -0.35], 'fov': fov}


def build_papercraft_states(
    scenes, timeline, total_sec, title, want_subs, sub_style,
    word_timings=None, voice_sig=None, portrait=True, gap=0.45,
    parse_stat_fn=None, format_stat_fn=None, wrap_words_fn=None,
    pop_state_fn=None, strip_tags_fn=None,
):
    """Sinh trước toàn bộ state JSON cho sân khấu Pop-Up 3D + 1 ảnh bìa sạch."""
    n = len(timeline)
    spans = []
    for i, (idx, st, en, say_dur) in enumerate(timeline):
        v_start = 0.0 if i == 0 else st - gap * 0.5
        v_end = total_sec if i == n - 1 else en + gap * 0.5
        spans.append((idx, v_start, v_end, st, st + say_dur))

    strip_fn = strip_tags_fn or (lambda s: s)
    wrap_fn = wrap_words_fn or (lambda s, k: [s.split()[j:j + k] for j in range(0, len(s.split()), k)])
    max_w_chunk = 3 if sub_style == 'viral' else (7 if portrait else 10)
    scene_words = [strip_fn(sc['say']).split() for sc in scenes]
    scene_chunks = [wrap_fn(sc['say'], max_w_chunk) for sc in scenes]
    stat_parsed = {i: parse_stat_fn(sc.get('stat', '')) for i, sc in enumerate(scenes) if sc.get('stat') and parse_stat_fn}

    mouth_env = _compute_mouth_env(voice_sig, total_sec, fps=FPS, sr=44100)
    total_frames = max(1, int(round(total_sec * FPS)))
    frames = []
    cur_i = 0

    for fi in range(total_frames):
        t = fi / FPS
        while cur_i + 1 < n and t >= spans[cur_i][2]:
            cur_i += 1
        idx, v_start, v_end, say_st, say_en = spans[cur_i]
        sc = scenes[idx]
        dur_v = max(0.15, v_end - v_start)
        age = max(0.0, t - v_start)
        prog = max(0.0, min(1.0, age / dur_v))
        e = _smoothstep(prog)

        unfold = max(0.0, min(1.0, age / 0.62))
        turn = max(0.0, min(1.0, age / 0.55)) if cur_i > 0 else 0.0
        prev_idx = spans[cur_i - 1][0] if cur_i > 0 else None

        talk_amp = float(mouth_env[min(fi, len(mouth_env) - 1)]) if (say_st <= t <= say_en) else 0.0

        stat_text = ''
        if sc.get('stat'):
            parsed_st = stat_parsed.get(idx)
            if parsed_st is not None and format_stat_fn:
                stat_text = format_stat_fn(parsed_st, min(1.0, age / 0.85))
            else:
                stat_text = sc['stat']

        sub_obj = None
        if want_subs and (say_st - 0.05 <= t <= say_en + 0.14):
            rel_t = max(0.0, t - say_st)
            dur_s = max(0.1, say_en - say_st)
            if sub_style == 'pop' and pop_state_fn:
                words = scene_words[idx]
                wt = word_timings[idx] if (word_timings and idx < len(word_timings)) else None
                pick = pop_state_fn(words, wt, rel_t, dur_s)
                if pick is not None:
                    wi, w_sc = pick
                    w_txt = words[wi]
                    accent = bool(re.search(r'[?!\d]', w_txt) or (wi % 5 == 4))
                    sub_obj = {'mode': 'pop', 'text': w_txt, 'accent': accent, 'scale': w_sc}
            else:
                chunks = scene_chunks[idx]
                if chunks:
                    all_w = sum(len(c) for c in chunks)
                    wt = word_timings[idx] if (word_timings and idx < len(word_timings)) else None
                    if wt and len(wt) == all_w:
                        w_pos = 0
                        for j, (ws, _we) in enumerate(wt):
                            if ws <= rel_t:
                                w_pos = j
                            else:
                                break
                    else:
                        w_pos = int(max(0.0, min(0.999, rel_t / dur_s)) * all_w)
                    acc, ci, ai = 0, 0, 0
                    for k, ch in enumerate(chunks):
                        if w_pos < acc + len(ch):
                            ci, ai = k, w_pos - acc
                            break
                        acc += len(ch)
                    txt = ' '.join(chunks[ci])
                    if sub_style == 'viral':
                        accent = bool(re.search(r'[?!\d]', txt) or (len(chunks) > 1 and ci == len(chunks) - 1))
                        sub_obj = {'mode': 'viral', 'text': txt, 'accent': accent, 'scale': 1.0}
                    else:
                        sub_obj = {'mode': 'pill', 'text': txt, 'activeIdx': ai}

        frames.append({
            't': round(t, 3),
            'sceneIdx': idx,
            'prevIdx': prev_idx,
            'prog': round(prog, 4),
            'unfold': round(unfold, 4),
            'turn': round(turn, 4),
            'motion': sc.get('motion_resolved', 'bat_nay'),
            'travelScale': round(float(sc.get('travel_scale', 1.0)), 3),
            'talkAmp': round(talk_amp, 3),
            'cam3d': _cam_for_scene(idx, e, portrait),
            'title': title if t < 2.2 else '',
            'stat': stat_text,
            'statAge': round(age, 3),
            'sub': sub_obj,
            'overall': round(fi / max(1, total_frames - 1), 4),
            'isThumb': False,
            'quality': 0.88,
        })

    # Ảnh bìa sạch (ưu tiên cảnh có chủ thể chuyển động đẹp nhất, không dính phụ đề)
    hero_i = next((i for i, sc in enumerate(scenes) if sc.get('has_subject') and sc.get('motion_resolved') == 'bay_luon'), None)
    if hero_i is None:
        hero_i = next((i for i, sc in enumerate(scenes) if sc.get('has_subject')), 0)
    thumb_state = {
        't': 1.2,
        'sceneIdx': hero_i,
        'prevIdx': None,
        'prog': 0.52,
        'unfold': 1.0,
        'turn': 0.0,
        'motion': scenes[hero_i].get('motion_resolved', 'bat_nay'),
        'travelScale': float(scenes[hero_i].get('travel_scale', 1.0)),
        'talkAmp': 0.0,
        'cam3d': {'pos': [0.0, 2.05, 5.45 if portrait else 4.55], 'look': [0.0, 1.48, -0.35], 'fov': 43.0 if portrait else 40.0},
        'title': '',
        'stat': '',
        'statAge': 0.0,
        'sub': None,
        'overall': 0.0,
        'isThumb': True,
        'quality': 0.94,
    }
    return frames, thumb_state


def _start_local_server(stage_dir):
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {
            **http.server.SimpleHTTPRequestHandler.extensions_map,
            '.js': 'application/javascript',
            '.mjs': 'application/javascript',
            '.ttf': 'font/ttf',
        }

        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=stage_dir, **kwargs)

        def log_message(self, fmt, *args):
            pass

    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, port


def _render_chunk_worker(args):
    wi, port, w, h, scene_urls, states_slice, out_chunk_mp4, thumb_state, thumb_path, ff_exe = args
    from playwright.sync_api import sync_playwright

    cmd = [
        ff_exe, '-y', '-v', 'error',
        '-f', 'image2pipe', '-vcodec', 'mjpeg', '-r', str(FPS), '-i', '-',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p',
        '-r', str(FPS), '-g', str(FPS), '-keyint_min', str(FPS),
        '-video_track_timescale', '15360',
        out_chunk_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    webgl_flag = False
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    '--no-sandbox',
                    '--disable-dev-shm-usage',
                    '--use-angle=swiftshader',
                    '--enable-unsafe-swiftshader',
                    '--ignore-gpu-blocklist',
                ],
            )
            page = browser.new_page(viewport={'width': w, 'height': h})
            page.on('console', lambda m: print(f'[P{wi} {m.type}] {m.text}', flush=True) if m.type in ('error', 'warning') else None)
            page.on('pageerror', lambda e: print(f'[P{wi} PAGEERR] {e}', flush=True))
            page.goto(f'http://127.0.0.1:{port}/stage.html', wait_until='domcontentloaded')
            init_res = page.evaluate('cfg => window.initStage(cfg)', {'w': w, 'h': h, 'scenes': scene_urls})
            webgl_flag = bool(isinstance(init_res, dict) and init_res.get('webgl'))
            page.wait_for_function('() => window.ready === true', timeout=45000)

            for st in states_slice:
                data_url = page.evaluate('s => window.renderFrame(s)', st)
                proc.stdin.write(base64.b64decode(data_url.split(',', 1)[1]))

            if thumb_state is not None and thumb_path:
                data_url = page.evaluate('s => window.renderFrame(s)', thumb_state)
                with open(thumb_path, 'wb') as tf:
                    tf.write(base64.b64decode(data_url.split(',', 1)[1]))

            browser.close()
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'Papercraft worker {wi} FFmpeg lỗi (exit {ret}).')
    return {'wi': wi, 'frames': len(states_slice), 'webgl': webgl_flag}


def render_papercraft_variant(
    scene_assets, scenes, timeline, total_sec, wav_path, title, want_subs,
    out_mp4, out_cover, w, h, sub_style='viral', word_timings=None,
    voice_sig=None, work_dir=None, ff_exe='ffmpeg', gap=0.45,
    cover_maker=None, parse_stat_fn=None, format_stat_fn=None,
    wrap_words_fn=None, pop_state_fn=None, strip_tags_fn=None,
):
    """Dựng 1 bản video Pop-Up Book 3D (dọc hoặc ngang) song song tối đa 4 luồng Chromium."""
    portrait = h > w
    stage_dir = os.path.join(work_dir, f'paper_stage_{w}x{h}')
    os.makedirs(os.path.join(stage_dir, 'lib'), exist_ok=True)
    for fn in ('stage.html', 'paper3d.js'):
        shutil.copyfile(os.path.join(PAPER_WEB_DIR, fn), os.path.join(stage_dir, fn))
    shutil.copyfile(THREE_SRC, os.path.join(stage_dir, 'lib', 'three.module.js'))
    if os.path.exists(FONT_FILE):
        shutil.copyfile(FONT_FILE, os.path.join(stage_dir, 'Montserrat.ttf'))

    scene_names = []
    for i, asset in enumerate(scene_assets):
        bg_pil, subj_rgba, travel_sc = asset
        bg_name = f'bg_{i}.jpg'
        bg_pil.convert('RGB').save(os.path.join(stage_dir, bg_name), quality=88)
        subj_name = ''
        if subj_rgba is not None:
            subj_name = f'subj_{i}.png'
            subj_rgba.save(os.path.join(stage_dir, subj_name))
        scenes[i]['has_subject'] = subj_rgba is not None
        scenes[i]['travel_scale'] = travel_sc
        scene_names.append((bg_name, subj_name))

    frames, thumb_state = build_papercraft_states(
        scenes, timeline, total_sec, title, want_subs, sub_style,
        word_timings=word_timings, voice_sig=voice_sig, portrait=portrait, gap=gap,
        parse_stat_fn=parse_stat_fn, format_stat_fn=format_stat_fn,
        wrap_words_fn=wrap_words_fn, pop_state_fn=pop_state_fn, strip_tags_fn=strip_tags_fn,
    )
    total_frames = len(frames)

    srv, port = _start_local_server(stage_dir)
    scene_urls = [
        {
            'bgUrl': f'http://127.0.0.1:{port}/{bn}',
            'subjUrl': f'http://127.0.0.1:{port}/{sn}' if sn else '',
        }
        for bn, sn in scene_names
    ]
    thumb_clean_path = os.path.join(work_dir, f'paper_thumb_{w}x{h}.jpg')

    n_workers = min(4, max(1, os.cpu_count() or 1)) if total_frames >= 48 else 1
    chunk_size = int(math.ceil(total_frames / n_workers))
    tasks, chunk_paths = [], []
    for wi in range(n_workers):
        a = wi * chunk_size
        b = min(total_frames, a + chunk_size)
        if a >= b:
            continue
        cp = os.path.join(work_dir, f'paper_chunk_{w}x{h}_{wi}.mp4')
        chunk_paths.append(cp)
        tasks.append((
            wi, port, w, h, scene_urls, frames[a:b], cp,
            thumb_state if wi == 0 else None,
            thumb_clean_path if wi == 0 else None,
            ff_exe,
        ))

    print(f'Dựng 3D Xếp giấy {w}x{h} ({total_sec:.1f}s, {total_frames} frame, {len(chunk_paths)} luồng song song, phụ đề={sub_style})...', flush=True)
    try:
        if len(chunk_paths) == 1:
            results = [_render_chunk_worker(tasks[0])]
        else:
            ctx = multiprocessing.get_context('spawn')
            with ctx.Pool(processes=len(chunk_paths)) as pool:
                results = pool.map(_render_chunk_worker, tasks)
    finally:
        srv.shutdown()

    webgl_used = all(r.get('webgl') for r in results)
    concat_txt = os.path.join(work_dir, f'paper_concat_{w}x{h}.txt')
    with open(concat_txt, 'w', encoding='utf-8') as f:
        for cp in chunk_paths:
            f.write(f"file '{cp.replace(chr(92), '/')}'\n")
    subprocess.run([
        ff_exe, '-y', '-v', 'error',
        '-f', 'concat', '-safe', '0', '-i', concat_txt,
        '-i', wav_path,
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'copy',
        '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart',
        out_mp4,
    ], check=True)

    thumb_pil = Image.open(thumb_clean_path).convert('RGB') if os.path.exists(thumb_clean_path) else scene_assets[0][0].convert('RGB')
    if cover_maker:
        cover_maker(thumb_pil, title, out_cover, w, h)
    else:
        thumb_pil.save(out_cover, quality=92)
    return {'webgl': webgl_used}
