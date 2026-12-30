# -*- coding: utf-8 -*-
"""Gọi API Muse (chuẩn OpenAI /v1/images/generations) để tạo hình minh họa
cho mục Vẽ tay, tự tách nền và lưu vào engine/assets/kho/.
Hỗ trợ nhiều endpoint dự phòng qua MUSE_ENDPOINTS (JSON array) hoặc
MUSE_URL, MUSE_KEY, MUSE_MODEL (cách nhau dấu phẩy).
"""
import base64
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request

from PIL import Image

import xu_ly_kho as XK

HERE = os.path.dirname(os.path.abspath(__file__))
KHO = os.path.join(HERE, 'assets', 'kho')
META_PATH = os.path.join(KHO, '_tu_khoa.json')
DEFAULT_MODEL = 'muse-web/muse-image'
_DEAD_ENDPOINTS = set()
_PERMANENT_ERR_RE = re.compile(r'quota|limit|exhaust|credit|balance|unauthorized|forbidden|disabled', re.I)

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


class _EndpointError(RuntimeError):
    def __init__(self, msg, permanent=False):
        super().__init__(msg)
        self.permanent = bool(permanent)


def _split_csv(raw):
    return [x.strip() for x in str(raw or '').split(',') if x.strip()]


def endpoints():
    """Trả danh sách (url, key, model) đã khử trùng theo thứ tự ưu tiên."""
    out = []
    seen = set()

    def _add(url, key, model):
        u = str(url or '').strip()
        k = str(key or '').strip()
        m = str(model or '').strip() or DEFAULT_MODEL
        if not u or not k:
            return
        ep = (u, k, m)
        if ep not in seen:
            seen.add(ep)
            out.append(ep)

    raw_json = os.environ.get('MUSE_ENDPOINTS', '').strip()
    if raw_json:
        try:
            items = json.loads(raw_json)
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict):
                        _add(it.get('url'), it.get('key'), it.get('model'))
        except Exception:
            pass

    urls = _split_csv(os.environ.get('MUSE_URL', ''))
    keys = _split_csv(os.environ.get('MUSE_KEY', ''))
    models = _split_csv(os.environ.get('MUSE_MODEL', '')) or [DEFAULT_MODEL]
    if urls and keys:
        n = max(len(urls), len(keys), len(models))
        for i in range(n):
            u = urls[i] if i < len(urls) else urls[-1]
            k = keys[i] if i < len(keys) else keys[-1]
            m = models[i] if i < len(models) else models[-1]
            _add(u, k, m)
    return out


def available():
    return bool(endpoints())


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


def _call_single(url, key, model, prompt, size='1024x1024', timeout=120, background='white'):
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
        if e.code in (400, 422) and (size != 'auto' or background != 'auto'):
            payload['size'] = 'auto'
            payload['background'] = 'auto'
            try:
                res = _post_json(url, key, payload, timeout=timeout)
            except urllib.error.HTTPError as e2:
                body2 = ''
                try:
                    body2 = e2.read().decode('utf-8', errors='replace')[:300]
                except Exception:
                    pass
                perm = e2.code in (401, 402, 403, 429) or bool(_PERMANENT_ERR_RE.search(body2))
                raise _EndpointError(f'Muse HTTP {e2.code}', permanent=perm) from None
            except urllib.error.URLError as e2:
                raise _EndpointError(f'Không kết nối được Muse ({type(e2.reason).__name__})') from None
            except Exception as e2:
                raise _EndpointError(f'Lỗi gọi Muse ({type(e2).__name__})') from None
        else:
            perm = e.code in (401, 402, 403, 429) or bool(_PERMANENT_ERR_RE.search(body))
            raise _EndpointError(f'Muse HTTP {e.code}', permanent=perm) from None
    except urllib.error.URLError as e:
        raise _EndpointError(f'Không kết nối được Muse ({type(e.reason).__name__})') from None
    except Exception as e:
        raise _EndpointError(f'Lỗi gọi Muse ({type(e).__name__})') from None

    items = res.get('data') if isinstance(res, dict) else None
    if not items or not isinstance(items[0], dict):
        raise _EndpointError('Phản hồi Muse không có trường data[0].')
    first = items[0]
    if first.get('b64_json'):
        try:
            raw = base64.b64decode(first['b64_json'])
        except Exception as e:
            raise _EndpointError(f'Lỗi giải mã ảnh Muse ({type(e).__name__})') from None
    elif first.get('url'):
        try:
            with urllib.request.urlopen(first['url'], timeout=timeout) as resp:
                raw = resp.read()
        except Exception as e:
            raise _EndpointError(f'Không tải được ảnh trả về từ Muse ({type(e).__name__})') from None
    else:
        raise _EndpointError('Phản hồi Muse thiếu b64_json và url.')
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        return im
    except Exception as e:
        raise _EndpointError(f'Ảnh Muse bị hỏng ({type(e).__name__})') from None


def call_muse(prompt, size='1024x1024', timeout=120, background='white'):
    """Gọi lần lượt các endpoint Muse/Gemini/ChatGPT dự phòng. Không bao giờ đưa URL/KEY vào log hay lỗi."""
    eps = endpoints()
    if not eps:
        raise RuntimeError('Thiếu cấu hình MUSE_ENDPOINTS hoặc MUSE_URL / MUSE_KEY.')

    candidates = [ep for ep in eps if ep not in _DEAD_ENDPOINTS]
    if not candidates:
        _DEAD_ENDPOINTS.clear()
        candidates = list(eps)

    total = len(eps)
    errs = []
    for pos, ep in enumerate(candidates):
        url, key, model = ep
        idx = eps.index(ep) + 1
        try:
            im = _call_single(url, key, model, prompt, size=size, timeout=timeout, background=background)
            if idx > 1:
                print(f'Muse dự phòng #{idx}/{total} ({model}): OK', flush=True)
            return im
        except _EndpointError as e:
            errs.append(f'#{idx}({model}): {e}')
            if e.permanent:
                _DEAD_ENDPOINTS.add(ep)
            if pos + 1 < len(candidates):
                nxt_ep = candidates[pos + 1]
                nxt_idx = eps.index(nxt_ep) + 1
                print(f'Muse #{idx}/{total} ({model}) lỗi ({e}) -> chuyển sang #{nxt_idx}/{total} ({nxt_ep[2]})...', flush=True)
    raise RuntimeError('Tất cả endpoint Muse đều lỗi: ' + ' | '.join(errs))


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
        print('Thiếu cấu hình MUSE_ENDPOINTS hoặc MUSE_URL / MUSE_KEY', file=sys.stderr)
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
