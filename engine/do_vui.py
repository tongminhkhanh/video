# -*- coding: utf-8 -*-
"""Đố vui / Trắc nghiệm Shorts (9:16 & 16:9) kéo comment mạnh, gắn trực tiếp thitong.io.vn.
Chạy: python engine/do_vui.py job.json out_dir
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
import voice_tags as VT

FPS = 24
MAX_QUESTIONS = 10
OPT_LETTERS = ('A', 'B', 'C', 'D')
OPT_COLORS = {
    'A': (37, 99, 235),
    'B': (124, 58, 237),
    'C': (217, 119, 6),
    'D': (13, 148, 136),
}


def log(*a):
    print(*a, flush=True)


def parse_quiz(text):
    """Đọc kịch bản đố vui dạng CÂU: / A:..D: / ĐÁP ÁN: / GIẢI THÍCH:."""
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u2060\ufffc\u200b\ufeff]', '', text)
    text = re.sub(r'(?m)^[ \t]*```.*$', '', text).replace('**', '')

    meta = {
        'title': '',
        'brand': 'THITONG.IO.VN',
        'style': 'bright clean educational flat illustration, friendly playful style, crisp outlines, vibrant colors, no text, no numbers, no watermark',
        'hook': '',
        'outro': '',
        'cta': 'Luyện miễn phí tại thitong.io.vn',
        'countdown': 3,
        'khung': '',
        'voice': '',
        'nhac': '',
    }
    questions = []
    cur = None

    def flush_cur():
        nonlocal cur
        if not cur:
            return
        q_txt = (cur.get('q') or '').strip()
        opts = [(k, v.strip()) for k, v in cur.get('opts', []) if v.strip()]
        if q_txt and len(opts) >= 2:
            keys = [k for k, _ in opts]
            ans = (cur.get('ans') or '').strip().upper()[:1]
            if ans not in keys:
                log(f'Cảnh báo: câu "{q_txt[:30]}" thiếu ĐÁP ÁN hợp lệ, tạm chọn {keys[0]}.')
                ans = keys[0]
            questions.append({
                'q': q_txt,
                'img': (cur.get('img') or '').strip(),
                'opts': opts[:4],
                'ans': ans,
                'explain': (cur.get('explain') or '').strip(),
            })
        cur = None

    meta_map = {
        'ten': 'title',
        'tieu de': 'title',
        'nhan': 'brand',
        'thuong hieu': 'brand',
        'phong cach': 'style',
        'chu de': 'style',
        'mo': 'hook',
        'mo dau': 'hook',
        'hook': 'hook',
        'ket': 'outro',
        'ket thuc': 'outro',
        'outro': 'outro',
        'cta': 'cta',
        'dem nguoc': 'countdown',
        'khung': 'khung',
        'giong': 'voice',
        'nhac': 'nhac',
    }

    for raw in text.split('\n'):
        line = raw.strip()
        if not line or re.fullmatch(r'-{3,}', line):
            continue
        m_q = re.match(r'^(?:cau|câu|question|q)\s*\d*\s*[:.]\s*(.+)$', line, re.I)
        if m_q:
            flush_cur()
            cur = {'q': m_q.group(1).strip(), 'img': '', 'opts': [], 'ans': '', 'explain': ''}
            continue
        m_opt = re.match(r'^([A-Da-d])\s*[\).:]\s*(.+)$', line)
        if m_opt and cur is not None:
            key = m_opt.group(1).upper()
            val = m_opt.group(2).strip()
            existing = [k for k, _ in cur['opts']]
            if key not in existing and len(cur['opts']) < 4:
                cur['opts'].append((key, val))
            continue
        m = re.match(r'^([^:]{2,22}):\s*(.*)$', line)
        if m:
            k_norm = KP.khong_dau(m.group(1)).strip()
            val = m.group(2).strip()
            if cur is None and k_norm in meta_map:
                field = meta_map[k_norm]
                if field == 'countdown':
                    num = re.search(r'\d+', val)
                    meta['countdown'] = max(2, min(8, int(num.group(0)))) if num else 3
                else:
                    meta[field] = val
                continue
            if cur is not None:
                if k_norm in ('anh', 'canh', 'hinh', 'mo ta anh', 'img', 'scene'):
                    cur['img'] = val
                    continue
                if k_norm in ('dap an', 'dung', 'answer', 'ans'):
                    cur['ans'] = val
                    continue
                if k_norm in ('giai thich', 'vi sao', 'ly do', 'explain', 'note'):
                    cur['explain'] = val
                    continue
        if cur is not None and not cur['opts'] and not cur['ans']:
            cur['q'] = (cur['q'] + ' ' + line).strip()

    flush_cur()
    meta['questions'] = questions[:MAX_QUESTIONS]
    if not meta['title'] and questions:
        meta['title'] = ' '.join(questions[0]['q'].split()[:8])
    return meta


def synth_tick(sr=44100, accent=False):
    """Tiếng tích tắc gọn sắc cho đồng hồ đếm ngược."""
    dur = 0.06
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float32) / sr
    base_f = 1320.0 if accent else 980.0
    click = np.sin(2.0 * np.pi * base_f * t) * np.exp(-95.0 * t)
    wood = np.sin(2.0 * np.pi * (base_f * 0.45) * t) * np.exp(-130.0 * t) * 0.55
    sig = click + wood
    peak = float(np.abs(sig).max()) or 1.0
    return (sig / peak).astype(np.float32)


def synth_ding(sr=44100):
    """Tiếng ding 2 nốt sáng khi bật đáp án đúng."""
    dur = 0.55
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float32) / sr
    sig = np.sin(2.0 * np.pi * 1046.5 * t) * np.exp(-7.5 * t) * np.minimum(1.0, t / 0.005)
    delay = int(0.085 * sr)
    if delay < n:
        t2 = t[:n - delay]
        sig[delay:] += 0.85 * np.sin(2.0 * np.pi * 1318.5 * t2) * np.exp(-6.5 * t2) * np.minimum(1.0, t2 / 0.005)
    peak = float(np.abs(sig).max()) or 1.0
    return (sig / peak).astype(np.float32)


def build_quiz_audio(parsed, voice, nhac, nhac_vol, read_opts, want_foley, work, sr=44100, bilingual=True, en_voice='en-US-AriaNeural'):
    """Tổng hợp giọng đọc (hỗ trợ song ngữ Anh–Việt bản xứ), ghép dòng thời gian và trộn nhạc + Foley."""
    qs = parsed['questions']
    countdown = int(parsed['countdown'])
    hook_txt = parsed['hook'] or f'Thử thách {len(qs)} câu hỏi nhanh! Bạn trả lời đúng được mấy câu?'
    outro_txt = parsed['outro'] or f'Hết giờ rồi! Bạn đúng mấy trên {len(qs)} câu? Bình luận điểm số ngay nhé!'

    texts = [LV.clean_say(hook_txt)]
    q_idx_map = []
    for q in qs:
        q_raw = q['q']
        opts_are_en = bilingual and all(VT.looks_english_phrase(v) for _k, v in q['opts'])
        if bilingual and opts_are_en:
            opts_say = '. '.join(f'{k}: [en]{v}[/en]' for k, v in q['opts'])
        else:
            opts_say = '. '.join(f'{k}: {v}' for k, v in q['opts'])
        q_say = f'{q_raw}. {opts_say}' if read_opts else q_raw
        ans_text = dict(q['opts']).get(q['ans'], '')
        ans_spoken = f'[en]{ans_text}[/en]' if (bilingual and opts_are_en) else ans_text
        rev_say = f'Đáp án đúng là {q["ans"]}, {ans_spoken}.'
        if q['explain']:
            rev_say += ' ' + q['explain']
        q_idx_map.append((len(texts), len(texts) + 1))
        texts.append(LV.clean_say(q_say))
        texts.append(LV.clean_say(rev_say))
    outro_idx = len(texts)
    texts.append(LV.clean_say(outro_txt))

    wavs = LV.tts_all(texts, voice, work, en_voice=en_voice, auto_en=bilingual)
    used_voice = LV.USED_VOICE[0] or voice
    clips = [LV.trim(LV.read_wav(w)) for w in wavs]

    parts = []
    t = 0.0
    lead = 0.25
    parts.append(np.zeros(int(lead * sr), np.float32))
    t += lead

    intro_clip = clips[0]
    intro_dur = max(1.8, len(intro_clip) / sr)
    intro_span = (t, t + intro_dur)
    parts.append(intro_clip)
    if intro_dur > len(intro_clip) / sr:
        parts.append(np.zeros(int((intro_dur - len(intro_clip) / sr) * sr), np.float32))
    t += intro_dur
    parts.append(np.zeros(int(0.35 * sr), np.float32))
    t += 0.35

    q_spans = []
    pop_times = []
    tick_times = []
    ding_times = []
    whoosh_times = []
    for qi, q in enumerate(qs):
        whoosh_times.append(max(0.0, t - 0.14))
        read_i, rev_i = q_idx_map[qi]
        c_read = clips[read_i]
        c_rev = clips[rev_i]
        read_dur = max(2.2, len(c_read) / sr)
        q_start = t
        parts.append(c_read)
        if read_dur > len(c_read) / sr:
            parts.append(np.zeros(int((read_dur - len(c_read) / sr) * sr), np.float32))
        t += read_dur

        for oi in range(len(q['opts'])):
            pop_times.append(q_start + 0.15 + oi * 0.22)

        cd_start = t
        parts.append(np.zeros(int(countdown * sr), np.float32))
        for sec in range(countdown):
            tick_times.append((cd_start + sec, sec == countdown - 1))
        t += countdown
        cd_end = t

        rev_start = t
        ding_times.append(rev_start)
        rev_dur = max(2.0, len(c_rev) / sr)
        parts.append(c_rev)
        if rev_dur > len(c_rev) / sr:
            parts.append(np.zeros(int((rev_dur - len(c_rev) / sr) * sr), np.float32))
        t += rev_dur
        parts.append(np.zeros(int(0.45 * sr), np.float32))
        t += 0.45
        q_spans.append({
            'start': q_start,
            'cd_start': cd_start,
            'cd_end': cd_end,
            'rev_start': rev_start,
            'end': t,
        })

    whoosh_times.append(max(0.0, t - 0.14))
    outro_clip = clips[outro_idx]
    outro_dur = max(3.2, len(outro_clip) / sr)
    outro_span = (t, t + outro_dur + 0.8)
    parts.append(outro_clip)
    if outro_dur > len(outro_clip) / sr:
        parts.append(np.zeros(int((outro_dur - len(outro_clip) / sr) * sr), np.float32))
    parts.append(np.zeros(int(0.8 * sr), np.float32))
    t += outro_dur + 0.8

    voice_sig = np.concatenate(parts)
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
            gain = 0.11 * (max(0.0, min(100.0, float(nhac_vol))) / 50.0)
            mix = voice_sig + bgm * gain
        else:
            mix = voice_sig
    else:
        mix = voice_sig

    if want_foley:
        pop = KP.synth_pop(sr=sr)
        whoosh = KP.synth_whoosh(sr=sr)
        tick_a = synth_tick(sr=sr, accent=False)
        tick_b = synth_tick(sr=sr, accent=True)
        ding = synth_ding(sr=sr)
        for wt in whoosh_times:
            KP.overlay_sfx(mix, whoosh, wt, 0.15, sr=sr)
        for pt in pop_times:
            KP.overlay_sfx(mix, pop, pt, 0.16, sr=sr)
        for tt, is_last in tick_times:
            KP.overlay_sfx(mix, tick_b if is_last else tick_a, tt, 0.34 if is_last else 0.24, sr=sr)
        for dt in ding_times:
            KP.overlay_sfx(mix, ding, dt, 0.32, sr=sr)

    peak = float(np.abs(mix).max()) if len(mix) else 1.0
    if peak > 0.96:
        mix = mix * (0.96 / peak)

    wav_out = os.path.join(work, 'audio.wav')
    pcm = (np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(wav_out, 'wb') as wv:
        wv.setnchannels(1)
        wv.setsampwidth(2)
        wv.setframerate(sr)
        wv.writeframes(pcm.tobytes())

    tl = {
        'intro': intro_span,
        'questions': q_spans,
        'outro': outro_span,
        'total': len(mix) / sr,
    }
    return wav_out, tl, used_voice


def wrap_lines(draw, text, font, max_w, max_lines=4):
    words = (text or '').split()
    if not words:
        return []
    lines, cur = [], []
    for w in words:
        cand = ' '.join(cur + [w])
        if cur and draw.textlength(cand, font=font) > max_w:
            lines.append(' '.join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(' '.join(cur))
    return lines[:max_lines]


def make_gradient_bg(w, h):
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :, None]
    c_top = np.array([42, 23, 15], dtype=np.float32)    # BGR #0f172a
    c_bot = np.array([59, 41, 30], dtype=np.float32)    # BGR #1e293b
    c_glow = np.array([82, 54, 24], dtype=np.float32)
    base = c_top * (1.0 - y) + c_bot * y
    glow = np.exp(-((x - 0.5) ** 2 + (y - 0.35) ** 2) * 5.0)
    bgr = np.clip(base + glow * (c_glow - c_top) * 0.55, 0, 255).astype(np.uint8)
    return bgr


def draw_rounded_rgba(w, h, radius, fill, outline=None, outline_w=0):
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=fill, outline=outline, width=outline_w)
    return im


def to_ov(pil_rgba, x, y):
    arr = np.asarray(pil_rgba)
    bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    alpha = arr[:, :, 3:4].astype(np.float32) / 255.0
    return bgr, alpha, int(x), int(y)


def build_brand_pill(brand, right_badge, w, h):
    portrait = h > w
    pad_x = 46 if portrait else 64
    top_y = 66 if portrait else 42
    pill_h = 66 if portrait else 58
    f_b = KP.font_load(30 if portrait else 26, 'ExtraBold')
    im = Image.new('RGBA', (w, pill_h + 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    bw = int(d.textlength(brand, font=f_b)) + 48
    d.rounded_rectangle((pad_x, 0, pad_x + bw, pill_h), radius=pill_h // 2, fill=(245, 158, 11, 245))
    d.text((pad_x + 24, (pill_h - 32) // 2), brand, font=f_b, fill=(17, 24, 39, 255))
    if right_badge:
        rw = int(d.textlength(right_badge, font=f_b)) + 44
        rx = w - pad_x - rw
        d.rounded_rectangle((rx, 0, rx + rw, pill_h), radius=pill_h // 2, fill=(255, 255, 255, 36), outline=(255, 255, 255, 95), width=2)
        d.text((rx + 22, (pill_h - 32) // 2), right_badge, font=f_b, fill=(255, 255, 255, 255))
    return to_ov(im, 0, top_y)


def build_question_card(q_text, x, y, cw, ch):
    im = draw_rounded_rgba(cw, ch, 28, fill=(255, 255, 255, 246))
    d = ImageDraw.Draw(im)
    fs = 46 if cw < 950 else 42
    while fs >= 30:
        f = KP.font_load(fs, 'ExtraBold')
        lines = wrap_lines(d, q_text, f, cw - 68, max_lines=4)
        if len(lines) * int(fs * 1.28) <= ch - 36:
            break
        fs -= 4
    f = KP.font_load(fs, 'ExtraBold')
    lines = wrap_lines(d, q_text, f, cw - 68, max_lines=4)
    lh = int(fs * 1.28)
    ty = (ch - lh * len(lines)) // 2
    for ln in lines:
        lw = d.textlength(ln, font=f)
        d.text(((cw - lw) / 2, ty), ln, font=f, fill=(15, 23, 42, 255))
        ty += lh
    return to_ov(im, x, y)


def build_option_card(letter, text, x, y, cw, ch, state='normal'):
    if state == 'correct':
        bg = (22, 163, 74, 255)
        border = (134, 239, 172, 255)
        t_col = (255, 255, 255, 255)
        badge_bg = (255, 255, 255, 255)
        badge_fg = (22, 101, 52, 255)
    elif state == 'dim':
        bg = (30, 41, 59, 155)
        border = (71, 85, 105, 120)
        t_col = (203, 213, 225, 185)
        badge_bg = (71, 85, 105, 180)
        badge_fg = (226, 232, 240, 200)
    else:
        bg = (255, 255, 255, 242)
        border = (226, 232, 240, 255)
        t_col = (15, 23, 42, 255)
        r, g, b = OPT_COLORS.get(letter, (37, 99, 235))
        badge_bg = (r, g, b, 255)
        badge_fg = (255, 255, 255, 255)

    im = draw_rounded_rgba(cw, ch, 24, fill=bg, outline=border, outline_w=4 if state == 'correct' else 2)
    d = ImageDraw.Draw(im)
    bs = int(ch * 0.66)
    bx, by = 18, (ch - bs) // 2
    d.rounded_rectangle((bx, by, bx + bs, by + bs), radius=bs // 2, fill=badge_bg)
    f_l = KP.font_load(max(28, int(bs * 0.56)), 'ExtraBold')
    lbl = '✓' if state == 'correct' else letter
    bb = d.textbbox((0, 0), lbl, font=f_l)
    d.text((bx + (bs - (bb[2] - bb[0])) / 2 - bb[0], by + (bs - (bb[3] - bb[1])) / 2 - bb[1]), lbl, font=f_l, fill=badge_fg)

    tx0 = bx + bs + 22
    max_tw = cw - tx0 - 24
    fs = 40 if ch >= 110 else 34
    while fs >= 24:
        f_t = KP.font_load(fs, 'Bold')
        lines = wrap_lines(d, text, f_t, max_tw, max_lines=2)
        if len(lines) * int(fs * 1.24) <= ch - 18:
            break
        fs -= 3
    f_t = KP.font_load(fs, 'Bold')
    lines = wrap_lines(d, text, f_t, max_tw, max_lines=2)
    lh = int(fs * 1.24)
    ty = (ch - lh * len(lines)) // 2
    for ln in lines:
        d.text((tx0, ty), ln, font=f_t, fill=t_col)
        ty += lh
    return to_ov(im, x, y)


def build_explain_toast(text, x, y, cw, ch):
    if not text:
        return None
    im = draw_rounded_rgba(cw, ch, 20, fill=(254, 243, 199, 250), outline=(245, 158, 11, 255), outline_w=3)
    d = ImageDraw.Draw(im)
    fs = 32 if ch >= 100 else 28
    while fs >= 22:
        f = KP.font_load(fs, 'Bold')
        lines = wrap_lines(d, 'Giải thích: ' + text, f, cw - 48, max_lines=3)
        if len(lines) * int(fs * 1.28) <= ch - 20:
            break
        fs -= 2
    f = KP.font_load(fs, 'Bold')
    lines = wrap_lines(d, 'Giải thích: ' + text, f, cw - 48, max_lines=3)
    lh = int(fs * 1.28)
    ty = (ch - lh * len(lines)) // 2
    for ln in lines:
        lw = d.textlength(ln, font=f)
        d.text(((cw - lw) / 2, ty), ln, font=f, fill=(120, 53, 15, 255))
        ty += lh
    return to_ov(im, x, y)


def build_intro_overlay(title, n_q, cta, w, h):
    portrait = h > w
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    badge = f'THỬ THÁCH {n_q} CÂU'
    f_tag = KP.font_load(38 if portrait else 34, 'ExtraBold')
    tw = int(d.textlength(badge, font=f_tag)) + 72
    th = 80
    bx = (w - tw) // 2
    by = int(h * (0.28 if portrait else 0.22))
    d.rounded_rectangle((bx, by, bx + tw, by + th), radius=40, fill=(245, 158, 11, 255))
    d.text((bx + 36, by + 18), badge, font=f_tag, fill=(15, 23, 42, 255))

    f_t = KP.font_load(74 if portrait else 68, 'ExtraBold')
    lines = wrap_lines(d, title, f_t, int(w * 0.86), max_lines=4)
    lh = int((74 if portrait else 68) * 1.22)
    ty = by + th + 48
    for ln in lines:
        lw = d.textlength(ln, font=f_t)
        d.text(((w - lw) / 2 + 4, ty + 6), ln, font=f_t, fill=(0, 0, 0, 175))
        d.text(((w - lw) / 2, ty), ln, font=f_t, fill=(255, 255, 255, 255))
        ty += lh

    f_c = KP.font_load(36 if portrait else 32, 'Bold')
    cw = int(d.textlength(cta, font=f_c)) + 64
    cy = int(h * (0.76 if portrait else 0.78))
    d.rounded_rectangle(((w - cw) // 2, cy, (w + cw) // 2, cy + 76), radius=38, fill=(255, 255, 255, 240))
    d.text(((w - d.textlength(cta, font=f_c)) / 2, cy + 17), cta, font=f_c, fill=(15, 23, 42, 255))
    return to_ov(im, 0, 0)


def build_outro_overlay(n_q, cta, w, h):
    portrait = h > w
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f_big = KP.font_load(76 if portrait else 70, 'ExtraBold')
    f_sub = KP.font_load(44 if portrait else 38, 'Bold')
    f_cta = KP.font_load(40 if portrait else 36, 'ExtraBold')

    y0 = int(h * (0.28 if portrait else 0.22))
    for txt, font, col, dy in (
        (f'BẠN ĐÚNG MẤY / {n_q} CÂU?', f_big, (255, 225, 53, 255), 0),
        ('Bình luận điểm số bên dưới!', f_sub, (255, 255, 255, 255), 140),
    ):
        lines = wrap_lines(d, txt, font, int(w * 0.86), max_lines=2)
        ty = y0 + dy
        for ln in lines:
            lw = d.textlength(ln, font=font)
            d.text(((w - lw) / 2 + 3, ty + 5), ln, font=font, fill=(0, 0, 0, 180))
            d.text(((w - lw) / 2, ty), ln, font=font, fill=col)
            ty += int(font.size * 1.25)

    cw = min(int(w * 0.88), int(d.textlength(cta, font=f_cta)) + 76)
    ch = 92
    cx = (w - cw) // 2
    cy = int(h * (0.64 if portrait else 0.66))
    d.rounded_rectangle((cx, cy, cx + cw, cy + ch), radius=46, fill=(245, 158, 11, 255))
    lw = d.textlength(cta, font=f_cta)
    d.text(((w - lw) / 2, cy + (ch - f_cta.size) // 2 - 4), cta, font=f_cta, fill=(15, 23, 42, 255))
    return to_ov(im, 0, 0)


def draw_countdown(frame, rem_sec, total_cd, cx, cy, r, bar_x, bar_y, bar_w):
    """Vẽ vòng tròn đếm ngược + thanh tiến trình trên khung BGR."""
    frac = max(0.0, min(1.0, rem_sec / max(0.1, total_cd)))
    col = (68, 68, 239) if rem_sec <= 1.2 else (11, 158, 245)  # BGR đỏ / vàng cam
    cv2.circle(frame, (cx, cy), r, (51, 65, 85), -1, cv2.LINE_AA)
    cv2.circle(frame, (cx, cy), r, (100, 116, 139), 5, cv2.LINE_AA)
    cv2.ellipse(frame, (cx, cy), (r - 2, r - 2), -90, 0, 360 * frac, col, 10, cv2.LINE_AA)
    num_str = str(max(1, int(np.ceil(rem_sec))))
    txt_size, _ = cv2.getTextSize(num_str, cv2.FONT_HERSHEY_DUPLEX, r / 28.0, 4)
    cv2.putText(frame, num_str, (cx - txt_size[0] // 2, cy + txt_size[1] // 2), cv2.FONT_HERSHEY_DUPLEX, r / 28.0, (255, 255, 255), 4, cv2.LINE_AA)

    cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + 18), (51, 65, 85), -1)
    fill_w = max(0, int(bar_w * frac))
    if fill_w > 0:
        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + fill_w, bar_y + 18), col, -1)


def make_quiz_cover(pil_img, title, brand, n_q, out_path, w, h):
    portrait = h > w
    bg = make_gradient_bg(w, h)
    if pil_img is not None:
        img_rgb = np.asarray(KP.fit_cover(pil_img, w, h))
        img_bgr = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR)
        bg = cv2.addWeighted(img_bgr, 0.34, bg, 0.66, 0.0)
    im = Image.fromarray(cv2.cvtColor(bg, cv2.COLOR_BGR2RGB)).convert('RGBA')
    ov = build_intro_overlay(title, n_q, brand, w, h)
    ov_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    ov_rgba[:, :, :3] = ov[0][:, :, [2, 1, 0]].astype(np.uint8)
    ov_rgba[:, :, 3] = np.clip(ov[1][:, :, 0] * 255.0, 0, 255).astype(np.uint8)
    im.alpha_composite(Image.fromarray(ov_rgba, 'RGBA'))
    im.convert('RGB').save(out_path, quality=92)


def render_quiz_variant(parsed, raw_imgs, tl, wav_path, out_mp4, out_cover, w, h):
    """Dựng 1 bản video đố vui (dọc 9:16 hoặc ngang 16:9)."""
    portrait = h > w
    qs = parsed['questions']
    n_q = len(qs)
    brand = parsed['brand'] or 'THITONG.IO.VN'
    cta = parsed['cta'] or 'Luyện miễn phí tại thitong.io.vn'
    total_sec = tl['total']
    log(f'Dựng Đố vui {w}x{h} ({total_sec:.1f}s, {n_q} câu)...')

    base_bg = make_gradient_bg(w, h)
    make_quiz_cover(raw_imgs[0] if raw_imgs else None, parsed['title'], brand, n_q, out_cover, w, h)

    if portrait:
        img_box = (56, 160, 968, 520)
        q_box = (56, 706, 968, 250)
        bar_geom = (96, 990, 888)
        cd_geom = (540, 1082, 54)
        opt_rects = [(56, 1164 + i * 138, 968, 118) for i in range(4)]
        exp_box = (56, 1732, 968, 126)
    else:
        img_box = (64, 134, 790, 480)
        q_box = (64, 640, 790, 250)
        bar_geom = (64, 926, 790)
        cd_geom = (1380, 244, 52)
        opt_rects = [
            (900, 336, 956, 116),
            (900, 474, 956, 116),
            (900, 612, 956, 116),
            (900, 750, 956, 116),
        ]
        exp_box = (900, 898, 956, 122)

    img_hi_w, img_hi_h = int(round(img_box[2] * 1.12)), int(round(img_box[3] * 1.12))
    q_img_bgr = []
    for im in raw_imgs:
        rgb = np.asarray(KP.fit_cover(im, img_hi_w, img_hi_h))
        q_img_bgr.append(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))

    mask_img = np.zeros((img_box[3], img_box[2], 1), dtype=np.float32)
    mask_pil = Image.new('L', (img_box[2], img_box[3]), 0)
    ImageDraw.Draw(mask_pil).rounded_rectangle((0, 0, img_box[2] - 1, img_box[3] - 1), radius=28, fill=255)
    mask_img[:, :, 0] = np.asarray(mask_pil, dtype=np.float32) / 255.0

    intro_ov = build_intro_overlay(VT.strip_display_tags(parsed['title']), n_q, cta, w, h)
    outro_ov = build_outro_overlay(n_q, cta, w, h)
    brand_intro = build_brand_pill(brand, '', w, h)
    brand_qs = [build_brand_pill(brand, f'CÂU {i + 1} / {n_q}', w, h) for i in range(n_q)]
    q_cards = [build_question_card(VT.strip_display_tags(q['q']), *q_box) for q in qs]
    exp_cards = [build_explain_toast(VT.strip_display_tags(q['explain']), *exp_box) for q in qs]
    opt_cards = []
    for q in qs:
        per_q = {}
        for oi, (k, txt) in enumerate(q['opts']):
            rx, ry, rw, rh = opt_rects[oi]
            clean_txt = VT.strip_display_tags(txt)
            per_q[k] = {
                'normal': build_option_card(k, clean_txt, rx, ry, rw, rh, 'normal'),
                'correct': build_option_card(k, clean_txt, rx, ry, rw, rh, 'correct'),
                'dim': build_option_card(k, clean_txt, rx, ry, rw, rh, 'dim'),
            }
        opt_cards.append(per_q)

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
    ix, iy, iw, ih = img_box
    cd_total = float(parsed['countdown'])

    try:
        for fi in range(total_frames):
            t = fi / FPS
            frame = base_bg.copy()

            if t < tl['questions'][0]['start']:
                p = t / max(0.2, tl['questions'][0]['start'])
                pic = KP.ken_burns_frame(q_img_bgr[0], w, h, p, 0)
                frame = cv2.addWeighted(pic, 0.25, frame, 0.75, 0.0)
                KP.blend_overlay(frame, brand_intro, 1.0)
                op = min(1.0, t / 0.35)
                KP.blend_overlay(frame, intro_ov, op)
            elif t >= tl['outro'][0]:
                dt = t - tl['outro'][0]
                pic = KP.ken_burns_frame(q_img_bgr[0], w, h, min(1.0, dt / 4.0), 1)
                frame = cv2.addWeighted(pic, 0.22, frame, 0.78, 0.0)
                KP.blend_overlay(frame, brand_intro, 1.0)
                KP.blend_overlay(frame, outro_ov, min(1.0, dt / 0.35))
            else:
                qi = 0
                for k, sp in enumerate(tl['questions']):
                    if sp['start'] <= t < sp['end']:
                        qi = k
                        break
                sp = tl['questions'][qi]
                q = qs[qi]
                q_prog = (t - sp['start']) / max(0.2, sp['end'] - sp['start'])
                pic = KP.ken_burns_frame(q_img_bgr[qi], iw, ih, q_prog, qi)
                roi = frame[iy:iy + ih, ix:ix + iw].astype(np.float32)
                frame[iy:iy + ih, ix:ix + iw] = np.clip(roi * (1.0 - mask_img) + pic.astype(np.float32) * mask_img, 0, 255).astype(np.uint8)

                KP.blend_overlay(frame, brand_qs[qi], 1.0)
                KP.blend_overlay(frame, q_cards[qi], min(1.0, (t - sp['start']) / 0.22))

                is_reveal = t >= sp['rev_start']
                for oi, (key, _txt) in enumerate(q['opts']):
                    appear_at = sp['start'] + 0.15 + oi * 0.22
                    if t < appear_at:
                        continue
                    op = min(1.0, (t - appear_at) / 0.18)
                    state = 'correct' if (is_reveal and key == q['ans']) else ('dim' if is_reveal else 'normal')
                    KP.blend_overlay(frame, opt_cards[qi][key][state], op)

                if sp['cd_start'] <= t < sp['cd_end']:
                    rem = sp['cd_end'] - t
                    draw_countdown(frame, rem, cd_total, cd_geom[0], cd_geom[1], cd_geom[2], bar_geom[0], bar_geom[1], bar_geom[2])
                elif t < sp['cd_start']:
                    draw_countdown(frame, cd_total, cd_total, cd_geom[0], cd_geom[1], cd_geom[2], bar_geom[0], bar_geom[1], bar_geom[2])
                elif is_reveal and exp_cards[qi] is not None:
                    KP.blend_overlay(frame, exp_cards[qi], min(1.0, (t - sp['rev_start']) / 0.25))

            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi xuất Đố vui {w}x{h} (exit {ret}).')


def run(job, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    parsed = parse_quiz(job.get('script', ''))
    qs = parsed['questions']
    if not qs:
        raise RuntimeError('Chưa đọc được câu hỏi nào. Mỗi câu cần CÂU:, ít nhất 2 đáp án A:/B: và ĐÁP ÁN:.')

    khung = job.get('khung') or parsed.get('khung') or 'doc'
    if khung not in ('doc', 'ngang', 'ca_hai'):
        khung = 'doc'
    voice = job.get('voice') or parsed.get('voice') or 'edge:vi-VN-HoaiMyNeural'
    nhac = job.get('nhac') if 'nhac' in job else (parsed.get('nhac') or 'tuoi_sang')
    nhac_vol = job.get('nhac_vol', 35)
    read_opts = job.get('read_opts', True)
    want_foley = job.get('foley', True)
    want_muse = job.get('use_muse', True)
    bilingual = job.get('bilingual', True)
    en_voice = str(job.get('en_voice') or 'en-US-AriaNeural').replace('edge:', '', 1)
    if job.get('countdown'):
        parsed['countdown'] = max(2, min(8, int(job['countdown'])))

    log(f'Đố vui: "{parsed["title"]}" | {len(qs)} câu | khung={khung} | giọng={voice} | song_ngu={bilingual}({en_voice}) | đếm ngược={parsed["countdown"]}s')

    with tempfile.TemporaryDirectory() as work:
        wav_path, tl, used_voice = build_quiz_audio(parsed, voice, nhac, nhac_vol, read_opts, want_foley, work, bilingual=bilingual, en_voice=en_voice)
        raw_imgs = []
        muse_ok = 0
        can_muse = want_muse and MUSE.available()
        for i, q in enumerate(qs):
            desc = q['img'] or f'friendly bright illustration symbolizing Vietnamese school quiz question: {q["q"][:120]}'
            if can_muse:
                try:
                    im = MUSE.call_muse_scene(desc, style=parsed['style'], aspect='ngang' if khung == 'ngang' else 'doc', timeout=120)
                    raw_imgs.append(im)
                    muse_ok += 1
                    log(f'Muse câu {i + 1}/{len(qs)}: OK')
                    continue
                except Exception as e:
                    log(f'Muse câu {i + 1}/{len(qs)} lỗi ({e}), dùng nền chuyển sắc.')
            raw_imgs.append(KP.fallback_image(i, 1280, 720))

        base = KP.slug(parsed['title'])
        file_doc, file_ngang = '', ''
        if khung in ('doc', 'ca_hai'):
            file_doc = base + '.mp4'
            render_quiz_variant(parsed, raw_imgs, tl, wav_path, os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'), 1080, 1920)
        if khung in ('ngang', 'ca_hai'):
            file_ngang = base + '_ngang_16x9.mp4'
            render_quiz_variant(parsed, raw_imgs, tl, wav_path, os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'), 1920, 1080)

        info = {
            'ok': True,
            'id': job.get('id', ''),
            'title': parsed['title'],
            'file': file_doc,
            'file_ngang': file_ngang,
            'khung': khung,
            'questions': len(qs),
            'seconds': round(tl['total'], 1),
            'muse_ok': muse_ok,
            'voice': used_voice,
            'bilingual': bool(bilingual),
            'en_voice': en_voice,
            'script': job.get('script', ''),
        }
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        log('HOÀN TẤT ĐỐ VUI:', file_doc or '-', '|', file_ngang or '-', f'| {tl["total"]:.1f}s')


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
