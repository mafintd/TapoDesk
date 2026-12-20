"""Programmatic crisp TapoDesk icon generator for tray, favicon, and packaging."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def create_app_icon_image(size: int = 256) -> Image.Image:
    """Render a clean rounded-square TapoDesk icon with gradient backdrop and bulb glyph."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Diagonal indigo-violet gradient rounded square
    margin = int(size * 0.06)
    radius = int(size * 0.24)
    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grad)
    c1 = (92, 125, 255)
    c2 = (148, 88, 246)
    for y in range(margin, size - margin):
        t = (y - margin) / max(1, size - 2 * margin)
        r = int(c1[0] + (c2[0] - c1[0]) * t)
        g = int(c1[1] + (c2[1] - c1[1]) * t)
        b = int(c1[2] + (c2[2] - c1[2]) * t)
        gdraw.line([(margin, y), (size - margin, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([margin, margin, size - margin, size - margin], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    draw = ImageDraw.Draw(img)
    cx = size / 2
    cy = size * 0.43
    bulb_r = size * 0.22

    # Subtle inner highlight ring
    draw.ellipse(
        [cx - bulb_r * 1.28, cy - bulb_r * 1.28, cx + bulb_r * 1.28, cy + bulb_r * 1.28],
        fill=(255, 255, 255, 36),
    )

    # Bulb glass
    draw.ellipse(
        [cx - bulb_r, cy - bulb_r, cx + bulb_r, cy + bulb_r],
        fill=(255, 255, 255, 245),
    )

    # Bulb neck
    neck_w = size * 0.14
    neck_top = cy + bulb_r * 0.65
    neck_bot = size * 0.72
    draw.rounded_rectangle(
        [cx - neck_w, neck_top, cx + neck_w, neck_bot],
        radius=int(size * 0.04),
        fill=(242, 246, 255, 245),
    )

    # Base lines
    base_w = size * 0.11
    line_h = max(2, int(size * 0.036))
    y1 = int(size * 0.755)
    y2 = int(size * 0.815)
    draw.rounded_rectangle([cx - base_w, y1, cx + base_w, y1 + line_h], radius=line_h, fill=(225, 234, 255, 230))
    draw.rounded_rectangle(
        [cx - base_w * 0.72, y2, cx + base_w * 0.72, y2 + line_h],
        radius=line_h,
        fill=(225, 234, 255, 200),
    )
    return img


def generate_asset_icons(assets_dir: Path) -> None:
    """Write assets/icon.png and assets/icon.ico for cross-platform builds."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    img = create_app_icon_image(256)
    img.save(assets_dir / "icon.png", format="PNG")
    img.save(
        assets_dir / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
