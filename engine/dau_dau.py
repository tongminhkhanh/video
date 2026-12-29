# -*- coding: utf-8 -*-
"""Đầu Đậu 2.5D – Hoạt hình nhân vật Đầu Đậu (2D Canvas bean cast) diễn trên nền Muse
với chuyển động máy quay liên tục, nhép miệng theo giọng đọc, phụ đề Pop từng từ kiểu Ricks Clips.
Chạy: python engine/dau_dau.py job.json out_dir
"""
import base64
import functools
import http.server
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import kham_pha as KP
import lam_video as LV
import muse as MUSE
import shorts_kit as SK
import voice_tags as VT

WEB_DIR = os.path.join(HERE, 'dau_dau_web')
FONT_FILE = os.path.join(HERE, 'assets', 'fonts', 'Montserrat.ttf')

FPS = 30
LEAD = 0.25
GAP = 0.18
TAIL = 0.65
MAX_BEATS = 24

VALID_EXPRS = {
    'neutral', 'grin', 'beam', 'smile', 'smugsmile', 'smirk', 'sly',
    'bored', 'sleepy', 'stern', 'angry', 'shock', 'nervous', 'think',
    'laugh', 'wink',
}
VALID_ARMS = {
    'hang', 'hip', 'wave', 'up', 'point', 'hold', 'holdUp', 'staff',
    'chin', 'mouth', 'cross', 'thumb',
}
VALID_OUTFITS = {
    'tee', 'suit', 'trench', 'lab', 'overalls', 'hoodie', 'sweater',
    'dress', 'uniform', 'apron', 'dong_phuc_hs', 'ao_dai', 'bo_do_the_thao',
}
VALID_HATS = {
    'cap', 'hair', 'fedora', 'hardhat', 'straw', 'pilot', 'beanie',
    'tophat', 'bald', 'bun', 'long', 'pigtails', 'curly', 'spiky',
    'flatcap', 'bowler', 'gendarme', 'non_la', 'mu_luoi_trai',
}
VALID_PROPS = {
    'envelope', 'bill', 'cash', 'cigar', 'pitchfork', 'wrench', 'briefcase',
    'scroll', 'phone', 'book', 'magnifier', 'coffee', 'coin',
    'bang_diem', 'sach_vo', 'dien_thoai', 'loa_tay',
}
CAM_ROT = ('zoom_in', 'pan_right', 'orbit', 'pan_left', 'punch_in', 'zoom_out')


def log(*a):
    print(*a, flush=True)


def _norm_key(s):
    return re.sub(r'[^a-z0-9_]+', '_', KP.khong_dau(s or '')).strip('_')


def _default_cast():
    return [
        {
            'name': 'Minh',
            'key': 'minh',
            'kid': True,
            'outfit': 'dong_phuc_hs',
            'top': '#ffffff',
            'pants': '#1f3a6d',
            'hairStyle': 'hair',
            'hair': '#2b211c',
            'hat': None,
            'hatCol': None,
            'voice': '',
            'propR': 'sach_vo',
        },
        {
            'name': 'Cô Lan',
            'key': 'co_lan',
            'kid': False,
            'outfit': 'ao_dai',
            'top': '#db2777',
            'pants': '#f8fafc',
            'hairStyle': 'bun',
            'hair': '#261b18',
            'glasses': 'round',
            'hat': None,
            'hatCol': None,
            'voice': '',
            'propR': None,
        },
    ]


