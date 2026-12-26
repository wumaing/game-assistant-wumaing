# -*- coding: utf-8 -*-
"""
生成「游戏助手」应用图标（方案 R3 · 青色反底）：
强调青圆角底板 + 深色键盘 + 深色鼠标（键帽与滚轮镂空，露出底板青色）。

产物：
    assets/icon.ico  多尺寸图标（16/20/24/32/40/48/64/128/256）
    assets/icon.png  256px 预览 / iconphoto 兜底

用法：
    python tools/make_icon.py
    python tools/make_icon.py --preview logs/icon_preview.png   # 另出一张检查图

配色与 app.py 的深色 UI 对齐：
    底板 #38e5bf → #12967a（ACCENT 强调青渐变），描边 #0c6e5a
    键鼠 #142231 → #091018（与 BG/PANEL2 同族深色）
    键帽 = 在键盘机身上镂空，直接露出底板青；滚轮 #38e5bf → #22be9e
"""
from __future__ import annotations

import argparse
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

# ICO 内置尺寸：16 是标题栏/托盘，20/24/32/40/48 是不同 DPI 的任务栏/资源管理器，256 是大图标
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

# 以下几何与颜色均在 256 单位坐标系下定义（主图按 SS 倍超采样绘制）
SS = 4  # 256 × 4 = 1024 主图

TILE_TOP = (56, 229, 191)
TILE_BOTTOM = (18, 150, 122)
TILE_BORDER = (12, 110, 90)
NAVY_TOP = (20, 34, 49)
NAVY_BOTTOM = (9, 16, 24)
WHEEL_TOP = (56, 229, 191)
WHEEL_BOTTOM = (34, 190, 158)
SLOT = (8, 18, 28)

# 键盘机身 / 鼠标胶囊（256 单位）
KB_BOX = (30.0, 67.5, 178.0, 168.0)
KB_RADIUS = 14.5
MS_BOX = (172.0, 109.0, 232.5, 193.0)
MS_HALO = 4.5  # 鼠标与键盘叠放处的留缝宽度

# 键帽：2 排 × 3 列 + 底部空格条 + 一枚小键
KEY_COLS = (44.0, 82.0, 120.0)
KEY_ROWS = (86.0, 115.0)
KEY_W, KEY_H, KEY_RADIUS = 33.5, 24.0, 5.5
SPACE_BOX = (44.0, 144.0, 118.0, 158.0)
SMALL_BOX = (122.5, 144.0, 153.5, 158.0)
BAR_RADIUS = 5.0

_MASTER: Image.Image | None = None


