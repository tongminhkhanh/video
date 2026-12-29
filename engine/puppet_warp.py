# -*- coding: utf-8 -*-
"""Bộ biến dạng lưới 2D nhẹ cho nhân vật Muse tách nền (cảm hứng AnimatedDrawings).
Chạy thuần CPU bằng NumPy + OpenCV (có fallback NumPy bilinear khi thiếu cv2) dưới 2s/nhân vật.
"""
import math

import numpy as np
from PIL import Image

try:
    import cv2
except Exception:
    cv2 = None

VALID_PUPPET_ACTIONS = ('vay_tay', 'di_bo', 'nhay_mua', 'chay', 'giai_thich')


def _bilinear_sample_rgba(src, map_x, map_y):
    """Fallback lấy mẫu song tuyến bằng NumPy khi môi trường không cài OpenCV."""
    h, w, _ = src.shape
    x0 = np.floor(map_x).astype(np.int32)
    y0 = np.floor(map_y).astype(np.int32)
    dx = (map_x - x0).astype(np.float32)[..., None]
    dy = (map_y - y0).astype(np.float32)[..., None]

    valid = (map_x >= 0) & (map_x <= w - 1) & (map_y >= 0) & (map_y <= h - 1)
    cx0 = np.clip(x0, 0, w - 1)
    cx1 = np.clip(x0 + 1, 0, w - 1)
    cy0 = np.clip(y0, 0, h - 1)
    cy1 = np.clip(y0 + 1, 0, h - 1)

    p00 = src[cy0, cx0].astype(np.float32)
    p10 = src[cy0, cx1].astype(np.float32)
    p01 = src[cy1, cx0].astype(np.float32)
    p11 = src[cy1, cx1].astype(np.float32)

    out = (
        p00 * (1.0 - dx) * (1.0 - dy)
        + p10 * dx * (1.0 - dy)
        + p01 * (1.0 - dx) * dy
        + p11 * dx * dy
    )
    out[~valid] = 0.0
    return np.clip(out, 0, 255).astype(np.uint8)


def _action_pose(action, ph, ch):
    """Trả về góc xoay (rad, chiều kim đồng hồ) và độ dịch (dx, dy) cho 6 vùng khớp."""
    s1 = math.sin(ph)
    c1 = math.cos(ph)
    s2 = math.sin(2.0 * ph)
    abs_s = abs(s1)

    body_dx = 0.0
    body_dy = 0.0
    pose = {
        'head': (0.0, 0.0, 0.0),
        'torso': (0.0, 0.0, 0.0),
        'arm_l': (0.0, 0.0, 0.0),
        'arm_r': (0.0, 0.0, 0.0),
        'leg_l': (0.0, 0.0, 0.0),
        'leg_r': (0.0, 0.0, 0.0),
    }

    if action == 'di_bo':
        body_dy = -0.025 * ch * abs_s
        pose['torso'] = (0.045 * s1, 0.0, 0.0)
        pose['head'] = (-0.03 * s1 + 0.025 * s2, 0.0, 0.0)
        pose['arm_l'] = (0.24 * s1, 0.0, 0.0)
        pose['arm_r'] = (-0.24 * s1, 0.0, 0.0)
        pose['leg_l'] = (-0.22 * s1, 0.0, 0.0)
        pose['leg_r'] = (0.22 * s1, 0.0, 0.0)
    elif action == 'chay':
        body_dy = -0.048 * ch * abs_s
        pose['torso'] = (0.095 + 0.04 * s1, 0.0, 0.0)
        pose['head'] = (-0.04 + 0.03 * s2, 0.0, 0.0)
        pose['arm_l'] = (0.36 * s1, 0.0, 0.0)
        pose['arm_r'] = (-0.36 * s1, 0.0, 0.0)
        pose['leg_l'] = (-0.32 * s1, 0.0, 0.0)
        pose['leg_r'] = (0.32 * s1, 0.0, 0.0)
    elif action == 'nhay_mua':
        body_dy = -0.078 * ch * abs_s
        body_dx = 0.018 * ch * s1
        pose['torso'] = (0.055 * s1, 0.0, 0.0)
        pose['head'] = (-0.06 * s1, 0.0, 0.0)
        pose['arm_l'] = (0.32 * abs_s + 0.14 * s1, 0.0, 0.0)
        pose['arm_r'] = (-0.32 * abs_s + 0.14 * s1, 0.0, 0.0)
        pose['leg_l'] = (0.14 * s1, 0.0, 0.0)
        pose['leg_r'] = (-0.14 * s1, 0.0, 0.0)
    elif action == 'giai_thich':
        body_dy = -0.014 * ch * (0.5 - 0.5 * c1)
        pose['torso'] = (0.03 * s1, 0.0, 0.0)
        pose['head'] = (0.065 * s1, 0.0, 0.0)
        pose['arm_l'] = (0.20 + 0.14 * s1, 0.0, 0.0)
        pose['arm_r'] = (-0.28 + 0.18 * math.sin(ph + 0.8), 0.0, 0.0)
        pose['leg_l'] = (0.02 * s1, 0.0, 0.0)
        pose['leg_r'] = (-0.02 * s1, 0.0, 0.0)
    else:  # vay_tay
        body_dy = -0.016 * ch * (0.5 - 0.5 * math.cos(2.0 * ph))
        pose['torso'] = (0.028 * s1, 0.0, 0.0)
        pose['head'] = (0.07 * s1, 0.0, 0.0)
        pose['arm_l'] = (0.08 * s1, 0.0, 0.0)
        pose['arm_r'] = (-0.42 + 0.24 * s1, 0.0, 0.0)
        pose['leg_l'] = (0.015 * s1, 0.0, 0.0)
        pose['leg_r'] = (-0.015 * s1, 0.0, 0.0)

    return body_dx, body_dy, pose


