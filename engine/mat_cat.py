# -*- coding: utf-8 -*-
"""Hoạt hình Mặt cắt 2D Lai (/mat-cat) — 6 mô-đun cơ học Vector + nền tranh Muse + bố cục 3 tầng.
Hỗ trợ: nha_phao, hang_dong, to_moi, gieng_nuoc, ruong_bac_thang, de_song, muse (lai).
Chạy: python engine/mat_cat.py job.json out_dir
"""
import base64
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
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import kham_pha as KP
import lam_video as LV
import muse as MU
import shorts_kit as SK
import voice_tags as VT
import xu_ly_kho as XK

WEB_DIR = os.path.join(HERE, 'mat_cat_web')
FONT_FILE = os.path.join(HERE, 'assets', 'fonts', 'Montserrat.ttf')

FPS = 30
LEAD = 0.25
GAP = 0.28
TAIL = 0.65
MAX_SCENES = 14

VALID_MODULES = ('nha_phao', 'hang_dong', 'to_moi', 'gieng_nuoc', 'ruong_bac_thang', 'de_song', 'muse')
VALID_PALETTES = ('tan_hoa', 'sa_mac', 'dai_duong', 'dong_que', 'khoa_hoc')
VALID_DAYS = ('dat', 'bien', 'co_the', 'ky_thuat', 'hoc_duong')
VALID_COS = ('toan_canh', 'can_canh', 'cat_ngang')
VALID_SUB_MOTIONS = ('noi_nuoc', 'chay_ngang', 'bom_nhip', 'bay_luon', 'roi_xuong')
VALID_EFFECTS = ('mua', 'khoi', 'gio', 'nong_lanh', 'set', 'nang')
VALID_CAMS = ('tinh', 'zoom_in', 'zoom_out', 'pan_trai', 'pan_phai')

TITLE_COLORS = {
    'do': '#ff5a5f', 'red': '#ff5a5f',
    'vang': '#ffd43b', 'yellow': '#ffd43b',
    'xanh': '#66d9e8', 'blue': '#66d9e8', 'cyan': '#66d9e8',
    'trang': '#ffffff', 'white': '#ffffff',
}

CO_PROMPTS = {
    'toan_canh': 'Wide establishing framing showing the full environment clearly.',
    'can_canh': 'Tight hero close-up framing where the main character or object fills 70-85% of the middle frame.',
    'cat_ngang': 'Clear architectural or scientific cutaway cross-section revealing the inside mechanism cleanly.',
}

MUSE_COMIC_STYLE = (
    '2D Vietnamese educational comic book illustration, bold thick dark ink outlines (#1b1714), '
    'clean simple flat cel-shaded colors, NOT realistic, NOT painterly, NOT cluttered, '
    'ONE large hero subject filling 65-80% of the middle frame, expressive cute simple characters, '
    'clean open empty sky or plain backdrop in the top 24% for title placement, '
    'clear flat horizon near bottom, NO text, NO letters, NO numbers, NO speech bubbles, NO watermark, NO borders'
)

MUSE_SUBJECT_STYLE = (
    'Draw ONE single isolated 2D comic illustration matching bold thick dark ink outlines (#1b1714) '
    'and simple flat cel-shaded colors. Pure solid pure-white background (#FFFFFF) with generous white margins on all sides. '
    'NO ground shadow, NO scenery, NO text, NO letters, NO numbers, NO watermark.'
)

ARROW_COLORS = {
    'xanh': '#38bdf8', 'blue': '#38bdf8', 'cyan': '#22d3ee', 'nuoc': '#38bdf8',
    'do': '#ff6b6b', 'red': '#ff6b6b', 'cam': '#ff922b', 'nong': '#ff6b6b',
    'vang': '#ffd43b', 'yellow': '#ffd43b', 'xanh_la': '#51cf66',
}


def log(*a):
    print(*a, flush=True)


def _norm_key(s):
    return re.sub(r'[^a-z0-9_]+', '_', KP.khong_dau(s or '')).strip('_')


def _to_bool(v):
    return _norm_key(str(v)) in ('co', 'yes', 'true', '1', 'bat', 'on')