def _parse_char_line(line):
    """Đọc dòng khai báo: '- Minh | trang_phuc: dong_phuc_hs | mau: #2563eb | mu: mu_luoi_trai | tre_em: co | giong: ...'"""
    s = re.sub(r'^[-*•]\s*', '', line.strip())
    parts = [p.strip() for p in s.split('|') if p.strip()]
    if not parts:
        return None
    name = parts[0].split(':', 1)[-1].strip() if re.match(r'^tên\s*:', parts[0], re.I) else parts[0]
    if not name:
        return None
    ch = {
        'name': name[:28],
        'key': _norm_key(name),
        'kid': False,
        'outfit': 'tee',
        'top': None,
        'pants': None,
        'hat': None,
        'hatCol': None,
        'hair': '#2b211c',
        'hairStyle': 'hair',
        'glasses': None,
        'voice': '',
        'propR': None,
    }
    for p in parts[1:]:
        if ':' not in p:
            continue
        k, v = p.split(':', 1)
        kn = _norm_key(k)
        vn = v.strip()
        if kn in ('trang_phuc', 'outfit', 'ao'):
            if vn in VALID_OUTFITS:
                ch['outfit'] = vn
            elif 'hoc_sinh' in _norm_key(vn) or 'dong_phuc' in _norm_key(vn):
                ch['outfit'] = 'dong_phuc_hs'
                ch['kid'] = True
            elif 'ao_dai' in _norm_key(vn):
                ch['outfit'] = 'ao_dai'
            elif 'vest' in _norm_key(vn) or 'suit' in _norm_key(vn):
                ch['outfit'] = 'suit'
            elif 'vay' in _norm_key(vn) or 'dress' in _norm_key(vn):
                ch['outfit'] = 'dress'
        elif kn in ('mau', 'top', 'color'):
            if re.fullmatch(r'#[0-9a-fA-F]{6}', vn):
                ch['top'] = vn
        elif kn in ('quan', 'pants'):
            if re.fullmatch(r'#[0-9a-fA-F]{6}', vn):
                ch['pants'] = vn
        elif kn in ('mu', 'hat', 'toc'):
            if vn in VALID_HATS:
                ch['hat'] = vn
        elif kn in ('mau_mu', 'hat_col', 'hatcol'):
            if re.fullmatch(r'#[0-9a-fA-F]{6}', vn):
                ch['hatCol'] = vn
        elif kn in ('kinh', 'glasses'):
            if vn in ('round', 'aviator', 'goggles'):
                ch['glasses'] = vn
        elif kn in ('tre_em', 'kid', 'nho'):
            ch['kid'] = _norm_key(vn) in ('1', 'co', 'true', 'yes')
        elif kn in ('dao_cu', 'prop'):
            if vn in VALID_PROPS:
                ch['propR'] = vn
        elif kn in ('giong', 'voice'):
            ch['voice'] = vn
    return ch


def _infer_expr(text):
    low = (text or '').lower()
    if any(k in low for k in ('sốc', 'trời ơi', 'bất ngờ', 'không thể tin', 'ối', 'hả?!', 'thật á')):
        return 'shock'
    if any(k in low for k in ('cười', 'haha', 'hihi', 'buồn cười', 'hài', 'đúng luôn')):
        return 'laugh'
    if any(k in low for k in ('bực', 'giận', 'tức', 'quát', 'sai bét')):
        return 'angry'
    if any(k in low for k in ('lo', 'sợ', 'run', 'chết rồi', 'tiêu rồi', 'nguy')):
        return 'nervous'
    if any(k in low for k in ('mẹo', 'bí mật', 'chiêu', 'đỉnh', 'thật ra', 'hóa ra', 'bẫy')):
        return 'smugsmile'
    if '?' in low or any(k in low for k in ('tại sao', 'vì sao', 'làm sao', 'nhỉ', 'đoán xem')):
        return 'think'
    if '!' in low:
        return 'beam'
    return 'grin'


def _infer_arms(expr, speaking):
    if expr == 'shock':
        return 'up', 'up'
    if expr == 'laugh':
        return 'hip', 'wave'
    if expr == 'angry':
        return 'hip', 'point'
    if expr == 'nervous':
        return 'mouth', 'hang'
    if expr == 'think':
        return 'chin', 'hang'
    if expr == 'smugsmile':
        return 'cross', 'thumb' if speaking else 'cross'
    if expr == 'beam':
        return 'wave', 'thumb'
    if speaking:
        return 'hang', 'point'
    return 'hang', 'hip'


def _parse_directing(raw_dir, cast_map):
    """Đọc dòng DIỄN: Nam [bieu_cam: shock, tay: up] | Cô Lan [bieu_cam: smugsmile] | cam: punch_in | nhan: BẪY!"""
    out = {'actors': {}, 'cam': '', 'placard': '', 'shake': False}
    if not raw_dir:
        return out
    for part in raw_dir.split('|'):
        seg = part.strip()
        if not seg:
            continue
        mc = re.match(r'^(cam|may|camera)\s*:\s*(.+)$', seg, re.I)
        if mc:
            out['cam'] = _norm_key(mc.group(2))
            continue
        mn = re.match(r'^(nhan|bang|label|chu)\s*:\s*(.+)$', seg, re.I)
        if mn:
            out['placard'] = mn.group(2).strip()[:28]
            continue
        if _norm_key(seg) in ('rung', 'shake'):
            out['shake'] = True
            continue
        ma = re.match(r'^([^\[]+?)\s*\[([^\]]+)\]\s*$', seg)
        if ma:
            cname = _norm_key(ma.group(1))
            if cname not in cast_map:
                # Cho phép khớp tên gần (vd: "Lan" -> "co_lan")
                found = next((k for k in cast_map if cname and (cname in k or k in cname)), None)
                if found:
                    cname = found
            info = {}
            for kv in ma.group(2).split(','):
                if ':' not in kv:
                    continue
                kk, vv = kv.split(':', 1)
                kn = _norm_key(kk)
                vn = vv.strip()
                if kn in ('bieu_cam', 'expr', 'mat'):
                    if vn in VALID_EXPRS:
                        info['expr'] = vn
                elif kn in ('tay', 'arm'):
                    if vn in VALID_ARMS:
                        info['arm'] = vn
                elif kn in ('tay_trai', 'l'):
                    if vn in VALID_ARMS:
                        info['L'] = vn
                elif kn in ('tay_phai', 'r'):
                    if vn in VALID_ARMS:
                        info['R'] = vn
                elif kn in ('dao_cu', 'prop'):
                    if vn in VALID_PROPS:
                        info['propR'] = vn
                elif kn in ('rung', 'shake'):
                    if _norm_key(vn) in ('1', 'co', 'true'):
                        out['shake'] = True
            if cname:
                out['actors'][cname] = info
    return out


