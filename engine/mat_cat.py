# -*- coding: utf-8 -*-
"""Hoạt hình Mặt cắt 2D Lai (/mat-cat) — 6 mô-đun cơ học Vector + nền tranh Muse + bố cục 3 tầng.
Tích hợp 5 nâng cấp: Nhân vật Comic 2D có khớp + Rough.js nét tay (#1), Vật lý Matter.js (#2),
19 chuyển động / 16 hiệu ứng / số đếm / thanh chương / đồng bộ từ Whisper / chuyển cảnh (#3),
Flubber biến hình SVG + Sticker Lottie (#4), và rối nhân vật Muse biến dạng lưới 2D (#5).
Chạy: python engine/mat_cat.py job.json out_dir
"""
import base64
import hashlib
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
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import kham_pha as KP
import lam_video as LV
import muse as MU
import puppet_warp as PW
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
MAX_PARTS = 8

VALID_MODULES = ('nha_phao', 'hang_dong', 'to_moi', 'gieng_nuoc', 'ruong_bac_thang', 'de_song', 'muse')
VALID_PALETTES = ('tan_hoa', 'sa_mac', 'dai_duong', 'dong_que', 'khoa_hoc')
VALID_DAYS = ('dat', 'bien', 'co_the', 'ky_thuat', 'hoc_duong')
VALID_COS = ('toan_canh', 'can_canh', 'cat_ngang')
VALID_SUB_MOTIONS = (
    'noi_nuoc', 'chay_ngang', 'bom_nhip', 'bay_luon', 'roi_xuong',
    'xoay_tron', 'lac_lu', 'rung_lac', 'bat_nay', 'truot_doc',
    'phong_to', 'cat_mo', 'nen_gian', 'quy_dao', 'song_luon',
    'do_nghieng', 'keo_day', 'moc_len', 'tach_doi',
)
VALID_PART_MOTIONS = ('tinh',) + VALID_SUB_MOTIONS
VALID_EFFECTS = (
    'mua', 'khoi', 'gio', 'nong_lanh', 'set', 'nang',
    'bot_khi', 'lua', 'hat_chay', 'tia_sang', 'vong_lan',
    'la_roi', 'tuyet', 'phan_hoa', 'nhay_nhiet', 'net_tay',
)
VALID_CAMS = (
    'tinh', 'zoom_in', 'zoom_out', 'pan_trai', 'pan_phai',
    'punch_in', 'zoom_chu_thich', 'nghieng_nhe', 'rung',
)
VALID_ROLES = ('nong_dan', 'hoc_sinh', 'ky_su', 'bac_si', 'dan_thuong')
VALID_ACTIONS = (
    'chi_tay', 'di_bo', 'chay', 'lam_viec', 'vac_do', 'vay_chao',
    'nhay_len', 'ngoi_hoc', 'leo_doc', 'boi_loi', 'suy_nghi', 'om_dau',
)
VALID_EXPRS = ('cuoi', 'ngac_nhien', 'lo_lang', 'tu_tin', 'giai_thich')
VALID_POS = ('trai', 'giua', 'phai')
VALID_PHYSICS = ('hat_roi', 'tuong_do', 'bap_benh', 'con_lac', 'bong_nay')
VALID_MORPH_SHAPES = (
    'giot_nuoc', 'may', 'tia_set', 'ngoi_nha', 'trai_tim', 'rang',
    'cay', 'banh_rang', 'mat_troi', 'ca', 'ngon_lua', 'bong_den',
)
VALID_STICKERS = ('bong_den', 'trai_tim', 'canh_bao', 'ngoi_sao', 'tich_xanh', 'dong_ho')
VALID_TRANSITIONS = ('cat', 'mo_dan', 'truot_ngang', 'zoom_xuyen')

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

