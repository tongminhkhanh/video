# -*- coding: utf-8 -*-
"""Đầu Đậu 3D Toon-Inked – Nhân vật Đầu Đậu (2D Canvas bean cast) trên sân khấu 3D Three.js
với đạo diễn góc máy tự động, diễn hoạt sống động, phụ đề Pop an toàn và render song song 4 luồng.
Chạy: python engine/dau_dau.py job.json out_dir
"""
import base64
import http.server
import io
import json
import math
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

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
GAP = 0.16
TAIL = 0.65
MAX_BEATS = 24

VALID_WORLDS = ('lop_hoc', 'san_truong', 'phong_nha', 'dau_truong', 'cong_vien', 'lai_muse')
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
SHOT_ALIASES = {
    'toan_canh': 'wide', 'wide': 'wide', 'zoom_out': 'wide',
    'can_mat': 'closeup', 'closeup': 'closeup', 'zoom_in': 'closeup',
    'qua_vai': 'ots', 'ots': 'ots', 'pan_left': 'ots', 'pan_right': 'ots',
    'nghieng': 'dutch_punch', 'dutch': 'dutch_punch', 'dutch_punch': 'dutch_punch', 'punch_in': 'dutch_punch',
    'goc_thap': 'low_angle', 'low_angle': 'low_angle', 'low': 'low_angle',
    'hai_nguoi': 'two_shot', 'two_shot': 'two_shot', 'orbit': 'two_shot',
}
CAM_ROT = ('closeup', 'ots', 'two_shot', 'low_angle', 'closeup', 'two_shot')

# Chuyển biểu cảm pha 2 cho các lượt dài >= 1.8s (micro-acting)
EXPR_PHASE2 = {
    'smugsmile': 'wink',
    'grin': 'beam',
    'shock': 'nervous',
    'think': 'smirk',
    'laugh': 'grin',
    'sly': 'smugsmile',
    'smile': 'beam',
    'nervous': 'shock',
    'beam': 'laugh',
    'stern': 'angry',
    'angry': 'stern',
    'sleepy': 'bored',
    'bored': 'think',
    'smirk': 'sly',
}

# Chuỗi 3 động tác tay mượt theo cảm xúc (nội suy bằng {a, b, t})
ARM_SEQS_SPK = {
    'shock': [('hang', 'up', 'up'), ('mouth', 'up', 'up'), ('up', 'mouth', 'hip')],
    'laugh': [('hip', 'wave', 'hip'), ('wave', 'hip', 'wave'), ('hip', 'up', 'hip')],
    'angry': [('hip', 'point', 'hip'), ('cross', 'point', 'up'), ('hip', 'point', 'cross')],
    'nervous': [('mouth', 'hang', 'chin'), ('hang', 'mouth', 'hip'), ('chin', 'mouth', 'hang')],
    'think': [('chin', 'hang', 'point'), ('hang', 'chin', 'up'), ('chin', 'hip', 'point')],
    'smugsmile': [('cross', 'thumb', 'point'), ('hip', 'point', 'thumb'), ('cross', 'hip', 'thumb')],
    'smirk': [('cross', 'chin', 'point'), ('hip', 'point', 'thumb')],
    'sly': [('chin', 'point', 'thumb'), ('cross', 'point', 'wave')],
    'beam': [('wave', 'thumb', 'up'), ('up', 'wave', 'thumb'), ('hip', 'up', 'wave')],
    'wink': [('hip', 'thumb', 'wave'), ('cross', 'thumb', 'point')],
    'default': [('hang', 'point', 'thumb'), ('hip', 'point', 'wave'), ('hang', 'wave', 'point')],
}
ARM_SEQS_LISTEN = {
    'shock': [('hang', 'up', 'mouth'), ('mouth', 'up', 'mouth')],
    'nervous': [('hang', 'chin', 'mouth'), ('mouth', 'hang', 'chin')],
    'laugh': [('hang', 'wave', 'hip'), ('hip', 'wave', 'hip')],
    'smugsmile': [('hang', 'cross', 'hip'), ('hip', 'cross', 'thumb')],
    'default': [('hang', 'hip', 'hang'), ('hip', 'hang', 'chin')],
}


def log(*a):
    print(*a, flush=True)


def _norm_key(s):
    return re.sub(r'[^a-z0-9_]+', '_', KP.khong_dau(s or '')).strip('_')


def _smoothstep(x):
    x = max(0.0, min(1.0, float(x)))
    return x * x * (3.0 - 2.0 * x)


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp3(a, b, t):
    return [_lerp(a[i], b[i], t) for i in range(3)]