def parse_script(text):
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u2060\ufffc\u200b\ufeff]', '', text)
    text = re.sub(r'(?m)^[ \t]*```.*$', '', text).replace('**', '')

    res = {
        'title': '',
        'style': '',
        'khung': '',
        'voice': '',
        'nhac': '',
        'cta': '',
        'cast': [],
        'beats': [],
        'backgrounds': [],
    }
    in_cast = False
    cur_scene = ''
    cur_dir = ''
    bg_index = {}

    def get_bg_idx(desc):
        clean = (desc or '').strip()
        if not clean:
            clean = 'bright warm cozy Vietnamese elementary classroom background'
        if clean not in bg_index:
            bg_index[clean] = len(res['backgrounds'])
            res['backgrounds'].append(clean)
        return bg_index[clean]

    for raw in text.split('\n'):
        line = raw.strip()
        if not line or re.fullmatch(r'-{3,}', line):
            continue
        if in_cast and re.match(r'^[-*•]\s+', line):
            ch = _parse_char_line(line)
            if ch:
                res['cast'].append(ch)
            continue
        in_cast = False

        m = re.match(r'^([^:]{2,24}):\s*(.*)$', line)
        if m:
            key_raw = m.group(1).strip()
            kn = _norm_key(key_raw)
            val = m.group(2).strip()
            if kn in ('ten', 'tieu_de'):
                res['title'] = val
                continue
            if kn in ('phong_cach', 'style'):
                res['style'] = val
                continue
            if kn == 'khung':
                res['khung'] = val
                continue
            if kn in ('giong', 'voice'):
                res['voice'] = val
                continue
            if kn in ('nhac', 'music'):
                res['nhac'] = val
                continue
            if kn == 'cta':
                res['cta'] = val
                continue
            if kn in ('nhan_vat', 'cast', 'dan_dien_vien'):
                in_cast = True
                if val:
                    ch = _parse_char_line(val)
                    if ch:
                        res['cast'].append(ch)
                continue
            if kn in ('canh', 'boi_canh', 'nen', 'bg', 'scene'):
                cur_scene = val
                get_bg_idx(cur_scene)
                continue
            if kn in ('dien', 'act', 'camera', 'may'):
                cur_dir = val
                continue
            if kn in ('nhan', 'bang', 'label'):
                cur_dir = (cur_dir + ' | nhan: ' + val).strip(' |')
                continue
            if kn in ('ke', 'thoai', 'loi', 'say', 'narration'):
                if val:
                    res['beats'].append({
                        'speaker': '',
                        'say': val,
                        'bg_idx': get_bg_idx(cur_scene),
                        'dir_raw': cur_dir,
                    })
                    cur_dir = ''
                continue
            # Kiểm tra tên nhân vật nói trực tiếp: "Minh: câu thoại"
            matched = next((c for c in res['cast'] if c['key'] == kn or _norm_key(c['name']) == kn), None)
            if not matched and not res['cast'] and len(key_raw.split()) <= 3 and kn not in ('so', 'anh', 'cau', 'dap_an', 'giai_thich'):
                # Tự tạo nhân vật khi kịch bản không khai báo khối NHÂN VẬT:
                pass
            if matched and val:
                res['beats'].append({
                    'speaker': matched['key'],
                    'say': val,
                    'bg_idx': get_bg_idx(cur_scene),
                    'dir_raw': cur_dir,
                })
                cur_dir = ''
                continue

        # Dòng văn tự do -> thành 1 beat kể chuyện
        if len(line) >= 3:
            res['beats'].append({
                'speaker': '',
                'say': line,
                'bg_idx': get_bg_idx(cur_scene),
                'dir_raw': cur_dir,
            })
            cur_dir = ''

    if not res['cast']:
        res['cast'] = _default_cast()
    if not res['backgrounds']:
        res['backgrounds'].append('bright warm cozy Vietnamese elementary classroom background')

    res['beats'] = res['beats'][:MAX_BEATS]
    cast_map = {c['key']: c for c in res['cast']}
    for idx, bt in enumerate(res['beats']):
        bt['dir'] = _parse_directing(bt.pop('dir_raw', ''), cast_map)
        if not bt['dir']['cam']:
            bt['dir']['cam'] = CAM_ROT[idx % len(CAM_ROT)]
        if not bt['speaker'] and res['cast']:
            # Người kể chung vẫn cho nhân vật đầu làm trọng tâm, luân phiên khi có nhiều lượt
            bt['speaker'] = res['cast'][0]['key'] if len(res['cast']) == 1 else res['cast'][idx % min(2, len(res['cast']))]['key']
    if not res['title'] and res['beats']:
        first_words = VT.strip_display_tags(res['beats'][0]['say']).split()[:9]
        res['title'] = ' '.join(first_words)
    return res


