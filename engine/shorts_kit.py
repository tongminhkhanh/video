# -*- coding: utf-8 -*-
"""Tiện ích dùng chung cho video ngắn (Shorts/TikTok):
1) Siết khoảng lặng giọng đọc (-58 dB, giữ đệm 90 ms) & master -14 LUFS
2) Phụ đề pop từng từ (88% -> 100% trong 70 ms, chống chớp tắt)
3) Ảnh lưới contact_sheet.jpg & kiểm toán chuyển động qa_motion_mp4
4) Ảnh bìa thumbnail kiểu viral & gói văn bản đăng kênh dang_kenh.txt
"""
import json
import os
import re
import shutil
import subprocess
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_PATH = os.path.join(HERE, 'assets', 'fonts', 'Montserrat.ttf')
BRAND_KIT_PATH = os.path.join(HERE, 'brand_kit.json')

DEFAULT_BRAND_KIT = {
    'name': 'THITONG.IO.VN',
    'tagline': 'Cổng Luyện Thi Tiểu Học Miễn Phí',
    'primary': '#f59e0b',
    'accent': '#1d4ed8',
    'cta': 'Luyện miễn phí tại thitong.io.vn',
    'handle': '@thitong.io.vn',
}


def load_brand_kit():
    """Đọc Brand Kit dùng chung từ engine/brand_kit.json (thiếu thì dùng mặc định)."""
    bk = dict(DEFAULT_BRAND_KIT)
    try:
        if os.path.exists(BRAND_KIT_PATH):
            data = json.load(open(BRAND_KIT_PATH, encoding='utf-8'))
            if isinstance(data, dict):
                for k in DEFAULT_BRAND_KIT:
                    val = str(data.get(k) or '').strip()
                    if val:
                        bk[k] = val
    except Exception:
        pass
    return bk


def _khong_dau(s):
    s = (s or '').replace('đ', 'd').replace('Đ', 'D')
    s = unicodedata.normalize('NFKD', s)
    return ''.join(ch for ch in s if not unicodedata.combining(ch)).lower()


def _default_font(size, weight='ExtraBold'):
    try:
        f = ImageFont.truetype(FONT_PATH, size)
        try:
            f.set_variation_by_name(weight)
        except Exception:
            pass
        return f
    except Exception:
        return ImageFont.load_default()


# =========================================================== 1) Âm thanh Shorts
def tighten_clip(sig, sr=44100, thr_db=-58.0, guard_sec=0.09, keep_sec=0.12):
    """Chỉ rút ngắn khoảng lặng thật (< -58 dB) giữa các từ, giữ đệm bảo vệ 90 ms hai đầu chữ.
    Không dùng atempo nên không bao giờ mất đuôi từ hoặc méo giọng."""
    arr = np.asarray(sig, dtype=np.float32)
    win = max(1, int(round(0.01 * sr)))
    if arr.ndim != 1 or len(arr) < win * 4:
        return arr

    frames = len(arr) // win
    trimmed = arr[:frames * win].reshape(frames, win)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-12)
    loud = (20.0 * np.log10(rms + 1e-12)) > float(thr_db)
    if not np.any(loud):
        return arr

    g = max(0, int(round(guard_sec / 0.01)))
    if g > 0:
        keep_mask = np.convolve(loud.astype(np.int32), np.ones(2 * g + 1, dtype=np.int32), mode='same') > 0
    else:
        keep_mask = loud

    out = []
    i = 0
    keep_samples = max(0, int(round(keep_sec * sr)))
    while i < frames:
        j = i
        state = bool(keep_mask[i])
        while j < frames and bool(keep_mask[j]) == state:
            j += 1
        seg = arr[i * win:j * win]
        if (not state) and i > 0 and j < frames and len(seg) > keep_samples:
            h = keep_samples // 2
            tail = keep_samples - h
            seg = np.concatenate([seg[:h], seg[len(seg) - tail:]]) if tail > 0 else seg[:h]
        out.append(seg)
        i = j

    rem = arr[frames * win:]
    if len(rem):
        out.append(rem)
    return np.concatenate(out).astype(np.float32) if out else arr