MUSE_PUPPET_STYLE = (
    'Draw ONE single full-body front-facing standing 2D comic character with arms slightly apart from torso and legs clearly separated so limbs are easy to rig. '
    'Bold thick dark ink outlines (#1b1714), clean flat cel-shaded colors, pure solid white background (#FFFFFF) with generous white margins on all sides. '
    'NO props blocking body, NO ground shadow, NO scenery, NO text, NO watermark.'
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


def _parse_xy(raw, default_x=0.5, default_y=0.45):
    nums = re.findall(r'\d+(?:[.,]\d+)?', str(raw or ''))
    if len(nums) < 2:
        return default_x, default_y
    x = float(nums[0].replace(',', '.'))
    y = float(nums[1].replace(',', '.'))
    if x > 1.0 or y > 1.0:
        x, y = x / 100.0, y / 100.0
    return round(max(0.05, min(0.95, x)), 3), round(max(0.10, min(0.90, y)), 3)


def _parse_callout(val):
    """Nhãn @ x,y -> tx,ty | tu: <từ khóa> (tọa độ chuẩn hóa 0..1)."""
    s = str(val or '').strip()
    if not s:
        return None
    tu = ''
    parts_pipe = [p.strip() for p in s.split('|') if p.strip()]
    main_part = parts_pipe[0]
    for seg in parts_pipe[1:]:
        if ':' in seg:
            k, v = seg.split(':', 1)
            if _norm_key(k) in ('tu', 'word', 'keyword', 'kw'):
                tu = v.strip()[:32]
    if '@' not in main_part:
        obj = {'text': main_part[:28], 'x': 0.5, 'y': 0.42, 'tx': None, 'ty': None}
        if tu:
            obj['tu'] = tu
        return obj
    label, rest = main_part.split('@', 1)
    label = label.strip()[:28]
    if not label:
        return None
    arrow_parts = re.split(r'->|→', rest, maxsplit=1)
    p1 = re.findall(r'\d+(?:[.,]\d+)?', arrow_parts[0])
    if len(p1) < 2:
        obj = {'text': label, 'x': 0.5, 'y': 0.42, 'tx': None, 'ty': None}
        if tu:
            obj['tu'] = tu
        return obj
    x, y = _parse_xy(arrow_parts[0], 0.5, 0.42)
    tx, ty = None, None
    if len(arrow_parts) > 1 and len(re.findall(r'\d+(?:[.,]\d+)?', arrow_parts[1])) >= 2:
        tx, ty = _parse_xy(arrow_parts[1], x, y)
    obj = {
        'text': label,
        'x': round(max(0.10, min(0.90, x)), 3),
        'y': round(max(0.18, min(0.70, y)), 3),
        'tx': tx,
        'ty': ty,
    }
    if tu:
        obj['tu'] = tu
    return obj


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


def _parse_part_decl(val):
    """<ten> = <English description on pure white bg>."""
    s = str(val or '').strip()
    if not s:
        return None, None
    if '=' in s:
        lhs, rhs = s.split('=', 1)
    elif '|' in s:
        lhs, rhs = s.split('|', 1)
    elif ':' in s:
        lhs, rhs = s.split(':', 1)
    else:
        return None, None
    name = _norm_key(lhs)[:32]
    desc = rhs.strip()[:260]
    if not name or not desc:
        return None, None
    return name, desc


def _parse_part_use(val):
    """<ten> [@ x,y] [| DONG: <motion>] [| co: 0.35..1.8] [| doi_sang: <ten2>] [| luc: 0.5]"""
    parts = [p.strip() for p in str(val or '').split('|') if p.strip()]
    if not parts:
        return None
    head = parts[0]
    x, y = 0.50, 0.55
    if '@' in head:
        raw_name, xy_raw = head.split('@', 1)
        x, y = _parse_xy(xy_raw, 0.50, 0.55)
    else:
        raw_name = head
    name = _norm_key(raw_name)[:32]
    if not name:
        return None
    x = round(max(0.12, min(0.88, x)), 3)
    y = round(max(0.22, min(0.78, y)), 3)
    motion = 'tinh'
    scale = 1.0
    swap_to = ''
    swap_at = 0.50
    for seg in parts[1:]:
        if ':' not in seg:
            sn = _norm_key(seg)
            if sn in VALID_PART_MOTIONS:
                motion = sn
            continue
        k, v = seg.split(':', 1)
        kn, vn = _norm_key(k), _norm_key(v)
        if kn in ('dong', 'hanh_dong', 'motion') and vn in VALID_PART_MOTIONS:
            motion = vn
        elif kn in ('co', 'scale'):
            m = re.search(r'\d+(?:[.,]\d+)?', v)
            if m:
                scale = round(max(0.35, min(1.8, float(m.group(0).replace(',', '.')))), 2)
        elif kn in ('doi_sang', 'swap', 'bien', 'to'):
            swap_to = vn[:32]
        elif kn in ('luc', 'at', 'moc'):
            m = re.search(r'\d+(?:[.,]\d+)?', v)
            if m:
                lv = float(m.group(0).replace(',', '.'))
                if lv > 1.0:
                    lv /= 100.0
                swap_at = round(max(0.10, min(0.90, lv)), 3)
    return {
        'name': name,
        'x': x,
        'y': y,
        'motion': motion,
        'scale': scale,
        'swap_to': swap_to,
        'swap_at': swap_at,
    }


def _parse_character(val):
    """role | hanh_dong: ... | bieu_cam: ... | vi_tri: ... | co: ..."""
    parts = [p.strip() for p in str(val or '').split('|') if p.strip()]
    if not parts:
        return None
    rn = _norm_key(parts[0])
    role = rn if rn in VALID_ROLES else 'dan_thuong'
    ch = {'role': role, 'action': 'vay_chao', 'expr': 'cuoi', 'pos': 'trai', 'scale': 1.0}
    for seg in parts[1:]:
        if ':' not in seg:
            sn = _norm_key(seg)
            if sn in VALID_ACTIONS:
                ch['action'] = sn
            elif sn in VALID_EXPRS:
                ch['expr'] = sn
            elif sn in VALID_POS:
                ch['pos'] = sn
            continue
        k, v = seg.split(':', 1)
        kn, vn = _norm_key(k), _norm_key(v)
        if kn in ('hanh_dong', 'dong', 'action') and vn in VALID_ACTIONS:
            ch['action'] = vn
        elif kn in ('bieu_cam', 'cam_xuc', 'expr') and vn in VALID_EXPRS:
            ch['expr'] = vn
        elif kn in ('vi_tri', 'pos') and vn in VALID_POS:
            ch['pos'] = vn
        elif kn in ('co', 'scale'):
            m = re.search(r'\d+(?:[.,]\d+)?', v)
            if m:
                ch['scale'] = round(max(0.6, min(1.8, float(m.group(0).replace(',', '.')))), 2)
    return ch


def _parse_puppet(val):
    """<English character desc> | DONG: vay_tay | vi_tri: giua"""
    parts = [p.strip() for p in str(val or '').split('|') if p.strip()]
    if not parts:
        return '', 'vay_tay', 'giua'
    desc = parts[0][:260]
    action = 'vay_tay'
    pos = 'giua'
    for seg in parts[1:]:
        if ':' not in seg:
            sn = _norm_key(seg)
            if sn in PW.VALID_PUPPET_ACTIONS:
                action = sn
            elif sn in VALID_POS:
                pos = sn
            continue
        k, v = seg.split(':', 1)
        kn, vn = _norm_key(k), _norm_key(v)
        if kn in ('dong', 'hanh_dong', 'action') and vn in PW.VALID_PUPPET_ACTIONS:
            action = vn
        elif kn in ('vi_tri', 'pos') and vn in VALID_POS:
            pos = vn
    return desc, action, pos


def _parse_morph(val):
    """shapeA -> shapeB [@ x,y] [| mau: ...]"""
    s = str(val or '').strip()
    if not s:
        return None
    color = '#38bdf8'
    if '|' in s:
        s, rest = s.split('|', 1)
        if ':' in rest:
            _, cv = rest.split(':', 1)
            cn = _norm_key(cv)
            color = ARROW_COLORS.get(cn, cv.strip() if re.match(r'^#[0-9a-fA-F]{6}$', cv.strip()) else '#38bdf8')
        else:
            cn = _norm_key(rest)
            color = ARROW_COLORS.get(cn, color)
    x, y = 0.80, 0.34
    if '@' in s:
        s, xy_raw = s.split('@', 1)
        x, y = _parse_xy(xy_raw, 0.80, 0.34)
    parts = re.split(r'->|→', s, maxsplit=1)
    if len(parts) < 2:
        return None
    a, b = _norm_key(parts[0]), _norm_key(parts[1])
    if a not in VALID_MORPH_SHAPES or b not in VALID_MORPH_SHAPES:
        return None
    return {'from': a, 'to': b, 'x': x, 'y': y, 'color': color}


def _parse_sticker(val):
    """name [@ x,y] [| co: ...]"""
    s = str(val or '').strip()
    if not s:
        return None
    scale = 1.0
    if '|' in s:
        s, rest = s.split('|', 1)
        m = re.search(r'\d+(?:[.,]\d+)?', rest)
        if m:
            scale = round(max(0.5, min(1.8, float(m.group(0).replace(',', '.')))), 2)
    x, y = 0.80, 0.34
    if '@' in s:
        s, xy_raw = s.split('@', 1)
        x, y = _parse_xy(xy_raw, 0.80, 0.34)
    name = _norm_key(s)
    if name not in VALID_STICKERS:
        return None
    return {'name': name, 'x': x, 'y': y, 'scale': scale}


def _parse_counter(val):
    """from -> to [unit]"""
    s = str(val or '').strip()
    if not s:
        return None
    parts = re.split(r'->|→', s, maxsplit=1)
    if len(parts) < 2:
        return None
    m1 = re.search(r'-?\d+(?:[.,]\d+)?', parts[0].replace(' ', ''))
    rhs = parts[1].strip()
    m2 = re.search(r'-?\d+(?:[.,]\d+)?', rhs)
    if not m1 or not m2:
        return None
    def _num(tok):
        clean = tok.replace(',', '.') if tok.count('.') <= 1 and tok.count(',') <= 1 else tok.replace('.', '').replace(',', '')
        return float(clean)
    unit = rhs[m2.end():].strip()[:24]
    prefix = parts[0][:parts[0].find(m1.group(0))].strip()[:12] if m1.group(0) in parts[0] else ''
    return {'from': _num(m1.group(0)), 'to': _num(m2.group(0)), 'unit': unit, 'prefix': prefix}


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
        kn, vv = _norm_key(k), v.strip()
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


_IMG_PERSON_RE = re.compile(
    r'\b(farmer|villager|villagers|person|people|man|woman|child|children|student|students|worker|engineer|doctor|boy|girl|family|homeowner)\b',
    re.I,
)
_STYLE_BOILERPLATE_PATTERNS = (
    r'2d vietnamese(?:\s+educational)?\s+comic(?:\s+book)?\s+illustration',
    r'bold(?:\s+thick)?\s+dark\s+ink\s+outlines(?:\s*\(#1b1714\))?',
    r'clean(?:\s+simple)?\s+flat\s+cel-shaded(?:\s+colors)?',
    r'not\s+realistic',
    r'not\s+painterly',
    r'not\s+cluttered',
    r'plain\s+open(?:\s+sky|\s+empty)?(?:\s+backdrop|\s+sky)?\s+in\s+top\s+24%',
    r'no\s+speech\s+bubbles',
    r'no\s+text',
    r'no\s+letters',
    r'no\s+numbers',
    r'no\s+watermark',
    r'no\s+borders',
)


def _dedupe_muse_img_prompt(img_prompt):
    """Loại bỏ cụm style lặp lại trong ẢNH: để không làm loãng MUSE_COMIC_STYLE chuẩn."""
    s = str(img_prompt or '').strip()
    if not s:
        return ''
    cleaned = s
    for pat in _STYLE_BOILERPLATE_PATTERNS:
        cleaned = re.sub(pat, '', cleaned, flags=re.I)
    cleaned = re.sub(r'\s*,\s*(?:,\s*)+', ', ', cleaned)
    cleaned = re.sub(r'^[,\s;.-]+|[,\s;.-]+$', '', cleaned).strip()
    return cleaned if len(cleaned) >= 12 else s


def parse_script(text, use_muse=True):
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[\u2060\ufffc\u200b\ufeff]', '', text)
    text = re.sub(r'(?m)^[ \t]*```.*$', '', text).replace('**', '')

    res = {'title': '', 'brand': '', 'palette': 'tan_hoa', 'day': 'dat', 'style': '', 'khung': '', 'voice': '', 'nhac': '', 'parts': {}, 'scenes': []}
    cur = None

    def flush():
        nonlocal cur
        if not cur:
            return
        say = ' '.join(cur['says']).strip()
        if not (say or cur['heading'] or cur['img'] or cur['character'] or cur['puppet'] or cur['uses']):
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
        # Tự chống trùng nhân vật & chồng huy hiệu trên cảnh Muse
        char_obj = cur['character']
        stickers = cur['stickers'][:2]
        if mod == 'muse':
            if char_obj and _IMG_PERSON_RE.search(cur['img'] or ''):
                char_obj = None
            if cur['morph'] and stickers:
                mx, my = float(cur['morph']['x']), float(cur['morph']['y'])
                stickers = [
                    st for st in stickers
                    if ((float(st['x']) - mx) ** 2 + (float(st['y']) - my) ** 2) ** 0.5 >= 0.28
                ]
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
            'character': char_obj,
            'puppet': cur['puppet'],
            'puppet_action': cur['puppet_action'],
            'puppet_pos': cur['puppet_pos'],
            'physics': cur['physics'],
            'morph': cur['morph'],
            'stickers': stickers,
            'counter': cur['counter'],
            'trans': cur['trans'],
            'water_from': cur['water_from'],
            'water_to': cur['water_to'],
            'effects': cur['effects'],
            'callouts': cur['callouts'][:3],
            'arrows': cur['arrows'][:4],
            'uses': cur['uses'][:3],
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
                'character': None, 'puppet': '', 'puppet_action': 'vay_tay', 'puppet_pos': 'giua',
                'physics': '', 'morph': None, 'stickers': [], 'counter': None, 'trans': 'cat',
                'water_from': None, 'water_to': None, 'effects': [],
                'callouts': [], 'arrows': [], 'uses': [], 'cam': 'zoom_in', 'says': [],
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
                res['title'] = val; continue
            if kn in ('tieu_de', 'td') and cur is None and not res['scenes'] and not res['title']:
                res['title'] = val; continue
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
                res['style'] = val; continue
            if kn in ('nhan', 'brand', 'thuong_hieu') and cur is None:
                res['brand'] = val; continue
            if kn == 'khung' and cur is None:
                res['khung'] = val; continue
            if kn in ('giong', 'voice') and cur is None:
                res['voice'] = val; continue
            if kn in ('nhac', 'music') and cur is None:
                res['nhac'] = val; continue
            if kn in ('bo_phan', 'part', 'kit', 'phu_kien'):
                pname, pdesc = _parse_part_decl(val)
                if pname and pdesc and (pname in res['parts'] or len(res['parts']) < MAX_PARTS):
                    res['parts'][pname] = pdesc
                continue
            if kn in ('dung', 'use', 'gan'):
                pu = _parse_part_use(val)
                if pu:
                    ensure()['uses'].append(pu)
                continue
            if kn in ('tieu_de', 'td', 'heading'):
                c = ensure()
                if c['heading'] or c['says']:
                    flush(); c = ensure()
                c['heading'] = val; continue
            if kn in ('canh', 'scene'):
                c = ensure()
                if c['says'] or c['heading']:
                    flush(); c = ensure()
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
            if kn in ('nhan_vat', 'char', 'character'):
                ch = _parse_character(val)
                if ch:
                    ensure()['character'] = ch
                continue
            if kn in ('nhan_vat_muse', 'puppet', 'roi_muse'):
                desc, act, pos = _parse_puppet(val)
                if desc:
                    c = ensure()
                    c['puppet'] = desc
                    c['puppet_action'] = act
                    c['puppet_pos'] = pos
                continue
            if kn in ('vat_ly', 'physics'):
                pv = _norm_key(val)
                if pv in VALID_PHYSICS:
                    ensure()['physics'] = pv
                continue
            if kn in ('bien_hinh', 'morph'):
                mp = _parse_morph(val)
                if mp:
                    ensure()['morph'] = mp
                continue
            if kn in ('sticker', 'icon'):
                st = _parse_sticker(val)
                if st:
                    ensure()['stickers'].append(st)
                continue
            if kn in ('so_dem', 'counter', 'dem_so'):
                ct = _parse_counter(val)
                if ct:
                    ensure()['counter'] = ct
                continue
            if kn in ('chuyen', 'chuyen_canh', 'trans', 'transition'):
                tv = _norm_key(val)
                if tv in VALID_TRANSITIONS:
                    ensure()['trans'] = tv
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
                ensure()['img'] = val; continue
            if kn in ('nuoc', 'water'):
                wf, wt = _parse_water(val)
                c = ensure()
                c['water_from'], c['water_to'] = wf, wt
                continue
            if kn in ('hieu_ung', 'fx', 'effect', 'effects'):
                effs = [_norm_key(x) for x in re.split(r'[,;|]+', val) if x.strip()]
                c = ensure()
                if 'rung_lac' in effs and c['cam'] == 'zoom_in':
                    c['cam'] = 'rung'
                c['effects'] = [e for e in effs if e in VALID_EFFECTS]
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


def _compute_mouth_env(voice_sig, total_sec, fps=FPS, sr=44100):
    n_frames = max(1, int(round(total_sec * fps)))
    if voice_sig is None or len(voice_sig) == 0:
        return np.zeros(n_frames, dtype=np.float32)
    hop = max(1, int(round(sr / fps)))
    env = np.zeros(n_frames, dtype=np.float32)
    for fi in range(n_frames):
        a = fi * hop
        b = min(len(voice_sig), a + hop)
        if b > a:
            env[fi] = float(np.sqrt(np.mean(voice_sig[a:b] ** 2) + 1e-12))
    p95 = float(np.percentile(env, 95)) if len(env) else 1.0
    if p95 < 1e-4:
        return np.zeros(n_frames, dtype=np.float32)
    return np.clip((env / p95 - 0.15) / 0.85, 0.0, 1.0)


def _resolve_callout_timings(scenes, scene_words, word_timings, timeline):
    """Khớp mốc hiện CHÚ THÍCH: theo từ khóa Whisper (`tu:`) và trả về danh sách pop_times."""
    pop_times = []
    for si, st, en in timeline:
        sc = scenes[si]
        dur = max(0.4, en - st)
        words_norm = [_norm_key(wd) for wd in (scene_words[si] if si < len(scene_words) else [])]
        wt = word_timings[si] if (word_timings and si < len(word_timings)) else None
        for k, co in enumerate(sc.get('callouts', [])):
            default_prog = 0.12 + k * 0.14
            rp = default_prog
            kw = _norm_key(co.get('tu', ''))
            if kw and words_norm:
                kw_toks = [x for x in kw.split('_') if x]
                match_idx = None
                for wi in range(len(words_norm)):
                    if kw_toks and words_norm[wi] == kw_toks[0]:
                        if len(kw_toks) == 1 or words_norm[wi:wi + len(kw_toks)] == kw_toks:
                            match_idx = wi
                            break
                    elif kw in words_norm[wi]:
                        match_idx = wi
                        break
                if match_idx is not None:
                    if wt and match_idx < len(wt):
                        rp = max(0.04, min(0.86, float(wt[match_idx][0]) / dur))
                    else:
                        rp = max(0.04, min(0.86, match_idx / float(max(1, len(words_norm)))))
            co['reveal_prog'] = round(rp, 3)
            pop_times.append(st + rp * dur)
    return pop_times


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


def _asset_hash(kind, prompt, aspect=''):
    norm = ' '.join(str(prompt or '').split())
    return hashlib.sha1(f'{kind}|{aspect}|{norm}'.encode('utf-8')).hexdigest()[:16]


def _write_assets_cache(stage_dir, manifest, out_zip):
    if not manifest:
        return False
    files = sorted({os.path.basename(v) for v in manifest.values() if v})
    kept = [fn for fn in files if os.path.isfile(os.path.join(stage_dir, fn))]
    if not kept:
        return False
    with zipfile.ZipFile(out_zip, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('asset_manifest.json', json.dumps(manifest, ensure_ascii=False, indent=1))
        for fn in kept:
            zf.write(os.path.join(stage_dir, fn), arcname=fn)
    return True


def _load_reuse_manifest(reuse_dir):
    if not reuse_dir or not os.path.isdir(reuse_dir):
        return {}
    mf_path = os.path.join(reuse_dir, 'asset_manifest.json')
    if not os.path.isfile(mf_path):
        return {}
    try:
        data = json.load(open(mf_path, encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def generate_muse_images(scenes, style, aspect, stage_dir, use_muse, parts_defs=None, reuse_dir=''):
    """Vẽ nền Comic 2D, chủ thể, rối Muse (#5) và bộ phận tái sử dụng (#2) kèm tái dùng cache (#3)."""
    images_map = {}
    subjects_map = {}
    puppets_map = {}
    parts_map = {}
    new_manifest = {}
    reused_ok = 0
    muse_calls = 0

    if not use_muse:
        for sc in scenes:
            if sc['module'] == 'muse':
                sc['module'] = guess_module_from_text(sc['heading'] + ' ' + sc['say'])
        return {
            'images': images_map, 'subjects': subjects_map, 'puppets': puppets_map, 'parts': parts_map,
            'manifest': new_manifest,
            'stats': {'muse_ok': 0, 'subjects_ok': 0, 'puppets_ok': 0, 'parts_ok': 0, 'reused_ok': 0, 'muse_calls': 0},
        }

    reuse_manifest = _load_reuse_manifest(reuse_dir)
    mu_avail = MU.available()

    def _try_reuse(h, dst_fn):
        nonlocal reused_ok
        cached = reuse_manifest.get(h)
        if not cached:
            return False
        bn = os.path.basename(str(cached))
        if not bn.lower().endswith(('.jpg', '.jpeg', '.png')):
            return False
        src = os.path.join(reuse_dir, bn)
        if not os.path.isfile(src):
            return False
        shutil.copyfile(src, os.path.join(stage_dir, dst_fn))
        new_manifest[h] = dst_fn
        reused_ok += 1
        return True

    full_style = f'{MUSE_COMIC_STYLE}, {style}' if style else MUSE_COMIC_STYLE
    for i, sc in enumerate(scenes):
        if sc['module'] == 'muse' and sc['img']:
            co_cue = CO_PROMPTS.get(sc.get('co', 'toan_canh'), CO_PROMPTS['toan_canh'])
            no_people = ', clean empty stage foreground with NO people and NO characters' if (sc.get('character') or sc.get('puppet')) else ''
            scene_desc = _dedupe_muse_img_prompt(sc['img'])
            full_prompt = f'{co_cue} {scene_desc}{no_people}'
            fn = f'bg_{i}.jpg'
            h = _asset_hash('bg', f'{full_style}|{full_prompt}', aspect)
            if _try_reuse(h, fn):
                log(f'Tái dùng ảnh nền cảnh {i + 1} từ cache ({h}).')
                images_map[str(i)] = '/' + fn
            elif mu_avail:
                try:
                    log(f'Gọi Muse Comic cảnh {i + 1} [{sc.get("co", "toan_canh")}]: {scene_desc[:70]}...')
                    im = MU.call_muse_scene(full_prompt, style=full_style, aspect=aspect, timeout=120)
                    im.convert('RGB').save(os.path.join(stage_dir, fn), quality=90)
                    images_map[str(i)] = '/' + fn
                    new_manifest[h] = fn
                    muse_calls += 1
                except Exception as e:
                    log(f'Muse cảnh {i + 1} lỗi ({e}) -> fallback mô-đun vector.')
                    sc['module'] = guess_module_from_text(sc['heading'] + ' ' + sc['say'])
            else:
                sc['module'] = guess_module_from_text(sc['heading'] + ' ' + sc['say'])

        if sc.get('subject'):
            prompt_sub = f'{MUSE_SUBJECT_STYLE}\n\nSubject: {sc["subject"]}'
            sfn = f'sub_{i}.png'
            h = _asset_hash('sub', prompt_sub, '1:1')
            if _try_reuse(h, sfn):
                log(f'Tái dùng chủ thể cảnh {i + 1} từ cache ({h}).')
                subjects_map[str(i)] = '/' + sfn
            elif mu_avail:
                try:
                    log(f'Gọi Muse Chủ thể cảnh {i + 1} [{sc.get("sub_motion", "noi_nuoc")}]: {sc["subject"][:60]}...')
                    im_s = MU.call_muse(prompt_sub, size='1024x1024', timeout=120, background='white')
                    cut = XK.remove_bg(im_s, tol=38)
                    cut.convert('RGBA').save(os.path.join(stage_dir, sfn))
                    subjects_map[str(i)] = '/' + sfn
                    new_manifest[h] = sfn
                    muse_calls += 1
                except Exception as e:
                    log(f'Chủ thể cảnh {i + 1} lỗi ({e}) -> bỏ qua lớp tách nền.')

        if sc.get('puppet'):
            prompt_pup = f'{MUSE_PUPPET_STYLE}\n\nCharacter: {sc["puppet"]}'
            pfn = f'puppet_{i}.png'
            act = sc.get('puppet_action', 'vay_tay')
            h = _asset_hash(f'pup:{act}', prompt_pup, '1:1')
            if _try_reuse(h, pfn):
                log(f'Tái dùng rối Muse cảnh {i + 1} từ cache ({h}).')
                puppets_map[str(i)] = '/' + pfn
            elif mu_avail:
                try:
                    log(f'Gọi Muse Rối cảnh {i + 1} [{act}]: {sc["puppet"][:60]}...')
                    im_p = MU.call_muse(prompt_pup, size='1024x1024', timeout=120, background='white')
                    cut_p = XK.remove_bg(im_p, tol=38)
                    sheet = PW.animate_cutout_spritesheet(cut_p, action=act, n_frames=12, frame_size=512)
                    sheet.save(os.path.join(stage_dir, pfn))
                    puppets_map[str(i)] = '/' + pfn
                    new_manifest[h] = pfn
                    muse_calls += 1
                except Exception as e:
                    log(f'Rối Muse cảnh {i + 1} lỗi ({e}) -> bỏ qua rối.')

    parts_defs = parts_defs or {}
    used_names = []
    seen = set()
    ref_set = set()
    for sc in scenes:
        for u in sc.get('uses', []):
            if u.get('name'):
                ref_set.add(u['name'])
            if u.get('swap_to'):
                ref_set.add(u['swap_to'])
    for pname in parts_defs:
        if pname in ref_set and pname not in seen and len(used_names) < MAX_PARTS:
            used_names.append(pname)
            seen.add(pname)

    for pname in used_names:
        style_cue = f' Style cue: {style[:180]}.' if style else ''
        prompt_part = f'{MUSE_SUBJECT_STYLE}{style_cue}\n\nSubject: {parts_defs[pname]}'
        fn = f'part_{pname}.png'
        h = _asset_hash('part', prompt_part, '1:1')
        if _try_reuse(h, fn):
            log(f'Tái dùng bộ phận "{pname}" từ cache ({h}).')
            parts_map[pname] = '/' + fn
        elif mu_avail:
            try:
                log(f'Gọi Muse Bộ phận "{pname}": {parts_defs[pname][:60]}...')
                im_p = MU.call_muse(prompt_part, size='1024x1024', timeout=120, background='white')
                cut_p = XK.remove_bg(im_p, tol=38)
                cut_p.convert('RGBA').save(os.path.join(stage_dir, fn))
                parts_map[pname] = '/' + fn
                new_manifest[h] = fn
                muse_calls += 1
            except Exception as e:
                log(f'Bộ phận "{pname}" lỗi ({e}) -> bỏ qua.')

    return {
        'images': images_map,
        'subjects': subjects_map,
        'puppets': puppets_map,
        'parts': parts_map,
        'manifest': new_manifest,
        'stats': {
            'muse_ok': len(images_map),
            'subjects_ok': len(subjects_map),
            'puppets_ok': len(puppets_map),
            'parts_ok': len(parts_map),
            'reused_ok': reused_ok,
            'muse_calls': muse_calls,
        },
    }


def _make_qa_scenes_sheet(items, out_path, portrait=True):
    """Ghép lưới ảnh QA lớn (1 khung rõ/cảnh kèm tên cảnh & nguồn Muse/Vector)."""
    if not items:
        return False
    n = len(items)
    cols = min(3 if portrait else 2, n)
    rows = (n + cols - 1) // cols
    cell_w = 540 if portrait else 720
    tw, th = items[0]['img'].size
    cell_h = max(240, int(round(cell_w * (th / max(1.0, float(tw))))))
    hdr_h = 40
    pad = 12
    W = cols * cell_w + (cols + 1) * pad
    H = rows * (cell_h + hdr_h) + (rows + 1) * pad
    sheet = Image.new('RGB', (W, H), (22, 18, 15))
    draw = ImageDraw.Draw(sheet)
    try:
        fnt = KP.font_load(21)
    except Exception:
        fnt = ImageFont.load_default()

    for i, it in enumerate(items):
        r, c = divmod(i, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + hdr_h + pad)
        draw.rectangle((x, y, x + cell_w, y + hdr_h), fill=(36, 30, 26))
        src_tag = 'Muse' if it.get('is_muse') else 'Vector'
        title = f'Cảnh {it["scene_idx"] + 1}: {it["heading"] or "(không tiêu đề)"}  [{src_tag}]'
        draw.text((x + 12, y + 9), title[:48], fill=(255, 212, 59), font=fnt)
        tile = it['img'].resize((cell_w, cell_h), Image.LANCZOS)
        sheet.paste(tile, (x, y + hdr_h))

    sheet.save(out_path, quality=88)
    return True


def render_variant(parsed, timeline, word_timings, mouth_env, wav_path, total_sec, sub_mode, palette, day_type, brand_kit, images_map, subjects_map, puppets_map, stickers_needed, out_mp4, out_cover, w, h, stage_dir, dna=None, parts_map=None, qa_scenes_path=''):
    from playwright.sync_api import sync_playwright

    scenes = parsed['scenes']
    scene_words = [VT.strip_display_tags(sc['say']).split() for sc in scenes]
    scene_chunks = [KP.wrap_words(sc['say'], 3) for sc in scenes]

    def _build_sub_obj(si, st, en, t):
        if sub_mode == 'off' or not (st - 0.04 <= t <= en + 0.12):
            return None
        dur_s = max(0.4, en - st)
        words = scene_words[si]
        wt = word_timings[si] if (word_timings and si < len(word_timings)) else None
        rel_t = max(0.0, t - st)
        if sub_mode == 'pop':
            pick = SK.select_pop_word_state(words, wt, rel_t, dur_s)
            if pick is None:
                return None
            wi, w_sc = pick
            w_txt = words[wi]
            return {'mode': 'pop', 'text': w_txt, 'accent': bool(re.search(r'[?!\d]', w_txt) or wi % 5 == 4), 'scale': w_sc}
        chunks = scene_chunks[si]
        if not chunks:
            return None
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
        return {
            'mode': 'viral', 'text': txt,
            'words': ch_words, 'active_idx': active_idx,
            'accent': bool(re.search(r'[?!\d]', txt)), 'scale': 1.0,
        }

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
    thumb_pil = None
    has_qa_scenes = False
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
                'puppets': puppets_map, 'parts': parts_map or {}, 'stickers': stickers_needed,
                'scene_count': len(scenes), 'dna': dna or {},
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
                mouth = float(mouth_env[fi]) if (mouth_env is not None and fi < len(mouth_env)) else 0.0
                sub_obj = _build_sub_obj(si, st, en, t)

                data_url = page.evaluate('s => window.renderFrame(s)', {
                    't': round(t, 3),
                    'prog': round(prog, 4),
                    'scene_dur': round(dur_s, 3),
                    'overall': round(fi / max(1, total_frames - 1), 4),
                    'scene_idx': si,
                    'scene': sc,
                    'mouth': round(mouth, 3),
                    'sub': sub_obj,
                    'quality': 0.90,
                })
                jpg_bytes = base64.b64decode(data_url.split(',', 1)[1])
                proc.stdin.write(jpg_bytes)
                if thumb_pil is None:
                    thumb_pil = Image.open(io.BytesIO(jpg_bytes)).convert('RGB')

            _, st0, en0 = timeline[0]
            dur0 = max(0.4, en0 - st0)
            t_th = st0 + dur0 * 0.55
            th_url = page.evaluate('s => window.renderFrame(s)', {
                't': round(t_th, 3),
                'prog': 0.55,
                'scene_dur': round(dur0, 3),
                'overall': 0.1,
                'scene_idx': 0,
                'scene': scenes[0],
                'mouth': 0.0,
                'sub': None,
                'hide_chrome': True,
                'skip_trans': True,
                'quality': 0.92,
            })
            thumb_pil = Image.open(io.BytesIO(base64.b64decode(th_url.split(',', 1)[1]))).convert('RGB')

            if qa_scenes_path:
                qa_items = []
                for si, st, en in timeline:
                    dur_s = max(0.4, en - st)
                    tq = st + dur_s * 0.58
                    sub_q = _build_sub_obj(si, st, en, tq)
                    q_url = page.evaluate('s => window.renderFrame(s)', {
                        't': round(tq, 3),
                        'prog': 0.58,
                        'scene_dur': round(dur_s, 3),
                        'overall': round((si + 0.58) / max(1, len(scenes)), 4),
                        'scene_idx': si,
                        'scene': scenes[si],
                        'mouth': 0.0,
                        'sub': sub_q,
                        'hide_chrome': False,
                        'skip_trans': True,
                        'quality': 0.88,
                    })
                    q_im = Image.open(io.BytesIO(base64.b64decode(q_url.split(',', 1)[1]))).convert('RGB')
                    qa_items.append({
                        'scene_idx': si,
                        'heading': scenes[si].get('heading', ''),
                        'is_muse': scenes[si].get('module') == 'muse' and str(si) in images_map,
                        'img': q_im,
                    })
                has_qa_scenes = _make_qa_scenes_sheet(qa_items, qa_scenes_path, portrait=(h > w))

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
    return has_qa_scenes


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
    dna = job.get('render_dna') if isinstance(job.get('render_dna'), dict) else {}
    style_override = str(job.get('style_override') or '').strip()
    if style_override and not parsed.get('style'):
        parsed['style'] = style_override
    tts_rate = str(dna.get('tts_rate') or '+0%')
    dna_trans = str(dna.get('transition_default') or '')
    if dna_trans in VALID_TRANSITIONS:
        for i, sc in enumerate(scenes):
            if i > 0 and sc.get('trans', 'cat') == 'cat':
                sc['trans'] = dna_trans

    want_tighten = job.get('tighten', True)
    want_foley = job.get('foley', True)

    log(f'Mặt cắt Comic 2D: "{parsed["title"]}" | {len(scenes)} cảnh | day={day_type} | palette={palette} | khung={khung} | muse={use_muse} | dna={bool(dna)} | rate={tts_rate}')

    with tempfile.TemporaryDirectory() as work:
        say_texts = [LV.clean_say(sc['say']) for sc in scenes]
        try:
            wavs = LV.tts_all(say_texts, voice, work, rate=tts_rate)
        except Exception as e:
            if str(voice).startswith('edge:'):
                fb_voice = 'auto:nam' if 'namminh' in str(voice).lower() else 'auto:nu'
                log(f'Edge-TTS lỗi ({type(e).__name__}) -> tự chuyển sang VieNeu-TTS ({fb_voice}).')
                wavs = LV.tts_all(say_texts, fb_voice, work, rate=tts_rate)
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
        whoosh_times = []
        for i, c in enumerate(clips):
            if i > 0:
                whoosh_times.append(max(0.0, t - GAP * 0.5))
            dur = max(3.0, len(c) / sr)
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
        total_sec = len(voice_sig) / sr

        # Căn Whisper sớm để đồng bộ cả chú thích (`tu:`), Foley pop lẫn phụ đề Karaoke
        try:
            word_timings, sub_sync = KP.align_clips_whisper(clips, scenes) if sub_mode != 'off' else (None, 'off')
        except Exception as e:
            log(f'Bỏ qua align Whisper ({e}) -> dùng chia tỉ lệ.')
            word_timings, sub_sync = None, 'proportional'
        scene_words = [VT.strip_display_tags(sc['say']).split() for sc in scenes]
        pop_times = _resolve_callout_timings(scenes, scene_words, word_timings, timeline)
        mouth_env = _compute_mouth_env(voice_sig, total_sec, fps=FPS, sr=sr)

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

        stage_dir = os.path.join(work, 'stage')
        os.makedirs(stage_dir, exist_ok=True)
        shutil.copyfile(os.path.join(WEB_DIR, 'stage.html'), os.path.join(stage_dir, 'stage.html'))
        for sub_dir in ('vendor', 'lottie'):
            src_d = os.path.join(WEB_DIR, sub_dir)
            if os.path.isdir(src_d):
                shutil.copytree(src_d, os.path.join(stage_dir, sub_dir), dirs_exist_ok=True)
        if os.path.exists(FONT_FILE):
            shutil.copyfile(FONT_FILE, os.path.join(stage_dir, 'Montserrat.ttf'))

        aspect = 'ngang' if khung == 'ngang' else 'doc'
        reuse_dir = str(job.get('reuse_cache_dir') or os.environ.get('REUSE_CACHE_DIR') or '').strip()
        assets_res = generate_muse_images(
            scenes, parsed['style'], aspect, stage_dir, use_muse,
            parts_defs=parsed.get('parts'), reuse_dir=reuse_dir,
        )
        images_map = assets_res['images']
        subjects_map = assets_res['subjects']
        puppets_map = assets_res['puppets']
        parts_map = assets_res['parts']
        ast_stats = assets_res['stats']
        has_cache = _write_assets_cache(stage_dir, assets_res['manifest'], os.path.join(out_dir, 'assets_cache.zip'))
        stickers_needed = sorted({
            st['name'] for sc in scenes for st in sc.get('stickers', []) if st.get('name') in VALID_STICKERS
        })

        base = KP.slug(parsed['title'])
        file_doc, file_ngang = '', ''
        qa_scenes_out = os.path.join(out_dir, 'qa_scenes.jpg')
        has_qa_scenes = False
        if khung in ('doc', 'ca_hai'):
            file_doc = base + '.mp4'
            has_qa_scenes = render_variant(
                parsed, timeline, word_timings, mouth_env, wav_out, total_sec, sub_mode, palette, day_type, bk,
                images_map, subjects_map, puppets_map, stickers_needed,
                os.path.join(out_dir, file_doc), os.path.join(out_dir, 'bia.jpg'), 1080, 1920, stage_dir,
                dna=dna, parts_map=parts_map, qa_scenes_path=qa_scenes_out,
            )
        if khung in ('ngang', 'ca_hai'):
            file_ngang = base + '_ngang_16x9.mp4'
            q_ngang = '' if has_qa_scenes else qa_scenes_out
            ok_ng = render_variant(
                parsed, timeline, word_timings, mouth_env, wav_out, total_sec, sub_mode, palette, day_type, bk,
                images_map, subjects_map, puppets_map, stickers_needed,
                os.path.join(out_dir, file_ngang), os.path.join(out_dir, 'bia_ngang.jpg'), 1920, 1080, stage_dir,
                dna=dna, parts_map=parts_map, qa_scenes_path=q_ngang,
            )
            if q_ngang:
                has_qa_scenes = ok_ng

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
            'muse_ok': ast_stats['muse_ok'], 'subjects_ok': ast_stats['subjects_ok'],
            'puppets_ok': ast_stats['puppets_ok'], 'parts_ok': ast_stats['parts_ok'],
            'reused_ok': ast_stats['reused_ok'], 'muse_calls': ast_stats['muse_calls'],
            'reuse_from': str(job.get('reuse_from') or ''),
            'sub_mode': sub_mode, 'sub_sync': sub_sync, 'used_dna': bool(dna),
            'tighten': bool(want_tighten), 'seconds': round(total_sec, 1),
            'has_sheet': bool(has_sheet), 'has_qa_scenes': bool(has_qa_scenes),
            'has_assets_cache': bool(has_cache), 'has_kenh': True,
            'qa': qa_m, 'qa_audio': qa_audio,
            'dang_kenh': dang_kenh, 'script': job.get('script', ''),
        }
        with open(os.path.join(out_dir, 'info.json'), 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        log('HOÀN TẤT MẶT CẮT COMIC 2D:', file_doc or '-', '|', file_ngang or '-',
            f'| {total_sec:.1f}s | day={day_type} | muse={ast_stats["muse_ok"]} | sub={ast_stats["subjects_ok"]} | pup={ast_stats["puppets_ok"]} | parts={ast_stats["parts_ok"]} | reused={ast_stats["reused_ok"]} | calls={ast_stats["muse_calls"]} | QA={qa_m["pass"]}')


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