def compute_mouth_env(sig, total_sec, fps=30, sr=44100):
    """Tính biên độ giọng đọc theo từng frame (0..1) để nhép miệng nhân vật."""
    n_frames = max(1, int(round(total_sec * fps)))
    hop = max(1, int(round(sr / fps)))
    env = np.zeros(n_frames, dtype=np.float32)
    for fi in range(n_frames):
        a = fi * hop
        b = min(len(sig), a + hop)
        if b > a:
            rms = float(np.sqrt(np.mean(sig[a:b] ** 2) + 1e-12))
            env[fi] = rms
    p95 = float(np.percentile(env, 95)) if len(env) else 1.0
    if p95 < 1e-4:
        return np.zeros(n_frames, dtype=np.float32)
    norm = np.clip((env / p95 - 0.14) / 0.86, 0.0, 1.0)
    return norm


def build_stage_layout(cast_list, portrait=True):
    n = min(3, max(1, len(cast_list)))
    if portrait:
        if n == 1:
            return [(0.50, 0.90, 0.82, 1)]
        if n == 2:
            return [(0.27, 0.90, 0.72, 1), (0.73, 0.90, 0.72, -1)]
        return [(0.20, 0.90, 0.60, 1), (0.50, 0.88, 0.66, 1), (0.80, 0.90, 0.60, -1)]
    else:
        if n == 1:
            return [(0.50, 0.91, 0.78, 1)]
        if n == 2:
            return [(0.31, 0.91, 0.74, 1), (0.69, 0.91, 0.74, -1)]
        return [(0.22, 0.91, 0.66, 1), (0.50, 0.89, 0.70, 1), (0.78, 0.91, 0.66, -1)]


def start_local_server(stage_dir):
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=stage_dir, **kwargs)

        def log_message(self, fmt, *args):
            pass

    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, port


def make_cartoon_bg_fallback(idx, w, h):
    palettes = [
        ((254, 243, 199), (253, 224, 71)),
        ((219, 234, 254), (147, 197, 253)),
        ((220, 252, 231), (134, 239, 172)),
        ((252, 231, 243), (249, 168, 212)),
    ]
    c1, c2 = palettes[idx % len(palettes)]
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    arr = np.array(c1, np.float32) * (1.0 - y) + np.array(c2, np.float32) * y
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    hy = int(h * 0.72)
    d.rectangle((0, hy, w, h), fill=(255, 255, 255))
    d.line((0, hy, w, hy), fill=(46, 33, 29), width=6)
    return im


