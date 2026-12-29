# -*- coding: utf-8 -*-
"""Gọi API Muse (chuẩn OpenAI /v1/images/generations) để tạo hình minh họa
cho mục Vẽ tay, tự tách nền và lưu vào engine/assets/kho/.
Đọc cấu hình từ biến môi trường: MUSE_URL, MUSE_KEY, MUSE_MODEL.
"""
import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request

from PIL import Image

import xu_ly_kho as XK

HERE = os.path.dirname(os.path.abspath(__file__))
KHO = os.path.join(HERE, 'assets', 'kho')
META_PATH = os.path.join(KHO, '_tu_khoa.json')

STYLE_PROMPT = (
    'Draw ONE simple, clean, flat 2D hand-drawn marker doodle illustration for an educational whiteboard explainer video. '
    'Bold clean dark ink outlines, simple flat pastel colors (#2046AA, #D62632, #EE8014, soft grey, natural skin tone). '
    'No shading, no gradients, no shadows. '
    'Pure solid pure-white background (#FFFFFF), centered with generous empty white margins on all sides. '
    'NO text, NO letters, NO numbers, NO logos, NO watermark, NO frame, NO border anywhere (books, signs, and screens stay blank). '
    'Understand the Vietnamese concept and draw ONE clear iconic scene or object representing it.'
)

SCENE_STYLE_DEFAULT = (
    'Cinematic documentary photography, natural sunlight, vivid rich colors, sharp focus, high detail, '
    'atmospheric depth, full-bleed edge-to-edge composition, NO text, NO letters, NO numbers, NO subtitles, '
    'NO logos, NO watermark, NO borders.'
)


def _cfg():
    return (
        os.environ.get('MUSE_URL', '').strip(),
        os.environ.get('MUSE_KEY', '').strip(),
        os.environ.get('MUSE_MODEL', '').strip() or 'muse-web/muse-image',
    )


def available():
    url, key, _ = _cfg()
    return bool(url and key)


def build_prompt(desc, context='', style=''):
    desc = (desc or '').strip()
    context = (context or '').strip()
    style = (style or '').strip()
    lines = [STYLE_PROMPT]
    if style:
        lines.append(f'Theme / art direction (keep white background, no text): {style[:180]}')
    lines.append(f'Subject: {desc}')
    if context:
        lines.append(f'Context (do NOT render any words): {context[:220]}')
    return '\n\n'.join(lines)


def _post_json(url, key, payload, timeout=120):
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=data,
        method='POST',
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {key}',
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def call_muse(prompt, size='1024x1024', timeout=120, background='white'):
    """Trả về PIL Image đã tải từ API Muse. Không bao giờ đưa URL/KEY vào thông báo lỗi."""
    url, key, model = _cfg()
    if not url or not key:
        raise RuntimeError('Thiếu biến môi trường MUSE_URL hoặc MUSE_KEY.')
    payload = {
        'model': model,
        'prompt': prompt,
        'n': 1,
        'size': size,
        'output_format': 'png',
        'quality': 'auto',
        'background': background,
        'watermark': False,
    }
    try:
        res = _post_json(url, key, payload, timeout=timeout)
    except urllib.error.HTTPError as e:
        body = ''
        try:
            body = e.read().decode('utf-8', errors='replace')[:300]
        except Exception:
            pass
        if e.code == 400 and 'size' in body.lower() and size != 'auto':
            payload['size'] = 'auto'
            res = _post_json(url, key, payload, timeout=timeout)
        else:
            raise RuntimeError(f'Muse HTTP {e.code}') from None
    except urllib.error.URLError as e:
        raise RuntimeError(f'Không kết nối được Muse ({type(e.reason).__name__})') from None
    except Exception as e:
        raise RuntimeError(f'Lỗi gọi Muse ({type(e).__name__})') from None

    items = res.get('data') if isinstance(res, dict) else None
    if not items or not isinstance(items[0], dict):
        raise RuntimeError('Phản hồi Muse không có trường data[0].')
    first = items[0]
    if first.get('b64_json'):
        raw = base64.b64decode(first['b64_json'])
    elif first.get('url'):
        try:
            with urllib.request.urlopen(first['url'], timeout=timeout) as resp:
                raw = resp.read()
        except Exception as e:
            raise RuntimeError(f'Không tải được ảnh trả về từ Muse ({type(e).__name__})') from None
    else:
        raise RuntimeError('Phản hồi Muse thiếu b64_json và url.')
    return Image.open(io.BytesIO(raw))


