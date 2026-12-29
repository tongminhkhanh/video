# -*- coding: utf-8 -*-
"""Đối thoại / Podcast 2 giọng kiểu NotebookLM (có sóng âm nhảy theo tiếng nói & phụ đề đổi màu theo nhân vật).
Chạy: python engine/doi_thoai.py job.json out_dir
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import wave

import cv2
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

FPS = 24
MAX_TURNS = 24
MAX_IMAGES = 15
LEAD = 0.30
GAP = 0.28
TAIL = 0.65
XFADE = 0.40

COLOR_A = (245, 158, 11)   # RGB Amber
COLOR_B = (56, 189, 248)   # RGB Sky


def log(*a):
    print(*a, flush=True)


def parse_dialogue(text):
    """Đọc kịch bản đối thoại dạng ẢNH: / A: / B: (nhận cả NAM:/NỮ:, HỎI:/ĐÁP:, hoặc tên nhân vật)."""
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u2060\ufffc\u200b\ufeff]', '', text)
    text = re.sub(r'(?m)^[ \t]*```.*$', '', text).replace('**', '')

    meta = {
        'title': '',
        'style': 'warm cinematic editorial illustration, cohesive soft natural lighting, crisp details, no text, no numbers, no watermark',
        'name_a': 'Minh',
        'name_b': 'Lan',
        'voice_a': '',
        'voice_b': '',
        'khung': '',
        'nhac': '',
    }
    meta_map = {
        'ten': 'title',
        'tieu de': 'title',
        'phong cach': 'style',
        'chu de': 'style',
        'nhan vat a': 'name_a',
        'a name': 'name_a',
        'nhan vat b': 'name_b',
        'b name': 'name_b',
        'giong a': 'voice_a',
        'giong b': 'voice_b',
        'khung': 'khung',
        'nhac': 'nhac',
    }
    a_aliases = {'a', 'nam', 'hoi', '1', 'anh', 'bo', 'ba', 'thay'}
    b_aliases = {'b', 'nu', 'dap', '2', 'chi', 'me', 'co', 'con', 'em'}

    images = []
    cur_img_idx = -1
    turns = []

    for raw in text.split('\n'):
        line = raw.strip()
        if not line or re.fullmatch(r'-{3,}', line):
            continue
        m = re.match(r'^([^:]{1,22}):\s*(.*)$', line)
        if m:
            raw_k = m.group(1).strip()
            k_norm = KP.khong_dau(raw_k).strip()
            val = m.group(2).strip()
            if not turns and not images and k_norm in meta_map:
                meta[meta_map[k_norm]] = val
                continue
            if k_norm in ('anh', 'canh', 'hinh', 'mo ta', 'scene', 'img'):
                if val:
                    if len(images) < MAX_IMAGES:
                        images.append(val)
                        cur_img_idx = len(images) - 1
                continue
            name_a_n = KP.khong_dau(meta['name_a']).strip()
            name_b_n = KP.khong_dau(meta['name_b']).strip()
            if k_norm in a_aliases or (name_a_n and k_norm == name_a_n):
                if val:
                    turns.append({'spk': 'A', 'say': val, 'img_idx': max(0, cur_img_idx)})
                continue
            if k_norm in b_aliases or (name_b_n and k_norm == name_b_n):
                if val:
                    turns.append({'spk': 'B', 'say': val, 'img_idx': max(0, cur_img_idx)})
                continue
        if turns:
            turns[-1]['say'] = (turns[-1]['say'] + ' ' + line).strip()

    turns = turns[:MAX_TURNS]
    if not images and turns:
        images = [f'two friendly characters discussing: {meta["title"] or turns[0]["say"][:90]}']
        for tr in turns:
            tr['img_idx'] = 0
    if not meta['title'] and turns:
        meta['title'] = ' '.join(turns[0]['say'].split()[:8])
    meta['images'] = images
    meta['turns'] = turns
    return meta


def compute_waveform_bars(voice_sig, fps=24, n_bars=24, sr=44100):
    """Tạo biên độ 24 cột sóng âm theo từng khung hình (giá trị [0.08, 1.0])."""
    n_frames = max(1, int(round((len(voice_sig) / sr) * fps)))
    hop = max(1, int(round(sr / fps)))
    energy = np.zeros(n_frames, dtype=np.float32)
    for fi in range(n_frames):
        s = fi * hop
        e = min(len(voice_sig), s + hop)
        if e > s:
            seg = voice_sig[s:e]
            energy[fi] = float(np.sqrt(np.mean(seg * seg)))
    ref = float(np.percentile(energy, 96)) if np.any(energy > 0) else 1.0
    if ref < 1e-5:
        ref = 1.0
    norm = np.clip(energy / ref, 0.0, 1.0)
    # Làm mượt theo thời gian để cột sóng nhảy êm mắt
    k = np.array([0.2, 0.6, 0.2], dtype=np.float32)
    norm = np.convolve(norm, k, mode='same')

    center = (n_bars - 1) / 2.0
    shape = np.array([1.0 - 0.58 * abs(i - center) / max(1.0, center) for i in range(n_bars)], dtype=np.float32)
    bars = np.zeros((n_frames, n_bars), dtype=np.float32)
    t_arr = np.arange(n_frames, dtype=np.float32) / fps
    for bi in range(n_bars):
        wobble = 0.62 + 0.38 * np.sin(t_arr * (6.2 + (bi % 5) * 2.1) + bi * 0.7)
        bars[:, bi] = np.clip(0.08 + norm * shape[bi] * wobble * 0.92, 0.08, 1.0)
    return bars


def render_speaker_pill(name, color_rgb, active, cw, ch):
    r, g, b = color_rgb
    im = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if active:
        d.rounded_rectangle((0, 0, cw - 1, ch - 1), radius=ch // 2, fill=(r, g, b, 245), outline=(255, 255, 255, 245), width=4)
        fg = (15, 23, 42, 255)
        dot = (255, 255, 255, 255)
    else:
        d.rounded_rectangle((0, 0, cw - 1, ch - 1), radius=ch // 2, fill=(30, 41, 59, 200), outline=(100, 116, 139, 130), width=2)
        fg = (203, 213, 225, 200)
        dot = (r, g, b, 150)
    dr = int(ch * 0.22)
    d.ellipse((24, (ch - dr * 2) // 2, 24 + dr * 2, (ch + dr * 2) // 2), fill=dot)
    f = KP.font_load(34 if ch >= 74 else 28, 'ExtraBold')
    disp = name[:16]
    bb = d.textbbox((0, 0), disp, font=f)
    tx = 24 + dr * 2 + 18
    ty = (ch - (bb[3] - bb[1])) // 2 - bb[1]
    d.text((tx, ty), disp, font=f, fill=fg)
    arr = np.asarray(im)
    return arr[:, :, [2, 1, 0]].astype(np.float32), arr[:, :, 3:4].astype(np.float32) / 255.0


def render_colored_sub(words, color_rgb, w, h, max_w_frac=0.88):
    text = ' '.join(words).strip()
    if not text:
        return None
    portrait = h > w
    fs = 66 if portrait else 52
    stroke_w = 10
    max_w = int(w * max_w_frac)
    tmp = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
    while fs > 38:
        f = KP.font_load(fs, 'ExtraBold')
        if tmp.textbbox((0, 0), text, font=f, stroke_width=stroke_w)[2] <= max_w:
            break
        fs -= 4
    f = KP.font_load(fs, 'ExtraBold')
    pad = stroke_w + 16
    bb = tmp.textbbox((0, 0), text, font=f, stroke_width=stroke_w)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw, bh = min(w - 16, tw + pad * 2), min(h // 3, th + pad * 2)
    ov = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    tx = (bw - tw) // 2 - bb[0]
    ty = (bh - th) // 2 - bb[1]
    r, g, b = color_rgb
    d.text((tx + 3, ty + 5), text, font=f, fill=(0, 0, 0, 185), stroke_width=stroke_w, stroke_fill=(0, 0, 0, 185))
    d.text((tx, ty), text, font=f, fill=(r, g, b, 255), stroke_width=stroke_w, stroke_fill=(10, 14, 22, 255))
    arr = np.asarray(ov)
    return arr[:, :, [2, 1, 0]].astype(np.float32), arr[:, :, 3:4].astype(np.float32) / 255.0


def render_dialogue_variant(parsed, raw_imgs, timeline, voice_sig, word_timings, wav_path, total_sec, want_subs, out_mp4, out_cover, w, h, sub_style='chunk'):
    portrait = h > w
    turns = parsed['turns']
    log(f'Dựng Đối thoại {w}x{h} ({total_sec:.1f}s, {len(turns)} lượt, {len(raw_imgs)} ảnh)...')

    if portrait:
        img_rect = (0, 0, w, int(h * 0.54))
        panel_rect = (0, int(h * 0.54), w, h - int(h * 0.54))
        pill_w, pill_h = 390, 82
        pill_a_pos = (w // 2 - pill_w - 28, panel_rect[1] + 64)
        pill_b_pos = (w // 2 + 28, panel_rect[1] + 64)
        wf_rect = (140, panel_rect[1] + 206, w - 280, 150)
        sub_cx, sub_cy = w // 2, panel_rect[1] + 510
        sub_frac = 0.86
    else:
        img_rect = (0, 0, int(w * 0.55), h)
        panel_rect = (int(w * 0.55), 0, w - int(w * 0.55), h)
        px0, _, pw, _ = panel_rect
        pill_w, pill_h = 340, 74
        pill_a_pos = (px0 + pw // 2 - pill_w - 16, 130)
        pill_b_pos = (px0 + pw // 2 + 16, 130)
        wf_rect = (px0 + 90, 310, pw - 180, 160)
        sub_cx, sub_cy = px0 + pw // 2, 700
        sub_frac = 0.40

    ix, iy, iw, ih = img_rect
    px0, py0, pw, ph = panel_rect
    hi_w, hi_h = int(round(iw * 1.12)), int(round(ih * 1.12))
    bgr_imgs = []
    for im in raw_imgs:
        rgb = np.asarray(KP.fit_cover(im, hi_w, hi_h))
        bgr_imgs.append(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))

    KP.make_cover(raw_imgs[0], parsed['title'], out_cover, w, h)

    base = np.full((h, w, 3), (33, 21, 16), dtype=np.uint8)  # BGR #101521
    title_ov = KP.render_title_overlay(parsed['title'], w, h)

    pill_a_on = (*render_speaker_pill(parsed['name_a'], COLOR_A, True, pill_w, pill_h), pill_a_pos[0], pill_a_pos[1])
    pill_a_off = (*render_speaker_pill(parsed['name_a'], COLOR_A, False, pill_w, pill_h), pill_a_pos[0], pill_a_pos[1])
    pill_b_on = (*render_speaker_pill(parsed['name_b'], COLOR_B, True, pill_w, pill_h), pill_b_pos[0], pill_b_pos[1])
    pill_b_off = (*render_speaker_pill(parsed['name_b'], COLOR_B, False, pill_w, pill_h), pill_b_pos[0], pill_b_pos[1])

    n_bars = 24
    bars = compute_waveform_bars(voice_sig, fps=FPS, n_bars=n_bars, sr=44100)
    turn_chunks = [KP.wrap_words(tr['say'], 4 if portrait else 5) for tr in turns]
    turn_words = [VT.strip_display_tags(tr['say']).split() for tr in turns]
    sub_cache = {}

    cmd = [
        KP.FF, '-y', '-v', 'error',
        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', str(FPS), '-i', '-',
        '-i', wav_path,
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart',
        out_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total_frames = int(round(total_sec * FPS))
    cur_i = 0
    n_t = len(timeline)

    try:
        for fi in range(total_frames):
            t = fi / FPS
            while cur_i + 1 < n_t and t >= timeline[cur_i][2] + GAP * 0.5:
                cur_i += 1
            ti, st, en = timeline[cur_i]
            tr = turns[ti]
            spk = tr['spk']
            img_idx = min(len(bgr_imgs) - 1, tr['img_idx'])

            frame = base.copy()
            dur_t = max(0.2, en - st)
            prog = max(0.0, min(1.0, (t - st) / dur_t))
            pic = KP.ken_burns_frame(bgr_imgs[img_idx], iw, ih, prog, img_idx)

            if cur_i + 1 < n_t:
                nxt_tr = turns[timeline[cur_i + 1][0]]
                nxt_img = min(len(bgr_imgs) - 1, nxt_tr['img_idx'])
                rem = (en + GAP * 0.5) - t
                if nxt_img != img_idx and 0.0 < rem < XFADE:
                    nxt_pic = KP.ken_burns_frame(bgr_imgs[nxt_img], iw, ih, 0.05, nxt_img)
                    alpha = 1.0 - rem / XFADE
                    pic = cv2.addWeighted(pic, 1.0 - alpha, nxt_pic, alpha, 0.0)
            frame[iy:iy + ih, ix:ix + iw] = pic

            # Đường kẻ phát sáng ngăn vùng ảnh và studio
            col_rgb = COLOR_A if spk == 'A' else COLOR_B
            col_bgr = (col_rgb[2], col_rgb[1], col_rgb[0])
            if portrait:
                cv2.rectangle(frame, (0, py0 - 4), (w, py0 + 4), col_bgr, -1)
            else:
                cv2.rectangle(frame, (px0 - 4, 0), (px0 + 4, h), col_bgr, -1)

            if title_ov is not None and t < 2.6:
                op = min(1.0, t / 0.35) if t < 0.35 else (max(0.0, (2.6 - t) / 0.5) if t > 2.1 else 1.0)
                KP.blend_overlay(frame, title_ov, op)

            KP.blend_overlay(frame, pill_a_on if spk == 'A' else pill_a_off, 1.0)
            KP.blend_overlay(frame, pill_b_on if spk == 'B' else pill_b_off, 1.0)

            wx, wy, ww, wh = wf_rect
            bar_vals = bars[min(fi, len(bars) - 1)]
            slot = ww / n_bars
            bw = max(6, int(slot * 0.62))
            cy_wf = wy + wh // 2
            for bi in range(n_bars):
                bh = max(10, int(bar_vals[bi] * wh))
                bx = int(wx + bi * slot + (slot - bw) * 0.5)
                cv2.rectangle(frame, (bx, cy_wf - bh // 2), (bx + bw, cy_wf + bh // 2), col_bgr, -1)

            if want_subs and st - 0.05 <= t <= en + 0.15:
                if sub_style == 'pop':
                    words = turn_words[ti]
                    wt = word_timings[ti] if (word_timings and ti < len(word_timings)) else None
                    pick = SK.select_pop_word_state(words, wt, max(0.0, t - st), max(0.1, en - st))
                    if pick is not None:
                        wi, w_sc = pick
                        ckey = ('pop', ti, wi, w_sc, spk)
                        if ckey not in sub_cache:
                            sub_cache[ckey] = SK.render_pop_word_overlay(
                                words[wi], False, w_sc, w, h, font_loader=KP.font_load,
                                text_rgb=col_rgb, cy_override=sub_cy, cx_override=sub_cx,
                            )
                        KP.blend_overlay(frame, sub_cache[ckey], 1.0)
                else:
                    chunks = turn_chunks[ti]
                    if chunks:
                        all_w = sum(len(c) for c in chunks)
                        wt = word_timings[ti] if (word_timings and ti < len(word_timings)) else None
                        if wt and len(wt) == all_w:
                            rel_t = max(0.0, t - st)
                            w_pos = 0
                            for j, (ws, _we) in enumerate(wt):
                                if ws <= rel_t:
                                    w_pos = j
                                else:
                                    break
                        else:
                            rel = max(0.0, min(0.999, (t - st) / max(0.1, en - st)))
                            w_pos = int(rel * all_w)
                        acc, ci = 0, 0
                        for k, ch in enumerate(chunks):
                            if w_pos < acc + len(ch):
                                ci = k
                                break
                            acc += len(ch)
                        ckey = (ti, ci, spk)
                        if ckey not in sub_cache:
                            res = render_colored_sub(chunks[ci], col_rgb, w, h, max_w_frac=sub_frac)
                            if res is not None:
                                sb, sa = res
                                sh, sw = sb.shape[:2]
                                sx = max(10, min(w - sw - 10, sub_cx - sw // 2))
                                sy = max(10, min(h - sh - 16, sub_cy - sh // 2))
                                sub_cache[ckey] = (sb, sa, sx, sy)
                            else:
                                sub_cache[ckey] = None
                        KP.blend_overlay(frame, sub_cache[ckey], 1.0)

            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi xuất Đối thoại {w}x{h} (exit {ret}).')


def run(job, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    parsed = parse_dialogue(job.get('script', ''))
    turns = parsed['turns']
    if not turns:
        raise RuntimeError('Chưa có câu thoại nào. Dùng định dạng A: ... / B: ... (hoặc NAM: / NỮ:).')

    khung = job.get('khung') or parsed.get('khung') or 'doc'
    if khung not in ('doc', 'ngang', 'ca_hai'):
        khung = 'doc'
    voice_a = job.get('voice_a') or parsed.get('voice_a') or 'edge:vi-VN-NamMinhNeural'
    voice_b = job.get('voice_b') or parsed.get('voice_b') or 'edge:vi-VN-HoaiMyNeural'
    nhac = job.get('nhac') if 'nhac' in job else (parsed.get('nhac') or 'nhe_nhang')
    nhac_vol = job.get('nhac_vol', 35)
    want_subs = job.get('subs', True)
    want_foley = job.get('foley', True)
    want_tighten = job.get('tighten', True)
    sub_style = 'pop' if str(job.get('sub_style') or '').lower() == 'pop' else 'chunk'

    log(f'Đối thoại: "{parsed["title"]}" | {len(turns)} lượt | {len(parsed["images"])} ảnh | A={voice_a} B={voice_b} | sub={sub_style} | tighten={want_tighten}')

    with tempfile.TemporaryDirectory() as work:
        idx_a = [i for i, tr in enumerate(turns) if tr['spk'] == 'A']
        idx_b = [i for i, tr in enumerate(turns) if tr['spk'] == 'B']
        wavs = [None] * len(turns)
        if idx_a:
            wa_dir = os.path.join(work, 'a')
            os.makedirs(wa_dir, exist_ok=True)
            a_wavs = LV.tts_all([LV.clean_say(turns[i]['say']) for i in idx_a], voice_a, wa_dir)
            for i, p in zip(idx_a, a_wavs):
                wavs[i] = p
        if idx_b:
            wb_dir = os.path.join(work, 'b')
            os.makedirs(wb_dir, exist_ok=True)
            b_wavs = LV.tts_all([LV.clean_say(turns[i]['say']) for i in idx_b], voice_b, wb_dir)
            for i, p in zip(idx_b, b_wavs):
                wavs[i] = p

        clips = [LV.trim(LV.read_wav(p)) for p in wavs]
        if want_tighten:
            clips = [SK.tighten_clip(c, sr=44100) for c in clips]
        clips = SK.level_clips(clips, sr=44100)
        sr = 44100
        parts = [np.zeros(int(LEAD * sr), np.float32)]
        t = LEAD
        timeline = []
        whoosh_times = []
        prev_img = -1
        for i, (tr, c) in enumerate(zip(turns, clips)):
            if prev_img != -1 and tr['img_idx'] != prev_img:
                whoosh_times.append(max(0.0, t - GAP * 0.5))
            prev_img = tr['img_idx']
            dur = max(0.8, len(c) / sr)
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
                gain = 0.12 * (max(0.0, min(100.0, float(nhac_vol))) / 50.0)
                mix = mix + bgm * gain

        if want_foley and whoosh_times:
            whoosh = KP.synth_whoosh(sr=sr)
            for wt in whoosh_times:
                KP.overlay_sfx(mix, whoosh, wt, 0.14, sr=sr)

        peak = float(np.abs(mix).max()) if len(mix) else 1.0
        if peak > 0.96:
            mix = mix * (0.96 / peak)

        qa_audio = SK.check_audio_mix(voice_sig, mix, clip_spans=[(st, en) for _, st, en in timeline], sr=sr)
        wav_raw = os.path.join(work, 'audio_raw.wav')
        wav_out = os.path.join(work, 'audio.wav')
        pcm = (np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16)
        with wave.open(wav_raw, 'wb') as wv:
            wv.setnchannels(1)
            wv.setsampwidth(2)
            wv.setframerate(sr)
            wv.writeframes(pcm.tobytes())
        SK.master_wav(wav_raw, wav_out, KP.FF)

        total_sec = len(mix) / sr
        if want_subs:
            word_timings, sub_sync = KP.align_clips_whisper(clips, turns)
        else:
            word_timings, sub_sync = None, 'off'

        raw_imgs = []
        muse_ok = 0
        can_muse = MUSE.available()
        for i, desc in enumerate(parsed['images']):
            if can_muse:
                try:
                    im = MUSE.call_muse_scene(desc, style=parsed['style'], aspect='ngang', timeout=120)
                    raw_imgs.append(im)
                    muse_ok += 1
                    log(f'Muse ảnh {i + 1}/{len(parsed["images"])}: OK')
                    continue
                except Exception as e:
                    log(f'Muse ảnh {i + 1} lỗi ({e}), dùng nền dự phòng.')
            raw_imgs.append(KP.fallback_image(i, 1280, 720))

        base = KP.slug(parsed['title'])
        file_doc, file_ngang = '', ''
        if khung in ('doc', 'ca_hai'):
            file_doc = base + '.mp4'
            render_dialogue_variant(parsed, raw_imgs, timeline, voice_sig, word_timings, wav_out, total_sec, want_subs,
                                    os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'), 1080, 1920, sub_style=sub_style)
        if khung in ('ngang', 'ca_hai'):
            file_ngang = base + '_ngang_16x9.mp4'
            render_dialogue_variant(parsed, raw_imgs, timeline, voice_sig, word_timings, wav_out, total_sec, want_subs,
                                    os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'), 1920, 1080, sub_style=sub_style)

        primary = os.path.join(out_dir, file_doc or file_ngang)
        sheet_path = os.path.join(out_dir, 'contact_sheet.jpg')
        has_sheet = SK.make_contact_sheet_from_mp4(primary, sheet_path)
        qa_m = SK.qa_motion_mp4(primary)
        if not qa_audio.get('pass', True):
            qa_m['warnings'] = list(qa_m.get('warnings') or []) + list(qa_audio.get('warnings') or [])
            qa_m['pass'] = False
        dang_kenh = SK.write_publish_pack(os.path.join(out_dir, 'dang_kenh.txt'), parsed['title'], job.get('script', ''), mode='doi_thoai', seconds=total_sec)

        info = {
            'ok': True,
            'id': job.get('id', ''),
            'title': parsed['title'],
            'file': file_doc,
            'file_ngang': file_ngang,
            'khung': khung,
            'turns': len(turns),
            'sub_style': sub_style,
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
        log('HOÀN TẤT ĐỐI THOẠI:', file_doc or '-', '|', file_ngang or '-', f'| {total_sec:.1f}s')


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