def detect_world_preset(backgrounds, title='', explicit_stage='auto', use_muse=True):
    """Chọn sân khấu 3D phù hợp: ưu tiên chỉ định tường minh, sau đó khớp từ khóa bối cảnh."""
    exp = _norm_key(explicit_stage)
    if exp in VALID_WORLDS:
        return exp
    alias_map = {
        'class': 'lop_hoc', 'classroom': 'lop_hoc', 'lop': 'lop_hoc',
        'schoolyard': 'san_truong', 'street': 'san_truong', 'pho': 'san_truong', 'san': 'san_truong',
        'home': 'phong_nha', 'room': 'phong_nha', 'nha': 'phong_nha', 'phong_hoc': 'phong_nha',
        'arena': 'dau_truong', 'quiz': 'dau_truong', 'stage': 'dau_truong', 'san_khau': 'dau_truong',
        'park': 'cong_vien', 'bridge': 'cong_vien', 'river': 'cong_vien', 'cau': 'cong_vien',
        'muse': 'lai_muse', 'hybrid': 'lai_muse',
    }
    if exp in alias_map:
        return alias_map[exp]

    blob = _norm_key(' '.join(backgrounds or []) + ' ' + (title or ''))
    rules = [
        ('dau_truong', ('dau_truong', 'arena', 'quiz', 'san_khau', 'cuoc_thi', 'gameshow', 'thi_dau', 'bang_vang', 'stage')),
        ('cong_vien', ('cong_vien', 'park', 'bridge', 'cau_go', 'bo_song', 'river', 'lake', 'forest', 'rung', 'vuon', 'garden')),
        ('san_truong', ('san_truong', 'schoolyard', 'street', 'pho_phuong', 'duong_pho', 'via_he', 'ngoai_troi', 'city', 'courtyard', 'outdoor', 'cho', 'market')),
        ('phong_nha', ('phong_ngu', 'phong_khach', 'goc_hoc', 'study_room', 'study_corner', 'bedroom', 'living_room', 'kitchen', 'bep', 'o_nha', 'at_home', 'bookshelf', 'home')),
        ('lop_hoc', ('lop_hoc', 'classroom', 'chalkboard', 'bang_den', 'bang_xanh', 'tieu_hoc', 'school', 'desk', 'giao_vien', 'teacher', 'student', 'hoc_sinh', 'bai_kiem_tra')),
    ]
    for world_id, kws in rules:
        if any(re.search(r'(?:^|_)' + re.escape(kw) + r'(?:_|$)', blob) for kw in kws):
            return world_id
    return 'lai_muse' if use_muse else 'lop_hoc'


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
    if any(k in low for k in ('sốc', 'trời ơi', 'bất ngờ', 'không thể tin', 'ối', 'hả?!', 'thật á', 'ơ!')):
        return 'shock'
    if any(k in low for k in ('cười', 'haha', 'hihi', 'buồn cười', 'hài', 'đúng luôn')):
        return 'laugh'
    if any(k in low for k in ('bực', 'giận', 'tức', 'quát', 'sai bét')):
        return 'angry'
    if any(k in low for k in ('lo', 'sợ', 'run', 'chết rồi', 'tiêu rồi', 'nguy', 'oan')):
        return 'nervous'
    if any(k in low for k in ('mẹo', 'bí mật', 'chiêu', 'đỉnh', 'thật ra', 'hóa ra', 'bẫy')):
        return 'smugsmile'
    if '?' in low or any(k in low for k in ('tại sao', 'vì sao', 'làm sao', 'nhỉ', 'đoán xem')):
        return 'think'
    if '!' in low:
        return 'beam'
    return 'grin'


def _parse_directing(raw_dir, cast_map):
    out = {'actors': {}, 'cam': '', 'shot': '', 'placard': '', 'shake': False}
    if not raw_dir:
        return out
    for part in raw_dir.split('|'):
        seg = part.strip()
        if not seg:
            continue
        mg = re.match(r'^(goc|shot|co_canh)\s*:\s*(.+)$', seg, re.I)
        if mg:
            out['shot'] = _norm_key(mg.group(2))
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
        'stage_3d': '',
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
            if kn in ('san_khau', 'world', 'stage', 'stage_3d'):
                res['stage_3d'] = val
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
            matched = next((c for c in res['cast'] if c['key'] == kn or _norm_key(c['name']) == kn), None)
            if matched and val:
                res['beats'].append({
                    'speaker': matched['key'],
                    'say': val,
                    'bg_idx': get_bg_idx(cur_scene),
                    'dir_raw': cur_dir,
                })
                cur_dir = ''
                continue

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
        if not bt['speaker'] and res['cast']:
            bt['speaker'] = res['cast'][0]['key'] if len(res['cast']) == 1 else res['cast'][idx % min(2, len(res['cast']))]['key']
    if not res['title'] and res['beats']:
        first_words = VT.strip_display_tags(res['beats'][0]['say']).split()[:9]
        res['title'] = ' '.join(first_words)
    return res


def compute_mouth_env(sig, total_sec, fps=30, sr=44100):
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
    return np.clip((env / p95 - 0.14) / 0.86, 0.0, 1.0)


def build_stage_layout_3d(cast_list, portrait=True):
    """Tọa độ sàn 3D (x, z, scale, flip) nằm gọn trong vùng an toàn trống đồ vật."""
    n = min(3, max(1, len(cast_list)))
    if portrait:
        if n == 1:
            return [(0.0, 0.35, 1.06, 1)]
        if n == 2:
            return [(-0.62, 0.38, 1.02, 1), (0.62, 0.24, 1.02, -1)]
        return [(-0.92, 0.42, 0.94, 1), (0.0, 0.08, 0.98, 1), (0.92, 0.42, 0.94, -1)]
    else:
        if n == 1:
            return [(0.0, 0.32, 1.05, 1)]
        if n == 2:
            return [(-0.98, 0.36, 1.02, 1), (0.98, 0.26, 1.02, -1)]
        return [(-1.24, 0.40, 0.96, 1), (0.0, 0.08, 1.0, 1), (1.24, 0.40, 0.96, -1)]


def _actor_head_y(ch, scale):
    return (1.12 if ch.get('kid') else 1.48) * scale