def _parse_water(val):
    s = str(val or '').strip()
    if not s:
        return None, None
    nums = re.findall(r'\d+(?:[.,]\d+)?', s)
    if not nums:
        return None, None
    vals = [float(n.replace(',', '.')) for n in nums[:2]]
    vals = [v / 100.0 if v > 1.0 else v for v in vals]
    vals = [max(0.0, min(0.96, v)) for v in vals]
    if len(vals) == 1:
        return round(vals[0], 3), round(vals[0], 3)
    return round(vals[0], 3), round(vals[1], 3)


def _parse_callout(val):
    """Nhãn @ x,y -> tx,ty hoặc Nhãn @ x,y (tọa độ chuẩn hóa 0..1)."""
    s = str(val or '').strip()
    if not s:
        return None
    if '@' not in s:
        return {'text': s[:28], 'x': 0.5, 'y': 0.42, 'tx': None, 'ty': None}
    label, rest = s.split('@', 1)
    label = label.strip()[:28]
    if not label:
        return None
    arrow_parts = re.split(r'->|→', rest, maxsplit=1)
    p1 = re.findall(r'\d+(?:[.,]\d+)?', arrow_parts[0])
    if len(p1) < 2:
        return {'text': label, 'x': 0.5, 'y': 0.42, 'tx': None, 'ty': None}
    x = float(p1[0].replace(',', '.'))
    y = float(p1[1].replace(',', '.'))
    if x > 1.0 or y > 1.0:
        x, y = x / 100.0, y / 100.0
    tx, ty = None, None
    if len(arrow_parts) > 1:
        p2 = re.findall(r'\d+(?:[.,]\d+)?', arrow_parts[1])
        if len(p2) >= 2:
            tx = float(p2[0].replace(',', '.'))
            ty = float(p2[1].replace(',', '.'))
            if tx > 1.0 or ty > 1.0:
                tx, ty = tx / 100.0, ty / 100.0
            tx, ty = round(max(0.03, min(0.97, tx)), 3), round(max(0.10, min(0.90, ty)), 3)
    return {
        'text': label,
        'x': round(max(0.10, min(0.90, x)), 3),
        'y': round(max(0.18, min(0.70, y)), 3),
        'tx': tx,
        'ty': ty,
    }


