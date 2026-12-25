"""How the Moode Remote looks: covers cut to fit, a colour scheme taken from each cover, Figtree
text at any weight, and the icons.

Drawn with Pillow because pygame's own fonts can't choose a variable font's weight. Text and
icons are kept once drawn, so a redraw is only copying.

    cover = load_cover(jpeg_bytes)      480x480 image, or raises if it isn't one
    look  = Look(*palette(cover))       panel, ink, accent and the shades between
    font  = Font(27, 600)               size() and render(), like a pygame font
    icon("heart", 34, look.ink)         a pygame surface
"""
import colorsys
import functools
import io
import math
import os

import pygame
from PIL import Image, ImageDraw, ImageFilter, ImageFont

COVER = 480                 # the cover fills the width of the screen
NEARLY_SQUARE = 1.12        # crop covers this close to square; others sit on a blurred copy
MIN_CONTRAST = 7.5          # text on the panel
WHITE, BLACK = (255, 255, 255), (18, 18, 20)
FIGTREE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fonts", "Figtree.ttf")
FONT_DIR = os.environ.get("PI3_FONT_DIR", "/usr/share/fonts/truetype/dejavu")


# ── Colour ────────────────────────────────────────────────────────────────────

def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def luminance(c):
    r, g, b = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in (x / 255 for x in c)]
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def main_colours(img, n):
    """[(how many pixels, colour)], most common first."""
    q = img.quantize(n)
    pal = q.getpalette()
    return sorted(((count, tuple(pal[i * 3:i * 3 + 3])) for count, i in q.getcolors()), reverse=True)


def palette(cover):
    """(panel, ink, accent) for a cover: the panel carries on from its bottom edge."""
    w, h = cover.size
    panel = main_colours(cover.crop((0, int(h * .86), w, h)).resize((96, 14)), 4)[0][1]
    ink = WHITE if luminance(panel) < .32 else BLACK
    for _ in range(60):                         # nudge mid tones until text is comfortable to read
        if contrast(panel, ink) >= MIN_CONTRAST:
            break
        panel = mix(panel, (0, 0, 0) if ink == WHITE else WHITE, .05)

    def vivid(c):
        _, light, sat = colorsys.rgb_to_hls(*[x / 255 for x in c])
        return sat * (1 - abs(light - .55))
    found = [c for _, c in main_colours(cover.resize((120, 120)), 12) if contrast(c, panel) >= 3 and vivid(c) > .22]
    return panel, ink, max(found, key=vivid, default=ink)


class Look:
    """A colour scheme: everything on screen is one of these."""

    def __init__(self, panel=(24, 21, 36), ink=WHITE, accent=(160, 120, 245)):
        self.panel, self.ink, self.accent = panel, ink, accent
        self.dim = mix(panel, ink, .74)         # second-rank text
        self.faint = mix(panel, ink, .20)       # the empty part of a progress bar
        self.card = mix(panel, ink, .09)
        self.card_hi = mix(panel, ink, .17)


# ── Covers ────────────────────────────────────────────────────────────────────

