"""
MIT License

Copyright (c) 2022-present ltzmax

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import bisect
import colorsys
import io
import json
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


# (Not actual discord name)
# Kimis build this file and will take care of some stuff with this file to do if anything should break.
# I can still fix a few things, he has explained to me so there should be no issue for both of us to fix.
# I still have some small experiences with pillow but i am still learning toward it so this is a lesson cog for me.

FONT_DIR = Path(__file__).parent / "fonts"
FONTS = {
    "clean": ("Inter", "Inter-Bold.ttf"),
    "modern": ("Poppins", "Poppins-Bold.ttf"),
    "tech": ("Orbitron", "Orbitron-Bold.ttf"),
    "gaming": ("Rajdhani", "Rajdhani-Bold.ttf"),
    "rounded": ("Fredoka", "Fredoka-Bold.ttf"),
    "soft": ("Nunito", "Nunito-ExtraBold.ttf"),
    "pixel": ("Press Start 2P", "PressStart2P-Regular.ttf"),
    "fantasy": ("Cinzel", "Cinzel-Bold.ttf"),
    "scifi": ("Audiowide", "Audiowide-Regular.ttf"),
    "comic": ("Bangers", "Bangers-Regular.ttf"),
    "cartoon": ("Luckiest Guy", "LuckiestGuy-Regular.ttf"),
    "esports": ("Bebas Neue", "BebasNeue-Regular.ttf"),
    "script": ("Pacifico", "Pacifico-Regular.ttf"),
}
ALIASES = {
    "retro": "pixel",
    **{label.split()[0].lower(): key for key, (label, _) in FONTS.items()},
    "luckiest": "cartoon",
    "bebas": "esports",
}
FALLBACK = "Inter-Bold.ttf"
TUNE = {
    "BebasNeue-Regular.ttf": (1.3, 12),
    "Bangers-Regular.ttf": (1.2, 16),
    "LuckiestGuy-Regular.ttf": (1.05, 30),
    "Pacifico-Regular.ttf": (0.95, 0),
}
CJK = ("NotoSansSC-Bold.ttf", "NotoSansJP-Bold.ttf", "NotoSansKR-Bold.ttf")
W, H = 1100, 440
AV = 290
RING = 14


def resolve(key: str | None) -> str:
    key = (key or "").lower()
    key = ALIASES.get(key, key)
    return key if key in FONTS else "clean"


def describe(key: str) -> str:
    key = resolve(key)
    return f"{key} ({FONTS[key][0]})"


@lru_cache(maxsize=1)
def _coverage() -> dict[str, tuple[list[int], list[int]]]:
    raw = json.loads((FONT_DIR / "coverage.json").read_text())
    return {k: ([a for a, _ in v], [b for _, b in v]) for k, v in raw.items()}


def _covers(file: str, ch: str) -> bool:
    starts, ends = _coverage()[file]
    i = bisect.bisect_right(starts, ord(ch)) - 1
    return i >= 0 and ord(ch) <= ends[i]


def fit_text(text: str, file: str) -> tuple[str, str]:
    text = "".join(c for c in str(text) if c.isprintable())
    if all(_covers(file, c) or c == " " for c in text):
        return text, file
    picks = [FALLBACK, *CJK]
    if any("\u3040" <= c <= "\u30ff" for c in text):
        picks = [FALLBACK, "NotoSansJP-Bold.ttf", "NotoSansSC-Bold.ttf", "NotoSansKR-Bold.ttf"]
    best = max(picks, key=lambda f: sum(c == " " or _covers(f, c) for c in text))
    text = "".join(c for c in text if c == " " or _covers(best, c)).strip()
    return text, best


@lru_cache(maxsize=64)
def _font(file: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / file), size)


def _fit_font(
    draw: ImageDraw.ImageDraw, text: str, file: str, size: int, width: int, smallest: int
) -> tuple[str, ImageFont.FreeTypeFont]:
    while size > smallest:
        font = _font(file, size)
        if draw.textlength(text, font=font) <= width:
            return text, font
        size -= 2
    font = _font(file, smallest)
    if draw.textlength(text, font=font) <= width:
        return text, font
    while text and draw.textlength(text.rstrip() + "...", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "...", font


def hue_colour(h: float, s: float = 0.75, v: float = 1.0) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return int(r * 255), int(g * 255), int(b * 255)


def _open(data: bytes | None) -> Image.Image | None:
    if not data:
        return None
    try:
        im = Image.open(io.BytesIO(data))
        im.seek(0)
        return im.convert("RGB")
    except Exception:
        return None


def _cover(im: Image.Image, w: int, h: int) -> Image.Image:
    scale = max(w / im.width, h / im.height)
    im = im.resize(
        (max(w, round(im.width * scale)), max(h, round(im.height * scale))), Image.LANCZOS
    )
    left, top = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((left, top, left + w, top + h))


def _gradient(rng: random.Random, accent: int | None) -> Image.Image:
    if accent:
        r, g, b = (accent >> 16) & 255, (accent >> 8) & 255, accent & 255
        h = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)[0]
    else:
        h = rng.random()
    corners = [
        hue_colour(h + d, 0.7, v) for d, v in ((0, 0.85), (0.08, 0.55), (-0.1, 0.45), (0.16, 0.7))
    ]
    small = Image.new("RGB", (2, 2))
    small.putdata(corners)
    return small.resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(40))


def _shade() -> Image.Image:
    ramp = Image.linear_gradient("L").rotate(90, expand=True).resize((W, H))
    ramp = ramp.point(lambda x: int(70 + (255 - x) * 0.62))
    return ramp


def _ring(size: int, mode: str, colour: tuple[int, int, int], spin: float) -> Image.Image:
    s = 4
    big = size * s
    layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if mode == "rgb":
        for deg in range(0, 360, 2):
            d.pieslice(
                (0, 0, big, big), deg, deg + 3, fill=(*hue_colour(deg / 360 + spin, 0.85), 255)
            )
    else:
        d.ellipse((0, 0, big, big), fill=(*colour, 255))
    mask = Image.new("L", (big, big), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse((0, 0, big, big), fill=255)
    inner = RING * s
    md.ellipse((inner, inner, big - inner, big - inner), fill=0)
    layer.putalpha(mask)
    return layer.resize((size, size), Image.LANCZOS)


def _circle(im: Image.Image, size: int) -> Image.Image:
    im = _cover(im, size, size).convert("RGBA")
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4, size * 4), fill=255)
    im.putalpha(mask.resize((size, size), Image.LANCZOS))
    return im


def card(
    *,
    banner: bytes | None,
    accent: int | None,
    avatar: bytes | None,
    title: str,
    name: str,
    line: str,
    font: str,
    ring: str,
    seed: int,
) -> bytes:
    rng = random.Random(seed)
    file = FONTS[resolve(font)][1]
    bg = _open(banner)
    canvas = _cover(bg, W, H) if bg else _gradient(rng, accent)
    canvas = canvas.convert("RGBA")
    dark = Image.new("RGBA", (W, H), (8, 8, 14, 255))
    dark.putalpha(_shade())
    canvas = Image.alpha_composite(canvas, dark)

    if ring.startswith("#"):
        colour = tuple(int(ring[i : i + 2], 16) for i in (1, 3, 5))
        mode = "solid"
    elif ring == "random":
        colour, mode = hue_colour(rng.random(), 0.8), "solid"
    else:
        colour, mode = (255, 255, 255), "rgb"

    outer = AV + RING * 2 + 8
    cx, cy = W - 60 - outer // 2, H // 2
    glow_src = _ring(outer, mode, colour, rng.random())
    glow = Image.new("RGBA", (W // 4, H // 4), (0, 0, 0, 0))
    g_small = glow_src.resize((outer // 4, outer // 4), Image.LANCZOS)
    glow.alpha_composite(g_small, ((cx - outer // 2) // 4, (cy - outer // 2) // 4))
    glow = glow.filter(ImageFilter.GaussianBlur(6)).resize((W, H), Image.BICUBIC)
    canvas = Image.alpha_composite(canvas, glow)
    canvas.alpha_composite(glow_src, (cx - outer // 2, cy - outer // 2))

    av = _open(avatar) or Image.new("RGB", (AV, AV), (60, 62, 80))
    canvas.alpha_composite(_circle(av, AV), (cx - AV // 2, cy - AV // 2))

    d = ImageDraw.Draw(canvas)
    left = 64
    width = cx - outer // 2 - left - 40
    pixel = file == "PressStart2P-Regular.ttf"
    t_text, t_file = fit_text(title.upper(), file)
    n_text, n_file = fit_text(name, file)
    l_text, l_file = fit_text(line, file)
    scale, tuned_gap = TUNE.get(file, (1.0, 10))
    t_text, t_font = _fit_font(
        d, t_text, t_file, 34 if pixel else round(58 * scale), width, 20 if pixel else 34
    )
    n_text, n_font = _fit_font(
        d, n_text, n_file, 36 if pixel else round(64 * scale), width, 22 if pixel else 38
    )
    l_text, l_font = _fit_font(
        d, l_text, l_file, 18 if pixel else round(28 * scale), width, 12 if pixel else 20
    )
    accent_col = colour if mode == "solid" else hue_colour(rng.random(), 0.55)
    gap = 18 if pixel else tuned_gap
    heights = [f.getbbox("Ag")[3] for f in (t_font, n_font, l_font) if f]
    total = sum(heights) + gap * 2
    y = (H - total) // 2
    for text, f, fill in (
        (t_text, t_font, accent_col),
        (n_text, n_font, (255, 255, 255)),
        (l_text, l_font, (205, 208, 225)),
    ):
        if text:
            d.text((left + 2, y + 3), text, font=f, fill=(0, 0, 0, 150))
            d.text((left, y), text, font=f, fill=fill)
        y += f.getbbox("Ag")[3] + gap

    mask = Image.new("L", (W * 2, H * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W * 2, H * 2), 56, fill=255)
    canvas.putalpha(mask.resize((W, H), Image.LANCZOS))
    buf = io.BytesIO()
    canvas.save(buf, "PNG")
    return buf.getvalue()


def font_sheet() -> bytes:
    rows = len(FONTS)
    im = Image.new("RGB", (900, 40 + rows * 70), (20, 21, 30))
    d = ImageDraw.Draw(im)
    for i, (key, (label, file)) in enumerate(FONTS.items()):
        y = 24 + i * 70
        d.text((24, y + 12), key, font=_font(FALLBACK, 22), fill=(150, 155, 175))
        size = 22 if file == "PressStart2P-Regular.ttf" else 38
        d.text((200, y), f"Welcome! - {label}", font=_font(file, size), fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()