def master_wav(in_wav, out_wav, ff_exe='ffmpeg'):
    """Nén nhẹ giọng 3:1 + chuẩn hóa âm lượng -14 LUFS chuẩn TikTok / YouTube Shorts."""
    af = 'acompressor=threshold=-20dB:ratio=3:attack=10:release=120,loudnorm=I=-14:TP=-2:LRA=9'
    try:
        r = subprocess.run(
            [ff_exe, '-y', '-v', 'error', '-i', in_wav, '-af', af, '-ac', '1', '-ar', '44100', '-sample_fmt', 's16', out_wav],
            capture_output=True, text=True, timeout=180,
        )
        if r.returncode == 0 and os.path.exists(out_wav) and os.path.getsize(out_wav) > 44:
            return True
    except Exception:
        pass
    try:
        if os.path.abspath(in_wav) != os.path.abspath(out_wav):
            shutil.copyfile(in_wav, out_wav)
    except Exception:
        pass
    return False


def _active_speech_db(sig, sr=44100):
    arr = np.asarray(sig, dtype=np.float32)
    win = max(1, int(round(0.4 * sr)))
    hop = max(1, int(round(0.1 * sr)))
    if len(arr) < win:
        rms = float(np.sqrt(np.mean(arr * arr) + 1e-12))
        return float(20.0 * np.log10(rms + 1e-12))
    rms_list = [float(np.sqrt(np.mean(arr[i:i + win] ** 2) + 1e-12)) for i in range(0, len(arr) - win + 1, hop)]
    db = 20.0 * np.log10(np.asarray(rms_list, dtype=np.float32) + 1e-12)
    act = db[db > db.max() - 20.0]
    if len(act) == 0:
        return -120.0
    return float(10.0 * np.log10(np.mean(10.0 ** (act / 10.0)) + 1e-12))


def level_clips(clips, sr=44100, target_db=-24.5, peak_cap_db=-1.5):
    """Cân bằng âm lượng nói thực tế (400 ms) giữa các câu/nhân vật, hạn chế câu to câu nhỏ."""
    out = []
    for c in clips:
        arr = np.asarray(c, dtype=np.float32)
        if arr.ndim != 1 or len(arr) == 0:
            out.append(arr)
            continue
        peak = float(np.abs(arr).max())
        if peak < 1e-4:
            out.append(arr)
            continue
        cur_db = _active_speech_db(arr, sr=sr)
        if cur_db <= -80.0:
            out.append(arr)
            continue
        gain_db = float(target_db) - cur_db
        peak_db = 20.0 * np.log10(peak + 1e-12)
        if peak_db + gain_db > float(peak_cap_db):
            gain_db = float(peak_cap_db) - peak_db
        gain_db = max(-18.0, min(18.0, gain_db))
        scale = 10.0 ** (gain_db / 20.0)
        out.append((arr * scale).astype(np.float32))
    return out


