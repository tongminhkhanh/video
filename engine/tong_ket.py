# -*- coding: utf-8 -*-
"""Tổng kết Wrapped (/tong-ket) — biến 1 dòng dữ liệu (hoặc CSV tối đa 10 học sinh)
thành video dọc 9:16 / ngang 16:9 kiểu Spotify Wrapped để phụ huynh/học sinh chụp khoe.
Chạy: python engine/tong_ket.py job.json out_dir
"""
import base64
import csv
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
import zipfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import kham_pha as KP
import lam_video as LV
import shorts_kit as SK

WEB_DIR = os.path.join(HERE, 'tong_ket_web')
FONT_FILE = os.path.join(HERE, 'assets', 'fonts', 'Montserrat.ttf')

FPS = 30
MAX_BATCH = 10
DEFAULT_DURS = [3.0, 3.6, 4.0, 3.4, 3.4, 4.0]


def log(*a):
    print(*a, flush=True)


def parse_rows(job):
    """Đọc 1 bản ghi (single) hoặc CSV hàng loạt (tối đa 10 dòng)."""
    csv_text = (job.get('batch_csv') or '').strip()
    rows = []
    if csv_text:
        rdr = csv.DictReader(io.StringIO(csv_text))
        for raw in rdr:
            norm = {(k or '').strip().lower(): (v or '').strip() for k, v in raw.items()}
            ten = norm.get('ten') or norm.get('name') or ''
            if not ten:
                continue
            rows.append({
                'ten': ten[:40],
                'ky': (norm.get('ky') or 'Tổng kết tuần')[:40],
                'so_lon': (norm.get('so_lon') or '100')[:16],
                'don_vi': (norm.get('don_vi') or 'câu hỏi đã luyện')[:48],
                'top1': (norm.get('top1') or 'IOE Tiếng Anh')[:36],
                'top2': (norm.get('top2') or '')[:36],
                'top3': (norm.get('top3') or '')[:36],
                'danh_hieu': (norm.get('danh_hieu') or 'Chiến binh chăm chỉ')[:36],
                'so_sanh': (norm.get('so_sanh') or 'Vượt 90% bạn cùng khối')[:48],
            })
            if len(rows) >= MAX_BATCH:
                break
    if not rows:
        d = job.get('data') or {}
        rows.append({
            'ten': str(d.get('ten') or 'Minh Anh').strip()[:40],
            'ky': str(d.get('ky') or 'Tuần 12 · Lớp 4').strip()[:40],
            'so_lon': str(d.get('so_lon') or '1250').strip()[:16],
            'don_vi': str(d.get('don_vi') or 'câu hỏi đã luyện').strip()[:48],
            'top1': str(d.get('top1') or 'IOE Tiếng Anh').strip()[:36],
            'top2': str(d.get('top2') or 'Trạng Nguyên Tiếng Việt').strip()[:36],
            'top3': str(d.get('top3') or 'Toán Violympic').strip()[:36],
            'danh_hieu': str(d.get('danh_hieu') or 'Chiến binh chăm chỉ').strip()[:36],
            'so_sanh': str(d.get('so_sanh') or 'Vượt 92% bạn cùng khối').strip()[:48],
        })
    return rows


def build_scene_scripts(row, brand_name):
    tops = [t for t in (row['top1'], row['top2'], row['top3']) if t]
    top_txt = ', '.join(tops) if tops else 'sự chăm chỉ mỗi ngày'
    return [
        f"Xin chúc mừng {row['ten']}! Cùng xem tổng kết {row['ky']} đầy ấn tượng nhé!",
        f"Con số nổi bật nhất: {row['so_lon']} {row['don_vi']}!",
        f"Thế mạnh hàng đầu của {row['ten']} gọi tên: {top_txt}.",
        f"Và danh hiệu xứng đáng nhất tuần này chính là: {row['danh_hieu']}!",
        f"Thành tích bứt phá: {row['so_sanh']}!",
        f"Quá đỉnh {row['ten']} ơi! Chụp ngay tấm thẻ này khoe cùng bố mẹ và luyện tiếp tại {brand_name} nhé!",
    ]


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


