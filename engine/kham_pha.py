# -*- coding: utf-8 -*-
"""Khám phá – dựng video tài liệu / thiên nhiên / kiến thức đa chủ đề bằng Muse + FFmpeg.
Ảnh tràn khung (không vẽ tay, không tách nền), chuyển động Ken Burns mượt, chuyển cảnh crossfade,
giọng đọc VieNeu-TTS, phụ đề karaoke tiếng Việt và nhạc nền. Hỗ trợ dọc 9:16, ngang 16:9, hoặc cả hai.

Chạy: python engine/kham_pha.py job.json out_dir
"""
import difflib
import json
import multiprocessing
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
import wave

import cv2
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import lam_video as LV
import muse as MUSE
import shorts_kit as SK
import voice_tags as VT

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(HERE, 'assets') + os.sep
FF = imageio_ffmpeg.get_ffmpeg_exe()

FPS = 24
LEAD = 0.35
GAP = 0.45
TAIL = 0.65
XFADE = 0.45
MAX_SCENES = 20

META = {
    'ten': 'title',
    'tieu de': 'title',
    'phong cach': 'style',
    'chu de': 'style',
    'khung': 'khung',
    'giong': 'voice',
    'nhac': 'nhac',
    'phu de': 'sub_style',
    'che do': 'mode',
}


def log(*a):
    print(*a, flush=True)


def khong_dau(s):
    s = unicodedata.normalize('NFD', (s or '').replace('đ', 'd').replace('Đ', 'D'))
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn').lower()


def slug(s):
    return re.sub(r'[^a-z0-9]+', '_', khong_dau(s)).strip('_')[:48] or 'kham_pha'


def parse_script(text):
    """Đọc kịch bản dạng CẢNH:/KỂ: hoặc các đoạn văn cách nhau 1 dòng trống."""
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u2060\ufffc\u200b\ufeff]', '', text)
    text = re.sub(r'(?m)^[ \t]*```.*$', '', text).replace('**', '')
    out = {'title': '', 'style': '', 'khung': '', 'voice': '', 'nhac': '', 'sub_style': '', 'mode': '', 'scenes': []}
    cur = None
    plain_buf = []

    def _split_subject_motion(val):
        raw = (val or '').strip()
        mot = ''
        if '|' in raw:
            parts = [p.strip() for p in raw.split('|') if p.strip()]
            keep = []
            for p in parts:
                mm = re.match(r'^(dong|chuyen\s*dong|motion)\s*:\s*(.+)$', p, re.I)
                if mm:
                    mot = mm.group(2).strip()
                else:
                    keep.append(p)
            raw = ' | '.join(keep)
        return raw, mot

    def flush_plain():
        nonlocal plain_buf
        if not plain_buf:
            return
        txt = ' '.join(plain_buf).strip()
        plain_buf = []
        if txt:
            out['scenes'].append({'scene': txt, 'say': txt, 'stat': '', 'subject': '', 'motion': ''})

    def flush_cur():
        nonlocal cur
        if not cur:
            return
        sc = (cur.get('scene') or '').strip()
        sy = ' '.join(cur.get('says') or []).strip()
        st = (cur.get('stat') or '').strip()
        sb = (cur.get('subject') or '').strip()
        mt = (cur.get('motion') or '').strip()
        if sc or sy:
            out['scenes'].append({'scene': sc or sy, 'say': sy or sc, 'stat': st, 'subject': sb, 'motion': mt})
        cur = None

    for raw in text.split('\n'):
        line = raw.strip()
        if not line or re.fullmatch(r'-{3,}', line):
            flush_plain()
            continue
        m = re.match(r'^([^:]{2,18}):\s*(.*)$', line)
        if m:
            key = khong_dau(m.group(1)).strip()
            val = m.group(2).strip()
            if key in META and not out['scenes'] and cur is None and not plain_buf:
                out[META[key]] = val
                continue
            if key in ('canh', 'hinh', 'anh', 'mo ta', 'scene'):
                flush_plain()
                flush_cur()
                cur = {'scene': val, 'says': [], 'stat': '', 'subject': '', 'motion': ''}
                continue
            if key in ('chu the', 'subject', 'vat', 'nhan vat chinh'):
                flush_plain()
                sb, inline_mot = _split_subject_motion(val)
                if cur is None:
                    cur = {'scene': '', 'says': [], 'stat': '', 'subject': sb, 'motion': inline_mot}
                else:
                    cur['subject'] = sb
                    if inline_mot:
                        cur['motion'] = inline_mot
                continue
            if key in ('dong', 'chuyen dong', 'motion'):
                flush_plain()
                if cur is None:
                    cur = {'scene': '', 'says': [], 'stat': '', 'subject': '', 'motion': val}
                else:
                    cur['motion'] = val
                continue
            if key in ('so', 'nhan', 'stat', 'con so'):
                flush_plain()
                if cur is None:
                    cur = {'scene': '', 'says': [], 'stat': val, 'subject': '', 'motion': ''}
                else:
                    cur['stat'] = val
                continue
            if key in ('ke', 'loi', 'doc', 'thuyet minh', 'voice', 'narration'):
                flush_plain()
                if cur is None:
                    cur = {'scene': '', 'says': [], 'stat': '', 'subject': '', 'motion': ''}
                if val:
                    cur['says'].append(val)
                continue
        if cur is not None:
            cur['says'].append(line)
        else:
            plain_buf.append(line)

    flush_plain()
    flush_cur()
    out['scenes'] = [s for s in out['scenes'] if s['say']][:MAX_SCENES]
    if not out['title'] and out['scenes']:
        out['title'] = ' '.join(out['scenes'][0]['say'].split()[:8])
    return out


def font_load(sz, weight='Bold'):
    f = ImageFont.truetype(A + 'fonts/Montserrat.ttf', sz)
    try:
        f.set_variation_by_name(weight)
    except Exception:
        pass
    return f


def fit_cover(im, tw, th):
    """Cắt giữa & phóng đúng kích thước (tw, th), không méo, không viền đen."""
    im = im.convert('RGB')
    iw, ih = im.size
    scale = max(tw / iw, th / ih)
    nw, nh = max(tw, int(round(iw * scale))), max(th, int(round(ih * scale)))
    im = im.resize((nw, nh), Image.LANCZOS)
    x0 = (nw - tw) // 2
    y0 = (nh - th) // 2
    return im.crop((x0, y0, x0 + tw, y0 + th))


def fallback_image(idx, tw, th):
    """Ảnh nền chuyển sắc dự phòng nếu 1 cảnh Muse bị lỗi mạng."""
    palettes = [
        ((18, 42, 34), (48, 96, 68)),
        ((20, 36, 56), (52, 92, 126)),
        ((42, 32, 24), (104, 78, 48)),
        ((24, 44, 52), (62, 108, 102)),
    ]
    c1, c2 = palettes[idx % len(palettes)]
    y = np.linspace(0, 1, th, dtype=np.float32)[:, None, None]
    arr = (np.array(c1, np.float32) * (1 - y) + np.array(c2, np.float32) * y)
    arr = np.broadcast_to(arr, (th, tw, 3)).astype(np.uint8).copy()
    return Image.fromarray(arr, mode='RGB')


