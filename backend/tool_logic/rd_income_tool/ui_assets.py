"""Hero branding assets (Yardi logo with transparency)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .config import resource_root

_ASSETS = resource_root() / "assets"
_LOGO_HERO_WHITE = _ASSETS / "yardi_logo_hero_white.png"
_LOGO_TRANSPARENT = _ASSETS / "yardi_logo_transparent.png"
_LOGO_SOURCE = _ASSETS / "yardi_logo.png"


def strip_near_black_background(img: Image.Image, threshold: int = 48) -> Image.Image:
    """Make solid black (or near-black) pixels transparent."""
    rgba = img.convert("RGBA")
    pixels = rgba.load()
    w, h = rgba.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a and r <= threshold and g <= threshold and b <= threshold:
                pixels[x, y] = (0, 0, 0, 0)
    bbox = rgba.getbbox()
    return rgba.crop(bbox) if bbox else rgba


def load_hero_yardi_logo() -> Image.Image | None:
    """Hero bar: white outline PNG, else transparent / source assets."""
    if _LOGO_HERO_WHITE.is_file():
        return Image.open(_LOGO_HERO_WHITE).convert("RGBA")
    if _LOGO_TRANSPARENT.is_file():
        return Image.open(_LOGO_TRANSPARENT).convert("RGBA")
    if _LOGO_SOURCE.is_file():
        return strip_near_black_background(Image.open(_LOGO_SOURCE))
    return None


def recolor_logo_white(img: Image.Image) -> Image.Image:
    """Tint non-transparent logo pixels to white (for blue hero bar)."""
    rgba = img.convert("RGBA")
    pixels = rgba.load()
    w, h = rgba.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a < 4:
                pixels[x, y] = (0, 0, 0, 0)
                continue
            strength = max(a, int(0.299 * r + 0.587 * g + 0.114 * b))
            pixels[x, y] = (255, 255, 255, min(255, strength))
    return rgba


def hero_yardi_logo_image(hex_background: str, *, target_height: int = 32) -> Image.Image | None:
    """White Yardi mark composited on the hero background color."""
    logo = load_hero_yardi_logo()
    if logo is None:
        return None
    use_outline_asset = _LOGO_HERO_WHITE.is_file()
    mark = logo if use_outline_asset else recolor_logo_white(logo)
    w, h = mark.size
    if h > 0 and h != target_height:
        scale = target_height / h
        mark = mark.resize(
            (max(1, int(w * scale)), target_height),
            Image.Resampling.LANCZOS,
        )
        if not use_outline_asset:
            mark = recolor_logo_white(mark)
    return flatten_on_color(mark, hex_background)


def flatten_on_color(img: Image.Image, hex_color: str) -> Image.Image:
    """Composite RGBA logo onto a solid color (CTk often renders transparent areas as black)."""
    hex_color = hex_color.lstrip("#")
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    base = Image.new("RGBA", img.size, (r, g, b, 255))
    return Image.alpha_composite(base, img.convert("RGBA"))


_TOOLBAR_ICON_KINDS = frozenset(
    {"building", "pin", "map", "populate", "package", "clear", "chart", "bell", "gear"}
)
_ACCENT_RGBA = (0, 120, 212, 255)
_WHITE_RGBA = (255, 255, 255, 255)


def render_toolbar_icon(kind: str, *, on_primary: bool, size: int = 26) -> Image.Image:
    """Simple line-style icons for action toolbar cards."""
    if kind not in _TOOLBAR_ICON_KINDS:
        kind = "building"
    color = _WHITE_RGBA if on_primary else _ACCENT_RGBA
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = h = size
    stroke = max(2, size // 13)

    if kind == "building":
        d.rectangle((2, h // 2, w // 2 - 1, h - 3), outline=color, width=stroke)
        d.rectangle((w // 2 + 1, h // 3, w - 3, h - 3), outline=color, width=stroke)
        for x in (5, w // 2 + 4):
            d.line((x, h // 2 + 4, x, h - 4), fill=color, width=stroke)
    elif kind == "pin":
        d.ellipse((w // 2 - 5, 3, w // 2 + 5, 13), outline=color, width=stroke)
        d.polygon(
            [(w // 2, h - 3), (w // 2 - 7, 12), (w // 2 + 7, 12)],
            outline=color,
            width=stroke,
        )
    elif kind == "map":
        d.polygon(
            [(3, 6), (w // 2, 3), (w - 3, 6), (w - 3, h - 4), (w // 2, h - 7), (3, h - 4)],
            outline=color,
            width=stroke,
        )
        d.line((w // 2, 3, w // 2, h - 7), fill=color, width=stroke)
    elif kind == "populate":
        d.rectangle((4, 4, w - 4, h - 4), outline=color, width=stroke)
        d.line((7, 9, w - 7, 9), fill=color, width=stroke)
        d.line((7, 13, w - 10, 13), fill=color, width=stroke)
        d.line((7, 17, w - 12, 17), fill=color, width=stroke)
    elif kind == "package":
        d.rectangle((4, 7, w - 4, h - 4), outline=color, width=stroke)
        d.line((4, 7, w // 2, 4, w - 4, 7), fill=color, width=stroke)
    elif kind == "bell":
        d.arc((8, 6, w - 8, h - 6), start=200, end=340, fill=color, width=stroke)
        d.line((w // 2, h - 6, w // 2, h - 3), fill=color, width=stroke)
        d.line((w // 2 - 4, h - 3, w // 2 + 4, h - 3), fill=color, width=stroke)
    elif kind == "gear":
        d.ellipse((7, 7, w - 7, h - 7), outline=color, width=stroke)
        d.ellipse((w // 2 - 4, h // 2 - 4, w // 2 + 4, h // 2 + 4), outline=color, width=stroke)
    elif kind == "chart":
        d.rectangle((3, 5, w - 3, h - 3), outline=color, width=stroke)
        d.rectangle((7, h - 8, 10, h - 6), fill=color)
        d.rectangle((12, h - 12, 15, h - 6), fill=color)
        d.rectangle((17, h - 10, 20, h - 6), fill=color)
    else:  # clear
        d.line((6, 6, w - 6, h - 6), fill=color, width=stroke)
        d.line((w - 6, 6, 6, h - 6), fill=color, width=stroke)

    return img


def render_hero_gradient(width: int, height: int) -> Image.Image:
    top = (8, 28, 52)
    bottom = (18, 48, 78)
    img = Image.new("RGBA", (max(width, 1), max(height, 1)))
    px = img.load()
    for y in range(img.size[1]):
        t = y / max(img.size[1] - 1, 1)
        rgb = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(img.size[0]):
            px[x, y] = (*rgb, 255)
    return img


def render_status_bar_background(width: int, height: int) -> Image.Image:
    """Dark navy vertical gradient strip for hero status cluster."""
    top = (14, 36, 58)
    bottom = (24, 56, 86)
    img = Image.new("RGBA", (max(width, 1), max(height, 1)))
    px = img.load()
    for y in range(img.size[1]):
        t = y / max(img.size[1] - 1, 1)
        rgb = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        for x in range(img.size[0]):
            px[x, y] = (*rgb, 255)
    return img


def render_hero_user_icon(size: int = 36) -> Image.Image:
    """White outline person-in-circle (hero credit avatar)."""
    color = (255, 255, 255, 255)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    stroke = max(2, size // 12)
    pad = 1
    d.ellipse(
        (pad, pad, size - pad - 1, size - pad - 1),
        outline=color,
        width=stroke,
    )
    cx = size // 2
    d.ellipse(
        (cx - 5, size // 4, cx + 5, size // 4 + 10),
        outline=color,
        width=stroke,
    )
    d.arc(
        (cx - 9, size // 3, cx + 9, size - 4),
        start=25,
        end=155,
        fill=color,
        width=stroke,
    )
    return img


def hero_logo_display_size(img: Image.Image, target_height: int = 38) -> tuple[int, int]:
    w, h = img.size
    if h <= 0:
        return (target_height * 3, target_height)
    scale = target_height / h
    return (max(1, int(w * scale)), target_height)