def compute_arm_pose(expr, speaking, beat_prog, beat_age, ov_l, ov_r, seed=0):
    """Nội suy tư thế tay 3 pha bằng dict {a, b, t} gốc của bean.js để tay cử động mượt liên tục."""
    bank = ARM_SEQS_SPK if speaking else ARM_SEQS_LISTEN
    seqs = bank.get(expr, bank['default'])
    seq = seqs[seed % len(seqs)]

    if speaking:
        p0, p1, p2 = seq
        if beat_prog < 0.24:
            t_b = _smoothstep(beat_prog / 0.24)
            r_dyn = {'a': p0, 'b': p1, 't': round(t_b, 3)}
            l_dyn = {'a': 'hang', 'b': 'hip', 't': round(t_b, 3)} if expr not in ('shock', 'beam') else {'a': 'hang', 'b': 'up', 't': round(t_b, 3)}
        elif beat_prog < 0.62:
            t_b = _smoothstep((beat_prog - 0.24) / 0.38)
            r_dyn = {'a': p1, 'b': p2, 't': round(t_b, 3)}
            l_dyn = 'hip' if expr not in ('shock', 'beam', 'smugsmile') else ('up' if expr == 'shock' else 'cross')
        else:
            t_b = _smoothstep((beat_prog - 0.62) / 0.38)
            r_dyn = {'a': p2, 'b': p1, 't': round(t_b, 3)}
            l_dyn = {'a': 'hip', 'b': 'hang', 't': round(t_b, 3)}
    else:
        p0, p1, p2 = seq
        if beat_prog < 0.34:
            r_dyn = p0
            l_dyn = 'hang'
        elif beat_prog < 0.72:
            t_b = _smoothstep((beat_prog - 0.34) / 0.38)
            r_dyn = {'a': p0, 'b': p1, 't': round(t_b, 3)}
            l_dyn = {'a': 'hang', 'b': 'hip', 't': round(t_b, 3)} if expr in ('shock', 'nervous', 'smugsmile') else 'hang'
        else:
            t_b = _smoothstep((beat_prog - 0.72) / 0.28)
            r_dyn = {'a': p1, 'b': p2, 't': round(t_b, 3)}
            l_dyn = 'hip' if expr in ('smugsmile', 'laugh') else 'hang'

    if ov_r:
        if beat_prog < 0.20:
            arm_r = {'a': 'hang', 'b': ov_r, 't': round(_smoothstep(beat_prog / 0.20), 3)}
        elif beat_prog > 0.72 and speaking:
            alt = 'wave' if ov_r in ('thumb', 'up') else ('point' if ov_r == 'chin' else 'hip')
            arm_r = {'a': ov_r, 'b': alt, 't': round(_smoothstep((beat_prog - 0.72) / 0.28) * 0.65, 3)}
        else:
            arm_r = ov_r
    else:
        arm_r = r_dyn

    if ov_l:
        arm_l = {'a': 'hang', 'b': ov_l, 't': round(_smoothstep(beat_age / 0.24), 3)} if beat_age < 0.24 else ov_l
    else:
        arm_l = l_dyn
    return arm_l, arm_r


def _resolve_shot(bt, bi, n_beats, n_cast, prev_shot, spk_expr):
    dr = bt['dir']
    explicit = SHOT_ALIASES.get(dr.get('shot', ''))
    if explicit:
        return explicit if n_cast >= 2 or explicit != 'ots' else 'closeup'
    legacy = SHOT_ALIASES.get(dr.get('cam', ''))

    if bi == 0:
        return 'wide_intro'
    if bi == n_beats - 1 and n_cast >= 2:
        return 'two_shot_out' if prev_shot != 'two_shot_out' else 'wide'
    if spk_expr in ('shock', 'angry') or dr.get('shake') or legacy == 'dutch_punch':
        return 'dutch_punch' if prev_shot != 'dutch_punch' else 'closeup'
    if spk_expr in ('smugsmile', 'sly', 'beam'):
        cand = 'low_angle' if prev_shot != 'low_angle' else 'closeup'
        return cand
    if legacy in ('closeup', 'ots', 'two_shot', 'wide') and legacy != prev_shot:
        if legacy == 'ots' and n_cast < 2:
            return 'closeup'
        return legacy
    # Tự động xoay vòng không lặp 2 cảnh liền kề
    pool = ['closeup', 'ots', 'two_shot', 'low_angle'] if n_cast >= 2 else ['closeup', 'low_angle', 'wide']
    for offset in range(len(pool)):
        cand = pool[(bi + offset) % len(pool)]
        if cand != prev_shot:
            return cand
    return 'closeup'