def ken_burns_frame(bgr_hi, w, h, progress, mode):
    """Cắt khung (w, h) mượt dưới-pixel từ ảnh nguồn lớn hơn (~1.14x)."""
    sh, sw = bgr_hi.shape[:2]
    t = max(0.0, min(1.0, float(progress)))
    e = t * t * (3.0 - 2.0 * t)
    m = mode % 4
    if m == 0:
        zoom = 1.0 + 0.11 * e
        cx, cy = sw * 0.5, sh * 0.5
    elif m == 1:
        zoom = 1.11 - 0.11 * e
        cx, cy = sw * 0.5, sh * 0.5
    elif m == 2:
        zoom = 1.09
        span = max(0.0, sw - sw / zoom) * 0.85
        cx, cy = sw * 0.5 - span * 0.5 + span * e, sh * 0.5
    else:
        zoom = 1.09
        span = max(0.0, sw - sw / zoom) * 0.85
        cx, cy = sw * 0.5 + span * 0.5 - span * e, sh * 0.5

    vis_w = sw / zoom
    vis_h = vis_w * (h / w)
    if vis_h > sh:
        vis_h = sh
        vis_w = vis_h * (w / h)
    x0 = max(0.0, min(sw - vis_w, cx - vis_w * 0.5))
    y0 = max(0.0, min(sh - vis_h, cy - vis_h * 0.5))
    sx = w / vis_w
    sy = h / vis_h
    M = np.array([[sx, 0.0, -x0 * sx], [0.0, sy, -y0 * sy]], dtype=np.float32)
    return cv2.warpAffine(bgr_hi, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def wrap_words(text, max_words):
    words = VT.strip_display_tags(text).split()
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or (re.search(r'[.,:;?!]$', w) and len(cur) >= max(3, max_words - 3)):
            chunks.append(cur)
            cur = []
    if cur:
        if chunks and len(cur) <= 2:
            chunks[-1] += cur
        else:
            chunks.append(cur)
    return chunks


def _parse_hex_rgb(hx, fallback):
    s = str(hx or '').strip().lstrip('#')
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def _apply_color_grade_bgr(bgr, grade):
    """Chỉnh nhẹ tương phản / bão hòa / độ ấm theo render_dna.grade (chỉ chạy 1 lần mỗi ảnh)."""
    if not isinstance(grade, dict):
        return bgr
    contrast = max(0.90, min(1.20, float(grade.get('contrast', 1.0) or 1.0)))
    sat = max(0.80, min(1.30, float(grade.get('saturation', 1.0) or 1.0)))
    warm = max(-0.15, min(0.15, float(grade.get('warmth', 0.0) or 0.0)))
    if abs(contrast - 1.0) <= 0.01 and abs(sat - 1.0) <= 0.01 and abs(warm) <= 0.01:
        return bgr
    out = bgr.astype(np.float32)
    out = (out - 127.5) * contrast + 127.5
    if abs(sat - 1.0) > 0.01:
        gray = (0.114 * out[:, :, 0] + 0.587 * out[:, :, 1] + 0.299 * out[:, :, 2])[:, :, None]
        out = gray + (out - gray) * sat
    if abs(warm) > 0.01:
        out[:, :, 2] *= (1.0 + warm)
        out[:, :, 0] *= (1.0 - warm)
    return np.clip(out, 0, 255).astype(np.uint8)


def render_sub_overlay(words, active_idx, w, h, sub_y_ratio=None, active_rgb=None):
    """Vẽ thanh phụ đề karaoke RGBA rõ nét ở 1/3 dưới khung hình."""
    portrait = h > w
    fs = 48 if portrait else 44
    f = font_load(fs, 'Bold')
    pad_x, pad_y = 28, 18
    max_line_w = int(w * (0.86 if portrait else 0.74))
    tmp = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
    space_w = tmp.textlength(' ', font=f)

    lines = [[]]
    line_w = 0.0
    for idx, word in enumerate(words):
        ww = tmp.textlength(word, font=f)
        add = ww + (space_w if lines[-1] else 0)
        if lines[-1] and line_w + add > max_line_w:
            lines.append([(idx, word, ww)])
            line_w = ww
        else:
            lines[-1].append((idx, word, ww))
            line_w += add

    line_h = int(fs * 1.38)
    box_w = int(max(sum(x[2] for x in ln) + space_w * max(0, len(ln) - 1) for ln in lines)) + pad_x * 2
    box_h = line_h * len(lines) + pad_y * 2
    box_w = min(w - 40, max(160, box_w))

    ov = Image.new('RGBA', (box_w, box_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle((0, 0, box_w - 1, box_h - 1), radius=24, fill=(14, 18, 24, 185))

    y = pad_y
    for ln in lines:
        lw = sum(x[2] for x in ln) + space_w * max(0, len(ln) - 1)
        x = (box_w - lw) / 2.0
        for idx, word, ww in ln:
            if idx == active_idx:
                hi = active_rgb if active_rgb else (255, 206, 48)
                d.rounded_rectangle((x - 8, y - 4, x + ww + 8, y + fs + 8), radius=10, fill=(hi[0], hi[1], hi[2], 240))
                d.text((x, y), word, font=f, fill=(20, 20, 24, 255))
            else:
                d.text((x + 2, y + 2), word, font=f, fill=(0, 0, 0, 170))
                d.text((x, y), word, font=f, fill=(255, 255, 255, 255))
            x += ww + space_w
        y += line_h

    arr = np.asarray(ov)
    bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    alpha = (arr[:, :, 3:4].astype(np.float32)) / 255.0
    x_pos = (w - box_w) // 2
    y_ratio = max(0.62, min(0.90, float(sub_y_ratio))) if sub_y_ratio is not None else (0.76 if portrait else 0.81)
    y_pos = int(h * y_ratio) - box_h // 2
    y_pos = max(20, min(h - box_h - 24, y_pos))
    return bgr, alpha, x_pos, y_pos


def render_sub_viral(words, accent, w, h, sub_y_ratio=None, active_rgb=None):
    """Phụ đề kiểu caloc.mp4: 1–3 chữ to đậm, viền đen dày, trắng nhấn vàng, không hộp nền."""
    portrait = h > w
    text = ' '.join(words).strip()
    if not text:
        return None
    fs = 82 if portrait else 74
    stroke_w = 12
    max_w = int(w * 0.88)
    tmp = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
    while fs > 54:
        f = font_load(fs, 'ExtraBold')
        if tmp.textbbox((0, 0), text, font=f, stroke_width=stroke_w)[2] <= max_w:
            break
        fs -= 4
    f = font_load(fs, 'ExtraBold')
    pad = stroke_w + 18
    bb = tmp.textbbox((0, 0), text, font=f, stroke_width=stroke_w)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw, bh = min(w - 16, tw + pad * 2), min(h // 3, th + pad * 2)
    ov = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    tx = (bw - tw) // 2 - bb[0]
    ty = (bh - th) // 2 - bb[1]
    hi = active_rgb if active_rgb else (255, 225, 53)
    fill = (hi[0], hi[1], hi[2], 255) if accent else (255, 255, 255, 255)
    d.text((tx + 4, ty + 7), text, font=f, fill=(0, 0, 0, 175), stroke_width=stroke_w, stroke_fill=(0, 0, 0, 175))
    d.text((tx, ty), text, font=f, fill=fill, stroke_width=stroke_w, stroke_fill=(12, 12, 14, 255))
    arr = np.asarray(ov)
    bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    alpha = (arr[:, :, 3:4].astype(np.float32)) / 255.0
    x_pos = (w - bw) // 2
    y_ratio = max(0.62, min(0.90, float(sub_y_ratio))) if sub_y_ratio is not None else (0.70 if portrait else 0.78)
    y_pos = int(h * y_ratio) - bh // 2
    y_pos = max(20, min(h - bh - 24, y_pos))
    return bgr, alpha, x_pos, y_pos


def render_stat_overlay(stat_text, w, h):
    """Số liệu nổi bật kiểu caloc.mp4 (VD: '82 cm', '100')."""
    stat_text = (stat_text or '').strip()
    if not stat_text:
        return None
    portrait = h > w
    pure_num = bool(re.fullmatch(r'[\d.,+%]+', stat_text))
    fs = (144 if len(stat_text) <= 4 else 108) if portrait else (132 if len(stat_text) <= 4 else 98)
    stroke_w = 14
    max_w = int(w * 0.84)
    tmp = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
    while fs > 60:
        f = font_load(fs, 'ExtraBold')
        if tmp.textbbox((0, 0), stat_text, font=f, stroke_width=stroke_w)[2] <= max_w:
            break
        fs -= 6
    f = font_load(fs, 'ExtraBold')
    pad = stroke_w + 20
    bb = tmp.textbbox((0, 0), stat_text, font=f, stroke_width=stroke_w)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    bw, bh = min(w - 16, tw + pad * 2), min(h // 2, th + pad * 2)
    ov = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    tx = (bw - tw) // 2 - bb[0]
    ty = (bh - th) // 2 - bb[1]
    fill = (255, 255, 255, 255) if pure_num else (255, 225, 53, 255)
    d.text((tx + 5, ty + 8), stat_text, font=f, fill=(0, 0, 0, 180), stroke_width=stroke_w, stroke_fill=(0, 0, 0, 180))
    d.text((tx, ty), stat_text, font=f, fill=fill, stroke_width=stroke_w, stroke_fill=(12, 12, 14, 255))
    arr = np.asarray(ov)
    bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    alpha = (arr[:, :, 3:4].astype(np.float32)) / 255.0
    x_pos = (w - bw) // 2
    y_pos = int(h * (0.20 if portrait else 0.18)) - bh // 2
    y_pos = max(20, min(h - bh - 24, y_pos))
    return bgr, alpha, x_pos, y_pos


def render_title_overlay(title, w, h):
    """Dải tiêu đề mở đầu tinh gọn (tự mờ dần sau 2.6 giây)."""
    if not title:
        return None
    portrait = h > w
    fs = 54 if portrait else 58
    f = font_load(fs, 'ExtraBold')
    max_w = int(w * (0.84 if portrait else 0.72))
    tmp = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
    words = title.strip().split()
    lines, cur = [], []
    for word in words:
        cand = ' '.join(cur + [word])
        if cur and tmp.textlength(cand, font=f) > max_w:
            lines.append(' '.join(cur))
            cur = [word]
        else:
            cur.append(word)
    if cur:
        lines.append(' '.join(cur))
    lines = lines[:3]

    line_h = int(fs * 1.32)
    pad_x, pad_y = 38, 26
    bw = int(max(tmp.textlength(ln, font=f) for ln in lines)) + pad_x * 2
    bh = line_h * len(lines) + pad_y * 2
    ov = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=26, fill=(10, 14, 20, 175))
    y = pad_y
    for ln in lines:
        lw = tmp.textlength(ln, font=f)
        x = (bw - lw) / 2.0
        d.text((x + 2, y + 3), ln, font=f, fill=(0, 0, 0, 180))
        d.text((x, y), ln, font=f, fill=(255, 255, 255, 255))
        y += line_h
    arr = np.asarray(ov)
    bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    alpha = (arr[:, :, 3:4].astype(np.float32)) / 255.0
    x_pos = (w - bw) // 2
    y_pos = int(h * (0.14 if portrait else 0.12))
    return bgr, alpha, x_pos, y_pos


def blend_overlay(frame_bgr, ov, opacity=1.0):
    if ov is None or opacity <= 0.01:
        return frame_bgr
    bgr, alpha, x, y = ov
    oh, ow = bgr.shape[:2]
    a = alpha * opacity
    roi = frame_bgr[y:y + oh, x:x + ow].astype(np.float32)
    frame_bgr[y:y + oh, x:x + ow] = np.clip(roi * (1.0 - a) + bgr * a, 0, 255).astype(np.uint8)
    return frame_bgr


def parse_stat_num(stat_text):
    """Tách tiền tố, số mục tiêu, số lẻ, dấu thập phân và hậu tố từ chuỗi SỐ: (VD: '82 cm', '3.5 tỷ', '100%')."""
    s = (stat_text or '').strip()
    m = re.match(r'^([^\d+-]*)([+-]?\d+(?:[.,]\d+)?)(.*)$', s)
    if not m:
        return None
    prefix, num_str, suffix = m.group(1), m.group(2), m.group(3)
    sep = ',' if ',' in num_str else '.'
    decimals = len(num_str.split(sep)[1]) if sep in num_str else 0
    try:
        target = float(num_str.replace(',', '.'))
    except ValueError:
        return None
    return prefix, target, decimals, sep, suffix, s


def format_stat_num(parsed, progress):
    """Đếm nhanh ease-out cubic từ 0 tới số mục tiêu; khi >= 1.0 trả về đúng chuỗi gốc."""
    if progress >= 1.0:
        return parsed[5]
    prefix, target, decimals, sep, suffix, _ = parsed
    p = max(0.0, min(1.0, float(progress)))
    e = 1.0 - (1.0 - p) ** 3
    val = target * e
    if decimals > 0:
        txt = f'{val:.{decimals}f}'
        if sep == ',':
            txt = txt.replace('.', ',')
    else:
        txt = str(int(round(val)))
    return f'{prefix}{txt}{suffix}'


def synth_whoosh(dur=0.28, sr=44100):
    """Tiếng whoosh nhẹ tự sinh khi chuyển cảnh."""
    n = int(dur * sr)
    rng = np.random.default_rng(42)
    noise = rng.standard_normal(n).astype(np.float32)
    k = np.ones(35, dtype=np.float32) / 35.0
    smooth = np.convolve(noise, k, mode='same')
    env = np.sin(np.pi * np.linspace(0.0, 1.0, n, dtype=np.float32)) ** 2
    sig = smooth * env
    peak = float(np.abs(sig).max()) or 1.0
    return sig / peak


def synth_pop(dur=0.11, sr=44100):
    """Tiếng pop gọn tự sinh khi bật con số nổi bật."""
    n = int(dur * sr)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    freq = np.where(t < 0.04, 520.0 + (980.0 - 520.0) * (t / 0.04), 980.0 - (980.0 - 440.0) * ((t - 0.04) / max(0.001, dur - 0.04)))
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    sig = np.sin(phase) * np.exp(-28.0 * t)
    peak = float(np.abs(sig).max()) or 1.0
    return sig.astype(np.float32) / peak


def overlay_sfx(buf, sfx, at_sec, gain, sr=44100):
    start = max(0, int(round(at_sec * sr)))
    if start >= len(buf):
        return
    end = min(len(buf), start + len(sfx))
    buf[start:end] += sfx[:end - start] * gain


BGM_EXTS = ('.m4a', '.mp3', '.aac', '.wav', '.ogg')


def find_bgm(nhac):
    """Tìm file nhạc nền theo key với nhiều định dạng (m4a, mp3, aac, wav, ogg)."""
    if not nhac or nhac == 'tat':
        return None
    nhac_dir = os.path.join(A, 'nhac')
    for ext in BGM_EXTS:
        cand = os.path.join(nhac_dir, nhac + ext)
        if os.path.exists(cand):
            return cand
    return None


def proportional_word_timings(words, dur):
    """Chia thời lượng câu đều theo độ dài chữ làm phương án dự phòng."""
    if not words:
        return []
    dur = max(0.05, float(dur))
    weights = [max(1, len(w)) for w in words]
    tot = float(sum(weights))
    out = []
    acc = 0.0
    for wlen in weights:
        s = dur * (acc / tot)
        acc += wlen
        e = dur * (acc / tot)
        out.append((s, e))
    return out


def align_words_to_script(orig_words, wh_words, dur):
    """Gán mốc thời gian từ faster-whisper về đúng từng từ gốc trong kịch bản (giữ nguyên chính tả gốc)."""
    n = len(orig_words)
    if n == 0:
        return []
    dur = max(0.05, float(dur))
    if not wh_words:
        return proportional_word_timings(orig_words, dur)

    orig_norm = [re.sub(r'[^\w]+', '', khong_dau(w)) for w in orig_words]
    wh_norm = [re.sub(r'[^\w]+', '', khong_dau(w[0])) for w in wh_words]
    mapped = [None] * n
    sm = difflib.SequenceMatcher(None, orig_norm, wh_norm, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for offset in range(i2 - i1):
                mapped[i1 + offset] = (float(wh_words[j1 + offset][1]), float(wh_words[j1 + offset][2]))
        elif tag == 'replace' and i2 > i1 and j2 > j1:
            t0 = float(wh_words[j1][1])
            t1 = max(t0, float(wh_words[j2 - 1][2]))
            seg_w = [max(1, len(w)) for w in orig_words[i1:i2]]
            tot = float(sum(seg_w))
            acc = 0.0
            for offset, wlen in enumerate(seg_w):
                s = t0 + (t1 - t0) * (acc / tot)
                acc += wlen
                e = t0 + (t1 - t0) * (acc / tot)
                mapped[i1 + offset] = (s, e)

    i = 0
    while i < n:
        if mapped[i] is not None:
            i += 1
            continue
        j = i
        while j < n and mapped[j] is None:
            j += 1
        t0 = mapped[i - 1][1] if i > 0 and mapped[i - 1] is not None else 0.0
        t1 = mapped[j][0] if j < n and mapped[j] is not None else dur
        if t1 < t0:
            t1 = t0
        seg_w = [max(1, len(w)) for w in orig_words[i:j]]
        tot = float(sum(seg_w))
        acc = 0.0
        for offset, wlen in enumerate(seg_w):
            s = t0 + (t1 - t0) * (acc / tot)
            acc += wlen
            e = t0 + (t1 - t0) * (acc / tot)
            mapped[i + offset] = (s, e)
        i = j

    out = []
    prev_s = 0.0
    for s, e in mapped:
        cs = max(prev_s, min(dur, float(s)))
        ce = max(cs, min(dur, float(e)))
        out.append((cs, ce))
        prev_s = cs
    return out


def align_clips_whisper(clips, scenes, sr=44100):
    """Căn chỉnh mốc thời gian từng từ bằng faster-whisper CPU; lỗi thì tự rơi về chia đều."""
    fallback = [proportional_word_timings(VT.strip_display_tags(sc['say']).split(), len(c) / sr) for c, sc in zip(clips, scenes)]
    try:
        from faster_whisper import WhisperModel
        model_name = os.environ.get('KP_WHISPER', 'base')
        model = WhisperModel(model_name, device='cpu', compute_type='int8')
    except Exception as e:
        log(f'Không dùng được faster-whisper ({e}), dùng chia đều theo độ dài chữ.')
        return fallback, 'proportional'

    pad_sec = 0.15
    pad_16k = np.zeros(int(round(pad_sec * 16000)), dtype=np.float32)
    timings = []
    for idx, (clip, sc) in enumerate(zip(clips, scenes)):
        orig_words = VT.strip_display_tags(sc['say']).split()
        dur = len(clip) / sr
        if not orig_words or len(clip) == 0:
            timings.append(proportional_word_timings(orig_words, dur))
            continue
        try:
            n16 = max(1, int(round(len(clip) * 16000.0 / sr)))
            xp = np.linspace(0.0, 1.0, len(clip), dtype=np.float32)
            x16 = np.linspace(0.0, 1.0, n16, dtype=np.float32)
            wav16 = np.interp(x16, xp, clip.astype(np.float32)).astype(np.float32)
            padded = np.concatenate([pad_16k, wav16, pad_16k])
            segs, _ = model.transcribe(padded, language='vi', beam_size=1, word_timestamps=True)
            wh_words = []
            for seg in segs:
                for w in (getattr(seg, 'words', None) or []):
                    wt = (w.word or '').strip()
                    if not wt:
                        continue
                    ws = max(0.0, min(dur, float(w.start) - pad_sec))
                    we = max(ws, min(dur, float(w.end) - pad_sec))
                    wh_words.append((wt, ws, we))
            timings.append(align_words_to_script(orig_words, wh_words, dur))
        except Exception as e:
            log(f'Whisper cảnh {idx + 1} lỗi ({e}), dùng chia đều cho cảnh này.')
            timings.append(proportional_word_timings(orig_words, dur))
    log(f'Đồng bộ phụ đề: faster-whisper ({model_name}) cho {len(timings)} cảnh.')
    return timings, 'whisper'


def mix_audio(clips, nhac, nhac_vol, work, sr=44100, scenes=None, want_foley=True, paper_foley=False, return_voice=False):
    """Ghép lời đọc + nhạc nền + hiệu ứng Foley (whoosh/pop hoặc giấy ASMR cho 3D xếp giấy)."""
    parts = [np.zeros(int(LEAD * sr), np.float32)]
    t = LEAD
    timeline = []
    for idx, c in enumerate(clips):
        dur = len(c) / sr
        min_dur = max(dur, 2.2)
        start = t
        parts.append(c)
        if min_dur > dur:
            parts.append(np.zeros(int((min_dur - dur) * sr), np.float32))
        end = start + min_dur
        timeline.append((idx, start, end, dur))
        t = end
        if idx < len(clips) - 1:
            parts.append(np.zeros(int(GAP * sr), np.float32))
            t += GAP
    parts.append(np.zeros(int(TAIL * sr), np.float32))
    total = t + TAIL
    voice_sig = np.concatenate(parts)

    bgm_path = find_bgm(nhac)

    if bgm_path and nhac_vol > 0:
        bgm_wav = os.path.join(work, 'bgm.wav')
        subprocess.run([FF, '-v', 'error', '-y', '-i', bgm_path, '-ac', '1', '-ar', str(sr), '-sample_fmt', 's16', bgm_wav], check=True)
        with wave.open(bgm_wav) as wv:
            bgm = np.frombuffer(wv.readframes(wv.getnframes()), np.int16).astype(np.float32) / 32768.0
        os.remove(bgm_wav)
        if len(bgm) > 0:
            reps = int(np.ceil(len(voice_sig) / len(bgm)))
            bgm = np.tile(bgm, reps)[:len(voice_sig)]
            fi = min(len(bgm), sr)
            fo = min(len(bgm), sr * 2)
            bgm[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)
            bgm[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)
            base_bgm = 0.045 if paper_foley else 0.14
            gain = base_bgm * (max(0.0, min(100.0, float(nhac_vol))) / 50.0)
            mix = voice_sig + bgm * gain
        else:
            mix = voice_sig
    else:
        mix = voice_sig

    if want_foley:
        if paper_foley:
            import papercraft3d as PC
            flip_sfx = PC.synth_paper_flip(sr=sr)
            pop_sfx = PC.synth_paper_pop(sr=sr)
            for idx, start, _end, _dur in timeline:
                if idx > 0:
                    overlay_sfx(mix, flip_sfx, max(0.0, start - GAP * 0.5 - 0.05), 0.028, sr=sr)
                overlay_sfx(mix, pop_sfx, start + (0.16 if idx == 0 else 0.08), 0.042, sr=sr)
        else:
            whoosh = synth_whoosh(sr=sr)
            pop = synth_pop(sr=sr)
            for idx, start, _end, _dur in timeline:
                if idx > 0:
                    overlay_sfx(mix, whoosh, start - GAP * 0.5 - 0.08, 0.16, sr=sr)
                if scenes and idx < len(scenes) and (scenes[idx].get('stat') or '').strip():
                    overlay_sfx(mix, pop, start + 0.04, 0.26, sr=sr)

    peak = float(np.abs(mix).max()) if len(mix) else 1.0
    if peak > 0.96:
        mix = mix * (0.96 / peak)

    qa_audio = SK.check_audio_mix(voice_sig, mix, clip_spans=[(st, en) for _, st, en, _ in timeline], sr=sr)
    wav_raw = os.path.join(work, 'audio_raw.wav')
    wav_out = os.path.join(work, 'audio.wav')
    pcm = (np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(wav_raw, 'wb') as wv:
        wv.setnchannels(1)
        wv.setsampwidth(2)
        wv.setframerate(sr)
        wv.writeframes(pcm.tobytes())
    SK.master_wav(wav_raw, wav_out, FF)
    if return_voice:
        return wav_out, timeline, len(mix) / sr, qa_audio, voice_sig
    return wav_out, timeline, len(mix) / sr, qa_audio


def make_cover(pil_img, title, out_path, w, h):
    """Ảnh bìa tràn khung với nền tối nhẹ ở đáy và tiêu đề rõ nét."""
    im = fit_cover(pil_img, w, h).convert('RGBA')
    portrait = h > w
    g = np.zeros((h, w, 4), np.uint8)
    g[:, :, :3] = (10, 16, 22)
    y_start = int(h * 0.48)
    al = np.zeros(h, np.float32)
    al[y_start:] = np.linspace(0.0, 0.84, h - y_start)
    g[:, :, 3] = (al[:, None] * 255).astype(np.uint8)
    im.alpha_composite(Image.fromarray(g))

    if title:
        d = ImageDraw.Draw(im)
        fs = 82 if portrait else 86
        f = font_load(fs, 'ExtraBold')
        max_w = int(w * 0.86)
        words = title.strip().split()
        lines, cur = [], []
        for word in words:
            cand = ' '.join(cur + [word])
            if cur and d.textlength(cand, font=f) > max_w:
                lines.append(' '.join(cur))
                cur = [word]
            else:
                cur.append(word)
        if cur:
            lines.append(' '.join(cur))
        lines = lines[:4]
        lh = int(fs * 1.24)
        total_h = lh * len(lines)
        y = int(h * (0.72 if portrait else 0.76)) - total_h // 2
        for li, ln in enumerate(lines):
            lw = d.textlength(ln, font=f)
            x = (w - lw) / 2.0
            col = (255, 210, 58, 255) if li % 2 == 1 else (255, 255, 255, 255)
            d.text((x + 4, y + 6), ln, font=f, fill=(0, 0, 0, 200), stroke_width=8, stroke_fill=(0, 0, 0, 200))
            d.text((x, y), ln, font=f, fill=col, stroke_width=8, stroke_fill=(12, 12, 16, 255))
            y += lh

    im.convert('RGB').save(out_path, quality=92)


def fit_cover_array(arr, tw, th):
    """Cắt giữa & phóng đúng (tw, th) cho mảng 2D float32 (bản đồ độ sâu) khớp hình học fit_cover."""
    ih, iw = arr.shape[:2]
    scale = max(tw / iw, th / ih)
    nw, nh = max(tw, int(round(iw * scale))), max(th, int(round(ih * scale)))
    resized = cv2.resize(arr.astype(np.float32), (nw, nh), interpolation=cv2.INTER_LINEAR)
    x0 = (nw - tw) // 2
    y0 = (nh - th) // 2
    return resized[y0:y0 + th, x0:x0 + tw]


def compute_depth_maps(raw_imgs):
    """Ước lượng bản đồ độ sâu 2.5D trên CPU bằng Depth-Anything-V2-Small; lỗi thì tự rơi về Ken Burns 2D."""
    try:
        import torch
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation
    except Exception as e:
        log(f'Không có torch/transformers cho Depth 2.5D ({e}), dùng Ken Burns 2D.')
        return None

    candidates = [
        os.environ.get('KP_DEPTH_MODEL', 'depth-anything/Depth-Anything-V2-Small-hf'),
        'LiheYoung/depth-anything-small-hf',
    ]
    processor, model, used_name = None, None, ''
    for name in candidates:
        if not name:
            continue
        try:
            processor = AutoImageProcessor.from_pretrained(name)
            model = AutoModelForDepthEstimation.from_pretrained(name)
            model.eval()
            used_name = name
            break
        except Exception as e:
            log(f'Không tải được model độ sâu {name}: {e}')

    if model is None or processor is None:
        log('Không khởi tạo được model độ sâu 2.5D, dùng Ken Burns 2D.')
        return None

    depths = []
    try:
        with torch.no_grad():
            for idx, im in enumerate(raw_imgs):
                rgb = im.convert('RGB')
                inputs = processor(images=rgb, return_tensors='pt')
                outputs = model(**inputs)
                pred = outputs.predicted_depth
                pred = torch.nn.functional.interpolate(
                    pred.unsqueeze(1),
                    size=(rgb.height, rgb.width),
                    mode='bicubic',
                    align_corners=False,
                ).squeeze().cpu().numpy().astype(np.float32)
                dmin, dmax = float(pred.min()), float(pred.max())
                if dmax - dmin < 1e-6:
                    norm = np.full((rgb.height, rgb.width), 0.5, dtype=np.float32)
                else:
                    norm = (pred - dmin) / (dmax - dmin)
                depths.append(norm)
        log(f'Đã tạo bản đồ độ sâu 2.5D ({used_name}) cho {len(depths)} ảnh.')
        return depths
    except Exception as e:
        log(f'Lỗi suy luận độ sâu 2.5D ({e}), dùng Ken Burns 2D.')
        return None


def depth_parallax_frame(bgr_hi, depth_hi, base_x, base_y, w, h, progress, mode):
    """Tạo hiệu ứng máy quay 2.5D Depth Parallax tách tiền cảnh khỏi hậu cảnh bằng cv2.remap."""
    hi_h, hi_w = bgr_hi.shape[:2]
    t = max(0.0, min(1.0, float(progress)))
    e = t * t * (3.0 - 2.0 * t)
    m = mode % 4
    if m == 0:
        # Tiến vào kèm cung ngang nhẹ
        zoom = 1.04 + 0.08 * e
        ox = -0.015 + 0.030 * e
        oy = -0.008 * np.sin(np.pi * e)
        dx = 0.026 * (e - 0.5)
        dy = -0.008 * np.sin(np.pi * e)
    elif m == 1:
        # Lượn vòng cung quỹ đạo mượt
        ang = np.pi * e
        zoom = 1.08 + 0.03 * np.sin(ang)
        ox = 0.020 * np.cos(ang)
        oy = 0.010 * np.sin(ang)
        dx = 0.028 * np.cos(ang)
        dy = 0.010 * np.sin(ang)
    elif m == 2:
        # Lia trái -> phải có chiều sâu
        zoom = 1.07
        ox = -0.028 + 0.056 * e
        oy = 0.0
        dx = -0.024 + 0.048 * e
        dy = 0.0
    else:
        # Lia phải -> trái kèm hạ nhẹ
        zoom = 1.07 + 0.03 * (1.0 - e)
        ox = 0.028 - 0.056 * e
        oy = 0.006 * np.sin(np.pi * e)
        dx = 0.024 - 0.048 * e
        dy = 0.006 * np.sin(np.pi * e)

    u = (base_x / zoom) + 0.5 + ox
    v = (base_y / zoom) + 0.5 + oy
    sx0 = np.clip(u * (hi_w - 1.0), 0.0, hi_w - 1.0).astype(np.float32)
    sy0 = np.clip(v * (hi_h - 1.0), 0.0, hi_h - 1.0).astype(np.float32)
    d_val = cv2.remap(depth_hi, sx0, sy0, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    d_rel = d_val - 0.5
    map_x = np.clip((u + d_rel * dx) * (hi_w - 1.0), 0.0, hi_w - 1.0).astype(np.float32)
    map_y = np.clip((v + d_rel * dy) * (hi_h - 1.0), 0.0, hi_h - 1.0).astype(np.float32)
    return cv2.remap(bgr_hi, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def render_variant(raw_imgs, scenes, timeline, total_sec, wav_path, title, want_subs, out_mp4, out_cover, w, h, sub_style='viral', word_timings=None, depth_maps=None, render_dna=None):
    """Dựng 1 bản video (dọc hoặc ngang) từ danh sách ảnh cảnh + timeline + audio."""
    dna = render_dna if isinstance(render_dna, dict) else {}
    dna_sub_y = dna.get('sub_y_ratio')
    dna_active_rgb = _parse_hex_rgb(dna.get('sub_active_color'), None) if dna.get('sub_active_color') else None
    dna_grade = dna.get('grade')
    use_25d = bool(depth_maps) and len(depth_maps) == len(raw_imgs)
    log(f'Dựng bản {w}x{h} ({total_sec:.1f}s, {len(scenes)} cảnh, phụ đề={sub_style}, dna={bool(dna)}, chuyển động={"2.5D" if use_25d else "KenBurns"})...')
    hi_w, hi_h = int(round(w * 1.14)), int(round(h * 1.14))
    bgr_imgs = []
    for im in raw_imgs:
        rgb = np.asarray(fit_cover(im, hi_w, hi_h))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        if dna_grade:
            bgr = _apply_color_grade_bgr(bgr, dna_grade)
        bgr_imgs.append(bgr)

    depth_hi_list = None
    base_x = base_y = None
    if use_25d:
        depth_hi_list = []
        for dm in depth_maps:
            dh = fit_cover_array(dm, hi_w, hi_h)
            dh = cv2.GaussianBlur(dh, (0, 0), sigmaX=max(2.0, hi_w / 180.0))
            depth_hi_list.append(dh)
        base_x, base_y = np.meshgrid(
            np.linspace(-0.5, 0.5, w, dtype=np.float32),
            np.linspace(-0.5, 0.5, h, dtype=np.float32),
        )

    make_cover(raw_imgs[0], title, out_cover, w, h)

    max_w_chunk = 3 if sub_style == 'viral' else (7 if h > w else 10)
    scene_chunks = [wrap_words(sc['say'], max_w_chunk) for sc in scenes]
    scene_words = [VT.strip_display_tags(sc['say']).split() for sc in scenes]
    sub_cache = {}
    stat_parsed = {i: parse_stat_num(sc.get('stat', '')) for i, sc in enumerate(scenes) if sc.get('stat')}
    stat_static = {i: render_stat_overlay(sc.get('stat', ''), w, h) for i, sc in enumerate(scenes) if sc.get('stat') and not stat_parsed.get(i)}
    stat_cache = {}
    title_ov = render_title_overlay(title, w, h)

    n = len(timeline)
    spans = []
    for i, (idx, st, en, say_dur) in enumerate(timeline):
        v_start = 0.0 if i == 0 else st - GAP * 0.5
        v_end = total_sec if i == n - 1 else en + GAP * 0.5
        spans.append((idx, v_start, v_end, st, st + say_dur))

    cmd = [
        FF, '-y', '-v', 'error',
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

    try:
        for fi in range(total_frames):
            t = fi / FPS
            while cur_i + 1 < n and t >= spans[cur_i][2]:
                cur_i += 1
            idx, v_start, v_end, say_st, say_en = spans[cur_i]
            dur_v = max(0.1, v_end - v_start)
            p = (t - v_start) / dur_v
            if use_25d:
                frame = depth_parallax_frame(bgr_imgs[idx], depth_hi_list[idx], base_x, base_y, w, h, p, idx)
            else:
                frame = ken_burns_frame(bgr_imgs[idx], w, h, p, idx)

            if cur_i + 1 < n:
                rem = v_end - t
                if 0.0 < rem < XFADE:
                    n_idx, n_st, n_en, _, _ = spans[cur_i + 1]
                    np_prog = max(0.0, (t - (v_end - XFADE)) / max(0.1, (n_en - n_st)))
                    if use_25d:
                        nxt = depth_parallax_frame(bgr_imgs[n_idx], depth_hi_list[n_idx], base_x, base_y, w, h, np_prog, n_idx)
                    else:
                        nxt = ken_burns_frame(bgr_imgs[n_idx], w, h, np_prog, n_idx)
                    alpha = 1.0 - (rem / XFADE)
                    frame = cv2.addWeighted(frame, 1.0 - alpha, nxt, alpha, 0.0)

            if title_ov is not None and t < 2.8:
                op = min(1.0, t / 0.35) if t < 0.35 else (max(0.0, (2.8 - t) / 0.5) if t > 2.3 else 1.0)
                blend_overlay(frame, title_ov, op)

            if idx in stat_parsed or idx in stat_static:
                st_in = t - v_start
                st_rem = v_end - t
                sop = min(1.0, st_in / 0.20) if st_in < 0.20 else (max(0.0, st_rem / 0.30) if st_rem < 0.30 else 1.0)
                parsed = stat_parsed.get(idx)
                if parsed is not None:
                    step = 14 if st_in >= 0.85 else min(14, int((st_in / 0.85) * 14))
                    skey = (idx, step)
                    if skey not in stat_cache:
                        stat_cache[skey] = render_stat_overlay(format_stat_num(parsed, step / 14.0), w, h)
                    blend_overlay(frame, stat_cache[skey], sop)
                elif stat_static.get(idx) is not None:
                    blend_overlay(frame, stat_static[idx], sop)

            if want_subs and say_st - 0.05 <= t <= say_en + 0.15:
                if sub_style == 'pop':
                    words = scene_words[idx]
                    wt = word_timings[idx] if (word_timings and idx < len(word_timings)) else None
                    pick = SK.select_pop_word_state(words, wt, max(0.0, t - say_st), max(0.1, say_en - say_st))
                    if pick is not None:
                        wi, w_sc = pick
                        ckey = ('pop', idx, wi, w_sc)
                        if ckey not in sub_cache:
                            accent = bool(re.search(r'[?!\d]', words[wi]) or (wi % 5 == 4))
                            sub_cache[ckey] = SK.render_pop_word_overlay(words[wi], accent, w_sc, w, h, font_loader=font_load)
                        blend_overlay(frame, sub_cache[ckey], 1.0)
                else:
                    chunks = scene_chunks[idx]
                    if chunks:
                        all_words = sum(len(c) for c in chunks)
                        wt = word_timings[idx] if (word_timings and idx < len(word_timings)) else None
                        if wt and len(wt) == all_words:
                            rel_t = max(0.0, t - say_st)
                            w_pos = 0
                            for j, (ws, _we) in enumerate(wt):
                                if ws <= rel_t:
                                    w_pos = j
                                else:
                                    break
                        else:
                            rel = max(0.0, min(0.999, (t - say_st) / max(0.1, say_en - say_st)))
                            w_pos = int(rel * all_words)
                        acc = 0
                        ci, ai = 0, 0
                        for k, ch in enumerate(chunks):
                            if w_pos < acc + len(ch):
                                ci, ai = k, w_pos - acc
                                break
                            acc += len(ch)
                        if sub_style == 'viral':
                            ckey = (idx, ci)
                            if ckey not in sub_cache:
                                joined = ' '.join(chunks[ci])
                                accent = bool(re.search(r'[?!\d]', joined) or (len(chunks) > 1 and ci == len(chunks) - 1))
                                sub_cache[ckey] = render_sub_viral(chunks[ci], accent, w, h, sub_y_ratio=dna_sub_y, active_rgb=dna_active_rgb)
                        else:
                            ckey = (idx, ci, ai)
                            if ckey not in sub_cache:
                                sub_cache[ckey] = render_sub_overlay(chunks[ci], ai, w, h, sub_y_ratio=dna_sub_y, active_rgb=dna_active_rgb)
                        blend_overlay(frame, sub_cache[ckey], 1.0)

            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi xuất video {w}x{h} (exit {ret}).')


def _is_papercraft_mode(parsed_d):
    mode_norm = khong_dau(parsed_d.get('mode') or '').strip()
    if any(k in mode_norm for k in ('xep giay', 'xep_giay', 'pop up', 'popup', 'papercraft', 'cat giay 3d')):
        return True
    return any(bool((sc.get('subject') or '').strip()) for sc in (parsed_d.get('scenes') or []))


def run(job, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    d = parse_script(job.get('script', ''))
    scenes = d['scenes']
    if not scenes:
        raise RuntimeError('Kịch bản trống hoặc chưa có câu kể nào.')

    dna = job.get('render_dna') if isinstance(job.get('render_dna'), dict) else {}
    style_override = str(job.get('style_override') or '').strip()
    title = d['title'] or 'Khám phá'
    style = (d['style'] or job.get('style') or style_override or '').strip()
    tts_rate = str(dna.get('tts_rate') or '+0%')
    khung = job.get('khung') or d.get('khung') or 'doc'
    if khung not in ('doc', 'ngang', 'ca_hai'):
        khung = 'doc'
    voice = job.get('voice') or d.get('voice') or 'auto:nam'
    nhac = job.get('nhac') if 'nhac' in job else (d.get('nhac') or 'nhe_nhang')
    nhac_vol = job.get('nhac_vol', 45)
    want_subs = job.get('subs', True)
    want_foley = job.get('foley', True)
    want_depth = job.get('depth_25d', True)
    want_tighten = job.get('tighten', True)
    want_papercraft = bool(job.get('papercraft_3d')) or _is_papercraft_mode(d)
    raw_ss = (job.get('sub_style') or d.get('sub_style') or 'viral').strip().lower()
    sub_style = raw_ss if raw_ss in ('pop', 'viral', 'pill') else 'viral'

    log(f'Khám phá: "{title}" | {len(scenes)} cảnh | khung={khung} | giọng={voice} | phụ đề={sub_style} | tighten={want_tighten} | foley={want_foley} | depth25d={want_depth} | papercraft3d={want_papercraft}')

    with tempfile.TemporaryDirectory() as work:
        say_txt = [LV.clean_say(sc['say']) for sc in scenes]
        wavs = LV.tts_all(say_txt, voice, work, rate=tts_rate)
        used_voice = LV.USED_VOICE[0] or voice
        clips = [LV.trim(LV.read_wav(w)) for w in wavs]
        if want_tighten:
            clips = [SK.tighten_clip(c, sr=44100) for c in clips]
        clips = SK.level_clips(clips, sr=44100)
        wav_path, timeline, total_sec, qa_audio, voice_sig = mix_audio(
            clips, nhac, nhac_vol, work, scenes=scenes, want_foley=want_foley,
            paper_foley=want_papercraft, return_voice=True,
        )
        if want_subs:
            word_timings, sub_sync = align_clips_whisper(clips, scenes)
        else:
            word_timings, sub_sync = None, 'off'

        raw_imgs = []
        subj_raw_imgs = [None] * len(scenes)
        muse_ok, muse_fail = 0, 0
        fb_w, fb_h = (1080, 1920) if khung == 'doc' else ((1920, 1080) if khung == 'ngang' else (1080, 1080))
        can_muse = MUSE.available()
        if not can_muse:
            log('Cảnh báo: chưa cấu hình MUSE_URL / MUSE_KEY, dùng ảnh nền dự phòng.')
        paper_style = style if ('paper' in style.lower()) else ((style + ', ' if style else '') + '3D layered paper-cut craft diorama illustration, tactile craft paper texture, soft studio shadows, no text, no numbers, no watermark')
        iso_style = 'isolated single 3D layered craft paper cutout figure centered cleanly on a pure solid flat white #ffffff background, crisp die-cut silhouette, no scenery, no shadows on background, no floor, no text, no numbers, no watermark'
        for i, sc in enumerate(scenes):
            use_style = paper_style if want_papercraft else style
            scene_prompt = sc['scene']
            if want_papercraft and sc.get('subject'):
                scene_prompt = f"{scene_prompt}, empty background stage with no main foreground hero creature or object, open space in center"
            if can_muse:
                try:
                    im = MUSE.call_muse_scene(scene_prompt, style=use_style, aspect=khung, timeout=120)
                    raw_imgs.append(im)
                    muse_ok += 1
                    log(f'Muse nền {i + 1}/{len(scenes)}: OK ({im.size[0]}x{im.size[1]})')
                except Exception as e:
                    muse_fail += 1
                    log(f'Muse nền {i + 1}/{len(scenes)} lỗi ({e}), dùng nền dự phòng.')
                    raw_imgs.append(fallback_image(i, fb_w, fb_h))
                if want_papercraft and sc.get('subject'):
                    try:
                        sim = MUSE.call_muse_scene(sc['subject'], style=iso_style, aspect=khung, timeout=120)
                        subj_raw_imgs[i] = sim
                        muse_ok += 1
                        log(f'Muse chủ thể {i + 1}/{len(scenes)}: OK ({sim.size[0]}x{sim.size[1]})')
                    except Exception as e:
                        muse_fail += 1
                        log(f'Muse chủ thể {i + 1}/{len(scenes)} lỗi ({e}), tự tách từ nền.')
            else:
                raw_imgs.append(fallback_image(i, fb_w, fb_h))

        if can_muse and muse_ok == 0:
            raise RuntimeError('Không gọi được API Muse cho cảnh nào. Kiểm tra lại MUSE_URL / MUSE_KEY hoặc trạng thái server Muse.')

        webgl_used = False
        base = slug(title)
        file_doc, file_ngang = '', ''
        if want_papercraft:
            import papercraft3d as PC
            depth_maps = compute_depth_maps(raw_imgs) if any(x is None for x in subj_raw_imgs) else None
            scene_assets = []
            for i, sc in enumerate(scenes):
                sc['motion_resolved'] = PC.infer_paper_motion(sc.get('motion', ''), sc.get('subject', ''), sc.get('scene', ''))
                if subj_raw_imgs[i] is not None:
                    cut = PC.extract_white_bg_cutout(subj_raw_imgs[i], border_px=10)
                    if cut is not None:
                        scene_assets.append((raw_imgs[i], cut, 1.0))
                        continue
                dm = depth_maps[i] if (depth_maps and i < len(depth_maps)) else None
                scene_assets.append(PC.extract_auto_cutout_and_inpaint(raw_imgs[i], depth_map=dm, border_px=8))
            motion_mode = 'papercraft_3d'
            if khung in ('doc', 'ca_hai'):
                file_doc = base + '.mp4'
                meta = PC.render_papercraft_variant(
                    scene_assets, scenes, timeline, total_sec, wav_path, title, want_subs,
                    os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'),
                    1080, 1920, sub_style=sub_style, word_timings=word_timings,
                    voice_sig=voice_sig, work_dir=work, ff_exe=FF, gap=GAP,
                    cover_maker=make_cover, parse_stat_fn=parse_stat_num, format_stat_fn=format_stat_num,
                    wrap_words_fn=wrap_words, pop_state_fn=SK.select_pop_word_state, strip_tags_fn=VT.strip_display_tags,
                )
                webgl_used = bool(meta.get('webgl'))
            if khung in ('ngang', 'ca_hai'):
                file_ngang = base + '_ngang_16x9.mp4'
                meta = PC.render_papercraft_variant(
                    scene_assets, scenes, timeline, total_sec, wav_path, title, want_subs,
                    os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'),
                    1920, 1080, sub_style=sub_style, word_timings=word_timings,
                    voice_sig=voice_sig, work_dir=work, ff_exe=FF, gap=GAP,
                    cover_maker=make_cover, parse_stat_fn=parse_stat_num, format_stat_fn=format_stat_num,
                    wrap_words_fn=wrap_words, pop_state_fn=SK.select_pop_word_state, strip_tags_fn=VT.strip_display_tags,
                )
                webgl_used = webgl_used or bool(meta.get('webgl'))
        else:
            depth_maps = compute_depth_maps(raw_imgs) if (want_depth and muse_ok > 0) else None
            motion_mode = 'depth_25d' if depth_maps else 'ken_burns'
            if khung in ('doc', 'ca_hai'):
                file_doc = base + '.mp4'
                render_variant(
                    raw_imgs, scenes, timeline, total_sec, wav_path, title, want_subs,
                    os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'),
                    1080, 1920, sub_style=sub_style, word_timings=word_timings, depth_maps=depth_maps, render_dna=dna,
                )
            if khung in ('ngang', 'ca_hai'):
                file_ngang = base + '_ngang_16x9.mp4'
                render_variant(
                    raw_imgs, scenes, timeline, total_sec, wav_path, title, want_subs,
                    os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'),
                    1920, 1080, sub_style=sub_style, word_timings=word_timings, depth_maps=depth_maps, render_dna=dna,
                )

        primary = os.path.join(out_dir, file_doc or file_ngang)
        sheet_path = os.path.join(out_dir, 'contact_sheet.jpg')
        has_sheet = SK.make_contact_sheet_from_mp4(primary, sheet_path)
        qa_m = SK.qa_motion_mp4(primary)
        if not qa_audio.get('pass', True):
            qa_m['warnings'] = list(qa_m.get('warnings') or []) + list(qa_audio.get('warnings') or [])
            qa_m['pass'] = False
        dang_kenh = SK.write_publish_pack(os.path.join(out_dir, 'dang_kenh.txt'), title, job.get('script', ''), mode='kham_pha', seconds=total_sec)

        info = {
            'ok': True,
            'id': job.get('id', ''),
            'title': title,
            'file': file_doc,
            'file_ngang': file_ngang,
            'khung': khung,
            'sub_style': sub_style,
            'sub_sync': sub_sync,
            'used_dna': bool(dna),
            'motion': motion_mode,
            'webgl': webgl_used,
            'tighten': bool(want_tighten),
            'seconds': round(total_sec, 1),
            'scenes': len(scenes),
            'muse_ok': muse_ok,
            'muse_fail': muse_fail,
            'foley': bool(want_foley),
            'has_sheet': bool(has_sheet),
            'has_kenh': True,
            'qa': qa_m,
            'qa_audio': qa_audio,
            'dang_kenh': dang_kenh,
            'voice': used_voice,
            'script': job.get('script', ''),
        }
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        log('HOÀN TẤT:', file_doc or '-', '|', file_ngang or '-', f'| {total_sec:.1f}s')


def main():
    if len(sys.argv) < 3:
        print('Cách dùng: python engine/kham_pha.py job.json out_dir')
        sys.exit(2)
    job = json.load(open(sys.argv[1], encoding='utf-8'))
    out_dir = sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    try:
        run(job, out_dir)
    except Exception as e:
        log('LỖI:', e)
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump({'ok': False, 'error': str(e)}, f, ensure_ascii=False)
        sys.exit(1)


if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