def render_dau_dau_variant(parsed, bg_files, clips, timeline, voice_sig, word_timings, wav_path, total_sec, sub_mode, out_mp4, out_cover, w, h, stage_dir):
    from playwright.sync_api import sync_playwright

    portrait = h > w
    cast = parsed['cast'][:3]
    layout = build_stage_layout(cast, portrait=portrait)
    beats = parsed['beats']
    mouth_env = compute_mouth_env(voice_sig, total_sec, fps=FPS, sr=44100)
    beat_words = [VT.strip_display_tags(b['say']).split() for b in beats]
    beat_chunks = [KP.wrap_words(b['say'], 3) for b in beats]

    srv, port = start_local_server(stage_dir)
    bg_urls = [f'http://127.0.0.1:{port}/{os.path.basename(p)}' for p in bg_files]

    cmd = [
        KP.FF, '-y', '-v', 'error',
        '-f', 'image2pipe', '-vcodec', 'mjpeg', '-r', str(FPS), '-i', '-',
        '-i', wav_path,
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart',
        out_mp4,
    ]
    total_frames = max(1, int(round(total_sec * FPS)))
    thumb_frame_idx = int(total_frames * 0.28)
    for bi, st, en in timeline:
        expr_hint = (beats[bi]['dir']['actors'].get(beats[bi]['speaker'], {}).get('expr') or _infer_expr(beats[bi]['say']))
        if expr_hint in ('shock', 'laugh', 'angry'):
            thumb_frame_idx = min(total_frames - 1, int(round((st + min(0.8, (en - st) * 0.5)) * FPS)))
            break
    thumb_pil = None

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    cur_i = 0
    n_t = len(timeline)
    log(f'Dựng Đầu Đậu {w}x{h} ({total_sec:.1f}s, {len(beats)} cảnh, {len(cast)} nhân vật, phụ đề={sub_mode})...')

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-dev-shm-usage'],
            )
            page = browser.new_page(viewport={'width': w, 'height': h})
            page.goto(f'http://127.0.0.1:{port}/stage.html', wait_until='domcontentloaded')
            page.evaluate('cfg => window.initStage(cfg)', {'w': w, 'h': h, 'bgs': bg_urls})
            page.wait_for_function('() => window.ready === true', timeout=30000)

            for fi in range(total_frames):
                t = fi / FPS
                while cur_i + 1 < n_t and t >= timeline[cur_i][2] + GAP * 0.5:
                    cur_i += 1
                bi, st, en = timeline[cur_i]
                bt = beats[bi]
                dr = bt['dir']
                dur_b = max(0.25, en - st)
                prog = max(0.0, min(1.0, (t - st) / dur_b))
                beat_age = max(0.0, t - st)

                talk_amp = float(mouth_env[min(fi, len(mouth_env) - 1)]) if (st <= t <= en) else 0.0
                shake = max(0.0, 1.0 - beat_age / 0.35) if dr.get('shake') else 0.0

                actors_state = []
                for ci, ch in enumerate(cast):
                    lx, ly, sc, fl = layout[ci]
                    is_spk = (ch['key'] == bt['speaker']) and (st - 0.05 <= t <= en + 0.05)
                    ov = dr['actors'].get(ch['key'], {})
                    expr = ov.get('expr') or (_infer_expr(bt['say']) if is_spk else 'smile')
                    if expr not in VALID_EXPRS:
                        expr = 'neutral'
                    def_l, def_r = _infer_arms(expr, is_spk)
                    arm_l = ov.get('L') or def_l
                    arm_r = ov.get('R') or ov.get('arm') or def_r
                    if not is_spk and dr['actors'].get(bt['speaker'], {}).get('expr') == 'shock' and 'expr' not in ov:
                        expr = 'shock'
                    # Nhịp thở & nhún nhẹ khi vào cảnh
                    breath = 0.015 * np.sin(t * 2.8 + ci * 1.4)
                    squash = 0.06 * max(0.0, 1.0 - beat_age / 0.16) if is_spk else 0.0
                    blink = ((fi + ci * 47) % 108) in (0, 1, 2)
                    head_tilt = (0.06 * np.sin(t * 3.2 + ci)) if is_spk else (0.025 * np.sin(t * 1.8 + ci))
                    actors_state.append({
                        'name': ch['name'],
                        'kid': bool(ch.get('kid')),
                        'outfit': ch.get('outfit') or 'tee',
                        'top': ch.get('top'),
                        'pants': ch.get('pants'),
                        'hat': ch.get('hat'),
                        'hatCol': ch.get('hatCol'),
                        'hair': ch.get('hair'),
                        'hairStyle': ch.get('hairStyle'),
                        'glasses': ch.get('glasses'),
                        'x': lx,
                        'y': ly,
                        'scale': sc * (1.03 if is_spk else 0.96) + breath * 0.25,
                        'flip': fl,
                        'expr': expr,
                        'look': 0.35 if (is_spk and fl > 0) else (-0.35 if is_spk else 0.0),
                        'L': arm_l,
                        'R': arm_r,
                        'propR': ov.get('propR') or ch.get('propR'),
                        'talk': round(talk_amp, 2) if is_spk else 0.0,
                        'blink': blink,
                        'headTilt': round(float(head_tilt), 3),
                        'squash': round(float(squash), 3),
                        'speaking': is_spk,
                        'showFX': is_spk or expr in ('shock', 'angry', 'laugh'),
                        'showName': len(cast) > 1 and t < 6.0,
                    })

                sub_obj = None
                if sub_mode != 'off' and (st - 0.04 <= t <= en + 0.12):
                    words = beat_words[bi]
                    wt = word_timings[bi] if (word_timings and bi < len(word_timings)) else None
                    rel_t = max(0.0, t - st)
                    if sub_mode == 'pop':
                        pick = SK.select_pop_word_state(words, wt, rel_t, dur_b)
                        if pick is not None:
                            wi, w_sc = pick
                            w_txt = words[wi]
                            accent = bool(re.search(r'[?!\d]', w_txt) or (wi % 5 == 4))
                            sub_obj = {'mode': 'pop', 'text': w_txt, 'accent': accent, 'scale': w_sc}
                    else:
                        chunks = beat_chunks[bi]
                        if chunks:
                            all_w = sum(len(c) for c in chunks)
                            if wt and len(wt) == all_w:
                                w_pos = 0
                                for j, (ws, _we) in enumerate(wt):
                                    if ws <= rel_t:
                                        w_pos = j
                                    else:
                                        break
                            else:
                                w_pos = int(max(0.0, min(0.999, rel_t / dur_b)) * all_w)
                            acc, ci_c = 0, 0
                            for k, ch_w in enumerate(chunks):
                                if w_pos < acc + len(ch_w):
                                    ci_c = k
                                    break
                                acc += len(ch_w)
                            txt = ' '.join(chunks[ci_c])
                            sub_obj = {'mode': 'viral', 'text': txt, 'accent': bool(re.search(r'[?!\d]', txt)), 'scale': 1.0}

                state = {
                    't': round(t, 3),
                    'prog': round(prog, 4),
                    'overall': round(fi / max(1, total_frames - 1), 4),
                    'bgIdx': bt['bg_idx'],
                    'cam': dr.get('cam') or 'orbit',
                    'shake': round(float(shake), 3),
                    'placard': dr.get('placard') or '',
                    'placardAge': round(beat_age, 3),
                    'title': parsed['title'] if t < 2.6 else '',
                    'actors': actors_state,
                    'sub': sub_obj,
                    'quality': 0.90,
                }
                data_url = page.evaluate('s => window.renderFrame(s)', state)
                jpg_bytes = base64.b64decode(data_url.split(',', 1)[1])
                proc.stdin.write(jpg_bytes)
                if fi == thumb_frame_idx or thumb_pil is None:
                    thumb_pil = Image.open(io.BytesIO(jpg_bytes)).convert('RGB')

            browser.close()
    finally:
        proc.stdin.close()
        ret = proc.wait()
        srv.shutdown()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi xuất Đầu Đậu {w}x{h} (exit {ret}).')

    # Tạo ảnh bìa Thumbnail 2 màu trắng / vàng #ffd23a nổi bật
    if thumb_pil is None:
        thumb_pil = make_cartoon_bg_fallback(0, w, h)
    badge = SK.load_brand_kit()['name'] if SK._is_edu_thitong(parsed['title'] + ' ' + parsed['cta']) else ''
    SK.make_viral_thumbnail(
        thumb_pil,
        parsed['title'],
        out_cover,
        w,
        h,
        punch_line='XEM NGAY CÚ TWIST!' if len(beats) >= 3 else '',
        badge=badge,
        font_loader=KP.font_load,
    )


