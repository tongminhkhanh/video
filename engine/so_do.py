# -*- coding: utf-8 -*-
"""Sơ đồ động & Khối tầng Isometric 2.5D (/so-do) — chạy mượt trên CPU qua Playwright Canvas 2D.
Hỗ trợ 4 loại cảnh: FLOW (lưu đồ lộ dần), CHART (biểu đồ cột + đếm số), ISO (khối tầng 2.5D), VS (so sánh 2 cột).
Chạy: python engine/so_do.py job.json out_dir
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
import shorts_kit as SK
import voice_tags as VT

WEB_DIR = os.path.join(HERE, 'so_do_web')
FONT_FILE = os.path.join(HERE, 'assets', 'fonts', 'Montserrat.ttf')

FPS = 30
LEAD = 0.25
GAP = 0.30
TAIL = 0.65
MAX_SCENES = 10


def log(*a):
    print(*a, flush=True)


def _norm_key(s):
    return re.sub(r'[^a-z0-9_]+', '_', KP.khong_dau(s or '')).strip('_')


def _parse_item(line, kind, left_hdr, right_hdr):
    s = re.sub(r'^[-*•]\s*', '', line.strip())
    if not s:
        return None
    if kind == 'CHART':
        # "- Toán: 92 | %" hoặc "- Lớp 4: 85"
        m = re.match(r'^([^:|]+)[:|]\s*([+-]?\d+(?:[.,]\d+)?)\s*(.*)$', s)
        if m:
            label = m.group(1).strip()[:24]
            val = float(m.group(2).replace(',', '.'))
            unit = m.group(3).lstrip('|').strip()[:8]
            return {'label': label, 'value': int(val) if val.is_integer() else val, 'unit': unit}
        return {'label': s[:24], 'value': 10, 'unit': ''}
    if kind == 'VS':
        # "- Tiêu chí: Giá trị trái | Giá trị phải"
        if ':' in s and '|' in s:
            lbl, rest = s.split(':', 1)
            lval, rval = rest.split('|', 1)
            return {'label': lbl.strip()[:36], 'left': lval.strip()[:28], 'right': rval.strip()[:28]}
        if '|' in s:
            parts = [p.strip() for p in s.split('|')]
            if len(parts) >= 3:
                return {'label': parts[0][:36], 'left': parts[1][:28], 'right': parts[2][:28]}
            return {'label': '', 'left': parts[0][:28], 'right': parts[1][:28]}
        return {'label': '', 'left': s[:28], 'right': ''}
    # FLOW hoặc ISO: "- Bước 1 | Mô tả ngắn" hoặc "- Tầng 1 | Tên | Mô tả"
    parts = [p.strip() for p in s.split('|') if p.strip()]
    if kind == 'ISO' and len(parts) >= 3:
        return {'label': parts[1][:30], 'desc': parts[2][:42]}
    if len(parts) >= 2:
        return {'label': parts[0][:30], 'desc': parts[1][:42]}
    return {'label': parts[0][:34], 'desc': ''}


def parse_script(text):
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u2060\ufffc\u200b\ufeff]', '', text)
    text = re.sub(r'(?m)^[ \t]*```.*$', '', text).replace('**', '')

    res = {'title': '', 'brand': '', 'khung': '', 'voice': '', 'nhac': '', 'scenes': []}
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        if cur['items'] or cur['says']:
            say = ' '.join(cur['says']).strip() or cur['heading'] or res['title']
            res['scenes'].append({
                'kind': cur['kind'],
                'heading': cur['heading'] or res['title'],
                'left': cur['left'] or 'Trước đây',
                'right': cur['right'] or 'Cách mới',
                'items': cur['items'][:6],
                'say': say,
            })
        cur = None

    def ensure():
        nonlocal cur
        if cur is None:
            cur = {'kind': 'FLOW', 'heading': '', 'left': '', 'right': '', 'items': [], 'says': []}
        return cur

    for raw in text.split('\n'):
        line = raw.strip()
        if not line or re.fullmatch(r'-{3,}', line):
            continue
        if re.match(r'^[-*•]\s+', line):
            c = ensure()
            it = _parse_item(line, c['kind'], c['left'], c['right'])
            if it:
                c['items'].append(it)
            continue
        m = re.match(r'^([^:]{2,24}):\s*(.*)$', line)
        if m:
            kn = _norm_key(m.group(1))
            val = m.group(2).strip()
            if kn in ('ten', 'tieu_de') and cur is None and not res['scenes']:
                res['title'] = val
                continue
            if kn in ('nhan', 'thuong_hieu', 'brand') and cur is None:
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
            if kn in ('loai', 'type', 'kieu'):
                if cur is not None and (cur['items'] or cur['says']):
                    flush()
                kmap = {'flow': 'FLOW', 'luu_do': 'FLOW', 'so_do': 'FLOW', 'chart': 'CHART', 'bieu_do': 'CHART', 'iso': 'ISO', 'isometric': 'ISO', 'tang': 'ISO', 'vs': 'VS', 'so_sanh': 'VS'}
                ensure()['kind'] = kmap.get(_norm_key(val), 'FLOW')
                continue
            if kn in ('tieu_de_canh', 'canh', 'heading'):
                c = ensure()
                if c['items'] or c['says']:
                    flush()
                    c = ensure()
                c['heading'] = val
                continue
            if kn in ('trai', 'left'):
                ensure()['left'] = val[:24]
                if '|' in val:
                    lp, rp = val.split('|', 1)
                    ensure()['left'] = lp.strip()[:24]
                    ensure()['right'] = re.sub(r'^(phải|right)\s*:\s*', '', rp.strip(), flags=re.I)[:24]
                continue
            if kn in ('phai', 'right'):
                ensure()['right'] = val[:24]
                continue
            if kn in ('ke', 'say', 'loi', 'doc'):
                if val:
                    ensure()['says'].append(val)
                continue
        ensure()['says'].append(line)

    flush()
    res['scenes'] = res['scenes'][:MAX_SCENES]
    if not res['title'] and res['scenes']:
        res['title'] = res['scenes'][0]['heading'] or 'Sơ đồ trực quan'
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


def render_so_do_variant(parsed, timeline, word_timings, wav_path, total_sec, sub_mode, brand_kit, out_mp4, out_cover, w, h, stage_dir):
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
    thumb_idx = min(total_frames - 1, int(total_frames * 0.40))
    thumb_pil = None
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    cur_i = 0
    n_t = len(timeline)
    log(f'Dựng Sơ đồ {w}x{h} ({total_sec:.1f}s, {len(scenes)} cảnh, phụ đề={sub_mode})...')

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
            page = browser.new_page(viewport={'width': w, 'height': h})
            page.goto(f'http://127.0.0.1:{port}/stage.html', wait_until='domcontentloaded')
            page.evaluate('cfg => window.initStage(cfg)', {'w': w, 'h': h, 'brand': brand_kit})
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
                            txt = ' '.join(chunks[ci_c])
                            sub_obj = {'mode': 'viral', 'text': txt, 'accent': bool(re.search(r'[?!\d]', txt)), 'scale': 1.0}

                data_url = page.evaluate('s => window.renderFrame(s)', {
                    't': round(t, 3),
                    'prog': round(prog, 4),
                    'overall': round(fi / max(1, total_frames - 1), 4),
                    'scene': sc,
                    'sub': sub_obj,
                    'quality': 0.90,
                })
                jpg_bytes = base64.b64decode(data_url.split(',', 1)[1])
                proc.stdin.write(jpg_bytes)
                if fi == thumb_idx or thumb_pil is None:
                    thumb_pil = Image.open(io.BytesIO(jpg_bytes)).convert('RGB')
            browser.close()
    finally:
        proc.stdin.close()
        ret = proc.wait()
        srv.shutdown()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi xuất Sơ đồ {w}x{h} (exit {ret}).')

    SK.make_viral_thumbnail(
        thumb_pil, parsed['title'], out_cover, w, h,
        punch_line='LƯU NGAY SƠ ĐỒ!', badge=brand_kit['name'], font_loader=KP.font_load,
    )


def run(job, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    parsed = parse_script(job.get('script', ''))
    scenes = parsed['scenes']
    if not scenes:
        raise RuntimeError('Chưa có cảnh sơ đồ nào. Dùng LOẠI: FLOW/CHART/ISO/VS, danh sách "- ..." và KỂ: ...')

    bk = SK.load_brand_kit()
    if parsed['brand']:
        bk['name'] = parsed['brand']
    khung = job.get('khung') or parsed.get('khung') or 'doc'
    if khung not in ('doc', 'ngang', 'ca_hai'):
        khung = 'doc'
    voice = job.get('voice') or parsed.get('voice') or 'edge:vi-VN-HoaiMyNeural'
    nhac = job.get('nhac') if 'nhac' in job else (parsed.get('nhac') or 'nhe_nhang')
    nhac_vol = job.get('nhac_vol', 32)
    sub_mode = str(job.get('sub_style') or 'pop').lower()
    if job.get('subs') is False:
        sub_mode = 'off'
    elif sub_mode not in ('pop', 'viral', 'off'):
        sub_mode = 'pop'
    want_tighten = job.get('tighten', True)
    want_foley = job.get('foley', True)

    log(f'Sơ đồ: "{parsed["title"]}" | {len(scenes)} cảnh | khung={khung} | phụ đề={sub_mode}')

    with tempfile.TemporaryDirectory() as work:
        wavs = LV.tts_all([LV.clean_say(sc['say']) for sc in scenes], voice, work)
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
            dur = max(3.2, len(c) / sr)
            st = t
            parts.append(c)
            if dur > len(c) / sr:
                parts.append(np.zeros(int((dur - len(c) / sr) * sr), np.float32))
            en = st + dur
            timeline.append((i, st, en))
            n_items = max(1, len(sc['items']))
            for k in range(n_items):
                pop_times.append(st + k * (dur / n_items) + 0.05)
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
                gain = 0.09 * (max(0.0, min(100.0, float(nhac_vol))) / 50.0)
                mix = mix + bgm * gain

        if want_foley:
            whoosh = KP.synth_whoosh(sr=sr)
            pop = KP.synth_pop(sr=sr)
            for wt in whoosh_times:
                KP.overlay_sfx(mix, whoosh, wt, 0.14, sr=sr)
            for pt in pop_times:
                KP.overlay_sfx(mix, pop, pt, 0.16, sr=sr)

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
        word_timings, sub_sync = KP.align_clips_whisper(clips, scenes) if sub_mode != 'off' else (None, 'off')

        stage_dir = os.path.join(work, 'stage')
        os.makedirs(stage_dir, exist_ok=True)
        shutil.copyfile(os.path.join(WEB_DIR, 'stage.html'), os.path.join(stage_dir, 'stage.html'))
        if os.path.exists(FONT_FILE):
            shutil.copyfile(FONT_FILE, os.path.join(stage_dir, 'Montserrat.ttf'))

        base = KP.slug(parsed['title'])
        file_doc, file_ngang = '', ''
        if khung in ('doc', 'ca_hai'):
            file_doc = base + '.mp4'
            render_so_do_variant(parsed, timeline, word_timings, wav_out, total_sec, sub_mode, bk,
                                 os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'), 1080, 1920, stage_dir)
        if khung in ('ngang', 'ca_hai'):
            file_ngang = base + '_ngang_16x9.mp4'
            render_so_do_variant(parsed, timeline, word_timings, wav_out, total_sec, sub_mode, bk,
                                 os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'), 1920, 1080, stage_dir)

        primary = os.path.join(out_dir, file_doc or file_ngang)
        sheet_path = os.path.join(out_dir, 'contact_sheet.jpg')
        has_sheet = SK.make_contact_sheet_from_mp4(primary, sheet_path)
        qa_m = SK.qa_motion_mp4(primary)
        if not qa_audio.get('pass', True):
            qa_m['warnings'] = list(qa_m.get('warnings') or []) + list(qa_audio.get('warnings') or [])
            qa_m['pass'] = False
        dang_kenh = SK.write_publish_pack(os.path.join(out_dir, 'dang_kenh.txt'), parsed['title'], job.get('script', ''), mode='so_do', seconds=total_sec)

        info = {
            'ok': True, 'id': job.get('id', ''), 'title': parsed['title'],
            'file': file_doc, 'file_ngang': file_ngang, 'khung': khung,
            'scenes': len(scenes), 'sub_mode': sub_mode, 'sub_sync': sub_sync,
            'tighten': bool(want_tighten), 'seconds': round(total_sec, 1),
            'has_sheet': bool(has_sheet), 'has_kenh': True, 'qa': qa_m, 'qa_audio': qa_audio,
            'dang_kenh': dang_kenh, 'script': job.get('script', ''),
        }
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        log('HOÀN TẤT SƠ ĐỒ:', file_doc or '-', '|', file_ngang or '-', f'| {total_sec:.1f}s | QA={qa_m["pass"]}')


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