def call_muse_scene(desc, style='', aspect='doc', timeout=120):
    """Tạo 1 ảnh tràn khung (không tách nền) cho mục Khám phá."""
    size = '1024x1792' if aspect == 'doc' else ('1792x1024' if aspect == 'ngang' else '1024x1024')
    parts = [SCENE_STYLE_DEFAULT]
    if (style or '').strip():
        parts.append(f'Theme / visual style: {style.strip()[:260]}')
    parts.append(f'Scene (do NOT render any text, letters, numbers, logos, or watermark): {(desc or "").strip()[:500]}')
    return call_muse('\n\n'.join(parts), size=size, timeout=timeout, background='auto')


def _load_meta():
    if os.path.exists(META_PATH):
        try:
            return json.load(open(META_PATH, encoding='utf-8'))
        except Exception:
            return {}
    return {}


def _save_meta(meta):
    os.makedirs(KHO, exist_ok=True)
    with open(META_PATH, 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)


def generate_to_kho(desc, name=None, extra_kws=(), context='', style='', timeout=120):
    """Tạo 1 ảnh bằng Muse, tách nền, lưu vào engine/assets/kho/<slug>.png và cập nhật _tu_khoa.json."""
    label = (name or desc or 'muse_img').strip()[:60]
    key = XK.slug(label)
    if key == 'hinh':
        key = 'muse_' + XK.slug(desc or 'img')[:40]
    prompt = build_prompt(desc or label, context=context, style=style)
    im = call_muse(prompt, timeout=timeout)
    out = XK.remove_bg(im)
    os.makedirs(KHO, exist_ok=True)
    XK.save_small(out, os.path.join(KHO, key + '.png'))
    meta = _load_meta()
    kws = [label.lower()] + [str(k).strip().lower() for k in (extra_kws or ()) if str(k).strip()]
    meta[key] = {'ten': label, 'tu_khoa': list(dict.fromkeys(kws)), 'muse': True}
    _save_meta(meta)
    return key


def main():
    if not available():
        print('Thiếu MUSE_URL hoặc MUSE_KEY', file=sys.stderr)
        sys.exit(1)
    if len(sys.argv) >= 3 and sys.argv[1] == '--batch-env':
        raw = os.environ.get(sys.argv[2], '').strip()
        if not raw:
            print('Không có dữ liệu lô ảnh.')
            return
        items = json.loads(raw)
        if not isinstance(items, list):
            raise RuntimeError('Dữ liệu lô ảnh phải là mảng JSON.')
        items = items[:10]
        style = os.environ.get('MUSE_STYLE', '').strip()
        ok = 0
        for i, it in enumerate(items, 1):
            t = str((it or {}).get('t', '')).strip()[:60]
            y = str((it or {}).get('y', '')).strip()[:200]
            if not t:
                continue
            try:
                key = generate_to_kho(y or t, name=t, context=y, style=style)
                print(f'[{i}/{len(items)}] OK -> {key} ({t})')
                ok += 1
            except Exception as e:
                print(f'[{i}/{len(items)}] LỖI ({t}): {e}', file=sys.stderr)
        print(f'Hoàn tất Muse: {ok}/{len(items)} hình.')
        if items and ok == 0:
            sys.exit(1)
        return
    raise RuntimeError('Cách dùng: python engine/muse.py --batch-env MUSE_ITEMS')


if __name__ == '__main__':
    main()