def run(job, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    parsed = parse_script(job.get('script', ''))
    beats = parsed['beats']
    if not beats:
        raise RuntimeError('Chưa có cảnh hoặc lời thoại nào trong kịch bản Đầu Đậu.')

    khung = job.get('khung') or parsed.get('khung') or 'doc'
    if khung not in ('doc', 'ngang', 'ca_hai'):
        khung = 'doc'
    default_voice = job.get('voice') or parsed.get('voice') or 'edge:vi-VN-HoaiMyNeural'
    nhac = job.get('nhac') if 'nhac' in job else (parsed.get('nhac') or 'nhe_nhang')
    nhac_vol = job.get('nhac_vol', 35)
    sub_mode = str(job.get('sub_style') or 'pop').lower()
    if job.get('subs') is False:
        sub_mode = 'off'
    elif sub_mode not in ('pop', 'viral', 'off'):
        sub_mode = 'pop'
    want_tighten = job.get('tighten', True)
    want_muse = job.get('use_muse', True)
    want_foley = job.get('foley', True)

    log(f'Đầu Đậu 2.5D: "{parsed["title"]}" | {len(beats)} cảnh | {len(parsed["backgrounds"])} nền | {len(parsed["cast"])} nhân vật | khung={khung}')

    with tempfile.TemporaryDirectory() as work:
        # Gom nhóm TTS theo từng giọng nhân vật
        cast_voice = {c['key']: (c.get('voice') or default_voice) for c in parsed['cast']}
        wavs = [None] * len(beats)
        by_voice = {}
        for i, bt in enumerate(beats):
            v = cast_voice.get(bt['speaker'], default_voice)
            by_voice.setdefault(v, []).append(i)
        for v, idxs in by_voice.items():
            vdir = os.path.join(work, 'v_' + re.sub(r'[^a-z0-9]+', '_', v.lower())[:24])
            os.makedirs(vdir, exist_ok=True)
            out_ws = LV.tts_all([LV.clean_say(beats[i]['say']) for i in idxs], v, vdir)
            for i, wp in zip(idxs, out_ws):
                wavs[i] = wp

        sr = 44100
        clips = []
        for wp in wavs:
            c = LV.trim(LV.read_wav(wp), sr=sr)
            if want_tighten:
                c = SK.tighten_clip(c, sr=sr)
            clips.append(c)
        clips = SK.level_clips(clips, sr=sr)

        parts = [np.zeros(int(LEAD * sr), np.float32)]
        t = LEAD
        timeline = []
        whoosh_times, pop_times = [], []
        prev_bg = -1
        for i, (bt, c) in enumerate(zip(beats, clips)):
            if prev_bg != -1 and bt['bg_idx'] != prev_bg:
                whoosh_times.append(max(0.0, t - GAP * 0.5))
            prev_bg = bt['bg_idx']
            if bt['dir'].get('placard'):
                pop_times.append(t + 0.05)
            dur = max(0.85, len(c) / sr)
            st = t
            parts.append(c)
            if dur > len(c) / sr:
                parts.append(np.zeros(int((dur - len(c) / sr) * sr), np.float32))
            en = st + dur
            timeline.append((i, st, en))
            t = en
            if i < len(clips) - 1:
                parts.append(np.zeros(int(GAP * sr), np.float32))
                t += GAP
        parts.append(np.zeros(int(TAIL * sr), np.float32))
        voice_sig = np.concatenate(parts)

        mix = voice_sig.copy()
        bgm_path = KP.find_bgm(nhac)
        if bgm_path and nhac_vol > 0:
            bgm_wav = os.path.join(work, 'bgm.wav')
            subprocess.run([KP.FF, '-v', 'error', '-y', '-i', bgm_path, '-ac', '1', '-ar', str(sr), '-sample_fmt', 's16', bgm_wav], check=True)
            with wave.open(bgm_wav) as wv:
                bgm = np.frombuffer(wv.readframes(wv.getnframes()), np.int16).astype(np.float32) / 32768.0
            os.remove(bgm_wav)
            if len(bgm) > 0:
                reps = int(np.ceil(len(voice_sig) / len(bgm)))
                bgm = np.tile(bgm, reps)[:len(voice_sig)]
                fi, fo = min(len(bgm), sr), min(len(bgm), sr * 2)
                bgm[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)
                bgm[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)
                # ~ -20 dB dưới giọng đọc tại mức mặc định 50%
                gain = 0.10 * (max(0.0, min(100.0, float(nhac_vol))) / 50.0)
                mix = mix + bgm * gain

        if want_foley:
            whoosh = KP.synth_whoosh(sr=sr)
            pop = KP.synth_pop(sr=sr)
            for wt in whoosh_times:
                KP.overlay_sfx(mix, whoosh, wt, 0.16, sr=sr)
            for pt in pop_times:
                KP.overlay_sfx(mix, pop, pt, 0.24, sr=sr)

        peak = float(np.abs(mix).max()) if len(mix) else 1.0
        if peak > 0.96:
            mix = mix * (0.96 / peak)

        qa_audio = SK.check_audio_mix(voice_sig, mix, clip_spans=[(st, en) for _, st, en in timeline], sr=sr)
        raw_wav = os.path.join(work, 'audio_raw.wav')
        wav_out = os.path.join(work, 'audio.wav')
        pcm = (np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16)
        with wave.open(raw_wav, 'wb') as wv:
            wv.setnchannels(1)
            wv.setsampwidth(2)
            wv.setframerate(sr)
            wv.writeframes(pcm.tobytes())
        SK.master_wav(raw_wav, wav_out, KP.FF)

        total_sec = len(mix) / sr
        if sub_mode != 'off':
            word_timings, sub_sync = KP.align_clips_whisper(clips, beats)
        else:
            word_timings, sub_sync = None, 'off'

        # Chuẩn bị thư mục web cục bộ cho Playwright
        stage_dir = os.path.join(work, 'stage')
        os.makedirs(stage_dir, exist_ok=True)
        for fn in ('stage.html', 'bean.js', 'bean_extras.js', 'vn_cast.js'):
            shutil.copyfile(os.path.join(WEB_DIR, fn), os.path.join(stage_dir, fn))
        if os.path.exists(FONT_FILE):
            shutil.copyfile(FONT_FILE, os.path.join(stage_dir, 'Montserrat.ttf'))

        # Vẽ nền Muse (bắt buộc không có người/chữ để nhân vật Đầu Đậu nổi sạch)
        style_base = parsed['style'] or 'warm hand-drawn 2D cartoon background illustration, soft inked outlines, cozy sunlit colors, storybook style'
        style_full = f'{style_base}, no people, no human characters, empty foreground floor space, no text, no numbers, no watermark'
        bg_files = []
        muse_ok = 0
        can_muse = want_muse and MUSE.available()
        fb_w, fb_h = (1080, 1920) if khung == 'doc' else (1920, 1080)
        for i, desc in enumerate(parsed['backgrounds']):
            bg_path = os.path.join(stage_dir, f'bg_{i}.jpg')
            im = None
            if can_muse:
                try:
                    im = MUSE.call_muse_scene(desc, style=style_full, aspect=khung, timeout=120)
                    muse_ok += 1
                    log(f'Muse nền {i + 1}/{len(parsed["backgrounds"])}: OK')
                except Exception as e:
                    log(f'Muse nền {i + 1} lỗi ({e}), dùng nền chuyển sắc hoạt hình.')
            if im is None:
                im = make_cartoon_bg_fallback(i, fb_w, fb_h)
            im.convert('RGB').save(bg_path, quality=90)
            bg_files.append(bg_path)

        base = KP.slug(parsed['title'])
        file_doc, file_ngang = '', ''
        if khung in ('doc', 'ca_hai'):
            file_doc = base + '.mp4'
            render_dau_dau_variant(
                parsed, bg_files, clips, timeline, voice_sig, word_timings, wav_out, total_sec, sub_mode,
                os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'), 1080, 1920, stage_dir,
            )
        if khung in ('ngang', 'ca_hai'):
            file_ngang = base + '_ngang_16x9.mp4'
            render_dau_dau_variant(
                parsed, bg_files, clips, timeline, voice_sig, word_timings, wav_out, total_sec, sub_mode,
                os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'), 1920, 1080, stage_dir,
            )

        primary = os.path.join(out_dir, file_doc or file_ngang)
        sheet_path = os.path.join(out_dir, 'contact_sheet.jpg')
        has_sheet = SK.make_contact_sheet_from_mp4(primary, sheet_path)
        qa_m = SK.qa_motion_mp4(primary)
        if not qa_audio.get('pass', True):
            qa_m['warnings'] = list(qa_m.get('warnings') or []) + list(qa_audio.get('warnings') or [])
            qa_m['pass'] = False
        dang_kenh = SK.write_publish_pack(
            os.path.join(out_dir, 'dang_kenh.txt'), parsed['title'], job.get('script', ''), mode='dau_dau', seconds=total_sec,
        )

        info = {
            'ok': True,
            'id': job.get('id', ''),
            'title': parsed['title'],
            'file': file_doc,
            'file_ngang': file_ngang,
            'khung': khung,
            'beats': len(beats),
            'sub_mode': sub_mode,
            'sub_sync': sub_sync,
            'tighten': bool(want_tighten),
            'seconds': round(total_sec, 1),
            'muse_ok': muse_ok,
            'has_sheet': bool(has_sheet),
            'has_kenh': True,
            'qa': qa_m,
            'qa_audio': qa_audio,
            'dang_kenh': dang_kenh,
            'script': job.get('script', ''),
        }
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        log('HOÀN TẤT ĐẦU ĐẬU:', file_doc or '-', '|', file_ngang or '-', f'| {total_sec:.1f}s | QA={qa_m["pass"]}')


if __name__ == '__main__':
    job_data = json.load(open(sys.argv[1], encoding='utf-8'))
    out_d = sys.argv[2] if len(sys.argv) > 2 else 'out'
    try:
        run(job_data, out_d)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        os.makedirs(out_d, exist_ok=True)
        with open(os.path.join(out_d, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump({'ok': False, 'error': str(exc)[:1500]}, f, ensure_ascii=False)
        sys.exit(1)