def _camera_keys_for_shot(shot_type, bi, spk_pos, lis_pos, spk_hy, lis_hy, portrait):
    sx, sz, sfl = spk_pos
    lx, lz, _lfl = lis_pos
    if shot_type == 'wide_intro':
        if portrait:
            return (
                [0.0, 1.32, 6.35], [0.0, 0.88, 0.28], 43.5, 0.0,
                [0.04 * sfl, 1.28, 5.55], [0.04 * sfl, 0.88, 0.28], 41.5, 0.0,
            )
        return (
            [0.0, 1.48, 4.75], [0.0, 1.02, 0.28], 42.0, 0.0,
            [0.10 * sfl, 1.42, 4.05], [0.06 * sfl, 1.02, 0.28], 40.0, 0.0,
        )
    if shot_type == 'two_shot_out' or shot_type == 'two_shot' or shot_type == 'wide':
        if portrait:
            if shot_type == 'two_shot_out':
                z0, z1 = 5.45, 6.15
                fov0, fov1 = 42.0, 44.0
            else:
                z0, z1 = 5.95, 5.45
                fov0, fov1 = 43.5, 41.5
            look_y = 0.88
            drift = 0.08 if bi % 2 == 0 else -0.08
            cam_y0, cam_y1 = 1.32, 1.30
        else:
            z0, z1 = (3.75, 4.45) if shot_type == 'two_shot_out' else (4.25, 3.85)
            fov0, fov1 = 40.0, 38.0
            look_y = 0.98
            drift = 0.22 if bi % 2 == 0 else -0.22
            cam_y0, cam_y1 = 1.36, 1.34
        return (
            [-drift, cam_y0, z0], [0.0, look_y, 0.28], fov0, -0.5 if bi % 2 == 0 else 0.5,
            [drift, cam_y1, z1], [0.0, look_y, 0.28], fov1, 0.5 if bi % 2 == 0 else -0.5,
        )
    if shot_type == 'dutch_punch':
        dist0, dist1 = (2.75, 2.25) if portrait else (2.75, 2.28)
        roll = 4.6 if sfl > 0 else -4.6
        return (
            [sx + 0.10 * sfl, spk_hy + 0.04, sz + dist0], [sx, spk_hy - 0.14, sz], 34.0, roll * 0.6,
            [sx + 0.04 * sfl, spk_hy + 0.02, sz + dist1], [sx, spk_hy - 0.14, sz], 32.0, roll,
        )
    if shot_type == 'low_angle':
        dist0, dist1 = (2.95, 2.52) if portrait else (2.85, 2.48)
        cam_y = max(0.58, spk_hy - 0.56)
        return (
            [sx + 0.28 * sfl, cam_y, sz + dist0], [sx, spk_hy - 0.06, sz], 37.0, -1.6 * sfl,
            [sx + 0.14 * sfl, cam_y + 0.06, sz + dist1], [sx, spk_hy - 0.08, sz], 35.0, 0.6 * sfl,
        )
    if shot_type == 'ots':
        side = 1.0 if lx >= sx else -1.0
        cx0 = lx + side * (0.36 if portrait else 0.55)
        cx1 = lx + side * (0.28 if portrait else 0.44)
        cz0 = lz + (2.72 if portrait else 2.25)
        cz1 = lz + (2.42 if portrait else 1.98)
        look_x = sx * (0.32 if portrait else 0.48)
        return (
            [cx0, lis_hy + 0.06, cz0], [look_x, spk_hy - 0.12, sz], 40.0 if portrait else 38.0, 0.0,
            [cx1, lis_hy + 0.02, cz1], [sx * (0.48 if portrait else 0.58), spk_hy - 0.12, sz], 38.0 if portrait else 36.0, 0.0,
        )
    # closeup mặc định: gương mặt chiếm ~55-70% màn hình, nằm gọn giữa 25%-52%
    dist0, dist1 = (3.00, 2.55) if portrait else (2.92, 2.48)
    return (
        [sx + 0.16 * sfl, spk_hy + 0.06, sz + dist0], [sx, spk_hy - 0.15, sz], 35.0, 0.0,
        [sx + 0.05 * sfl, spk_hy + 0.03, sz + dist1], [sx, spk_hy - 0.15, sz], 33.0, 0.0,
    )


def plan_choreography(parsed, timeline, portrait=True):
    """Lập kế hoạch góc máy 3D & diễn hoạt từng lượt thoại, đảm bảo không lặp cỡ cảnh liên tiếp."""
    cast = parsed['cast'][:3]
    layout = build_stage_layout_3d(cast, portrait=portrait)
    beats = parsed['beats']
    shot_plan = []
    prev_shot = ''

    for bi, _st, _en in timeline:
        bt = beats[bi]
        dr = bt['dir']
        spk_i = next((i for i, c in enumerate(cast) if c['key'] == bt['speaker']), 0)
        lis_i = next((i for i in range(len(cast)) if i != spk_i), spk_i)
        ov_spk = dr['actors'].get(cast[spk_i]['key'], {})
        spk_expr = ov_spk.get('expr') or _infer_expr(bt['say'])
        if spk_expr not in VALID_EXPRS:
            spk_expr = 'neutral'

        shot_type = _resolve_shot(bt, bi, len(beats), len(cast), prev_shot, spk_expr)
        prev_shot = shot_type

        spk_x, spk_z, spk_sc, spk_fl = layout[spk_i]
        lis_x, lis_z, lis_sc, lis_fl = layout[lis_i]
        spk_hy = _actor_head_y(cast[spk_i], spk_sc)
        lis_hy = _actor_head_y(cast[lis_i], lis_sc)
        # Đặt nhẹ người nói lên trước và người nghe hơi chếch trong góc OTS để có chiều sâu 3D
        sz_eff = spk_z - 0.18 if shot_type == 'ots' else spk_z
        lz_eff = lis_z + 0.36 if shot_type == 'ots' else lis_z

        p0, l0, f0, r0, p1, l1, f1, r1 = _camera_keys_for_shot(
            shot_type, bi, (spk_x, sz_eff, spk_fl), (lis_x, lz_eff, lis_fl), spk_hy, lis_hy, portrait,
        )
        shot_plan.append({
            'bi': bi,
            'shot': shot_type,
            'spk_i': spk_i,
            'lis_i': lis_i,
            'spk_expr': spk_expr,
            'p0': p0, 'l0': l0, 'f0': f0, 'r0': r0,
            'p1': p1, 'l1': l1, 'f1': f1, 'r1': r1,
            'sz_eff': sz_eff,
            'lz_eff': lz_eff,
            'dramatic': shot_type == 'dutch_punch' or bool(dr.get('shake')) or spk_expr in ('shock', 'angry'),
        })
    return layout, shot_plan