def load_cover(data):
    img = Image.open(io.BytesIO(data))
    img.draft("RGB", (COVER, COVER))            # big JPEGs: decode at a smaller size, much quicker
    img = img.convert("RGB")
    w, h = img.size
    if max(w, h) / min(w, h) < NEARLY_SQUARE:
        s = min(w, h)
        x, y = (w - s) // 2, (h - s) // 2
        return img.crop((x, y, x + s, y + s)).resize((COVER, COVER), Image.LANCZOS)
    back = img.resize((COVER, COVER)).filter(ImageFilter.GaussianBlur(COVER // 18)).point(lambda v: int(v * .55))
    k = COVER / max(w, h)
    img = img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    back.paste(img, ((COVER - img.width) // 2, (COVER - img.height) // 2))
    return back


def to_surface(img):
    return pygame.image.fromstring(img.tobytes(), img.size, img.mode)


def tinted(mask, colour):
    img = Image.new("RGB", mask.size, colour)
    img.putalpha(mask)
    return to_surface(img)


@functools.lru_cache(maxsize=1)
def top_fade(height=110):
    """A dark fade that keeps the clock and buttons readable on top of any cover."""
    img = Image.new("RGBA", (1, height))
    for y in range(height):
        img.putpixel((0, y), (0, 0, 0, int(225 * (1 - y / height) ** 1.1)))
    return to_surface(img.resize((COVER, height)))


# ── Text ──────────────────────────────────────────────────────────────────────

@functools.lru_cache(maxsize=None)
def _pil_font(name, size, weight):
    if name == "Figtree":
        try:
            font = ImageFont.truetype(FIGTREE, size)
            font.set_variation_by_axes([weight])
            return font
        except (OSError, NotImplementedError) as e:
            print(f"[font] no Figtree at weight {weight}: {e}", flush=True)
    path = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf" if weight >= 600 else "DejaVuSans.ttf")
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


@functools.lru_cache(maxsize=4096)
def _in_figtree(ch):
    if ch.isspace():
        return True
    font = _pil_font("Figtree", 24, 500)
    return bytes(font.getmask(ch)) != bytes(font.getmask("\uffff"))     # not the "missing" box


class Font:
    """Figtree, falling back to DejaVu for a piece of text Figtree has no letters for."""

    def __init__(self, size, weight=450):
        self.px, self.weight = size, weight
        self.size = functools.lru_cache(maxsize=512)(self._size)
        self.render = functools.lru_cache(maxsize=96)(self._render)

    def _font(self, text):
        return _pil_font("Figtree" if all(map(_in_figtree, text)) else "DejaVu", self.px, self.weight)

    def _size(self, text):
        font = self._font(text)
        return math.ceil(font.getlength(text)), sum(font.getmetrics())

    def ascent(self, text):
        return self._font(text).getmetrics()[0]

    def _render(self, text, antialias, colour):
        w, h = self.size(text)
        mask = Image.new("L", (max(1, w), h), 0)
        ImageDraw.Draw(mask).text((0, 0), text, font=self._font(text), fill=255)
        return tinted(mask, colour)


def truncate(text, font, max_width):
    if font.size(text)[0] <= max_width:
        return text
    while text and font.size(text + "…")[0] > max_width:
        text = text[:-1]
    return text.rstrip() + "…"


def wrap(text, font, max_width, lines):
    """Split at spaces into at most this many lines; whatever doesn't fit ends in an ellipsis."""
    out, words = [], text.split()
    while words and len(out) < lines - 1:
        n = len(words)
        while n > 1 and font.size(" ".join(words[:n]))[0] > max_width:
            n -= 1
        out.append(truncate(" ".join(words[:n]), font, max_width))
        words = words[n:]
    if words:
        out.append(truncate(" ".join(words), font, max_width))
    return out


# ── Icons ─────────────────────────────────────────────────────────────────────
# Each draws on a 100 x 100 square through box/poly/disc, in white (255) or cut out (0).

def _heart(d, k, r=1.0, v=255):
    pts = []
    for i in range(120):
        t = i * math.pi / 60
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append(((50 + x * 2.9 * r) * k, (47 - y * 2.9 * r) * k))
    d.polygon(pts, fill=v)


def _speaker(d, k, on):
    def disc(cx, cy, r, v):
        d.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), fill=v)
    d.rounded_rectangle((18 * k, 2 * k, 82 * k, 98 * k), 13 * k, fill=255)
    if not on:
        d.rounded_rectangle((26 * k, 10 * k, 74 * k, 90 * k), 6 * k, fill=0)
    disc(50, 27, 7, 0 if on else 255)
    disc(50, 64, 18, 0 if on else 255)
    disc(50, 64, 10, 255 if on else 0)


def _draw_icon(name, d, k):
    def box(x0, y0, x1, y1, r=5, v=255):
        d.rounded_rectangle((x0 * k, y0 * k, x1 * k, y1 * k), r * k, fill=v)

    def poly(*pts):
        d.polygon([(x * k, y * k) for x, y in pts], fill=255)

    if name == "heart":
        _heart(d, k)
    elif name == "heart-off":
        _heart(d, k)
        _heart(d, k, .76, 0)
    elif name == "prev":
        box(6, 6, 20, 94)
        poly((94, 6), (94, 94), (24, 50))
    elif name == "next":
        box(80, 6, 94, 94)
        poly((6, 6), (6, 94), (76, 50))
    elif name == "play":
        poly((22, 6), (22, 94), (92, 50))
    elif name == "pause":
        box(14, 6, 40, 94, 8)
        box(60, 6, 86, 94, 8)
    elif name == "home":
        poly((2, 52), (50, 6), (98, 52))
        box(18, 48, 82, 94, 4)
    elif name == "moon":
        d.ellipse((6 * k, 6 * k, 94 * k, 94 * k), fill=255)
        d.ellipse((38 * k, -10 * k, 114 * k, 66 * k), fill=0)
    elif name in ("speaker", "speaker-off"):
        _speaker(d, k, name == "speaker")


@functools.lru_cache(maxsize=128)
def icon(name, size, colour):
    big = Image.new("L", (size * 4, size * 4), 0)
    _draw_icon(name, ImageDraw.Draw(big), size * 4 / 100)
    return tinted(big.resize((size, size), Image.LANCZOS), colour)


@functools.lru_cache(maxsize=32)
def disc(size, colour):
    """A smooth filled circle (pygame's own have jagged edges)."""
    big = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(big).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    return tinted(big.resize((size, size), Image.LANCZOS), colour)