def _build_wrapped_audio(row, bk, voice, nhac, nhac_vol, want_voice, want_tighten, want_foley, work, sr=44100):
    if want_voice:
        lines = [LV.clean_say(s) for s in build_scene_scripts(row, bk['name'])]
        wavs = LV.tts_all(lines, voice, work)
        clips = [LV.trim(LV.read_wav(w), sr=sr) for w in wavs]
        if want_tighten:
            clips = [SK.tighten_clip(c, sr=sr) for c in clips]
        clips = SK.level_clips(clips, sr=sr)
        parts = [np.zeros(int(0.2 * sr), np.float32)]
        t = 0.2
        spans = []
        for i, c in enumerate(clips):
            min_d = 3.6 if i == 5 else 2.6
            dur = max(min_d, len(c) / sr + 0.35)
            st = t
            parts.append(c)
            if dur > len(c) / sr:
                parts.append(np.zeros(int((dur - len(c) / sr) * sr), np.float32))
            en = st + dur
            spans.append((st, en))
            t = en
        voice_sig = np.concatenate(parts)
    else:
        spans = []
        t = 0.0
        for d in DEFAULT_DURS:
            spans.append((t, t + d))
            t += d
        voice_sig = np.zeros(int(t * sr), np.float32)

    mix = voice_sig.copy()
    bgm_path = KP.find_bgm(nhac)
    if bgm_path and (nhac_vol > 0 or not want_voice):
        bgm_wav = os.path.join(work, 'bgm.wav')
        subprocess.run([KP.FF, '-v', 'error', '-y', '-i', bgm_path, '-ac', '1', '-ar', str(sr), '-sample_fmt', 's16', bgm_wav], check=True)
        with wave.open(bgm_wav) as wv:
            bgm = np.frombuffer(wv.readframes(wv.getnframes()), np.int16).astype(np.float32) / 32768.0
        os.remove(bgm_wav)
        if len(bgm) > 0:
            reps = int(np.ceil(len(mix) / len(bgm)))
            bgm = np.tile(bgm, reps)[:len(mix)]
            fi, fo = min(len(bgm), sr), min(len(bgm), sr * 2)
            bgm[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)
            bgm[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)
            base_g = 0.11 if want_voice else 0.42
            gain = base_g * (max(10.0, min(100.0, float(nhac_vol or 45))) / 50.0)
            mix = mix + bgm * gain

    if want_foley:
        pop = KP.synth_pop(sr=sr)
        whoosh = KP.synth_whoosh(sr=sr)
        for i, (st, _en) in enumerate(spans):
            if i > 0:
                KP.overlay_sfx(mix, whoosh, max(0.0, st - 0.1), 0.16, sr=sr)
            KP.overlay_sfx(mix, pop, st + 0.08, 0.22, sr=sr)

    peak = float(np.abs(mix).max()) if len(mix) else 1.0
    if peak > 0.96:
        mix = mix * (0.96 / peak)

    qa_audio = SK.check_audio_mix(voice_sig, mix, clip_spans=spans if want_voice else None, sr=sr) if want_voice else {'pass': True, 'speech_db': -120.0, 'peak_db': round(float(20 * np.log10(peak + 1e-12)), 1), 'max_res_rel_db': 0.0, 'warnings': []}
    raw_wav = os.path.join(work, 'audio_raw.wav')
    wav_out = os.path.join(work, 'audio.wav')
    with wave.open(raw_wav, 'wb') as wv:
        wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(sr)
        wv.writeframes((np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes())
    SK.master_wav(raw_wav, wav_out, KP.FF)
    return wav_out, spans, len(mix) / sr, qa_audio


def _render_one_row(page, row, spans, total_sec, wav_path, out_mp4, out_cover, w, h):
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
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    cover_bytes = None
    cur_s = 0
    try:
        for fi in range(total_frames):
            t = fi / FPS
            while cur_s + 1 < len(spans) and t >= spans[cur_s][1]:
                cur_s += 1
            st, en = spans[cur_s]
            prog = max(0.0, min(1.0, (t - st) / max(0.2, en - st)))
            data_url = page.evaluate('s => window.renderFrame(s)', {
                't': round(t, 3),
                'sceneIdx': cur_s,
                'prog': round(prog, 4),
                'row': row,
                'quality': 0.90,
            })
            jb = base64.b64decode(data_url.split(',', 1)[1])
            proc.stdin.write(jb)
            if cur_s == 5 and prog >= 0.4 and cover_bytes is None:
                cover_bytes = jb
        if cover_bytes:
            Image.open(io.BytesIO(cover_bytes)).convert('RGB').save(out_cover, quality=92)
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi xuất Wrapped {w}x{h} (exit {ret}).')


def run(job, out_dir):
    from playwright.sync_api import sync_playwright

    os.makedirs(out_dir, exist_ok=True)
    rows = parse_rows(job)
    bk = SK.load_brand_kit()
    khung = job.get('khung') or 'doc'
    w, h = (1920, 1080) if khung == 'ngang' else (1080, 1920)
    theme = str(job.get('theme') or 'tuoi_sang')
    voice = str(job.get('voice') or 'edge:vi-VN-HoaiMyNeural')
    want_voice = voice != 'none' and job.get('use_voice', True)
    nhac = str(job.get('nhac') or 'tuoi_sang')
    nhac_vol = job.get('nhac_vol', 40)
    want_tighten = job.get('tighten', True)
    want_foley = job.get('foley', True)

    log(f'Tổng kết Wrapped: {len(rows)} học sinh | khung={khung} | màu={theme} | giọng={voice if want_voice else "chỉ nhạc"}')

    with tempfile.TemporaryDirectory() as work:
        stage_dir = os.path.join(work, 'stage')
        os.makedirs(stage_dir, exist_ok=True)
        shutil.copyfile(os.path.join(WEB_DIR, 'stage.html'), os.path.join(stage_dir, 'stage.html'))
        if os.path.exists(FONT_FILE):
            shutil.copyfile(FONT_FILE, os.path.join(stage_dir, 'Montserrat.ttf'))

        srv, port = start_local_server(stage_dir)
        out_files = []
        primary_mp4 = ''
        primary_dur = 0.0
        primary_qa_audio = {'pass': True, 'warnings': []}
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=['--no-sandbox', '--disable-dev-shm-usage'])
                page = browser.new_page(viewport={'width': w, 'height': h})
                page.goto(f'http://127.0.0.1:{port}/stage.html', wait_until='domcontentloaded')
                page.evaluate('cfg => window.initStage(cfg)', {'w': w, 'h': h, 'brand': bk, 'theme': theme})
                page.wait_for_function('() => window.ready === true', timeout=30000)

                for ri, row in enumerate(rows):
                    rw = os.path.join(work, f'r_{ri}')
                    os.makedirs(rw, exist_ok=True)
                    wav_path, spans, dur, qa_a = _build_wrapped_audio(
                        row, bk, voice, nhac, nhac_vol, want_voice, want_tighten, want_foley, rw,
                    )
                    sl = KP.slug(f"wrapped_{row['ten']}")
                    mp4_name = f'{sl}.mp4' if len(rows) == 1 else f'{ri + 1:02d}_{sl}.mp4'
                    mp4_path = os.path.join(out_dir, mp4_name)
                    cov_path = os.path.join(out_dir, 'bia.jpg' if ri == 0 else f'bia_{ri + 1:02d}.jpg')
                    _render_one_row(page, row, spans, dur, wav_path, mp4_path, cov_path, w, h)
                    out_files.append((mp4_path, cov_path))
                    if ri == 0:
                        primary_mp4 = mp4_path
                        primary_dur = dur
                        primary_qa_audio = qa_a
                    log(f'  Đã xuất {ri + 1}/{len(rows)}: {mp4_name} ({dur:.1f}s)')
                browser.close()
        finally:
            srv.shutdown()

        has_zip = False
        if len(out_files) > 1:
            zip_path = os.path.join(out_dir, 'wrapped_batch.zip')
            with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
                for mp, cp in out_files:
                    if os.path.exists(mp):
                        zf.write(mp, os.path.basename(mp))
                    if os.path.exists(cp):
                        zf.write(cp, os.path.basename(cp))
            has_zip = os.path.exists(zip_path)

        sheet_path = os.path.join(out_dir, 'contact_sheet.jpg')
        has_sheet = SK.make_contact_sheet_from_mp4(primary_mp4, sheet_path)
        qa_m = SK.qa_motion_mp4(primary_mp4)
        if not primary_qa_audio.get('pass', True):
            qa_m['warnings'] = list(qa_m.get('warnings') or []) + list(primary_qa_audio.get('warnings') or [])
            qa_m['pass'] = False

        title = f"Tổng kết {rows[0]['ten']} – {rows[0]['ky']}" if len(rows) == 1 else f"Wrapped hàng loạt ({len(rows)} học sinh)"
        dang_kenh = SK.write_publish_pack(os.path.join(out_dir, 'dang_kenh.txt'), title, json.dumps(rows[0], ensure_ascii=False), mode='tong_ket', seconds=primary_dur)

        info = {
            'ok': True, 'id': job.get('id', ''), 'title': title,
            'file': os.path.basename(primary_mp4) if khung != 'ngang' else '',
            'file_ngang': os.path.basename(primary_mp4) if khung == 'ngang' else '',
            'khung': khung, 'batch_count': len(rows), 'has_zip': bool(has_zip),
            'seconds': round(primary_dur, 1), 'has_sheet': bool(has_sheet), 'has_kenh': True,
            'qa': qa_m, 'qa_audio': primary_qa_audio, 'dang_kenh': dang_kenh,
        }
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        log('HOÀN TẤT WRAPPED:', title, f'| {len(rows)} video | zip={has_zip}')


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