def _parse_arrow(val):
    """x1,y1 -> x2,y2 | mau"""
    s = str(val or '').strip()
    if not s:
        return None
    color = '#38bdf8'
    if '|' in s:
        s, cname = s.split('|', 1)
        cn = _norm_key(cname)
        color = ARROW_COLORS.get(cn, cname.strip() if re.match(r'^#[0-9a-fA-F]{6}$', cname.strip()) else '#38bdf8')
    parts = re.split(r'->|→', s, maxsplit=1)
    if len(parts) < 2:
        return None
    p1 = re.findall(r'\d+(?:[.,]\d+)?', parts[0])
    p2 = re.findall(r'\d+(?:[.,]\d+)?', parts[1])
    if len(p1) < 2 or len(p2) < 2:
        return None
    coords = [float(v.replace(',', '.')) for v in (p1[0], p1[1], p2[0], p2[1])]
    if any(v > 1.0 for v in coords):
        coords = [v / 100.0 for v in coords]
    x1, y1, x2, y2 = [round(max(0.02, min(0.98, v)), 3) for v in coords]
    return {'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2, 'color': color}


def _parse_module_line(val):
    parts = [p.strip() for p in str(val or '').split('|') if p.strip()]
    if not parts:
        return 'auto', {}
    head = _norm_key(parts[0])
    aliases = {
        'nha_phao': 'nha_phao', 'nha_noi': 'nha_phao', 'nha': 'nha_phao', 'lu_lut': 'nha_phao',
        'hang_dong': 'hang_dong', 'hang': 'hang_dong', 'thung_lung': 'hang_dong',
        'to_moi': 'to_moi', 'moi': 'to_moi', 'thong_gio': 'to_moi',
        'gieng_nuoc': 'gieng_nuoc', 'gieng': 'gieng_nuoc', 'mach_nuoc': 'gieng_nuoc', 'loc_nuoc': 'gieng_nuoc',
        'ruong_bac_thang': 'ruong_bac_thang', 'ruong': 'ruong_bac_thang', 'bac_thang': 'ruong_bac_thang',
        'de_song': 'de_song', 'de': 'de_song', 'dap_nuoc': 'de_song',
        'muse': 'muse', 'ai': 'muse', 'lai': 'muse',
        'auto': 'auto',
    }
    mod = aliases.get(head, 'auto')
    opts = {}
    for seg in parts[1:]:
        if ':' not in seg:
            continue
        k, v = seg.split(':', 1)
        kn = _norm_key(k)
        vv = v.strip()
        if kn in ('thung', 'phao', 'barrel', 'noi'):
            opts['thung'] = _to_bool(vv)
        elif kn in ('cot', 'pole', 'tru'):
            opts['cot'] = _to_bool(vv)
        elif kn in ('gac', 'attic', 'mai'):
            opts['gac'] = _to_bool(vv)
        elif kn in ('nguoi', 'pose', 'nhan_vat'):
            nv = _norm_key(vv)
            opts['nguoi'] = nv if nv in ('nau_com', 'vac_thung', 'len_nui', 'chao', 'khong') else 'nau_com'
    return mod, opts


def guess_module_from_text(text):
    low = KP.khong_dau(text or '')
    if any(k in low for k in ('to moi', 'thong gio', 'doi luu', 'dieu hoa')):
        return 'to_moi'
    if any(k in low for k in ('gieng', 'loc nuoc', 'nuoc man', 'nuoc ngot', 'mach nuoc', 'tang cat')):
        return 'gieng_nuoc'
    if any(k in low for k in ('bac thang', 'tay bac', 'thua ruong', 'lua nuoc')):
        return 'ruong_bac_thang'
    if any(k in low for k in ('de song', 'giu de', 'dap nuoc', 'song hong', 'ap luc nuoc')):
        return 'de_song'
    if any(k in low for k in ('hang thoat', 'hang dong', 'thung lung', 'tan hoa', 'nui da')):
        return 'hang_dong'
    return 'nha_phao'


def parse_script(text, use_muse=True):
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u2060\ufffc\u200b\ufeff]', '', text)
    text = re.sub(r'(?m)^[ \t]*```.*$', '', text).replace('**', '')

    res = {'title': '', 'brand': '', 'palette': 'tan_hoa', 'day': 'dat', 'style': '', 'khung': '', 'voice': '', 'nhac': '', 'scenes': []}
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        say = ' '.join(cur['says']).strip()
        if not (say or cur['heading'] or cur['img']):
            cur = None
            return
        mod = cur['module']
        if mod == 'auto':
            if cur['img'] and use_muse:
                mod = 'muse'
            else:
                mod = guess_module_from_text(cur['heading'] + ' ' + say)
        elif mod == 'muse' and not (cur['img'] and use_muse):
            mod = guess_module_from_text(cur['heading'] + ' ' + say)
        res['scenes'].append({
            'heading': cur['heading'][:34],
            'module': mod,
            'opts': cur['opts'],
            'img': cur['img'],
            'day': cur['day'],
            'co': cur['co'],
            'title_color': cur['title_color'],
            'subject': cur['subject'],
            'sub_motion': cur['sub_motion'],
            'water_from': cur['water_from'],
            'water_to': cur['water_to'],
            'effects': cur['effects'],
            'callouts': cur['callouts'][:3],
            'arrows': cur['arrows'][:4],
            'cam': cur['cam'],
            'say': say or cur['heading'] or res['title'],
        })
        cur = None

    def ensure():
        nonlocal cur
        if cur is None:
            cur = {
                'heading': '', 'module': 'auto', 'opts': {}, 'img': '',
                'day': '', 'co': 'toan_canh', 'title_color': '',
                'subject': '', 'sub_motion': 'noi_nuoc',
                'water_from': None, 'water_to': None, 'effects': [],
                'callouts': [], 'arrows': [], 'cam': 'zoom_in', 'says': [],
            }
        return cur

    for raw in text.split('\n'):
        line = raw.strip()
        if not line or re.fullmatch(r'-{3,}', line):
            continue
        if re.match(r'^CẢNH(?:\s+\d+)?\s*:?\s*$', line, flags=re.I) or re.match(r'^CANH(?:\s+\d+)?\s*:?\s*$', line, flags=re.I):
            if cur is not None:
                flush()
            ensure()
            continue
        m = re.match(r'^([^:]{2,26}):\s*(.*)$', line)
        if m:
            kn = _norm_key(m.group(1))
            val = m.group(2).strip()
            if kn in ('ten', 'tieu_de_video') and cur is None and not res['scenes']:
                res['title'] = val
                continue
            if kn in ('tieu_de', 'td') and cur is None and not res['scenes'] and not res['title']:
                res['title'] = val
                continue
            if kn in ('bang_mau', 'palette', 'mau') and cur is None:
                pv = _norm_key(val)
                if pv in VALID_PALETTES:
                    res['palette'] = pv
                continue
            if kn in ('day', 'nen_day', 'bottom') and cur is None:
                dv = _norm_key(val)
                if dv in VALID_DAYS:
                    res['day'] = dv
                continue
            if kn in ('phong_cach', 'style') and cur is None:
                res['style'] = val
                continue
            if kn in ('nhan', 'brand', 'thuong_hieu') and cur is None:
                res['brand'] = val
                continue
            if kn == 'khung' and cur is None:
                res['khung'] = val
                continue
            if kn in ('giong', 'voice') and cur is None:
                res['voice'] = val
                continue
            if kn in ('nhac', 'music') and cur is None:
                res['nhac'] = val
                continue
            if kn in ('tieu_de', 'td', 'heading'):
                c = ensure()
                if c['heading'] or c['says']:
                    flush()
                    c = ensure()
                c['heading'] = val
                continue
            if kn in ('canh', 'scene'):
                c = ensure()
                if c['says'] or c['heading']:
                    flush()
                    c = ensure()
                if val and not c['heading']:
                    c['heading'] = val
                continue
            if kn in ('day', 'nen_day', 'bottom'):
                dv = _norm_key(val)
                if dv in VALID_DAYS:
                    ensure()['day'] = dv
                continue
            if kn in ('co', 'co_canh', 'shot', 'framing'):
                cv = _norm_key(val)
                if cv in VALID_COS:
                    ensure()['co'] = cv
                continue
            if kn in ('mau_td', 'mau_tieu_de', 'title_color'):
                tv = _norm_key(val)
                if tv in TITLE_COLORS:
                    ensure()['title_color'] = TITLE_COLORS[tv]
                elif re.match(r'^#[0-9a-fA-F]{6}$', val):
                    ensure()['title_color'] = val
                continue
            if kn in ('chu_the', 'subject', 'vat_the'):
                c = ensure()
                if '|' in val:
                    s_desc, s_rest = val.split('|', 1)
                    c['subject'] = s_desc.strip()[:260]
                    mm = re.search(r'(?:dong|motion)\s*:\s*([a-z_]+)', _norm_key(s_rest).replace('__', '_'))
                    mv = _norm_key(re.sub(r'^[^:]*:', '', s_rest).strip()) if ':' in s_rest else _norm_key(s_rest)
                    if mv in VALID_SUB_MOTIONS:
                        c['sub_motion'] = mv
                    elif mm and mm.group(1) in VALID_SUB_MOTIONS:
                        c['sub_motion'] = mm.group(1)
                else:
                    c['subject'] = val[:260]
                continue
            if kn in ('mo_hinh', 'module', 'mau_canh'):
                mod, opts = _parse_module_line(val)
                c = ensure()
                c['module'] = mod
                c['opts'].update(opts)
                continue
            if kn in ('anh', 'nen', 'img', 'image'):
                ensure()['img'] = val
                continue
            if kn in ('nuoc', 'water'):
                wf, wt = _parse_water(val)
                c = ensure()
                c['water_from'], c['water_to'] = wf, wt
                continue
            if kn in ('hieu_ung', 'fx', 'effect', 'effects'):
                effs = [_norm_key(x) for x in re.split(r'[,;|]+', val) if x.strip()]
                ensure()['effects'] = [e for e in effs if e in VALID_EFFECTS]
                continue
            if kn in ('chu_thich', 'callout', 'ghim', 'tag'):
                co = _parse_callout(val)
                if co:
                    ensure()['callouts'].append(co)
                continue
            if kn in ('mui_ten', 'arrow'):
                ar = _parse_arrow(val)
                if ar:
                    ensure()['arrows'].append(ar)
                continue
            if kn in ('cam', 'camera'):
                cv = _norm_key(val)
                if cv in VALID_CAMS:
                    ensure()['cam'] = cv
                continue
            if kn in ('ke', 'say', 'loi', 'doc'):
                if val:
                    ensure()['says'].append(val)
                continue
        ensure()['says'].append(line)

    flush()
    res['scenes'] = res['scenes'][:MAX_SCENES]
    if not res['title'] and res['scenes']:
        res['title'] = res['scenes'][0]['heading'] or 'Hoạt hình Mặt cắt 2D'
    return res


