"""将高颜值主图转换为符合 macOS 规范的标准圆角透明背景 AppIcon.iconset。"""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "icon_v2.jpg"
ICONSET = ROOT / "AppIcon.iconset"


def build_macos_icon(src_path: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    img = Image.open(src_path).convert("RGBA")
    w, h = img.size

    # 原图内部已有圆角框（约占中心 82%），先精准裁出内部主体并略微放大以去外框
    margin = int(w * 0.088)
    cropped = img.crop((margin, margin, w - margin, h - margin))

    # macOS Big Sur+ 规范：1024 画布内，图标本体占 824x824（四周留 100px 透明边距），圆角约 185px
    canvas_size = 1024
    inner_size = 832
    offset = (canvas_size - inner_size) // 2
    radius = 186

    inner = cropped.resize((inner_size, inner_size), Image.Resampling.LANCZOS)

    # 超采样绘制平滑圆角蒙版
    scale = 4
    mask_hi = Image.new("L", (inner_size * scale, inner_size * scale), 0)
    draw = ImageDraw.Draw(mask_hi)
    draw.rounded_rectangle(
        (0, 0, inner_size * scale - 1, inner_size * scale - 1),
        radius=radius * scale,
        fill=255,
    )
    mask = mask_hi.resize((inner_size, inner_size), Image.Resampling.LANCZOS)

    # 柔和底部投影
    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    shadow_alpha = mask.point(lambda p: int(p * 0.42))
    shadow = Image.new("RGBA", (inner_size, inner_size), (0, 0, 0, 255))
    shadow.putalpha(shadow_alpha)
    shadow_layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    shadow_layer.paste(shadow, (offset, offset + 14))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=18))
    canvas = Image.alpha_composite(canvas, shadow_layer)

    # 贴上圆角图标本体
    rounded = Image.new("RGBA", (inner_size, inner_size), (0, 0, 0, 0))
    rounded.paste(inner, (0, 0), mask)
    canvas.paste(rounded, (offset, offset), rounded)

    # 输出全套 iconset 尺寸
    sizes = [16, 32, 128, 256, 512]
    for s in sizes:
        canvas.resize((s, s), Image.Resampling.LANCZOS).save(out_dir / f"icon_{s}x{s}.png")
        s2 = s * 2
        canvas.resize((s2, s2), Image.Resampling.LANCZOS).save(out_dir / f"icon_{s}x{s}@2x.png")

    canvas.save(ROOT / "icon_preview.png")
    print("ICONSET_OK", out_dir)


if __name__ == "__main__":
    build_macos_icon(SRC, ICONSET)