def _vgrad(w: int, h: int, top: tuple, bottom: tuple) -> Image.Image:
    grad = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        grad.putpixel((0, y), tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return grad.resize((w, h))


def _rrect_mask(w: int, box: tuple, radius: float) -> Image.Image:
    mask = Image.new("L", (w, w), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    return mask


def _render_master() -> Image.Image:
    """256 单位坐标系 × SS 倍超采样绘制方案 R3 主图（1024px RGBA）。"""
    s = SS
    w = 256 * s

    def r(v: float) -> int:
        return round(v * s)

    tile_grad = _vgrad(w, w, TILE_TOP, TILE_BOTTOM)
    navy_grad = _vgrad(w, w, NAVY_TOP, NAVY_BOTTOM)

    # 底板：圆角青渐变 + 细描边（防止在浅色/深色任务栏上边界发糊）
    img = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    img.paste(tile_grad, (0, 0), _rrect_mask(w, (0, 0, w - 1, w - 1), r(57)))
    border = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle(
        (r(1.25), r(1.25), w - 1 - r(1.25), w - 1 - r(1.25)),
        radius=r(56), outline=(*TILE_BORDER, 255), width=max(1, r(2.5)),
    )
    img.alpha_composite(border)

    kb_box = (r(KB_BOX[0]), r(KB_BOX[1]), r(KB_BOX[2]), r(KB_BOX[3]))
    ms_box = (r(MS_BOX[0]), r(MS_BOX[1]), r(MS_BOX[2]), r(MS_BOX[3]))
    kb_mask = _rrect_mask(w, kb_box, r(KB_RADIUS))
    ms_mask = _rrect_mask(w, ms_box, r((MS_BOX[2] - MS_BOX[0]) / 2))

    # 键鼠组合的柔和投影
    shadow = Image.new("L", (w, w), 0)
    shadow.paste(ImageChops.lighter(kb_mask, ms_mask), (0, r(6.5)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(r(11))).point(lambda v: int(v * 110 / 255))
    shadow_layer = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    shadow_layer.paste((0, 0, 0, 255), (0, 0), shadow)
    img.alpha_composite(shadow_layer)

    # 键盘：深色机身 + 键帽镂空（直接贴回底板渐变）
    img.paste(navy_grad, (0, 0), kb_mask)
    for row_y in KEY_ROWS:
        for x in KEY_COLS:
            box = (r(x), r(row_y), r(x + KEY_W), r(row_y + KEY_H))
            img.paste(tile_grad, (0, 0), _rrect_mask(w, box, r(KEY_RADIUS)))
    img.paste(tile_grad, (0, 0), _rrect_mask(
        w, (r(SPACE_BOX[0]), r(SPACE_BOX[1]), r(SPACE_BOX[2]), r(SPACE_BOX[3])), r(BAR_RADIUS)))
    img.paste(tile_grad, (0, 0), _rrect_mask(
        w, (r(SMALL_BOX[0]), r(SMALL_BOX[1]), r(SMALL_BOX[2]), r(SMALL_BOX[3])), r(BAR_RADIUS)))

    # 鼠标：先在叠放处留缝露出底板，再画深色胶囊 + 分隔线 + 青滚轮
    halo = r(MS_HALO)
    ms_r = r((MS_BOX[2] - MS_BOX[0]) / 2)
    img.paste(tile_grad, (0, 0), _rrect_mask(
        w, (ms_box[0] - halo, ms_box[1] - halo, ms_box[2] + halo, ms_box[3] + halo), ms_r + halo))
    img.paste(navy_grad, (0, 0), ms_mask)

    cx = (ms_box[0] + ms_box[2]) // 2
    split_y = ms_box[1] + round((ms_box[3] - ms_box[1]) * 0.42)
    wheel_top = split_y - round((ms_box[3] - ms_box[1]) * 0.27)
    detail = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    dd = ImageDraw.Draw(detail)
    dd.line((ms_box[0] + r(1.5), split_y, ms_box[2] - r(1.5), split_y), fill=(*SLOT, 215), width=r(2.5))
    dd.line((cx, ms_box[1] + r(1.5), cx, wheel_top + r(1.5)), fill=(*SLOT, 215), width=r(2.5))
    wheel_h = r(22)
    wheel_box = (cx - r(5.75), wheel_top, cx + r(5.75), wheel_top + wheel_h)
    detail.paste(_vgrad(w, w, WHEEL_TOP, WHEEL_BOTTOM), (0, 0), _rrect_mask(w, wheel_box, r(5.75)))
    clipped = Image.composite(detail, Image.new("RGBA", (w, w), (0, 0, 0, 0)), ms_mask)
    img.alpha_composite(clipped)
    return img


def _master() -> Image.Image:
    global _MASTER
    if _MASTER is None:
        _MASTER = _render_master()
    return _MASTER


def _render_tiny(size: int) -> Image.Image:
    """16/20px：按整像素网格单独排版（键帽成点阵、滚轮 1-2px），不经过缩放。"""
    tile = (43, 211, 174, 255)
    navy = (15, 26, 38, 255)
    cyan = (56, 229, 191, 255)
    cyan2 = (45, 214, 178, 255)

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if size == 16:
        d.rounded_rectangle((0, 0, 15, 15), radius=3, fill=tile)
        # 键盘：深色机身 + 3×2 键帽点阵 + 空格条
        d.rounded_rectangle((1, 4, 9, 11), radius=1, fill=navy)
        for y in (6, 8):
            for x in (3, 5, 7):
                d.point((x, y), fill=cyan)
        d.rectangle((3, 10, 7, 10), fill=cyan2)
        # 鼠标：深色胶囊 + 青滚轮（与键盘隔 1px）
        d.rounded_rectangle((11, 5, 14, 12), radius=2, fill=navy)
        d.rectangle((12, 7, 12, 8), fill=cyan)
    else:  # 20：键帽 2×2 整像素，空格 + 小键，滚轮 3px
        d.rounded_rectangle((0, 0, 19, 19), radius=4, fill=tile)
        d.rounded_rectangle((1, 5, 12, 14), radius=1, fill=navy)
        for y in (6, 9):
            for x in (3, 6, 9):
                d.rectangle((x, y, x + 1, y + 1), fill=cyan)
        d.rectangle((3, 12, 7, 12), fill=cyan2)
        d.rectangle((9, 12, 10, 12), fill=cyan2)
        d.rounded_rectangle((14, 6, 18, 15), radius=2, fill=navy)
        d.rectangle((16, 8, 16, 10), fill=cyan)
    return img


def render(size: int) -> Image.Image:
    """渲染指定尺寸的 RGBA 图标。"""
    if size <= 20:
        return _render_tiny(size)
    return _master().resize((size, size), Image.Resampling.LANCZOS)


def make_preview(sizes: list[int], out_path: str) -> None:
    """检查图：每种尺寸给 1x（深/浅底）和 8x 最近邻放大，方便看小尺寸辨识度。"""
    rows = [s for s in sizes if s <= 64]
    pad, row_h, zoom = 16, 112, 96
    col_x = [pad, pad + 150, pad + 300]
    width = col_x[-1] + zoom + pad
    height = pad * 2 + row_h * len(rows)
    sheet = Image.new("RGB", (width, height), (245, 246, 248))
    d = ImageDraw.Draw(sheet)
    for i, sz in enumerate(rows):
        y = pad + i * row_h
        d.rectangle((col_x[0] - 8, y, col_x[0] + 120, y + row_h - 12), fill=(32, 32, 32))
        d.rectangle((col_x[1] - 8, y, col_x[1] + 120, y + row_h - 12), fill=(235, 238, 242))
        im = render(sz)
        sheet.paste(im, (col_x[0] + 44 - sz // 2, y + (row_h - 12) // 2 - sz // 2), im)
        sheet.paste(im, (col_x[1] + 44 - sz // 2, y + (row_h - 12) // 2 - sz // 2), im)
        k = max(1, zoom // sz)
        z = im.resize((sz * k, sz * k), Image.Resampling.NEAREST)
        sheet.paste(z, (col_x[2], y + (row_h - 12 - z.height) // 2))
    sheet.save(out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="生成游戏助手应用图标（方案 R3 · 青色反底）")
    parser.add_argument("--preview", help="额外输出检查图路径")
    args = parser.parse_args()

    os.makedirs(ASSETS, exist_ok=True)
    frames = [render(sz) for sz in ICO_SIZES]
    master = frames[-1]

    ico_path = os.path.join(ASSETS, "icon.ico")
    png_path = os.path.join(ASSETS, "icon.png")
    master.save(png_path, "PNG")
    master.save(
        ico_path,
        format="ICO",
        sizes=[(sz, sz) for sz in ICO_SIZES],
        append_images=frames[:-1],
        bitmap_format="bmp",
    )
    print(f"已生成 {ico_path}（{len(ICO_SIZES)} 个尺寸：{', '.join(map(str, ICO_SIZES))}）")
    print(f"已生成 {png_path}（{master.size[0]}px）")

    if args.preview:
        make_preview(ICO_SIZES, args.preview)
        print(f"检查图：{args.preview}")


if __name__ == "__main__":
    main()