def check_audio_mix(voice_sig, mix_sig, clip_spans=None, sr=44100):
    """Kiểm toán 4 luật trộn âm (chuyển thể từ lubomier/explainer-video-skill):
    A) Các đoạn nói không lệch quá ±3.5 dB quanh trung vị
    B) Nhạc + SFX (mix - voice) dưới L - 3 dB
    C) Không có SFX tăng đột biến > 10 dB trong 100 ms lên trên L - 4 dB
    D) Sample peak < -0.5 dBFS
    """
    v = np.asarray(voice_sig, dtype=np.float32)
    m = np.asarray(mix_sig, dtype=np.float32)
    n = min(len(v), len(m))
    if n < int(0.5 * sr):
        return {'pass': True, 'speech_db': -120.0, 'peak_db': -120.0, 'max_res_rel_db': -120.0, 'warnings': []}
    v, m = v[:n], m[:n]

    win = int(round(0.4 * sr))
    hop = int(round(0.1 * sr))
    idxs = range(0, n - win + 1, hop)

    def _win_db(sig, a, b):
        seg = sig[max(0, a):max(0, b)]
        return float(20.0 * np.log10(np.sqrt(np.mean(seg * seg) + 1e-12))) if len(seg) else -120.0

    vl = np.asarray([_win_db(v, i, i + win) for i in idxs], dtype=np.float32)
    act = vl[vl > vl.max() - 20.0]
    if len(act) == 0 or float(vl.max()) < -70.0:
        return {'pass': True, 'speech_db': -120.0, 'peak_db': float(20.0 * np.log10(np.abs(m).max() + 1e-12)), 'max_res_rel_db': -120.0, 'warnings': []}
    L = float(np.median(act))

    warnings = []
    if clip_spans:
        beat_lvs = []
        for idx_b, (st, en) in enumerate(clip_spans):
            a = max(0, int(round(st * sr)))
            b = min(n, int(round(en * sr)))
            if b - a >= win:
                lv = _active_speech_db(v[a:b], sr=sr)
                if lv > -70.0:
                    beat_lvs.append((idx_b + 1, lv))
        if len(beat_lvs) >= 2:
            med = float(np.median([x[1] for x in beat_lvs]))
            bad_a = [f'#{bi} ({lv - med:+.1f} dB)' for bi, lv in beat_lvs if abs(lv - med) > 3.5]
            if bad_a:
                warnings.append('A: Lệch âm lượng câu nói: ' + ', '.join(bad_a[:4]))

    res = m - v
    rl = np.asarray([_win_db(res, i, i + win) for i in idxs], dtype=np.float32)
    max_res = float(rl.max()) if len(rl) else -120.0
    if max_res > L - 3.0:
        k = int(np.argmax(rl))
        warnings.append(f'B: Nhạc/SFX hơi lớn tại {k * 0.1:.1f}s ({max_res - L:+.1f} dB so với giọng).')

    swin = max(1, int(round(0.05 * sr)))
    shop = max(1, swin // 2)
    short_l = np.asarray([_win_db(res, i, i + swin) for i in range(0, n - swin + 1, shop)], dtype=np.float32)
    for i in range(4, len(short_l)):
        jump = float(short_l[i] - short_l[i - 4])
        if jump > 10.0 and float(short_l[i]) > L - 4.0:
            warnings.append(f'C: Hiệu ứng tăng đột biến +{jump:.1f} dB tại {i * 0.025:.1f}s.')
            break

    peak_db = float(20.0 * np.log10(np.abs(m).max() + 1e-12))
    if peak_db > -0.5:
        warnings.append(f'D: Âm lượng đỉnh cao ({peak_db:.1f} dBFS), có nguy cơ rè.')

    return {
        'pass': len(warnings) == 0,
        'speech_db': round(L, 1),
        'peak_db': round(peak_db, 1),
        'max_res_rel_db': round(max_res - L, 1),
        'warnings': warnings,
    }


# =========================================================== 2) Phụ đề Pop từng từ
def _proportional_timings(words, clip_dur):
    n = len(words)
    if n == 0:
        return []
    dur = max(0.05, float(clip_dur))
    ws = [max(1, len(w)) for w in words]
    tot = float(sum(ws))
    out, acc = [], 0.0
    for wlen in ws:
        s = dur * (acc / tot)
        acc += wlen
        e = dur * (acc / tot)
        out.append((s, e))
    return out


def select_pop_word_state(words, word_timings, rel_t, clip_dur):
    """Chọn từ đang hiện và tỷ lệ phóng pop (0.88 -> 1.00 trong 70 ms), nối liền khe hở < 0.4s."""
    n = len(words)
    if n == 0:
        return None
    timings = word_timings if (word_timings and len(word_timings) == n) else _proportional_timings(words, clip_dur)
    t = max(0.0, float(rel_t))
    for i, (ws, we) in enumerate(timings):
        if i + 1 < n and (timings[i + 1][0] - we) < 0.4:
            end_t = timings[i + 1][0]
        else:
            end_t = we + 0.10
        if ws - 0.02 <= t < end_t:
            dt = max(0.0, t - ws)
            if dt < 0.02:
                sc = 0.88
            elif dt < 0.045:
                sc = 0.94
            elif dt < 0.07:
                sc = 0.98
            else:
                sc = 1.00
            return i, sc
    return None


def render_pop_word_overlay(word, accent, scale, w, h, font_loader=None, text_rgb=None, cy_override=None, cx_override=None):
    """Vẽ 1 chữ lớn viền đen dày kiểu Ricks Clips với hiệu ứng pop phóng to."""
    txt = (word or '').strip()
    if not txt:
        return None
    loader = font_loader or _default_font
    portrait = h > w
    base_fs = 104 if portrait else 92
    stroke_w = 12 if portrait else 10
    max_w = int(w * 0.88)
    tmp = ImageDraw.Draw(Image.new('RGBA', (10, 10)))
    fs = base_fs
    while fs > 52:
        f = loader(fs, 'ExtraBold')
        if tmp.textbbox((0, 0), txt, font=f, stroke_width=stroke_w)[2] <= max_w:
            break
        fs -= 4
    f = loader(fs, 'ExtraBold')
    pad = stroke_w + 18
    bb = tmp.textbbox((0, 0), txt, font=f, stroke_width=stroke_w)
    tw, th = max(1, bb[2] - bb[0]), max(1, bb[3] - bb[1])
    bw, bh = min(w - 12, tw + pad * 2), min(h // 2, th + pad * 2)
    ov = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    tx = (bw - tw) // 2 - bb[0]
    ty = (bh - th) // 2 - bb[1]
    if text_rgb is not None:
        fill = (int(text_rgb[0]), int(text_rgb[1]), int(text_rgb[2]), 255)
    elif accent:
        fill = (255, 210, 58, 255)
    else:
        fill = (255, 255, 255, 255)
    d.text((tx + 4, ty + 7), txt, font=f, fill=(0, 0, 0, 175), stroke_width=stroke_w, stroke_fill=(0, 0, 0, 175))
    d.text((tx, ty), txt, font=f, fill=fill, stroke_width=stroke_w, stroke_fill=(12, 12, 14, 255))

    sc = max(0.5, min(1.3, float(scale)))
    if abs(sc - 1.0) > 0.005:
        nw = max(4, int(round(bw * sc)))
        nh = max(4, int(round(bh * sc)))
        ov = ov.resize((nw, nh), Image.LANCZOS)
        bw, bh = nw, nh

    arr = np.asarray(ov)
    bgr = arr[:, :, [2, 1, 0]].astype(np.float32)
    alpha = arr[:, :, 3:4].astype(np.float32) / 255.0
    cx = int(cx_override) if cx_override is not None else w // 2
    cy = int(cy_override) if cy_override is not None else int(h * (0.65 if portrait else 0.78))
    x_pos = max(4, min(w - bw - 4, cx - bw // 2))
    y_pos = max(4, min(h - bh - 4, cy - bh // 2))
    return bgr, alpha, x_pos, y_pos


# =========================================================== 3) Contact Sheet & Motion QA
def make_contact_sheet_from_mp4(mp4_path, out_jpg, cols=4, rows=3):
    """Ghép lưới ảnh thu nhỏ của toàn bộ video kèm nhãn thời gian MM:SS để soi lỗi trong 2 giây."""
    if not mp4_path or not os.path.exists(mp4_path):
        return False
    cap = cv2.VideoCapture(mp4_path)
    if not cap.isOpened():
        return False
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps <= 0:
            fps = 30.0
        if total <= 0:
            return False

        n_tiles = max(1, int(cols) * int(rows))
        start_f = int(total * 0.02)
        end_f = max(start_f, int(total * 0.97))
        if n_tiles == 1:
            idxs = [start_f]
        else:
            idxs = [int(round(start_f + (end_f - start_f) * i / (n_tiles - 1))) for i in range(n_tiles)]

        samples = []
        for idx in idxs:
            cap.set(cv2.CAP_PROP_POS_FRAMES, min(total - 1, max(0, idx)))
            ok, fr = cap.read()
            if not ok or fr is None:
                continue
            samples.append((idx / fps, fr))
        if not samples:
            return False

        fh, fw = samples[0][1].shape[:2]
        portrait = fh >= fw
        tw, th = (270, 480) if portrait else (426, 240)
        gutter = 6
        actual_rows = (len(samples) + cols - 1) // cols
        actual_cols = min(cols, len(samples))
        sw = actual_cols * tw + (actual_cols + 1) * gutter
        sh = actual_rows * th + (actual_rows + 1) * gutter
        canvas = Image.new('RGB', (sw, sh), (17, 24, 39))
        f_ts = _default_font(22 if portrait else 20, 'Bold')

        for i, (sec, bgr) in enumerate(samples):
            rgb = cv2.cvtColor(cv2.resize(bgr, (tw, th), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
            tile = Image.fromarray(rgb)
            td = ImageDraw.Draw(tile)
            mm, ss = divmod(max(0, int(round(sec))), 60)
            label = f'{mm:02d}:{ss:02d}'
            lw = td.textlength(label, font=f_ts)
            td.rounded_rectangle((8, 8, int(lw) + 26, 38), radius=8, fill=(15, 23, 42))
            td.text((17, 11), label, font=f_ts, fill=(255, 255, 255))
            gx = gutter + (i % cols) * (tw + gutter)
            gy = gutter + (i // cols) * (th + gutter)
            canvas.paste(tile, (gx, gy))

        canvas.save(out_jpg, quality=88)
        return os.path.exists(out_jpg)
    except Exception:
        return False
    finally:
        cap.release()


def edge_scan_mp4(mp4_path, sample_fps=4):
    """Quét hở viền trắng/đen trên 4 cạnh khung hình do camera pan/zoom 2.5D quá biên."""
    if not mp4_path or not os.path.exists(mp4_path):
        return {'pass': True, 'runs': [], 'warnings': []}
    cap = cv2.VideoCapture(mp4_path)
    if not cap.isOpened():
        return {'pass': True, 'runs': [], 'warnings': []}
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps <= 0:
            fps = 30.0
        step = max(1, int(round(fps / max(1, sample_fps))))
        eff_step = step / fps
        runs = []
        idx = 0
        si = 0
        while True:
            ok, fr = cap.read()
            if not ok or fr is None:
                break
            if idx % step == 0:
                gray = fr.mean(axis=2).astype(np.float32) if fr.ndim == 3 else fr.astype(np.float32)
                fh, fw = gray.shape[:2]
                if fh >= 120 and fw >= 120:
                    y0, y1 = int(fh * 0.05), int(fh * 0.95)
                    x0, x1 = int(fw * 0.05), int(fw * 0.95)
                    strips = {
                        'L': (gray[y0:y1, 0:8], gray[y0:y1, 40:48]),
                        'R': (gray[y0:y1, fw - 8:fw], gray[y0:y1, fw - 48:fw - 40]),
                        'T': (gray[0:8, x0:x1], gray[40:48, x0:x1]),
                        'B': (gray[fh - 8:fh, x0:x1], gray[fh - 48:fh - 40, x0:x1]),
                    }
                    t = si * eff_step
                    for edge, (outer, inner) in strips.items():
                        out_m = float(outer.mean())
                        in_m = float(inner.mean())
                        in_std = float(inner.std())
                        if (out_m >= 242.0 or out_m <= 18.0) and abs(out_m - in_m) > 18.0 and in_std > 4.0:
                            if runs and runs[-1]['edge'] == edge and (t - runs[-1]['end']) <= eff_step + 1e-4:
                                runs[-1]['end'] = round(t, 2)
                            else:
                                runs.append({'edge': edge, 'start': round(t, 2), 'end': round(t, 2), 'luma': round(out_m)})
                si += 1
            idx += 1
        runs = [r for r in runs if (r['end'] - r['start']) >= 0.5]
        warnings = []
        if runs:
            ex = ', '.join(f"{r['edge']} ({r['start']}-{r['end']}s)" for r in runs[:3])
            warnings.append(f'Phát hiện nghi hở viền khung hình: {ex}.')
        return {'pass': len(runs) == 0, 'runs': runs[:8], 'warnings': warnings}
    except Exception:
        return {'pass': True, 'runs': [], 'warnings': []}
    finally:
        cap.release()


def qa_motion_mp4(mp4_path, sample_fps=4):
    """Kiểm toán nhanh MP4: phát hiện khung hình trống, đứng hình quá lâu, hở viền và số lần chuyển cảnh."""
    if not mp4_path or not os.path.exists(mp4_path):
        return {'pass': False, 'dead_pct': 100.0, 'longest_dead_sec': 0.0, 'scene_changes': 0, 'blank_frames': 0, 'edge_runs': [], 'warnings': ['Không đọc được file video để kiểm toán.']}
    cap = cv2.VideoCapture(mp4_path)
    if not cap.isOpened():
        return {'pass': False, 'dead_pct': 100.0, 'longest_dead_sec': 0.0, 'scene_changes': 0, 'blank_frames': 0, 'edge_runs': [], 'warnings': ['Không mở được file video để kiểm toán.']}
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps <= 0:
            fps = 30.0
        step = max(1, int(round(fps / max(1, sample_fps))))
        eff_fps = fps / step
        frames = []
        idx = 0
        while True:
            ok, fr = cap.read()
            if not ok or fr is None:
                break
            if idx % step == 0:
                frames.append(cv2.resize(fr, (64, 36), interpolation=cv2.INTER_AREA))
            idx += 1

        n = len(frames)
        if n < 2:
            return {'pass': True, 'dead_pct': 0.0, 'longest_dead_sec': 0.0, 'scene_changes': 0, 'blank_frames': 0, 'edge_runs': [], 'warnings': []}

        blank_frames = sum(1 for fr in frames if float(fr.std()) < 4.0)
        dead_flags = []
        for i in range(n - 1):
            diff = float(np.mean(np.abs(frames[i + 1].astype(np.float32) - frames[i].astype(np.float32))))
            dead_flags.append(diff < 0.6)

        dead_pct = 100.0 * sum(1 for d in dead_flags if d) / max(1, len(dead_flags))
        longest_run, cur_run = 0, 0
        for d in dead_flags:
            cur_run = cur_run + 1 if d else 0
            if cur_run > longest_run:
                longest_run = cur_run
        longest_dead_sec = longest_run / eff_fps

        hists = []
        for fr in frames:
            hs = []
            for c in range(3):
                hist, _ = np.histogram(fr[:, :, c], bins=16, range=(0, 256))
                hs.append(hist)
            h = np.concatenate(hs).astype(np.float32)
            hists.append(h / max(1.0, float(fr.shape[0] * fr.shape[1])))

        scene_changes = 0
        cooldown = 0
        for k in range(max(0, n - 2)):
            if cooldown > 0:
                cooldown -= 1
                continue
            hd = float(np.sum(np.abs(hists[k + 2] - hists[k])))
            if hd > 0.65:
                scene_changes += 1
                cooldown = 4

        warnings = []
        if blank_frames > 0:
            warnings.append(f'Phát hiện {blank_frames} khung hình gần như trống/một màu.')
        if longest_dead_sec > 3.5:
            warnings.append(f'Đứng hình liên tục {longest_dead_sec:.1f}s (> 3.5s).')
        if dead_pct > 45.0:
            warnings.append(f'Tỷ lệ khung ít chuyển động cao ({dead_pct:.1f}%).')

        edge = edge_scan_mp4(mp4_path, sample_fps=sample_fps)
        warnings.extend(edge.get('warnings') or [])

        return {
            'pass': len(warnings) == 0,
            'dead_pct': round(dead_pct, 1),
            'longest_dead_sec': round(longest_dead_sec, 2),
            'scene_changes': int(scene_changes),
            'blank_frames': int(blank_frames),
            'edge_runs': edge.get('runs') or [],
            'warnings': warnings,
        }
    except Exception as e:
        return {'pass': False, 'dead_pct': 0.0, 'longest_dead_sec': 0.0, 'scene_changes': 0, 'blank_frames': 0, 'edge_runs': [], 'warnings': [f'Lỗi kiểm toán: {e}']}
    finally:
        cap.release()


# =========================================================== 4) Thumbnail & Gói đăng kênh
def _fit_cover_rgb(pil_img, tw, th):
    rgb = pil_img.convert('RGB')
    iw, ih = rgb.size
    sc = max(tw / max(1, iw), th / max(1, ih))
    nw, nh = max(tw, int(round(iw * sc))), max(th, int(round(ih * sc)))
    resized = rgb.resize((nw, nh), Image.LANCZOS)
    x0, y0 = (nw - tw) // 2, (nh - th) // 2
    return resized.crop((x0, y0, x0 + tw, y0 + th))


def _wrap_text(draw, text, font, max_w, max_lines=3):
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


def make_viral_thumbnail(pil_img, title, out_path, w, h, punch_line='', badge='THITONG.IO.VN', font_loader=None):
    """Tạo ảnh bìa 9:16 / 16:9 nổi bật: dòng 1 trắng, dòng 2 vàng #ffd23a viền đen dày, chừa giữa cho mặt nhân vật."""
    loader = font_loader or _default_font
    portrait = h > w
    im = _fit_cover_rgb(pil_img, w, h).convert('RGBA')

    # Vignette trên & dưới, chừa sáng hoàn toàn vùng giữa cho chủ thể/mặt nhân vật
    g = np.zeros((h, w, 4), dtype=np.uint8)
    g[:, :, :3] = (10, 14, 24)
    al = np.zeros(h, dtype=np.float32)
    top_end = int(h * (0.34 if portrait else 0.40))
    bot_start = int(h * (0.68 if portrait else 0.62))
    al[:top_end] = np.linspace(0.78, 0.0, top_end)
    al[bot_start:] = np.linspace(0.0, 0.84, h - bot_start)
    g[:, :, 3] = (al[:, None] * 255).astype(np.uint8)
    im.alpha_composite(Image.fromarray(g))

    d = ImageDraw.Draw(im)
    y_top = 58 if portrait else 38
    if badge:
        f_b = loader(30 if portrait else 26, 'ExtraBold')
        bw = int(d.textlength(badge, font=f_b)) + 48
        bh = 58 if portrait else 52
        bx = (w - bw) // 2
        d.rounded_rectangle((bx, y_top, bx + bw, y_top + bh), radius=bh // 2, fill=(245, 158, 11, 250))
        bb = d.textbbox((0, 0), badge, font=f_b)
        d.text((bx + (bw - (bb[2] - bb[0])) / 2 - bb[0], y_top + (bh - (bb[3] - bb[1])) / 2 - bb[1]), badge, font=f_b, fill=(15, 23, 42, 255))
        y_top += bh + 28

    max_tw = int(w * 0.88)
    fs = 82 if portrait else 78
    while fs > 48:
        f_t = loader(fs, 'ExtraBold')
        lines = _wrap_text(d, (title or '').strip(), f_t, max_tw, max_lines=3)
        if len(lines) <= 2:
            break
        fs -= 6
    f_t = loader(fs, 'ExtraBold')
    lines = _wrap_text(d, (title or '').strip(), f_t, max_tw, max_lines=3)
    lh = int(fs * 1.18)
    stroke_w = 10
    ty = y_top
    for li, ln in enumerate(lines):
        lw = d.textlength(ln, font=f_t)
        tx = (w - lw) / 2.0
        col = (255, 210, 58, 255) if li % 2 == 1 else (255, 255, 255, 255)
        d.text((tx + 4, ty + 6), ln, font=f_t, fill=(0, 0, 0, 190), stroke_width=stroke_w, stroke_fill=(0, 0, 0, 190))
        d.text((tx, ty), ln, font=f_t, fill=col, stroke_width=stroke_w, stroke_fill=(12, 12, 16, 255))
        ty += lh

    if punch_line:
        f_p = loader(40 if portrait else 38, 'ExtraBold')
        pl = punch_line.strip().upper()
        pw = min(max_tw, int(d.textlength(pl, font=f_p)) + 56)
        ph = 76 if portrait else 70
        px = (w - pw) // 2
        py = h - ph - (110 if portrait else 58)
        d.rounded_rectangle((px, py, px + pw, py + ph), radius=ph // 2, fill=(220, 38, 38, 245), outline=(255, 210, 58, 255), width=4)
        bb = d.textbbox((0, 0), pl, font=f_p)
        d.text((px + (pw - (bb[2] - bb[0])) / 2 - bb[0], py + (ph - (bb[3] - bb[1])) / 2 - bb[1]), pl, font=f_p, fill=(255, 255, 255, 255))

    im.convert('RGB').save(out_path, quality=92)
    return out_path


def _is_edu_thitong(text):
    t = _khong_dau(text)
    return any(k in t for k in ('thitong', 'ioe', 'violympic', 'vioedu', 'trang nguyen', 'tieu hoc', 'lop 1', 'lop 2', 'lop 3', 'lop 4', 'lop 5', 'hoc sinh', 'bai thi', 'de thi', 'chinh ta'))


def _build_hashtags(title, script_text, mode):
    t = _khong_dau((title or '') + ' ' + (script_text or '')[:1500])
    tags = []
    mode_tags = {
        've_tay': ['#vetay', '#kienthuc'],
        'kham_pha': ['#khampha', '#khoahoc', '#suthatthuvi'],
        'do_vui': ['#dovui', '#tracnghiem', '#thuthach'],
        'doi_thoai': ['#podcast', '#doithoai', '#kienthuc'],
        'dau_dau': ['#hoathinh', '#kechuyen', '#daudau'],
        'so_do': ['#sodo', '#infographic', '#kienthuc'],
        'tong_ket': ['#tongket', '#wrapped', '#vinhdanh'],
    }
    tags.extend(mode_tags.get(mode, ['#shorts', '#kienthuc']))
    if _is_edu_thitong(t):
        tags.extend(['#thitong', '#tieuhoc', '#hoctap'])
    if any(k in t for k in ('buom', 'ca ', 'dong vat', 'thien nhien', 'rung', 'bien')):
        tags.append('#thiennhien')
    if any(k in t for k in ('lich su', 'co dai', 'chien thang', 'vua')):
        tags.append('#lichsu')
    if any(k in t for k in ('toan', 'phan so', 'hinh hoc', 'so hoc')):
        tags.append('#toanhoc')
    if any(k in t for k in ('tieng anh', 'english', 'tu vung', 'ioe')):
        tags.append('#tienganh')
    if any(k in t for k in ('suc khoe', 'ngu', 'co the', 'nao')):
        tags.append('#suckhoe')
    tags.append('#shorts')
    seen, uniq = set(), []
    for tg in tags:
        if tg not in seen:
            seen.add(tg)
            uniq.append(tg)
    return uniq[:8]


def build_publish_pack(title, script_text, mode='kham_pha', seconds=0, extra_meta=None):
    """Sinh gói nội dung sẵn sàng dán khi đăng YouTube Shorts / TikTok / Reels."""
    meta = extra_meta or {}
    clean_title = (title or 'Video ngắn thú vị').strip()
    yt_title = clean_title if len(clean_title) <= 90 else clean_title[:87].rstrip() + '...'
    if '#shorts' not in yt_title.lower():
        yt_title = f'{yt_title} #shorts'

    is_edu = _is_edu_thitong(clean_title + ' ' + (script_text or '')[:1500]) or mode in ('do_vui', 'tong_ket')
    bk = load_brand_kit()
    tags = _build_hashtags(clean_title, script_text, mode)
    tag_line = ' '.join(tags)
    kw_line = ', '.join(t.lstrip('#') for t in tags)

    if mode == 'do_vui':
        nq = meta.get('questions') or '?'
        hook_q = f'Bạn trả lời đúng mấy / {nq} câu? Bình luận điểm số của bạn ngay bên dưới nhé!'
    elif mode == 'dau_dau':
        hook_q = 'Bạn có từng gặp tình huống y như trong clip chưa? Chia sẻ câu chuyện của bạn ở phần bình luận nhé!'
    elif mode == 'doi_thoai':
        hook_q = 'Bạn đồng ý với góc nhìn nào hơn? Để lại ý kiến ở bình luận nhé!'
    elif mode == 'so_do':
        hook_q = 'Bước nào trong sơ đồ bạn thấy hữu ích nhất? Lưu lại để áp dụng ngay nhé!'
    elif mode == 'tong_ket':
        hook_q = 'Tuần này bạn đạt được cột mốc nào rồi? Chia sẻ thành tích ở bình luận nhé!'
    else:
        hook_q = 'Chi tiết nào trong video làm bạn bất ngờ nhất? Bình luận cho mình biết nhé!'

    desc_lines = [clean_title, hook_q]
    if seconds:
        desc_lines.append(f'Thời lượng: {int(round(seconds))} giây.')
    if is_edu:
        desc_lines.append(f"{bk['cta']} ({bk['name']})")
        pin_line = f"{bk['tagline']} — {bk['cta']}. Nhớ ghi điểm số/cảm nhận của bạn ở đây nhé!"
    else:
        pin_line = 'Bạn muốn mình làm tiếp chủ đề nào? Nhắn xuống bình luận để mình dựng tập tiếp theo nhé!'
    desc_lines.append('')
    desc_lines.append(tag_line)

    return '\n'.join([
        'TIÊU ĐỀ:',
        yt_title,
        '',
        'MÔ TẢ:',
        '\n'.join(desc_lines),
        '',
        'BÌNH LUẬN GHIM:',
        pin_line,
        '',
        'TỪ KHÓA / HASHTAG:',
        kw_line,
    ]).strip() + '\n'


def write_publish_pack(out_path, title, script_text, mode='kham_pha', seconds=0, extra_meta=None):
    txt = build_publish_pack(title, script_text, mode=mode, seconds=seconds, extra_meta=extra_meta)
    try:
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(txt)
    except Exception:
        pass
    return txt