def start_local_server(stage_dir):
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=stage_dir, **kwargs)

        def log_message(self, fmt, *args):
            pass

    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, port


def generate_muse_images(scenes, style, aspect, stage_dir, use_muse):
    """Vẽ nền Comic 2D và chủ thể tách nền trắng (nếu có CHỦ THỂ:) bằng Muse; lỗi thì fallback an toàn."""
    images_map = {}
    subjects_map = {}
    muse_ok = 0
    subjects_ok = 0
    if not use_muse or not MU.available():
        for sc in scenes:
            if sc['module'] == 'muse':
                sc['module'] = guess_module_from_text(sc['heading'] + ' ' + sc['say'])
        return images_map, subjects_map, muse_ok, subjects_ok

    full_style = f'{MUSE_COMIC_STYLE}, {style}' if style else MUSE_COMIC_STYLE
    for i, sc in enumerate(scenes):
        if sc['module'] == 'muse' and sc['img']:
            co_cue = CO_PROMPTS.get(sc.get('co', 'toan_canh'), CO_PROMPTS['toan_canh'])
            try:
                log(f'Gọi Muse Comic cảnh {i + 1} [{sc.get("co", "toan_canh")}]: {sc["img"][:70]}...')
                im = MU.call_muse_scene(f'{co_cue} {sc["img"]}', style=full_style, aspect=aspect, timeout=120)
                fn = f'bg_{i}.jpg'
                im.convert('RGB').save(os.path.join(stage_dir, fn), quality=90)
                images_map[str(i)] = '/' + fn
                muse_ok += 1
            except Exception as e:
                log(f'Muse cảnh {i + 1} lỗi ({e}) -> fallback mô-đun vector.')
                sc['module'] = guess_module_from_text(sc['heading'] + ' ' + sc['say'])

        if sc.get('subject'):
            try:
                log(f'Gọi Muse Chủ thể cảnh {i + 1} [{sc.get("sub_motion", "noi_nuoc")}]: {sc["subject"][:60]}...')
                prompt_sub = f'{MUSE_SUBJECT_STYLE}\n\nSubject: {sc["subject"]}'
                im_s = MU.call_muse(prompt_sub, size='1024x1024', timeout=120, background='white')
                cut = XK.remove_bg(im_s, tol=38)
                sfn = f'sub_{i}.png'
                cut.convert('RGBA').save(os.path.join(stage_dir, sfn))
                subjects_map[str(i)] = '/' + sfn
                subjects_ok += 1
            except Exception as e:
                log(f'Chủ thể cảnh {i + 1} lỗi ({e}) -> bỏ qua lớp tách nền.')
    return images_map, subjects_map, muse_ok, subjects_ok