def build_frame_states(parsed, timeline, mouth_env, word_timings, total_sec, sub_mode, portrait=True):
    """Sinh trước toàn bộ danh sách state JSON cho mọi frame + 1 frame ảnh bìa sạch."""
    cast = parsed['cast'][:3]
    beats = parsed['beats']
    layout, shot_plan = plan_choreography(parsed, timeline, portrait=portrait)
    beat_words = [VT.strip_display_tags(b['say']).split() for b in beats]
    beat_chunks = [KP.wrap_words(b['say'], 3) for b in beats]

    total_frames = max(1, int(round(total_sec * FPS)))
    frames = []
    cur_i = 0
    n_t = len(timeline)

    for fi in range(total_frames):
        t = fi / FPS
        while cur_i + 1 < n_t and t >= timeline[cur_i][2] + GAP * 0.5:
            cur_i += 1
        bi, st, en = timeline[cur_i]
        bt = beats[bi]
        dr = bt['dir']
        sp = shot_plan[cur_i]
        dur_b = max(0.25, en - st)
        prog = max(0.0, min(1.0, (t - st) / dur_b))
        beat_age = max(0.0, t - st)
        ease_p = _smoothstep(prog)

        talk_amp = float(mouth_env[min(fi, len(mouth_env) - 1)]) if (st <= t <= en) else 0.0
        shake = max(0.0, 1.0 - beat_age / 0.36) if (dr.get('shake') or sp['shot'] == 'dutch_punch') else 0.0
        flash = max(0.0, (1.0 - beat_age / 0.14) * 0.38) if (sp['shot'] == 'dutch_punch' and bi > 0) else 0.0
        speedlines = max(0.0, 1.0 - beat_age / 0.95) if sp['dramatic'] and (sp['shot'] == 'dutch_punch' or sp['spk_expr'] == 'shock') else 0.0

        # Camera keyframe interpolation + handheld breathing + impact kick
        pos = _lerp3(sp['p0'], sp['p1'], ease_p)
        look = _lerp3(sp['l0'], sp['l1'], ease_p)
        fov = _lerp(sp['f0'], sp['f1'], ease_p)
        roll = _lerp(sp['r0'], sp['r1'], ease_p)
        pos[0] += 0.028 * math.sin(t * 1.9) + 0.014 * math.cos(t * 3.1)
        pos[1] += 0.020 * math.cos(t * 1.6)
        if shake > 0.01:
            pos[0] += shake * 0.08 * math.sin(t * 54.0)
            pos[1] += shake * 0.06 * math.cos(t * 62.0)
            roll += shake * 3.4 * math.sin(t * 48.0)

        actors_state = []
        for ci, ch in enumerate(cast):
            bx, bz, sc, fl = layout[ci]
            is_spk = (ci == sp['spk_i']) and (st - 0.05 <= t <= en + 0.08)
            ov = dr['actors'].get(ch['key'], {})
            base_expr = ov.get('expr') or (_infer_expr(bt['say']) if ci == sp['spk_i'] else 'smile')
            if base_expr not in VALID_EXPRS:
                base_expr = 'neutral'
            if ci != sp['spk_i'] and sp['spk_expr'] == 'shock' and 'expr' not in ov:
                base_expr = 'shock'

            # Micro-acting 2 pha biểu cảm trong câu dài >= 1.8s (áp dụng cả khi kịch bản ghi bieu_cam)
            fx_age = beat_age
            if ci == sp['spk_i'] and dur_b >= 1.8 and prog >= 0.56:
                expr = EXPR_PHASE2.get(base_expr, base_expr)
                fx_age = max(0.0, (prog - 0.56) * dur_b)
            elif ci != sp['spk_i'] and prog >= 0.32 and 'expr' not in ov:
                if sp['spk_expr'] in ('smugsmile', 'sly'):
                    expr = 'think'
                elif sp['spk_expr'] == 'laugh':
                    expr = 'laugh'
                elif sp['spk_expr'] == 'angry':
                    expr = 'nervous'
                elif sp['spk_expr'] == 'shock':
                    expr = 'shock'
                else:
                    expr = 'grin' if base_expr == 'smile' else base_expr
                fx_age = max(0.0, (prog - 0.32) * dur_b)
            else:
                expr = base_expr

            # Blocking 3D: Walk-in, tiến tới thách đố, giật lùi khi sốc, nhảy nhún khi cười
            ax = bx
            az = sp['sz_eff'] if ci == sp['spk_i'] else sp['lz_eff']
            walk_ph = None
            jump_y = 0.0

            if bi == 0 and ci == sp['spk_i'] and beat_age < 0.62:
                wt_in = _smoothstep(beat_age / 0.62)
                ax = _lerp(bx - 0.50 * fl, bx, wt_in)
                walk_ph = round((t * 2.35) % 1.0, 3)
            elif is_spk and expr in ('smugsmile', 'sly', 'angry', 'beam'):
                az += 0.24 * _smoothstep(min(1.0, beat_age / 0.35))

            if expr in ('shock', 'nervous'):
                recoil = _smoothstep(min(1.0, beat_age / 0.28))
                az -= 0.32 * recoil
                ax -= 0.16 * fl * recoil
                if beat_age < 0.28:
                    u = beat_age / 0.28
                    jump_y = 0.18 * (4.0 * u * (1.0 - u))
            elif expr in ('laugh', 'beam') and (is_spk or prog > 0.32):
                jump_y = abs(math.sin(t * 8.6 + ci * 1.1)) * 0.095
            elif is_spk:
                jump_y = talk_amp * 0.032

            # Cánh tay chuyển mượt {a, b, t} qua 3 dáng trong mỗi câu
            arm_l, arm_r = compute_arm_pose(expr, is_spk, prog, beat_age, ov.get('L'), ov.get('R') or ov.get('arm'), seed=bi + ci)

            # Đảo mắt tự nhiên: nhìn đối phương, liếc thẳng ra ống kính ở câu khôn/punchline
            if expr in ('smugsmile', 'sly', 'wink') and prog >= 0.42:
                look_dir = 0.0
            elif is_spk:
                look_dir = 0.42 * fl + 0.12 * math.sin(t * 2.4 + ci)
            else:
                look_dir = -0.35 * fl

            breath = 0.016 * math.sin(t * 2.8 + ci * 1.5)
            voice_sq = talk_amp * 0.045 if is_spk else 0.0
            entry_sq = 0.075 * max(0.0, 1.0 - beat_age / 0.16) if is_spk else 0.0
            squash = voice_sq + entry_sq
            blink = ((fi + ci * 47) % 102) in (0, 1, 2)
            head_tilt = (5.5 * math.sin(t * 3.6 + ci) + talk_amp * 2.5) if is_spk else (2.8 * math.sin(t * 1.9 + ci))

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
                'x': round(ax, 4),
                'z': round(az, 4),
                'jumpY': round(jump_y, 4),
                'scale': round(sc * (1.03 if is_spk else 0.97) + breath * 0.25, 4),
                'flip': fl,
                'expr': expr,
                'look': round(look_dir, 3),
                'L': arm_l,
                'R': arm_r,
                'propR': ov.get('propR') or ch.get('propR'),
                'talk': round(talk_amp, 2) if is_spk else 0.0,
                'walk': walk_ph,
                'blink': blink,
                'headTilt': round(head_tilt, 2),
                'squash': round(squash, 3),
                'speaking': is_spk,
                'showFX': is_spk or expr in ('shock', 'angry', 'laugh', 'nervous', 'think', 'beam'),
                'fxAge': round(fx_age, 3),
                'showName': len(cast) > 1 and t < 4.5,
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

        frames.append({
            't': round(t, 3),
            'beatAge': round(beat_age, 3),
            'overall': round(fi / max(1, total_frames - 1), 4),
            'mood': 'dramatic' if sp['dramatic'] else None,
            'cam3d': {
                'pos': [round(v, 4) for v in pos],
                'look': [round(v, 4) for v in look],
                'fov': round(fov, 3),
                'roll': round(roll, 3),
            },
            'flash': round(flash, 3),
            'speedlines': round(speedlines, 3),
            'placard': dr.get('placard') or '',
            'placardAge': round(beat_age, 3),
            'title': parsed['title'] if t < 2.2 else '',
            'actors': actors_state,
            'sub': sub_obj,
            'isThumb': False,
            'quality': 0.88,
        })

    # Dựng 1 state ảnh bìa sạch (TẮT hoàn toàn phụ đề, tiêu đề nhỏ và thanh tiến trình)
    hero_actors = []
    for ci, ch in enumerate(cast):
        bx, bz, sc, fl = layout[ci]
        if ci == 0:
            ex, ar_l, ar_r = 'smugsmile', 'hip', 'point'
        elif ci == 1:
            ex, ar_l, ar_r = 'shock', 'up', 'up'
        else:
            ex, ar_l, ar_r = 'laugh', 'wave', 'hip'
        hero_actors.append({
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
            'x': round(bx * 0.90, 4),
            'z': round(bz, 4),
            'jumpY': 0.0,
            'scale': round(sc * 1.06, 4),
            'flip': fl,
            'expr': ex,
            'look': 0.0,
            'L': ar_l,
            'R': ar_r,
            'propR': ch.get('propR'),
            'talk': 0.0,
            'walk': None,
            'blink': False,
            'headTilt': -4.0 if ci == 0 else 4.0,
            'squash': 0.0,
            'speaking': ci == 0,
            'showFX': True,
            'fxAge': 0.35,
            'showName': False,
        })
    thumb_state = {
        't': 1.5,
        'beatAge': 0.35,
        'overall': 0.0,
        'mood': None,
        'cam3d': {
            'pos': [0.0, 1.32, 5.15 if portrait else 3.45],
            'look': [0.0, 0.96, 0.30],
            'fov': 43.0 if portrait else 38.0,
            'roll': -1.2,
        },
        'flash': 0.0,
        'speedlines': 0.35,
        'placard': '',
        'placardAge': 0.0,
        'title': '',
        'actors': hero_actors,
        'sub': None,
        'isThumb': True,
        'quality': 0.94,
    }
    return frames, thumb_state, shot_plan


