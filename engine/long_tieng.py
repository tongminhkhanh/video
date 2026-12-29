# -*- coding: utf-8 -*-
"""Lồng tiếng Việt khớp mốc thời gian file phụ đề .srt / .vtt (học từ cit-voice-studio).
Hỗ trợ 2 chế độ:
  1) Có video_url: tải video gốc, hạ nhẹ tiếng gốc, ghép giọng đọc khớp từng mốc giây + đốt phụ đề Việt.
  2) Chỉ có .srt: xuất file audio long_tieng.mp3 (đưa thẳng vào CapCut) + video xem trước phụ đề.
Chạy: python engine/long_tieng.py job.json out_dir
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import wave

import cv2
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import kham_pha as KP
import lam_video as LV
import voice_tags as VT

FPS = 24
MAX_CUES = 180
MAX_DOWNLOAD_BYTES = 250 * 1024 * 1024

_TIME = r'(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[,.](\d{1,3})'
_TIMING_RE = re.compile(rf'^\s*{_TIME}\s*-->\s*{_TIME}')
_HTML_TAG_RE = re.compile(r'<[^>]*>')
_ASS_TAG_RE = re.compile(r'\{[^}]*\}')
_MUSIC_RE = re.compile(r'[♪♫]')


def log(*a):
    print(*a, flush=True)


def _to_sec(h, m, s, ms):
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, '0')) / 1000.0


def _fmt_srt_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        ms = 0
        s += 1
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def parse_srt(content):
    """Đọc phụ đề SRT / WebVTT linh hoạt: xử lý BOM, CRLF, dấu phẩy/chấm ms, thẻ HTML/ASS, ký hiệu nhạc."""
    txt = (content or '').lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    cues = []
    for block in re.split(r'\n\s*\n', txt):
        lines = block.strip('\n').split('\n')
        for i, line in enumerate(lines):
            m = _TIMING_RE.match(line)
            if m:
                start = _to_sec(*m.groups()[:4])
                end = _to_sec(*m.groups()[4:])
                raw_say = ' '.join(lines[i + 1:])
                cleaned = _MUSIC_RE.sub(' ', _ASS_TAG_RE.sub(' ', _HTML_TAG_RE.sub(' ', raw_say)))
                cleaned = re.sub(r'\s+', ' ', cleaned).strip()
                if cleaned:
                    cues.append({'start': start, 'end': max(start + 0.2, end), 'text': cleaned})
                break
    if not cues:
        raise RuntimeError('Không đọc được câu thoại nào từ phụ đề. Hãy kiểm tra định dạng .srt (00:00:01,000 --> 00:00:04,000).')
    cues.sort(key=lambda c: c['start'])
    return cues[:MAX_CUES]


def write_clean_srt(cues, out_srt):
    lines = []
    for idx, c in enumerate(cues, start=1):
        lines.append(str(idx))
        lines.append(f'{_fmt_srt_time(c["start"])} --> {_fmt_srt_time(c["end"])}')
        lines.append(VT.strip_display_tags(c['text']))
        lines.append('')
    with open(out_srt, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))


def atempo_wav(in_wav, out_wav, speed, sr=44100):
    """Tăng tốc nhẹ giọng đọc không đổi cao độ bằng bộ lọc atempo của FFmpeg."""
    sp = max(0.5, min(2.0, float(speed)))
    subprocess.run(
        [KP.FF, '-v', 'error', '-y', '-i', in_wav, '-filter:a', f'atempo={sp:.4f}', '-ac', '1', '-ar', str(sr), '-sample_fmt', 's16', out_wav],
        check=True,
    )


def build_dubbed_audio(cues, voice, en_voice, max_speed, nhac, nhac_vol, work, out_mp3, sr=44100):
    say_txt = [LV.clean_say(c['text']) for c in cues]
    wavs = LV.tts_all(say_txt, voice, work, en_voice=en_voice, auto_en=False)
    used_voice = LV.USED_VOICE[0] or voice

    placed = []
    stretched = 0
    max_end = 0.0
    max_speed = max(1.0, min(2.0, float(max_speed or 1.35)))

    for i, (cue, wav_p) in enumerate(zip(cues, wavs)):
        clip = LV.trim(LV.read_wav(wav_p), sr=sr)
        if len(clip) == 0:
            continue
        start = max(0.0, float(cue['start']))
        if i + 1 < len(cues):
            avail = max(0.4, float(cues[i + 1]['start']) - start - 0.04)
        else:
            avail = max(0.8, float(cue['end']) - start)
        dur = len(clip) / sr
        if dur > avail and avail >= 0.4 and max_speed > 1.03:
            sp = min(max_speed, dur / avail)
            if sp > 1.03:
                fast_p = os.path.join(work, f'fast_{i:03d}.wav')
                atempo_wav(wav_p, fast_p, sp, sr=sr)
                clip = LV.trim(LV.read_wav(fast_p), sr=sr)
                stretched += 1
        end_s = start + len(clip) / sr
        max_end = max(max_end, end_s)
        placed.append((start, clip))

    last_cue_end = max(c['end'] for c in cues) if cues else 0.0
    total_sec = max(last_cue_end + 0.8, max_end + 0.5, 2.0)
    total_n = int(round(total_sec * sr))
    voice_sig = np.zeros(total_n, dtype=np.float32)
    for start, clip in placed:
        s0 = int(round(start * sr))
        e0 = min(total_n, s0 + len(clip))
        if e0 > s0:
            voice_sig[s0:e0] += clip[:e0 - s0]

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

    peak = float(np.abs(mix).max()) if len(mix) else 1.0
    if peak > 0.96:
        mix = mix * (0.96 / peak)

    wav_out = os.path.join(work, 'dub_voice.wav')
    pcm = (np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(wav_out, 'wb') as wv:
        wv.setnchannels(1)
        wv.setsampwidth(2)
        wv.setframerate(sr)
        wv.writeframes(pcm.tobytes())

    subprocess.run([KP.FF, '-v', 'error', '-y', '-i', wav_out, '-c:a', 'libmp3lame', '-b:a', '192k', out_mp3], check=True)
    return wav_out, total_sec, stretched, used_voice


def download_source_video(url, work):
    if not re.match(r'^https?://', url, re.I):
        raise RuntimeError('Link video gốc phải bắt đầu bằng http:// hoặc https://')
    out_mp4 = os.path.join(work, 'source.mp4')
    path_only = urllib.parse.urlparse(url).path.lower()
    if path_only.endswith(('.mp4', '.mov', '.webm', '.mkv')):
        log('Đang tải video trực tiếp...')
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        total = 0
        with urllib.request.urlopen(req, timeout=90) as resp, open(out_mp4, 'wb') as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise RuntimeError('Video gốc vượt quá giới hạn 250 MB.')
                f.write(chunk)
        return out_mp4

    log('Đang tải video gốc bằng yt-dlp...')
    cmd = [
        sys.executable, '-m', 'yt_dlp',
        '--no-playlist',
        '--max-filesize', '250M',
        '-f', 'bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b',
        '--merge-output-format', 'mp4',
        '-o', out_mp4,
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if res.returncode != 0 or not os.path.exists(out_mp4):
        raise RuntimeError('Không tải được video gốc: ' + ((res.stderr or res.stdout or '')[-600:]))
    return out_mp4


def probe_video(path):
    info = subprocess.run([KP.FF, '-i', path], capture_output=True, text=True).stderr or ''
    m_dur = re.search(r'Duration:\s*(\d+):(\d+):([\d.]+)', info)
    dur = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3)) if m_dur else 0.0
    m_dim = re.search(r'Video:.*?(\d{2,5})x(\d{2,5})', info)
    vw, vh = (int(m_dim.group(1)), int(m_dim.group(2))) if m_dim else (1080, 1920)
    has_audio = 'Audio:' in info
    return dur, vw, vh, has_audio


def escape_ff_sub_path(path):
    return path.replace('\\', '/').replace(':', '\\:').replace("'", "\\'")


def mux_source_video(src_mp4, dub_wav, srt_path, orig_vol, burn_subs, out_mp4, out_cover):
    dur, _vw, _vh, has_audio = probe_video(src_mp4)
    ov = max(0.0, min(1.0, float(orig_vol) / 100.0))

    cmd = [KP.FF, '-v', 'error', '-y', '-i', src_mp4, '-i', dub_wav]
    filters = []
    if burn_subs:
        sub_p = escape_ff_sub_path(srt_path)
        style = "FontName=DejaVu Sans,FontSize=20,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Alignment=2,MarginV=36"
        filters.append(f"[0:v]subtitles='{sub_p}':force_style='{style}'[vout]")
        vmap = '[vout]'
    else:
        vmap = '0:v:0'

    if has_audio and ov > 0.005:
        filters.append(f'[0:a]volume={ov:.3f}[origa]')
        filters.append('[origa][1:a]amix=inputs=2:duration=longest:dropout_transition=2,alimiter=limit=0.95[aout]')
        amap = '[aout]'
    else:
        amap = '1:a:0'

    if filters:
        cmd += ['-filter_complex', ';'.join(filters)]
    cmd += ['-map', vmap, '-map', amap]
    cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p'] if burn_subs else ['-c:v', 'copy']
    cmd += ['-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', out_mp4]
    subprocess.run(cmd, check=True)

    cap_t = min(2.0, max(0.2, dur * 0.2)) if dur > 0 else 0.5
    subprocess.run([KP.FF, '-v', 'error', '-y', '-ss', f'{cap_t:.2f}', '-i', out_mp4, '-frames:v', '1', '-q:v', '3', out_cover], check=False)


def render_preview_video(cues, title, total_sec, dub_wav, out_mp4, out_cover, w, h):
    """Dựng video xem trước nền tối thanh lịch kèm phụ đề Việt & thanh tiến trình (khi không gắn video gốc)."""
    portrait = h > w
    base = np.full((h, w, 3), (38, 22, 16), dtype=np.uint8)
    title_ov = KP.render_title_overlay(title, w, h)
    sub_cache = {}

    # Ảnh bìa xem trước
    cov = base.copy()
    KP.blend_overlay(cov, title_ov, 1.0)
    KP.blend_overlay(cov, KP.render_sub_overlay(VT.strip_display_tags(cues[0]['text']).split(), -1, w, h), 1.0)
    Image.fromarray(cv2.cvtColor(cov, cv2.COLOR_BGR2RGB)).save(out_cover, quality=92)

    cmd = [
        KP.FF, '-y', '-v', 'error',
        '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', str(FPS), '-i', '-',
        '-i', dub_wav,
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart',
        out_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    total_frames = int(round(total_sec * FPS))
    bar_x = 90 if portrait else 160
    bar_w = w - bar_x * 2
    bar_y = int(h * 0.88)
    try:
        for fi in range(total_frames):
            t = fi / FPS
            frame = base.copy()
            KP.blend_overlay(frame, title_ov, 1.0)

            active_idx = -1
            for idx, c in enumerate(cues):
                if c['start'] - 0.05 <= t <= c['end'] + 0.10:
                    active_idx = idx
                    break
            if active_idx >= 0:
                if active_idx not in sub_cache:
                    words = VT.strip_display_tags(cues[active_idx]['text']).split()
                    ov = KP.render_sub_overlay(words, -1, w, h)
                    bgr, alpha, x0, _y0 = ov
                    sub_cache[active_idx] = (bgr, alpha, x0, h // 2 - bgr.shape[0] // 2)
                KP.blend_overlay(frame, sub_cache[active_idx], 1.0)

            cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + 12), (71, 85, 105), -1)
            fill = max(8, int(bar_w * min(1.0, t / max(0.1, total_sec))))
            cv2.rectangle(frame, (bar_x, bar_y), (bar_x + fill, bar_y + 12), (24, 158, 245), -1)
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'FFmpeg lỗi khi xuất video xem trước Lồng tiếng (exit {ret}).')


def run(job, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    srt_text = job.get('srt', '')
    cues = parse_srt(srt_text)
    title = (job.get('title') or '').strip() or 'Long tieng SRT'
    voice = job.get('voice') or 'edge:vi-VN-HoaiMyNeural'
    en_voice = str(job.get('en_voice') or 'en-US-AriaNeural').replace('edge:', '', 1)
    max_speed = max(1.0, min(2.0, float(job.get('max_speed', 1.35))))
    nhac = job.get('nhac', 'tat')
    nhac_vol = job.get('nhac_vol', 20)
    orig_vol = job.get('orig_vol', 15)
    burn_subs = job.get('burn_subs', True)
    video_url = (job.get('video_url') or '').strip()
    khung = job.get('khung') or 'ngang'
    if khung not in ('doc', 'ngang'):
        khung = 'ngang'

    log(f'Lồng tiếng SRT: "{title}" | {len(cues)} câu | giọng={voice} | video_gốc={"có" if video_url else "không"}')
    out_mp3 = os.path.join(out_dir, 'long_tieng.mp3')
    base = KP.slug(title)
    out_mp4_name = f'{base}.mp4'
    out_mp4 = os.path.join(out_dir, out_mp4_name)
    out_cover = os.path.join(out_dir, 'bia.jpg')

    with tempfile.TemporaryDirectory() as work:
        srt_path = os.path.join(work, 'vi.srt')
        write_clean_srt(cues, srt_path)
        dub_wav, total_sec, stretched, used_voice = build_dubbed_audio(
            cues, voice, en_voice, max_speed, nhac, nhac_vol, work, out_mp3,
        )
        has_src = False
        if video_url:
            src_mp4 = download_source_video(video_url, work)
            mux_source_video(src_mp4, dub_wav, srt_path, orig_vol, burn_subs, out_mp4, out_cover)
            has_src = True
        else:
            pw, ph = (1080, 1920) if khung == 'doc' else (1920, 1080)
            render_preview_video(cues, title, total_sec, dub_wav, out_mp4, out_cover, pw, ph)

    info = {
        'ok': True,
        'id': job.get('id', ''),
        'title': title,
        'file': out_mp4_name,
        'audio_file': 'long_tieng.mp3',
        'khung': khung,
        'cues': len(cues),
        'stretched': stretched,
        'has_source_video': has_src,
        'seconds': round(total_sec, 1),
        'voice': used_voice,
    }
    with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    log('HOÀN TẤT LỒNG TIẾNG:', out_mp4_name, f'| {len(cues)} câu | co giãn={stretched} | {total_sec:.1f}s')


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