def render_variant(parsed, timeline, word_timings, wav_path, total_sec, sub_mode, palette, day_type, brand_kit, images_map, subjects_map, out_mp4, out_cover, w, h, stage_dir):
    from playwright.sync_api import sync_playwright

    scenes = parsed['scenes']
    scene_words = [VT.strip_display_tags(sc['say']).split() for sc in scenes]
    scene_chunks = [KP.wrap_words(sc['say'], 3) for sc in scenes]

    srv, port = start_local_server(stage_dir)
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
    thumb_idx = min(total_frames - 1, int(total_frames * 0.36))
    thumb_pil = None
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    cur_i = 0
    n_t = len(timeline)
    log(f'Dựng Mặt cắt Comic 2D {w}x{h} ({total_sec:.1f}s, {len(scenes)} cảnh, day={day_type}, phụ đề={sub_mode})...')

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
            page = browser.new_page(viewport={'width': w, 'height': h})
            page.goto(f'http://127.0.0.1:{port}/stage.html', wait_until='domcontentloaded')
            page.evaluate('cfg => window.initStage(cfg)', {
                'w': w, 'h': h, 'palette': palette, 'day': day_type,
                'brand': brand_kit, 'images': images_map, 'subjects': subjects_map,
            })
            page.wait_for_function('() => window.ready === true', timeout=30000)

            for fi in range(total_frames):
                t = fi / FPS
                while cur_i + 1 < n_t and t >= timeline[cur_i][2] + GAP * 0.5:
                    cur_i += 1
                si, st, en = timeline[cur_i]
                sc = scenes[si]
                dur_s = max(0.4, en - st)
                prog = max(0.0, min(1.0, (t - st) / dur_s))

                sub_obj = None
                if sub_mode != 'off' and (st - 0.04 <= t <= en + 0.12):
                    words = scene_words[si]
                    wt = word_timings[si] if (word_timings and si < len(word_timings)) else None
                    rel_t = max(0.0, t - st)
                    if sub_mode == 'pop':
                        pick = SK.select_pop_word_state(words, wt, rel_t, dur_s)
                        if pick is not None:
                            wi, w_sc = pick
                            w_txt = words[wi]
                            sub_obj = {'mode': 'pop', 'text': w_txt, 'accent': bool(re.search(r'[?!\d]', w_txt) or wi % 5 == 4), 'scale': w_sc}
                    else:
                        chunks = scene_chunks[si]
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
                                w_pos = int(max(0.0, min(0.999, rel_t / dur_s)) * all_w)
                            acc, ci_c = 0, 0
                            for k, ch_w in enumerate(chunks):
                                if w_pos < acc + len(ch_w):
                                    ci_c = k
                                    break
                                acc += len(ch_w)
                            ch_words = chunks[ci_c]
                            active_idx = max(0, min(len(ch_words) - 1, w_pos - acc))
                            txt = ' '.join(ch_words)
                            sub_obj = {
                                'mode': 'viral', 'text': txt,
                                'words': ch_words, 'active_idx': active_idx,
                                'accent': bool(re.search(r'[?!\d]', txt)), 'scale': 1.0,
                            }

                data_url = page.evaluate('s => window.renderFrame(s)', {
                    't': round(t, 3),
                    'prog': round(prog, 4),
                    'overall': round(fi / max(1, total_frames - 1), 4),
                    'scene_idx': si,
                    'scene': sc,
                    'sub': sub_obj,
                    'quality': 0.90,
                })
                jpg_bytes = base64.b64decode(data_url.split(',', 1)[1])
                proc.stdin.write(jpg_bytes)
                if fi == thumb_idx or thumb_pil is None:
                    thumb_pil = Image.open(io.BytesIO(jpg_bytes)).convert('RGB')
            # Render 1 frame bìa sạch chữ từ cảnh mở đầu (nhà phao/hook chính) để tránh chồng chữ trên bia.jpg
            _, st0, en0 = timeline[0]
            t_th = st0 + (en0 - st0) * 0.55
            th_url = page.evaluate('s => window.renderFrame(s)', {
                't': round(t_th, 3),
                'prog': 0.55,
                'overall': 0.1,
                'scene_idx': 0,
                'scene': scenes[0],
                'sub': None,
                'hide_chrome': True,
                'quality': 0.92,
            })
            thumb_pil = Image.open(io.BytesIO(base64.b64decode(th_url.split(',', 1)[1]))).convert('RGB')
            browser.close()
    finally:
        proc.stdin.close()
        ret = proc.wait()
        srv.shutdown()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi xuất Mặt cắt 2D {w}x{h} (exit {ret}).')

    SK.make_viral_thumbnail(
        thumb_pil, parsed['title'], out_cover, w, h,
        punch_line='BÍ MẬT BÊN DƯỚI!', badge=brand_kit['name'], font_loader=KP.font_load,
    )