def animate_cutout_spritesheet(rgba_im, action='vay_tay', n_frames=12, frame_size=512):
    """Tạo spritesheet ngang RGBA gồm n_frames khung từ ảnh nhân vật đã tách nền."""
    if action not in VALID_PUPPET_ACTIONS:
        action = 'vay_tay'
    n_frames = max(4, min(24, int(n_frames)))
    frame_size = max(128, min(768, int(frame_size)))

    im = rgba_im.convert('RGBA')
    arr = np.asarray(im)
    alpha = arr[:, :, 3]
    ys, xs = np.where(alpha > 20)
    if len(xs) == 0 or len(ys) == 0:
        return Image.new('RGBA', (n_frames * frame_size, frame_size), (0, 0, 0, 0))

    x_min, x_max = int(xs.min()), int(xs.max()) + 1
    y_min, y_max = int(ys.min()), int(ys.max()) + 1
    crop = im.crop((x_min, y_min, x_max, y_max))

    avail = int(frame_size * 0.64)
    scale = min(avail / max(1, crop.width), avail / max(1, crop.height))
    nw = max(1, int(round(crop.width * scale)))
    nh = max(1, int(round(crop.height * scale)))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new('RGBA', (frame_size, frame_size), (0, 0, 0, 0))
    x0 = (frame_size - nw) // 2
    y0 = int(round((frame_size - nh) * 0.56))
    canvas.paste(resized, (x0, y0), resized)
    src = np.asarray(canvas)

    yy, xx = np.mgrid[0:frame_size, 0:frame_size].astype(np.float32)
    u = (xx - x0) / float(max(1, nw))
    v = (yy - y0) / float(max(1, nh))

    # 6 trường trọng số Gaussian mịn chuẩn hóa theo từng điểm ảnh để tránh rách đường viền khớp
    bone_defs = {
        'head':  ((0.50, 0.19), (0.26, 0.16), (0.50, 0.33)),
        'torso': ((0.50, 0.49), (0.24, 0.22), (0.50, 0.66)),
        'arm_l': ((0.18, 0.44), (0.16, 0.19), (0.33, 0.36)),
        'arm_r': ((0.82, 0.44), (0.16, 0.19), (0.67, 0.36)),
        'leg_l': ((0.36, 0.80), (0.15, 0.18), (0.40, 0.66)),
        'leg_r': ((0.64, 0.80), (0.15, 0.18), (0.60, 0.66)),
    }
    weights = {}
    w_sum = np.zeros((frame_size, frame_size), dtype=np.float32)
    for name, ((cu, cv_c), (su, sv), _) in bone_defs.items():
        g = np.exp(-0.5 * (((u - cu) / su) ** 2 + ((v - cv_c) / sv) ** 2)).astype(np.float32)
        if name == 'torso':
            g = g + 0.04
        weights[name] = g
        w_sum += g
    for name in weights:
        weights[name] /= np.maximum(w_sum, 1e-6)

    sheet = Image.new('RGBA', (n_frames * frame_size, frame_size), (0, 0, 0, 0))
    for k in range(n_frames):
        ph = 2.0 * math.pi * k / float(n_frames)
        body_dx, body_dy, pose = _action_pose(action, ph, float(nh))
        disp_x = np.zeros((frame_size, frame_size), dtype=np.float32)
        disp_y = np.zeros((frame_size, frame_size), dtype=np.float32)

        for name, (_, _, (pu, pv)) in bone_defs.items():
            ang, lx, ly = pose[name]
            px = x0 + pu * nw
            py = y0 + pv * nh
            ca = math.cos(ang)
            sa = math.sin(ang)
            rx = xx - (px + body_dx + lx)
            ry = yy - (py + body_dy + ly)
            sx = px + rx * ca + ry * sa
            sy = py - rx * sa + ry * ca
            w = weights[name]
            disp_x += w * (sx - xx)
            disp_y += w * (sy - yy)

        map_x = xx + disp_x
        map_y = yy + disp_y
        if cv2 is not None:
            frame_arr = cv2.remap(
                src, map_x, map_y,
                interpolation=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0, 0),
            )
        else:
            frame_arr = _bilinear_sample_rgba(src, map_x, map_y)
        sheet.paste(Image.fromarray(frame_arr, mode='RGBA'), (k * frame_size, 0))
    return sheet
