# -*- coding: utf-8 -*-
"""Giải Toán & Hình Học chuyển động bằng Manim Community Edition (không cần cài TeXLive).
Hỗ trợ 2 chế độ:
  1) Khối trực quan an toàn: PHÂN SỐ / HÌNH / CÔNG THỨC / TRỤC SỐ / SO SÁNH / VĂN BẢN + KỂ:
  2) CODE_MANIM: chạy trực tiếp class VideoScene(Scene) tùy biến.
Chạy: python engine/toan_manim.py job.json out_dir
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
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import kham_pha as KP
import lam_video as LV

FPS = 30
LEAD = 0.30
GAP = 0.35
TAIL = 0.65
MAX_STEPS = 12

BLOCK_KINDS = {
    'phan so': 'phan_so',
    'hinh': 'hinh',
    'hinh hoc': 'hinh',
    'cong thuc': 'cong_thuc',
    'truc so': 'truc_so',
    'so sanh': 'so_sanh',
    'van ban': 'van_ban',
    'chu': 'van_ban',
}


def log(*a):
    print(*a, flush=True)


def parse_math_script(text):
    """Đọc kịch bản Toán khối chuẩn hoặc CODE_MANIM:."""
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u2060\ufffc\u200b\ufeff]', '', text)

    meta = {'title': '', 'khung': '', 'voice': '', 'nhac': '', 'raw_code': '', 'steps': []}
    meta_map = {'ten': 'title', 'tieu de': 'title', 'khung': 'khung', 'giong': 'voice', 'nhac': 'nhac'}

    if re.search(r'(?m)^CODE_MANIM\s*:', text):
        parts = re.split(r'(?m)^CODE_MANIM\s*:\s*', text, maxsplit=1)
        head, tail = parts[0], parts[1]
        for raw in head.split('\n'):
            line = raw.strip()
            m = re.match(r'^([^:]{2,16}):\s*(.*)$', line)
            if m and KP.khong_dau(m.group(1)).strip() in meta_map:
                meta[meta_map[KP.khong_dau(m.group(1)).strip()]] = m.group(2).strip()
        code_lines = []
        say_lines = []
        in_code = True
        for raw in tail.split('\n'):
            stripped = raw.strip()
            if re.fullmatch(r'```(?:python|py)?', stripped, re.I):
                continue
            m_say = re.match(r'^(?:ke|kể|loi|lời)\s*:\s*(.*)$', raw, re.I)
            if m_say and not raw.startswith((' ', '\t')):
                in_code = False
                if m_say.group(1).strip():
                    say_lines.append(m_say.group(1).strip())
                continue
            if in_code:
                code_lines.append(raw)
            elif stripped:
                say_lines.append(stripped)
        meta['raw_code'] = '\n'.join(code_lines).strip()
        meta['steps'] = [{'kind': 'raw', 'spec': '', 'say': ' '.join(say_lines) or meta['title'] or 'Bài giảng toán học'}]
        if not meta['title']:
            meta['title'] = 'Video Toán Manim'
        return meta

    clean = re.sub(r'(?m)^[ \t]*```.*$', '', text).replace('**', '')
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        if cur.get('say') or cur.get('spec'):
            cur['say'] = (cur.get('say') or cur.get('spec') or '').strip()
            meta['steps'].append(cur)
        cur = None

    for raw in clean.split('\n'):
        line = raw.strip()
        if not line or re.fullmatch(r'-{3,}', line):
            continue
        m = re.match(r'^([^:]{2,20}):\s*(.*)$', line)
        if m:
            k_norm = KP.khong_dau(m.group(1)).strip()
            val = m.group(2).strip()
            if not meta['steps'] and cur is None and k_norm in meta_map:
                meta[meta_map[k_norm]] = val
                continue
            if k_norm in BLOCK_KINDS:
                flush()
                cur = {'kind': BLOCK_KINDS[k_norm], 'spec': val, 'say': ''}
                continue
            if k_norm in ('ke', 'loi', 'doc', 'thuyet minh', 'voice'):
                if cur is None:
                    cur = {'kind': 'van_ban', 'spec': meta['title'] or 'Ghi nhớ', 'say': ''}
                cur['say'] = ((cur['say'] + ' ' + val).strip()) if val else cur['say']
                continue
        if cur is not None:
            cur['say'] = (cur['say'] + ' ' + line).strip()

    flush()
    meta['steps'] = meta['steps'][:MAX_STEPS]
    if not meta['title'] and meta['steps']:
        meta['title'] = ' '.join((meta['steps'][0]['say'] or meta['steps'][0]['spec']).split()[:8])
    return meta


def generate_manim_script(parsed, durs, w, h):
    """Sinh mã Manim CE thuần Pango (Text DejaVu Sans, 0 cần LaTeX) tương thích cả 9:16 và 16:9."""
    portrait = h > w
    fw, fh = (9.0, 16.0) if portrait else (16.0, 9.0)
    steps_payload = json.dumps(parsed['steps'], ensure_ascii=False)
    durs_payload = json.dumps([round(max(1.2, float(d)), 3) for d in durs])
    title_payload = json.dumps(parsed['title'] or 'Toán học trực quan', ensure_ascii=False)

    return f'''# -*- coding: utf-8 -*-
import re
from manim import *

config.background_color = "#0f172a"
config.frame_width = {fw}
config.frame_height = {fh}

STEPS = {steps_payload}
DURS = {durs_payload}
TITLE = {title_payload}
PORTRAIT = {bool(portrait)}
FONT_NAME = "DejaVu Sans"
MAX_W = {7.6 if portrait else 13.4}
SUB_RESERVE = {3.2 if portrait else 2.2}


def tlabel(txt, size=34, color=WHITE, weight=NORMAL):
    m = Text(str(txt), font=FONT_NAME, font_size=size, color=color, weight=weight)
    if m.width > MAX_W:
        m.scale_to_fit_width(MAX_W)
    return m


def make_frac_bar(num, den, color=BLUE, width=4.6, height=0.72):
    den = max(1, min(12, int(den)))
    num = max(0, min(den, int(num)))
    cells = VGroup()
    cw = width / den
    for i in range(den):
        r = Rectangle(width=cw, height=height, stroke_color=WHITE, stroke_width=2.5)
        r.set_fill(color, opacity=0.88 if i < num else 0.08)
        cells.add(r)
    cells.arrange(RIGHT, buff=0)
    lbl = Text(f"{{num}}/{{den}}", font=FONT_NAME, font_size=34, color=YELLOW, weight=BOLD)
    lbl.next_to(cells, RIGHT, buff=0.3)
    return VGroup(cells, lbl)


def parse_fracs(expr):
    out = []
    for m in re.finditer(r"(\\d+)\\s*/\\s*(\\d+)", str(expr)):
        out.append((int(m.group(1)), int(m.group(2))))
    return out[:4]


class VideoScene(Scene):
    def construct(self):
        # Thanh tiêu đề đầu trang cố định gọn gàng
        hdr_bg = RoundedRectangle(width=MAX_W + 0.5, height=1.05, corner_radius=0.25, fill_color="#1e293b", fill_opacity=0.92, stroke_color="#38bdf8", stroke_width=2)
        hdr_tx = tlabel(TITLE, size=32 if PORTRAIT else 34, color=YELLOW, weight=BOLD)
        if hdr_tx.width > MAX_W - 0.2:
            hdr_tx.scale_to_fit_width(MAX_W - 0.2)
        hdr = VGroup(hdr_bg, hdr_tx)
        hdr_tx.move_to(hdr_bg)
        hdr.to_edge(UP, buff=0.7 if PORTRAIT else 0.4)
        self.play(FadeIn(hdr, shift=DOWN * 0.25), run_time=0.30)

        active = None
        for idx, (st, dur) in enumerate(zip(STEPS, DURS)):
            used = 0.0
            if active is not None:
                self.play(FadeOut(active), run_time=0.25)
                used += 0.25

            kind = st.get("kind", "van_ban")
            spec = str(st.get("spec", "")).strip()
            parts = [p.strip() for p in spec.split("|") if p.strip()]
            grp = VGroup()

            if kind == "phan_so":
                head = tlabel(spec, size=44 if PORTRAIT else 48, color=YELLOW, weight=BOLD)
                bars = VGroup()
                palette = [BLUE, GREEN, ORANGE, PURPLE]
                fr = parse_fracs(spec)
                if not fr:
                    fr = [(1, 2), (1, 4), (3, 4)]
                for bi, (n_, d_) in enumerate(fr):
                    bars.add(make_frac_bar(n_, d_, color=palette[bi % len(palette)], width=5.0 if PORTRAIT else 6.6))
                bars.arrange(DOWN, buff=0.45)
                grp = VGroup(head, bars).arrange(DOWN, buff=0.7)
            elif kind == "hinh":
                shape_kw = (parts[0] if parts else spec).lower()
                label_txt = parts[1] if len(parts) > 1 else ""
                if "tam" in shape_kw:
                    poly = Polygon([-2.5, -1.5, 0], [2.5, -1.5, 0], [-0.4, 2.0, 0], stroke_color=YELLOW, stroke_width=5, fill_color=BLUE, fill_opacity=0.24)
                    alt = DashedLine([-0.4, 2.0, 0], [-0.4, -1.5, 0], color=RED, stroke_width=4)
                    hl = tlabel("h", size=34, color=RED, weight=BOLD).next_to(alt, RIGHT, buff=0.15)
                    bl = tlabel("a", size=34, color=YELLOW, weight=BOLD).next_to(poly, DOWN, buff=0.2)
                    fig = VGroup(poly, alt, hl, bl)
                elif "vuong" in shape_kw:
                    sq = Square(side_length=3.6, stroke_color=YELLOW, stroke_width=5, fill_color=TEAL, fill_opacity=0.24)
                    sl = tlabel("a", size=36, color=YELLOW, weight=BOLD).next_to(sq, DOWN, buff=0.2)
                    fig = VGroup(sq, sl)
                elif "tron" in shape_kw:
                    ci = Circle(radius=2.0, stroke_color=YELLOW, stroke_width=5, fill_color=BLUE, fill_opacity=0.22)
                    rad = Line(ci.get_center(), ci.point_at_angle(0), color=RED, stroke_width=4)
                    rl = tlabel("R", size=34, color=RED, weight=BOLD).next_to(rad, UP, buff=0.12)
                    dot = Dot(ci.get_center(), color=WHITE)
                    fig = VGroup(ci, rad, rl, dot)
                elif "thang" in shape_kw:
                    tr = Polygon([-2.8, -1.4, 0], [2.8, -1.4, 0], [1.5, 1.5, 0], [-1.5, 1.5, 0], stroke_color=YELLOW, stroke_width=5, fill_color=PURPLE, fill_opacity=0.22)
                    alt = DashedLine([-1.5, 1.5, 0], [-1.5, -1.4, 0], color=RED, stroke_width=4)
                    fig = VGroup(tr, alt, tlabel("h", size=32, color=RED, weight=BOLD).next_to(alt, RIGHT, buff=0.12))
                else:
                    rc = Rectangle(width=4.8, height=2.9, stroke_color=YELLOW, stroke_width=5, fill_color=BLUE, fill_opacity=0.22)
                    fig = VGroup(rc, tlabel("a", size=34, color=YELLOW, weight=BOLD).next_to(rc, DOWN, buff=0.2), tlabel("b", size=34, color=ORANGE, weight=BOLD).next_to(rc, RIGHT, buff=0.2))
                cap = tlabel(label_txt or shape_kw, size=34, color=WHITE, weight=BOLD)
                grp = VGroup(fig, cap).arrange(DOWN, buff=0.55)
            elif kind == "cong_thuc":
                rows = [tlabel(p, size=40 if PORTRAIT else 44, color=YELLOW if ri == len(parts) - 1 else WHITE, weight=BOLD if ri == len(parts) - 1 else NORMAL) for ri, p in enumerate(parts or [spec])]
                grp = VGroup(*rows).arrange(DOWN, buff=0.55)
            elif kind == "truc_so":
                rng_txt = parts[0] if parts else "0..10"
                nums = [int(x) for x in re.findall(r"-?\\d+", rng_txt)]
                lo, hi = (nums[0], nums[1]) if len(nums) >= 2 and nums[1] > nums[0] else (0, 10)
                if hi - lo > 16:
                    hi = lo + 16
                nl = NumberLine(x_range=[lo, hi, 1], length=6.8 if PORTRAIT else 10.6, include_numbers=True, font_size=26, color=WHITE)
                extra_txt = parts[1] if len(parts) > 1 else ""
                ex_nums = [int(x) for x in re.findall(r"-?\\d+", extra_txt) if lo <= int(x) <= hi]
                marks = VGroup()
                for en in ex_nums[:3]:
                    marks.add(Dot(nl.n2p(en), color=YELLOW, radius=0.14))
                if len(ex_nums) >= 2:
                    marks.add(CurvedArrow(nl.n2p(ex_nums[0]) + UP * 0.12, nl.n2p(ex_nums[1]) + UP * 0.12, color=GREEN, angle=-PI / 3))
                cap = tlabel(extra_txt or f"Từ {{lo}} đến {{hi}}", size=36, color=YELLOW, weight=BOLD)
                grp = VGroup(VGroup(nl, marks), cap).arrange(DOWN, buff=0.7)
            elif kind == "so_sanh":
                expr = parts[0] if parts else spec
                note = parts[1] if len(parts) > 1 else ""
                fr = parse_fracs(expr)
                title_s = tlabel(expr, size=48 if PORTRAIT else 52, color=YELLOW, weight=BOLD)
                if len(fr) >= 2:
                    b1 = make_frac_bar(fr[0][0], fr[0][1], color=BLUE, width=5.0 if PORTRAIT else 6.6)
                    b2 = make_frac_bar(fr[1][0], fr[1][1], color=ORANGE, width=5.0 if PORTRAIT else 6.6)
                    bars = VGroup(b1, b2).arrange(DOWN, buff=0.45)
                else:
                    bars = VGroup()
                grp = VGroup(title_s, bars, tlabel(note, size=32, color=GREEN, weight=BOLD) if note else VGroup()).arrange(DOWN, buff=0.55)
            else:
                head_txt = parts[0] if parts else spec
                body_txts = parts[1:] if len(parts) > 1 else []
                card = RoundedRectangle(width=MAX_W - 0.3, height=max(2.6, 1.8 + 0.85 * len(body_txts)), corner_radius=0.35, fill_color="#1e293b", fill_opacity=0.95, stroke_color="#f59e0b", stroke_width=4)
                inner = VGroup(tlabel(head_txt, size=40, color=YELLOW, weight=BOLD), *[tlabel(b, size=31, color=WHITE) for b in body_txts]).arrange(DOWN, buff=0.35)
                if inner.width > card.width - 0.7:
                    inner.scale_to_fit_width(card.width - 0.7)
                inner.move_to(card)
                grp = VGroup(card, inner)

            avail_h = config.frame_height - 2.6 - SUB_RESERVE
            if grp.height > avail_h:
                grp.scale_to_fit_height(avail_h)
            if grp.width > MAX_W:
                grp.scale_to_fit_width(MAX_W)
            grp.move_to(UP * ({0.6 if portrait else 0.35}))

            if kind == "cong_thuc" and len(grp) > 1:
                step_t = min(0.75, max(0.35, (dur - used - 0.45) / len(grp)))
                for row in grp:
                    self.play(Write(row), run_time=step_t)
                    used += step_t
                box = SurroundingRectangle(grp[-1], color=YELLOW, buff=0.18, corner_radius=0.15)
                self.play(Create(box), run_time=0.35)
                used += 0.35
                grp.add(box)
            elif kind == "hinh":
                draw_t = min(1.3, max(0.55, dur * 0.45))
                self.play(Create(grp), run_time=draw_t)
                used += draw_t
            else:
                draw_t = min(1.0, max(0.45, dur * 0.35))
                self.play(FadeIn(grp, shift=UP * 0.3), run_time=draw_t)
                used += draw_t

            rem = max(0.15, dur - used)
            self.wait(rem)
            active = grp

        self.wait(0.65)
'''


def mux_with_subs(raw_mp4, wav_path, scenes, timeline, word_timings, total_sec, want_subs, sub_style, out_mp4, out_cover, w, h):
    cap = cv2.VideoCapture(raw_mp4)
    if not cap.isOpened():
        raise RuntimeError(f'Không mở được video Manim thô: {raw_mp4}')
    src_fps = cap.get(cv2.CAP_PROP_FPS) or FPS
    total_frames = int(round(total_sec * src_fps))
    max_w_chunk = 3 if sub_style == 'viral' else (7 if h > w else 10)
    scene_chunks = [KP.wrap_words(sc['say'], max_w_chunk) for sc in scenes]
    sub_cache = {}
    cover_saved = False
    n = len(timeline)
    cur_i = 0

    cmd = [
        KP.FF, '-y', '-v', 'error',
        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', str(src_fps), '-i', '-',
        '-i', wav_path,
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart',
        out_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    last_frame = None
    try:
        for fi in range(total_frames):
            ok, frame = cap.read()
            if ok:
                if frame.shape[1] != w or frame.shape[0] != h:
                    frame = cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA)
                last_frame = frame
            elif last_frame is not None:
                frame = last_frame.copy()
            else:
                frame = np.full((h, w, 3), (42, 23, 15), dtype=np.uint8)

            t = fi / src_fps
            if not cover_saved and t >= min(2.0, total_sec * 0.35):
                Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).save(out_cover, quality=92)
                cover_saved = True

            if want_subs and timeline:
                while cur_i + 1 < n and t >= timeline[cur_i][2] + GAP * 0.5:
                    cur_i += 1
                idx, st, en = timeline[cur_i]
                if st - 0.05 <= t <= en + 0.15:
                    chunks = scene_chunks[idx]
                    if chunks:
                        all_w = sum(len(c) for c in chunks)
                        wt = word_timings[idx] if (word_timings and idx < len(word_timings)) else None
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
                        acc, ci, ai = 0, 0, 0
                        for k, ch in enumerate(chunks):
                            if w_pos < acc + len(ch):
                                ci, ai = k, w_pos - acc
                                break
                            acc += len(ch)
                        if sub_style == 'viral':
                            ckey = (idx, ci)
                            if ckey not in sub_cache:
                                joined = ' '.join(chunks[ci])
                                accent = bool(re.search(r'[?!\d=+\-*/]', joined))
                                sub_cache[ckey] = KP.render_sub_viral(chunks[ci], accent, w, h)
                        else:
                            ckey = (idx, ci, ai)
                            if ckey not in sub_cache:
                                sub_cache[ckey] = KP.render_sub_overlay(chunks[ci], ai, w, h)
                        KP.blend_overlay(frame, sub_cache[ckey], 1.0)

            proc.stdin.write(frame.tobytes())
    finally:
        cap.release()
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi ghép Manim {w}x{h} (exit {ret}).')
    if not cover_saved and last_frame is not None:
        Image.fromarray(cv2.cvtColor(last_frame, cv2.COLOR_BGR2RGB)).save(out_cover, quality=92)


def render_manim_variant(parsed, durs, scenes, timeline, word_timings, wav_path, total_sec, want_subs, sub_style, work, out_mp4, out_cover, w, h):
    log(f'Dựng Toán Manim {w}x{h} ({total_sec:.1f}s, {len(scenes)} bước)...')
    py_path = os.path.join(work, f'scene_{w}x{h}.py')
    code = parsed['raw_code'] if parsed['raw_code'] else generate_manim_script(parsed, durs, w, h)
    with open(py_path, 'w', encoding='utf-8') as f:
        f.write(code)

    media_dir = os.path.join(work, f'media_{w}x{h}')
    cmd = [
        sys.executable, '-m', 'manim', 'render',
        '--disable_caching',
        '--media_dir', media_dir,
        '-r', f'{w},{h}',
        '--fps', str(FPS),
        '--format', 'mp4',
        '-o', 'raw.mp4',
        py_path, 'VideoScene',
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if res.returncode != 0:
        raise RuntimeError('Manim render lỗi: ' + ((res.stderr or res.stdout or '')[-1200:]))

    raw_mp4 = None
    for root, _dirs, files in os.walk(media_dir):
        if 'raw.mp4' in files:
            raw_mp4 = os.path.join(root, 'raw.mp4')
            break
    if not raw_mp4:
        raise RuntimeError('Không tìm thấy file raw.mp4 sau khi Manim chạy xong.')

    mux_with_subs(raw_mp4, wav_path, scenes, timeline, word_timings, total_sec, want_subs, sub_style, out_mp4, out_cover, w, h)


def run(job, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    parsed = parse_math_script(job.get('script', ''))
    steps = parsed['steps']
    if not steps:
        raise RuntimeError('Kịch bản Toán trống. Dùng PHÂN SỐ:/HÌNH:/CÔNG THỨC:/TRỤC SỐ:/SO SÁNH: kèm KỂ: hoặc CODE_MANIM:.')

    khung = job.get('khung') or parsed.get('khung') or 'doc'
    if khung not in ('doc', 'ngang', 'ca_hai'):
        khung = 'doc'
    voice = job.get('voice') or parsed.get('voice') or 'edge:vi-VN-HoaiMyNeural'
    nhac = job.get('nhac') if 'nhac' in job else (parsed.get('nhac') or 'nhe_nhang')
    nhac_vol = job.get('nhac_vol', 30)
    want_subs = job.get('subs', True)
    sub_style = 'pill' if (job.get('sub_style') or 'viral') == 'pill' else 'viral'

    with tempfile.TemporaryDirectory() as work:
        say_txt = [LV.clean_say(s['say']) for s in steps]
        wavs = LV.tts_all(say_txt, voice, work)
        used_voice = LV.USED_VOICE[0] or voice
        clips = [LV.trim(LV.read_wav(p)) for p in wavs]

        sr = 44100
        parts = [np.zeros(int(LEAD * sr), np.float32)]
        t = LEAD
        timeline = []
        durs = []
        for i, c in enumerate(clips):
            dur = max(2.0, len(c) / sr)
            st = t
            parts.append(c)
            if dur > len(c) / sr:
                parts.append(np.zeros(int((dur - len(c) / sr) * sr), np.float32))
            en = st + dur
            timeline.append((i, st, en))
            durs.append(dur + (GAP if i < len(clips) - 1 else 0.0))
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
                gain = 0.11 * (max(0.0, min(100.0, float(nhac_vol))) / 50.0)
                mix = mix + bgm * gain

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

        total_sec = len(mix) / sr
        if want_subs:
            word_timings, sub_sync = KP.align_clips_whisper(clips, steps)
        else:
            word_timings, sub_sync = None, 'off'

        base = KP.slug(parsed['title'])
        file_doc, file_ngang = '', ''
        if khung in ('doc', 'ca_hai'):
            file_doc = base + '.mp4'
            render_manim_variant(parsed, durs, steps, timeline, word_timings, wav_out, total_sec, want_subs, sub_style,
                                 work, os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'), 1080, 1920)
        if khung in ('ngang', 'ca_hai'):
            file_ngang = base + '_ngang_16x9.mp4'
            render_manim_variant(parsed, durs, steps, timeline, word_timings, wav_out, total_sec, want_subs, sub_style,
                                 work, os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'), 1920, 1080)

        info = {
            'ok': True,
            'id': job.get('id', ''),
            'title': parsed['title'],
            'file': file_doc,
            'file_ngang': file_ngang,
            'khung': khung,
            'steps': len(steps),
            'mode': 'raw' if parsed['raw_code'] else 'blocks',
            'sub_sync': sub_sync,
            'seconds': round(total_sec, 1),
            'voice': used_voice,
            'script': job.get('script', ''),
        }
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        log('HOÀN TẤT TOÁN MANIM:', file_doc or '-', '|', file_ngang or '-', f'| {total_sec:.1f}s')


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