def start_local_server(stage_dir):
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {
            **http.server.SimpleHTTPRequestHandler.extensions_map,
            '.js': 'application/javascript',
            '.mjs': 'application/javascript',
            '.ttf': 'font/ttf',
        }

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


def _render_chunk_worker(args):
    """Worker độc lập mở Chromium SwiftShader riêng để dựng song song 1 đoạn frame."""
    wi, port, w, h, world_id, bg_urls, states_slice, out_chunk_mp4, thumb_state, thumb_path = args
    from playwright.sync_api import sync_playwright

    ff = shutil.which('ffmpeg') or KP.FF
    cmd = [
        ff, '-y', '-v', 'error',
        '-f', 'image2pipe', '-vcodec', 'mjpeg', '-r', str(FPS), '-i', '-',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p',
        '-r', str(FPS), '-g', str(FPS), '-keyint_min', str(FPS),
        '-video_track_timescale', '15360',
        out_chunk_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    webgl_flag = False
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    '--no-sandbox',
                    '--disable-dev-shm-usage',
                    '--use-angle=swiftshader',
                    '--enable-unsafe-swiftshader',
                    '--ignore-gpu-blocklist',
                ],
            )
            page = browser.new_page(viewport={'width': w, 'height': h})
            page.on('console', lambda m: print(f'[W{wi} {m.type}] {m.text}', flush=True) if m.type in ('error', 'warning') else None)
            page.on('pageerror', lambda e: print(f'[W{wi} PAGEERR] {e}', flush=True))
            page.goto(f'http://127.0.0.1:{port}/stage.html', wait_until='domcontentloaded')
            init_res = page.evaluate('cfg => window.initStage(cfg)', {'w': w, 'h': h, 'world': world_id, 'bgs': bg_urls})
            webgl_flag = bool(isinstance(init_res, dict) and init_res.get('webgl'))
            page.wait_for_function('() => window.ready === true', timeout=45000)

            for st in states_slice:
                data_url = page.evaluate('s => window.renderFrame(s)', st)
                proc.stdin.write(base64.b64decode(data_url.split(',', 1)[1]))

            if thumb_state is not None and thumb_path:
                data_url = page.evaluate('s => window.renderFrame(s)', thumb_state)
                with open(thumb_path, 'wb') as tf:
                    tf.write(base64.b64decode(data_url.split(',', 1)[1]))

            browser.close()
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f'Worker {wi} FFmpeg lỗi (exit {ret}).')
    return {'wi': wi, 'frames': len(states_slice), 'webgl': webgl_flag}