def run(job, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    use_muse = job.get('use_muse', True) is not False
    parsed = parse_script(job.get('script', ''), use_muse=use_muse)
    scenes = parsed['scenes']
    if not scenes:
        raise RuntimeError('Chưa có cảnh nào. Hãy dùng TIÊU ĐỀ:, MÔ HÌNH:, CHÚ THÍCH: và KỂ:.')

    bk = SK.load_brand_kit()
    if parsed['brand']:
        bk['name'] = parsed['brand']
    khung = job.get('khung') or parsed.get('khung') or 'doc'
    if khung not in ('doc', 'ngang', 'ca_hai'):
        khung = 'doc'
    palette = job.get('palette') or parsed.get('palette') or 'tan_hoa'
    if palette not in VALID_PALETTES:
        palette = 'tan_hoa'
    day_type = job.get('day') or parsed.get('day') or 'dat'
    if day_type not in VALID_DAYS:
        day_type = 'dat'
    voice = job.get('voice') or parsed.get('voice') or 'edge:vi-VN-HoaiMyNeural'
    nhac = job.get('nhac') if 'nhac' in job else (parsed.get('nhac') or 'nhe_nhang')
    nhac_vol = job.get('nhac_vol', 30)
    sub_mode = str(job.get('sub_style') or 'viral').lower()
    if sub_mode not in ('pop', 'viral', 'off'):
        sub_mode = 'viral'
    want_tighten = job.get('tighten', True)
    want_foley = job.get('foley', True)

    log(f'Mặt cắt Comic 2D: "{parsed["title"]}" | {len(scenes)} cảnh | day={day_type} | palette={palette} | khung={khung} | muse={use_muse}')

    with tempfile.TemporaryDirectory() as work:
        say_texts = [LV.clean_say(sc['say']) for sc in scenes]
        try:
            wavs = LV.tts_all(say_texts, voice, work)
        except Exception as e:
            if str(voice).startswith('edge:'):
                fb_voice = 'auto:nam' if 'namminh' in str(voice).lower() else 'auto:nu'
                log(f'Edge-TTS lỗi ({type(e).__name__}) -> tự chuyển sang VieNeu-TTS ({fb_voice}).')
                wavs = LV.tts_all(say_texts, fb_voice, work)
            else:
                raise
        sr = 44100
        clips = [LV.trim(LV.read_wav(w), sr=sr) for w in wavs]
        if want_tighten:
            clips = [SK.tighten_clip(c, sr=sr) for c in clips]
        clips = SK.level_clips(clips, sr=sr)

        parts = [np.zeros(int(LEAD * sr), np.float32)]
        t = LEAD
        timeline = []
        whoosh_times, pop_times = [], []
        for i, (sc, c) in enumerate(zip(scenes, clips)):
            if i > 0:
                whoosh_times.append(max(0.0, t - GAP * 0.5))
            dur = max(3.0, len(c) / sr)
            st = t
            parts.append(c)
            if dur > len(c) / sr:
                parts.append(np.zeros(int((dur - len(c) / sr) * sr), np.float32))
            en = st + dur
            timeline.append((i, st, en))
            for k in range(len(sc['callouts'])):
                pop_times.append(st + (0.12 + k * 0.14) * dur)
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
                gain = 0.08 * (max(0.0, min(100.0, float(nhac_vol))) / 50.0)
                mix = mix + bgm * gain

        if want_foley:
            whoosh = KP.synth_whoosh(sr=sr)
            pop = KP.synth_pop(sr=sr)
            for wt in whoosh_times:
                KP.overlay_sfx(mix, whoosh, wt, 0.055, sr=sr)
            for pt in pop_times:
                KP.overlay_sfx(mix, pop, pt, 0.045, sr=sr)

        peak = float(np.abs(mix).max()) if len(mix) else 1.0
        if peak > 0.96:
            mix = mix * (0.96 / peak)

        qa_audio = SK.check_audio_mix(voice_sig, mix, clip_spans=[(st, en) for _, st, en in timeline], sr=sr)
        raw_wav = os.path.join(work, 'audio_raw.wav')
        wav_out = os.path.join(work, 'audio.wav')
        with wave.open(raw_wav, 'wb') as wv:
            wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(sr)
            wv.writeframes((np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes())
        SK.master_wav(raw_wav, wav_out, KP.FF)

        total_sec = len(mix) / sr
        try:
            word_timings, sub_sync = KP.align_clips_whisper(clips, scenes) if sub_mode != 'off' else (None, 'off')
        except Exception as e:
            log(f'Bỏ qua align Whisper ({e}) -> dùng chia tỉ lệ.')
            word_timings, sub_sync = None, 'proportional'

        stage_dir = os.path.join(work, 'stage')
        os.makedirs(stage_dir, exist_ok=True)
        shutil.copyfile(os.path.join(WEB_DIR, 'stage.html'), os.path.join(stage_dir, 'stage.html'))
        if os.path.exists(FONT_FILE):
            shutil.copyfile(FONT_FILE, os.path.join(stage_dir, 'Montserrat.ttf'))

        aspect = 'ngang' if khung == 'ngang' else 'doc'
        images_map, subjects_map, muse_ok, subjects_ok = generate_muse_images(scenes, parsed['style'], aspect, stage_dir, use_muse)

        base = KP.slug(parsed['title'])
        file_doc, file_ngang = '', ''
        if khung in ('doc', 'ca_hai'):
            file_doc = base + '.mp4'
            render_variant(parsed, timeline, word_timings, wav_out, total_sec, sub_mode, palette, day_type, bk, images_map, subjects_map,
                           os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'), 1080, 1920, stage_dir)
        if khung in ('ngang', 'ca_hai'):
            file_ngang = base + '_ngang_16x9.mp4'
            render_variant(parsed, timeline, word_timings, wav_out, total_sec, sub_mode, palette, day_type, bk, images_map, subjects_map,
                           os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'), 1920, 1080, stage_dir)

        primary = os.path.join(out_dir, file_doc or file_ngang)
        sheet_path = os.path.join(out_dir, 'contact_sheet.jpg')
        has_sheet = SK.make_contact_sheet_from_mp4(primary, sheet_path)
        qa_m = SK.qa_motion_mp4(primary)
        if not qa_audio.get('pass', True):
            qa_m['warnings'] = list(qa_m.get('warnings') or []) + list(qa_audio.get('warnings') or [])
            qa_m['pass'] = False
        dang_kenh = SK.write_publish_pack(os.path.join(out_dir, 'dang_kenh.txt'), parsed['title'], job.get('script', ''), mode='mat_cat', seconds=total_sec)

        info = {
            'ok': True, 'id': job.get('id', ''), 'title': parsed['title'],
            'file': file_doc, 'file_ngang': file_ngang, 'khung': khung,
            'palette': palette, 'day': day_type, 'scenes': len(scenes),
            'muse_ok': muse_ok, 'subjects_ok': subjects_ok,
            'sub_mode': sub_mode, 'sub_sync': sub_sync,
            'tighten': bool(want_tighten), 'seconds': round(total_sec, 1),
            'has_sheet': bool(has_sheet), 'has_kenh': True, 'qa': qa_m, 'qa_audio': qa_audio,
            'dang_kenh': dang_kenh, 'script': job.get('script', ''),
        }
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        log('HOÀN TẤT MẶT CẮT COMIC 2D:', file_doc or '-', '|', file_ngang or '-', f'| {total_sec:.1f}s | day={day_type} | muse={muse_ok} | sub={subjects_ok} | QA={qa_m["pass"]}')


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
