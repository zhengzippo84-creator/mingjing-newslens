# -*- coding: utf-8 -*-
"""Generate the NewsLens app icon (PNG, SVG companion, ICO).

Run from the repository root:
    python scripts/make_icon.py
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
WEB_ASSETS = ROOT / "web" / "assets"
S = 1024


def gradient(size: int, c1, c2, angle: float = 45.0) -> Image.Image:
    y, x = np.mgrid[0:size, 0:size]
    rad = math.radians(angle)
    t = (x * math.cos(rad) + y * math.sin(rad)) / (size * (abs(math.cos(rad)) + abs(math.sin(rad))))
    t = np.clip(t, 0, 1)[..., None]
    a = np.array(c1, dtype=np.float32)
    b = np.array(c2, dtype=np.float32)
    arr = a + (b - a) * t
    arr = np.repeat(arr, size, axis=0) if arr.shape[0] == 1 else arr
    # arr shape is (size,size,4) because t is (size,size,1)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def radial_glow(size: int, center, radius: float, color, strength: float) -> Image.Image:
    y, x = np.mgrid[0:size, 0:size]
    cx, cy = center
    d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / radius
    alpha = np.clip(1 - d, 0, 1) ** 2 * strength
    arr = np.zeros((size, size, 4), dtype=np.float32)
    arr[..., 0] = color[0]
    arr[..., 1] = color[1]
    arr[..., 2] = color[2]
    arr[..., 3] = alpha * 255
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def star_polygon(cx: float, cy: float, outer: float, inner: float):
    pts = []
    for i in range(8):
        angle = math.radians(-90 + i * 45)
        r = outer if i % 2 == 0 else inner
        pts.append((cx + math.cos(angle) * r, cy + math.sin(angle) * r))
    return pts


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    WEB_ASSETS.mkdir(parents=True, exist_ok=True)

    # Background: deep ink with a mint/amber atmosphere.
    bg = gradient(S, (18, 27, 31, 255), (5, 8, 11, 255), angle=55)
    bg = Image.alpha_composite(bg, radial_glow(S, (230, 170), 520, (125, 211, 199), 0.20))
    bg = Image.alpha_composite(bg, radial_glow(S, (840, 850), 430, (240, 179, 91), 0.10))
    mask = rounded_mask(S, 220)
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    canvas.paste(bg, (0, 0), mask)

    # Thin inner border.
    border = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border)
    bd.rounded_rectangle((5, 5, S - 6, S - 6), radius=215, outline=(116, 151, 154, 90), width=3)
    canvas = Image.alpha_composite(canvas, Image.composite(border, Image.new("RGBA", (S, S), (0, 0, 0, 0)), mask))

    cx, cy = 468, 468
    ring_r = 272
    ring_w = 62
    ring_box = (cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r)

    # Soft glow behind the lens.
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse(ring_box, outline=(125, 211, 199, 120), width=ring_w + 18)
    glow = glow.filter(ImageFilter.GaussianBlur(34))
    canvas = Image.alpha_composite(canvas, glow)

    # Ring gradient.
    ring_mask = Image.new("L", (S, S), 0)
    rd = ImageDraw.Draw(ring_mask)
    rd.ellipse(ring_box, outline=255, width=ring_w)
    ring_grad = gradient(S, (190, 248, 239, 255), (63, 183, 169, 255), angle=35)
    ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ring.paste(ring_grad, (0, 0), ring_mask)

    # A small highlight on the upper-left of the ring.
    highlight = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(highlight)
    hd.arc(ring_box, 195, 255, fill=(255, 255, 255, 120), width=10)
    canvas = Image.alpha_composite(canvas, highlight)

    # Amber handle.
    handle = Image.new("L", (S, S), 0)
    hd = ImageDraw.Draw(handle)
    p1 = (654, 654)
    p2 = (842, 842)
    hd.line([p1, p2], fill=255, width=62)
    hd.ellipse((p1[0] - 31, p1[1] - 31, p1[0] + 31, p1[1] + 31), fill=255)
    hd.ellipse((p2[0] - 31, p2[1] - 31, p2[0] + 31, p2[1] + 31), fill=255)
    handle_grad = gradient(S, (255, 211, 122, 255), (214, 133, 40, 255), angle=45)
    handle_img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    handle_img.paste(handle_grad, (0, 0), handle)
    # Shadow for the handle.
    handle_shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hs = ImageDraw.Draw(handle_shadow)
    hs.line([(p1[0] + 10, p1[1] + 14), (p2[0] + 10, p2[1] + 14)], fill=(0, 0, 0, 150), width=70)
    handle_shadow = handle_shadow.filter(ImageFilter.GaussianBlur(22))
    canvas = Image.alpha_composite(canvas, handle_shadow)
    canvas = Image.alpha_composite(canvas, handle_img)

    # Ring sits above the handle root so the lens reads as one object.
    canvas = Image.alpha_composite(canvas, ring)

    # Four-point star in the lens.
    star = star_polygon(cx, cy, 132, 30)
    star_mask = Image.new("L", (S, S), 0)
    sd = ImageDraw.Draw(star_mask)
    sd.polygon(star, fill=255)
    star_grad = gradient(S, (255, 255, 255, 255), (168, 239, 227, 255), angle=60)
    star_img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    star_img.paste(star_grad, (0, 0), star_mask)
    # Glow behind star.
    star_glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sgd = ImageDraw.Draw(star_glow)
    sgd.polygon(star, fill=(125, 211, 199, 110))
    star_glow = star_glow.filter(ImageFilter.GaussianBlur(26))
    canvas = Image.alpha_composite(canvas, star_glow)
    canvas = Image.alpha_composite(canvas, star_img)

    # Amber diamond at the centre of the star.
    diamond = [(cx, cy - 30), (cx + 30, cy), (cx, cy + 30), (cx - 30, cy)]
    dd = ImageDraw.Draw(canvas)
    dd.polygon(diamond, fill=(240, 179, 91, 255))

    # Tiny signal spark at the upper right.
    spark = star_polygon(790, 238, 40, 9)
    sd = ImageDraw.Draw(canvas)
    sd.polygon(spark, fill=(255, 211, 122, 235))

    # Downsample for crisp edges.
    icon512 = canvas.resize((512, 512), Image.LANCZOS)
    icon512.save(ASSETS / "icon-512.png")
    icon512.save(WEB_ASSETS / "icon-512.png")
    for size in (256, 192, 128, 64, 48, 32, 16):
        img = canvas.resize((size, size), Image.LANCZOS)
        img.save(ASSETS / f"icon-{size}.png")
        if size in (192, 64, 32, 16):
            img.save(WEB_ASSETS / f"icon-{size}.png")
    icon512.save(ASSETS / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    icon512.save(WEB_ASSETS / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])

    # SVG companion (hand-tuned to match the raster composition).
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#121b1f"/><stop offset="1" stop-color="#05080b"/>
    </linearGradient>
    <radialGradient id="mint" cx="22%" cy="17%" r="65%">
      <stop offset="0" stop-color="#7dd3c7" stop-opacity=".28"/><stop offset="1" stop-color="#7dd3c7" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="amber" cx="84%" cy="84%" r="55%">
      <stop offset="0" stop-color="#f0b35b" stop-opacity=".16"/><stop offset="1" stop-color="#f0b35b" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#bef8ef"/><stop offset="1" stop-color="#3fb7a9"/>
    </linearGradient>
    <linearGradient id="handle" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#ffd37a"/><stop offset="1" stop-color="#d68528"/>
    </linearGradient>
    <filter id="soft" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="14"/></filter>
  </defs>
  <rect x="3" y="3" width="506" height="506" rx="110" fill="url(#bg)"/>
  <rect x="3" y="3" width="506" height="506" rx="110" fill="url(#mint)"/>
  <rect x="3" y="3" width="506" height="506" rx="110" fill="url(#amber)"/>
  <rect x="4.5" y="4.5" width="503" height="503" rx="108" fill="none" stroke="#74979a" stroke-opacity=".35" stroke-width="2"/>
  <circle cx="234" cy="234" r="136" fill="none" stroke="#7dd3c7" stroke-opacity=".22" stroke-width="42" filter="url(#soft)"/>
  <path d="M327 327 L421 421" stroke="#d68528" stroke-width="31" stroke-linecap="round"/>
  <path d="M327 327 L421 421" stroke="url(#handle)" stroke-width="31" stroke-linecap="round"/>
  <circle cx="234" cy="234" r="136" fill="none" stroke="url(#ring)" stroke-width="31"/>
  <path d="M234 168 L252 216 L300 234 L252 252 L234 300 L216 252 L168 234 L216 216 Z" fill="#f8fffd"/>
  <path d="M234 204 L244 224 L264 234 L244 244 L234 264 L224 244 L204 234 L224 224 Z" fill="#f0b35b"/>
  <path d="M395 119 L402 137 L420 144 L402 151 L395 169 L388 151 L370 144 L388 137 Z" fill="#ffd37a"/>
</svg>
"""
    (ASSETS / "icon.svg").write_text(svg, encoding="utf-8")
    (WEB_ASSETS / "icon.svg").write_text(svg, encoding="utf-8")

    # Contact sheet for quick visual QA.
    sheet = Image.new("RGBA", (720, 220), (10, 13, 17, 255))
    x = 20
    for size in (128, 64, 48, 32, 24, 16):
        img = canvas.resize((size, size), Image.LANCZOS)
        sheet.alpha_composite(img, (x, (220 - size) // 2))
        x += size + 22
    sheet.save(ROOT / "docs" / "icon-sizes.png")
    print("Wrote assets/icon-512.png, assets/icon.ico, web/assets/icon.svg, docs/icon-sizes.png")


if __name__ == "__main__":
    main()