def render_dau_dau_variant(parsed, world_id, bg_files, clips, timeline, voice_sig, word_timings, wav_path, total_sec, sub_mode, out_mp4, out_cover, w, h, stage_dir, work_dir):
    portrait = h > w
    mouth_env = compute_mouth_env(voice_sig, total_sec, fps=FPS, sr=44100)
    frames, thumb_state, shot_plan = build_frame_states(parsed, timeline, mouth_env, word_timings, total_sec, sub_mode, portrait=portrait)
    total_frames = len(frames)

    srv, port = start_local_server(stage_dir)
    bg_urls = [f'http://127.0.0.1:{port}/{os.path.basename(p)}' for p in bg_files]
    thumb_clean_path = os.path.join(work_dir, f'thumb_clean_{w}x{h}.jpg')

    n_workers = min(4, max(1, os.cpu_count() or 1)) if total_frames >= 60 else 1
    chunk_size = int(math.ceil(total_frames / n_workers))
    tasks = []
    chunk_paths = []
    for wi in range(n_workers):
        a = wi * chunk_size
        b = min(total_frames, a + chunk_size)
        if a >= b:
            continue
        cp = os.path.join(work_dir, f'chunk_{w}x{h}_{wi}.mp4')
        chunk_paths.append(cp)
        tasks.append((
            wi, port, w, h, world_id, bg_urls, frames[a:b], cp,
            thumb_state if wi == 0 else None,
            thumb_clean_path if wi == 0 else None,
        ))

    log(f'Dựng Đầu Đậu 3D [{world_id}] {w}x{h} ({total_sec:.1f}s, {total_frames} frame, {len(chunk_paths)} luồng song song, phụ đề={sub_mode})...')
    try:
        if len(chunk_paths) == 1:
            results = [_render_chunk_worker(tasks[0])]
        else:
            ctx = multiprocessing.get_context('spawn')
            with ctx.Pool(processes=len(chunk_paths)) as pool:
                results = pool.map(_render_chunk_worker, tasks)
    finally:
        srv.shutdown()

    webgl_used = all(r.get('webgl') for r in results)
    log(f'Hoàn tất render {sum(r["frames"] for r in results)} frame (WebGL 3D={webgl_used}).')

    concat_txt = os.path.join(work_dir, f'concat_{w}x{h}.txt')
    with open(concat_txt, 'w', encoding='utf-8') as f:
        for cp in chunk_paths:
            safe_p = cp.replace('\\', '/')
            f.write(f"file '{safe_p}'\n")
    subprocess.run([
        KP.FF, '-y', '-v', 'error',
        '-f', 'concat', '-safe', '0', '-i', concat_txt,
        '-i', wav_path,
        '-map', '0:v:0', '-map', '1:a:0',
        '-c:v', 'copy',
        '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart',
        out_mp4,
    ], check=True)

    if os.path.exists(thumb_clean_path):
        thumb_pil = Image.open(thumb_clean_path).convert('RGB')
    else:
        thumb_pil = make_cartoon_bg_fallback(0, w, h)
    badge = SK.load_brand_kit()['name'] if SK._is_edu_thitong(parsed['title'] + ' ' + parsed['cta']) else ''
    SK.make_viral_thumbnail(
        thumb_pil,
        parsed['title'],
        out_cover,
        w,
        h,
        punch_line='XEM NGAY CÚ TWIST!' if len(parsed['beats']) >= 3 else '',
        badge=badge,
        font_loader=KP.font_load,
    )
    return {'webgl': webgl_used, 'shots': [s['shot'] for s in shot_plan]}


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
    explicit_stage = job.get('stage_3d') or parsed.get('stage_3d') or 'auto'
    world_id = detect_world_preset(parsed['backgrounds'], parsed['title'], explicit_stage=explicit_stage, use_muse=want_muse)

    log(f'Đầu Đậu 3D: "{parsed["title"]}" | sân khấu={world_id} | {len(beats)} lượt | {len(parsed["cast"])} nhân vật | khung={khung}')

    with tempfile.TemporaryDirectory() as work:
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
        for i, (bt, c) in enumerate(zip(beats, clips)):
            if i > 0:
                whoosh_times.append(max(0.0, t - GAP * 0.5))
            if bt['dir'].get('placard') or bt['dir'].get('shake'):
                pop_times.append(t + 0.16)
            dur = max(0.95, len(c) / sr)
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
                gain = 0.045 * (max(0.0, min(100.0, float(nhac_vol))) / 50.0)
                mix = mix + bgm * gain

        if want_foley:
            whoosh = KP.synth_whoosh(sr=sr)
            pop = KP.synth_pop(sr=sr)
            for wt in whoosh_times:
                KP.overlay_sfx(mix, whoosh, wt, 0.025, sr=sr)
            for pt in pop_times:
                KP.overlay_sfx(mix, pop, pt, 0.040, sr=sr)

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

        # Đóng gói toàn bộ mã nguồn web 3D vào thư mục cục bộ cho HTTP server
        stage_dir = os.path.join(work, 'stage')
        os.makedirs(os.path.join(stage_dir, 'lib'), exist_ok=True)
        for fn in ('stage.html', 'stage3d.js', 'worlds3d.js', 'bean.js', 'bean_extras.js', 'vn_cast.js'):
            shutil.copyfile(os.path.join(WEB_DIR, fn), os.path.join(stage_dir, fn))
        shutil.copyfile(os.path.join(WEB_DIR, 'lib', 'three.module.js'), os.path.join(stage_dir, 'lib', 'three.module.js'))
        if os.path.exists(FONT_FILE):
            shutil.copyfile(FONT_FILE, os.path.join(stage_dir, 'Montserrat.ttf'))

        # Chỉ gọi Muse khi dùng chế độ lai_muse (làm mờ nhẹ DoF để không xung đột nét mực 3D)
        bg_files = []
        muse_ok = 0
        if world_id == 'lai_muse' and want_muse and MUSE.available():
            style_base = parsed['style'] or 'warm hand-drawn 2D cartoon background illustration, soft gouache, storybook style'
            style_full = f'{style_base}, no people, no human characters, empty foreground floor space, no text, no numbers, no watermark'
            bg_path = os.path.join(stage_dir, 'bg_0.jpg')
            try:
                im = MUSE.call_muse_scene(parsed['backgrounds'][0], style=style_full, aspect='ngang', timeout=120)
                im = im.convert('RGB').filter(ImageFilter.GaussianBlur(radius=4.5))
                im.save(bg_path, quality=88)
                bg_files.append(bg_path)
                muse_ok = 1
                log('Muse nền lai_muse: OK (đã làm mờ DoF 4.5px)')
            except Exception as e:
                log(f'Muse nền lỗi ({e}), dùng bầu trời ấm mặc định.')

        base = KP.slug(parsed['title'])
        file_doc, file_ngang = '', ''
        meta_doc = None
        if khung in ('doc', 'ca_hai'):
            file_doc = base + '.mp4'
            meta_doc = render_dau_dau_variant(
                parsed, world_id, bg_files, clips, timeline, voice_sig, word_timings, wav_out, total_sec, sub_mode,
                os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'), 1080, 1920, stage_dir, work,
            )
        if khung in ('ngang', 'ca_hai'):
            file_ngang = base + '_ngang_16x9.mp4'
            meta_ng = render_dau_dau_variant(
                parsed, world_id, bg_files, clips, timeline, voice_sig, word_timings, wav_out, total_sec, sub_mode,
                os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'), 1920, 1080, stage_dir, work,
            )
            if meta_doc is None:
                meta_doc = meta_ng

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
            'world': world_id,
            'webgl': bool(meta_doc and meta_doc.get('webgl')),
            'shots': (meta_doc or {}).get('shots', []),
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
        log('HOÀN TẤT ĐẦU ĐẬU 3D:', file_doc or '-', '|', file_ngang or '-', f'| world={world_id} | webgl={info["webgl"]} | {total_sec:.1f}s | QA={qa_m["pass"]}')


if __name__ == '__main__':
    multiprocessing.freeze_support()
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
