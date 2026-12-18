"""High-DPI anti-aliased vector-style icons rendered via Pillow."""

from __future__ import annotations

import math
from functools import lru_cache

import customtkinter as ctk
from PIL import Image, ImageDraw

from src.ui.theme import Palette


def _new_canvas(size: int, scale: int = 4) -> tuple[Image.Image, ImageDraw.ImageDraw, int]:
    px = size * scale
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    return img, draw, scale


def _finalize(img: Image.Image, size: int) -> ctk.CTkImage:
    resized = img.resize((size, size), Image.Resampling.LANCZOS)
    return ctk.CTkImage(light_image=resized, dark_image=resized, size=(size, size))


@lru_cache(maxsize=64)
def get_icon(name: str, color: str = Palette.TEXT_PRIMARY, size: int = 16) -> ctk.CTkImage:
    """Return a cached, anti-aliased CTkImage icon."""
    img, d, s = _new_canvas(size)
    w = max(2, int(round(1.8 * s)))
    p = size * s

    if name == "logo":
        # Rounded gradient-like indigo/coral badge with crisp play triangle
        d.rounded_rectangle([1 * s, 1 * s, p - 1 * s, p - 1 * s], radius=int(7 * s), fill=Palette.ACCENT)
        tri = [
            (p * 0.40, p * 0.30),
            (p * 0.40, p * 0.70),
            (p * 0.72, p * 0.50),
        ]
        d.polygon(tri, fill="#FFFFFF")
    elif name == "paste":
        d.rounded_rectangle([3.5 * s, 3.5 * s, 12.5 * s, 14.5 * s], radius=int(1.8 * s), outline=color, width=w)
        d.rounded_rectangle([5.8 * s, 1.5 * s, 10.2 * s, 4.2 * s], radius=int(1 * s), fill=color)
        d.line([5.8 * s, 7.5 * s, 10.2 * s, 7.5 * s], fill=color, width=w)
        d.line([5.8 * s, 10.5 * s, 9.2 * s, 10.5 * s], fill=color, width=w)
    elif name == "analyze":
        r_cx, r_cy, rad = 6.8 * s, 6.8 * s, 4.3 * s
        d.ellipse([r_cx - rad, r_cy - rad, r_cx + rad, r_cy + rad], outline=color, width=w)
        d.line([10.0 * s, 10.0 * s, 14.0 * s, 14.0 * s], fill=color, width=int(w * 1.15))
    elif name == "download":
        d.line([8.0 * s, 2.5 * s, 8.0 * s, 10.5 * s], fill=color, width=w)
        d.line([4.8 * s, 7.6 * s, 8.0 * s, 11.0 * s, 11.2 * s, 7.6 * s], fill=color, width=w, joint="curve")
        d.line([3.0 * s, 13.5 * s, 13.0 * s, 13.5 * s], fill=color, width=w)
    elif name == "cancel":
        d.line([4.0 * s, 4.0 * s, 12.0 * s, 12.0 * s], fill=color, width=w)
        d.line([12.0 * s, 4.0 * s, 4.0 * s, 12.0 * s], fill=color, width=w)
    elif name == "folder":
        d.polygon(
            [
                (2.0 * s, 3.5 * s),
                (6.2 * s, 3.5 * s),
                (7.6 * s, 5.0 * s),
                (14.0 * s, 5.0 * s),
                (14.0 * s, 13.0 * s),
                (2.0 * s, 13.0 * s),
            ],
            outline=color,
            width=w,
        )
    elif name == "open_file":
        d.rounded_rectangle([2.5 * s, 2.5 * s, 13.5 * s, 13.5 * s], radius=int(2.2 * s), outline=color, width=w)
        d.polygon([(6.5 * s, 5.2 * s), (6.5 * s, 10.8 * s), (11.0 * s, 8.0 * s)], fill=color)
    elif name == "check":
        d.line([3.2 * s, 8.5 * s, 6.6 * s, 11.8 * s, 13.0 * s, 4.5 * s], fill=color, width=int(w * 1.1), joint="curve")
    elif name == "alert":
        d.ellipse([2.0 * s, 2.0 * s, 14.0 * s, 14.0 * s], outline=color, width=w)
        d.line([8.0 * s, 4.8 * s, 8.0 * s, 9.0 * s], fill=color, width=w)
        d.ellipse([7.2 * s, 10.8 * s, 8.8 * s, 12.4 * s], fill=color)
    elif name == "chevron_down":
        d.line([3.5 * s, 6.0 * s, 8.0 * s, 10.5 * s, 12.5 * s, 6.0 * s], fill=color, width=w, joint="curve")
    elif name == "chevron_up":
        d.line([3.5 * s, 10.5 * s, 8.0 * s, 6.0 * s, 12.5 * s, 10.5 * s], fill=color, width=w, joint="curve")
    elif name == "video":
        d.rounded_rectangle([1.8 * s, 4.0 * s, 10.8 * s, 12.0 * s], radius=int(1.8 * s), outline=color, width=w)
        d.polygon([(11.2 * s, 6.2 * s), (14.2 * s, 4.5 * s), (14.2 * s, 11.5 * s), (11.2 * s, 9.8 * s)], fill=color)
    elif name == "audio":
        d.line([6.5 * s, 3.2 * s, 6.5 * s, 11.2 * s], fill=color, width=w)
        d.line([12.0 * s, 2.4 * s, 12.0 * s, 10.2 * s], fill=color, width=w)
        d.line([6.5 * s, 3.2 * s, 12.0 * s, 2.4 * s], fill=color, width=int(w * 1.2))
        d.ellipse([3.4 * s, 9.6 * s, 7.2 * s, 13.0 * s], fill=color)
        d.ellipse([8.9 * s, 8.6 * s, 12.7 * s, 12.0 * s], fill=color)
    else:
        # Fallback circle dot
        cx = p / 2
        rad = p * 0.25
        d.ellipse([cx - rad, cx - rad, cx + rad, cx + rad], fill=color)

    return _finalize(img, size)


def make_rounded_thumbnail(image_bytes: bytes, target_size: tuple[int, int] = (256, 144), radius: int = 10) -> ctk.CTkImage:
    """Decode image bytes, aspect-crop to 16:9, apply rounded corners, and return CTkImage."""
    import io

    from PIL import ImageOps

    with Image.open(io.BytesIO(image_bytes)) as src:
        rgb = src.convert("RGBA")
        fitted = ImageOps.fit(rgb, target_size, method=Image.Resampling.LANCZOS)

    # Anti-aliased rounded mask via 4x supersampling
    scale = 4
    mw, mh = target_size[0] * scale, target_size[1] * scale
    mask = Image.new("L", (mw, mh), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.rounded_rectangle([0, 0, mw - 1, mh - 1], radius=radius * scale, fill=255)
    mask_down = mask.resize(target_size, Image.Resampling.LANCZOS)

    fitted.putalpha(mask_down)
    return ctk.CTkImage(light_image=fitted, dark_image=fitted, size=target_size)


def make_placeholder_thumbnail(target_size: tuple[int, int] = (256, 144), radius: int = 10) -> ctk.CTkImage:
    """Create a sleek dark placeholder thumbnail."""
    w, h = target_size
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill="#1B1E2A", outline="#2A2F42", width=1)
    cx, cy = w // 2, h // 2
    r = 18
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#262A3C")
    tri = [
        (cx - 4, cy - 7),
        (cx - 4, cy + 7),
        (cx + 8, cy),
    ]
    draw.polygon(tri, fill="#7E85A1")
    return ctk.CTkImage(light_image=img, dark_image=img, size=target_size)


def _unused_math_keep() -> float:
    return math.pi
