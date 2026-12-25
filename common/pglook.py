"""The shared look of the pygame apps: Figtree text at any weight, smooth shapes and icons, and
the sums for keeping text readable.

Drawn with Pillow because pygame's own fonts can't choose a variable font's weight. Text and
shapes are kept once drawn, so a redraw is only copying.

    font = Font(27, 600)                      size() and render(), like a pygame font
    Serif(40, bold=True, italic=True)         the same for GNU FreeSerif
    backdrop(((92, 62, 164), (20, 14, 44)))   a screenful of colours run together, top to bottom
    icon("home", 28, WHITE)                   a pygame surface; so are the two below
    disc(78, WHITE)
    rounded(220, 162, 20, WHITE, alpha=30)    a card, see-through if you like
"""
import functools
import math
import os
import re

import pygame
from PIL import Image, ImageDraw, ImageFont

WHITE = (255, 255, 255)
FIGTREE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fonts", "Figtree.ttf")
FONT_DIR = os.environ.get("PI3_FONT_DIR", "/usr/share/fonts/truetype/dejavu")
SERIF_DIR = os.environ.get("PI3_SERIF_DIR", "/usr/share/fonts/truetype/freefont")


# ── Colour ────────────────────────────────────────────────────────────────────

def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def luminance(c):
    r, g, b = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in (x / 255 for x in c)]
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + .05) / (lo + .05)


# ── Surfaces ──────────────────────────────────────────────────────────────────

def to_surface(img):
    return pygame.image.fromstring(img.tobytes(), img.size, img.mode)


def tinted(mask, colour):
    img = Image.new("RGB", mask.size, colour)
    img.putalpha(mask)
    return to_surface(img)


@functools.lru_cache(maxsize=6)
def backdrop(colours, w=480, h=800):
    """Colours run together down a screen."""
    column, n = Image.new("RGB", (1, h)), len(colours) - 1
    for y in range(h):
        i, t = divmod(y * n / h, 1)
        column.putpixel((0, y), mix(colours[int(i)], colours[int(i) + 1], t))
    return fast(to_surface(column.resize((w, h))))


def fast(surf):
    """In the display's own format, for quick copying (when there is a display)."""
    try:
        return surf.convert()
    except pygame.error:
        return surf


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
    """Figtree, with DejaVu standing in for whatever Figtree has no letters for: a symbol on its
    own, but the whole of a word."""

    def __init__(self, size, weight=450):
        self.px, self.weight, self.lengths = size, weight, {}
        self.size = functools.lru_cache(maxsize=512)(self._size)
        self.render = functools.lru_cache(maxsize=96)(self._render)

    def _runs(self, text):
        """[(PIL font, piece of the text)]"""
        if all(map(_in_figtree, text)):
            return [(_pil_font("Figtree", self.px, self.weight), text)]
        runs = []
        for word in re.findall(r"\s+|\S+", text):
            spelt = any(ch.isalpha() and not _in_figtree(ch) for ch in word)
            for ch in word:
                name = "DejaVu" if spelt or not _in_figtree(ch) else "Figtree"
                if runs and (ch.isspace() or runs[-1][0] == name):
                    runs[-1][1] += ch
                else:
                    runs.append([name, ch])
        return [(_pil_font(name, self.px, self.weight), s) for name, s in runs]

    def length(self, word):
        """A word's width, unrounded (remembered, for laying out paragraphs)."""
        if word not in self.lengths:
            if len(self.lengths) > 3000:
                self.lengths.clear()
            self.lengths[word] = sum(f.getlength(s) for f, s in self._runs(word))
        return self.lengths[word]

    def _size(self, text):
        runs = self._runs(text)
        ascent, descent = (max(m) for m in zip(*(f.getmetrics() for f, _ in runs)))
        return math.ceil(sum(f.getlength(s) for f, s in runs)), ascent + descent

    def ascent(self, text=""):
        return max(f.getmetrics()[0] for f, _ in self._runs(text))

    def get_linesize(self):
        return self.size("")[1]

    def _render(self, text, antialias, colour):
        w, h = self.size(text)
        mask = Image.new("L", (max(1, w), h), 0)
        draw, x, base = ImageDraw.Draw(mask), 0, self.ascent(text)
        for f, s in self._runs(text):
            draw.text((x, base - f.getmetrics()[0]), s, font=f, fill=255)
            x += f.getlength(s)
        return tinted(mask, colour)


class Serif(Font):
    """GNU FreeSerif (it has italics, and comes with pygame on the Pi), else DejaVu Serif."""

    def __init__(self, size, bold=False, italic=False):
        super().__init__(size, 700 if bold else 400)
        name = "FreeSerif" + ("Bold" if bold else "") + ("Italic" if italic else "") + ".ttf"
        self.face = None
        for path in (os.path.join(SERIF_DIR, name),
                     os.path.join(FONT_DIR, "DejaVuSerif-Bold.ttf" if bold else "DejaVuSerif.ttf")):
            try:
                self.face = ImageFont.truetype(path, size)
                break
            except OSError:
                continue

    def _runs(self, text):
        return [(self.face, text)] if self.face else super()._runs(text)


def truncate(text, font, max_width):
    if len(text) <= max_width and font.size(text)[0] <= max_width:
        return text
    lo, hi = 0, min(len(text), max(1, int(max_width)))      # the longest start that fits (a letter is over 1 px)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if font.size(text[:mid].rstrip() + "…")[0] <= max_width else (lo, mid - 1)
    return text[:lo].rstrip() + "…"


def wrap(text, font, max_width, lines=1000):
    """Split at spaces into at most this many lines; whatever doesn't fit ends in an ellipsis."""
    out, words, i = [], text.split(), 0
    space = font.length(" ")
    while i < len(words) and len(out) < lines - 1:
        j, w = i + 1, font.length(words[i])
        while j < len(words) and w + space + font.length(words[j]) <= max_width:
            w += space + font.length(words[j])
            j += 1
        out.append(truncate(" ".join(words[i:j]), font, max_width))
        i = j
    if i < len(words):
        out.append(truncate(" ".join(words[i:]), font, max_width))
    return out


def fitted(text, fonts, width, height, spacing=1.42):
    """(font, lines, line height): text in the first of these fonts (biggest first) that gets it
    into the height, or in the last, cut short. Newlines start new paragraphs, half a line apart
    ("" in lines)."""
    def lay(font):
        out = []
        for k, para in enumerate(text.split("\n")):
            out += ([""] if k else []) + wrap(para, font, width)
        lh = round(font.px * spacing)
        return font, out, lh, sum(lh if s else lh // 2 for s in out)
    lo, hi = 0, len(fonts) - 1                              # the first that fits
    while lo < hi:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if lay(fonts[mid])[3] <= height else (mid + 1, hi)
    font, out, lh, tall = lay(fonts[lo])
    while tall > height and len(out) > 1:
        tall -= lh if out.pop() else lh // 2
        out[-1] = truncate(out[-1] + " …", font, width) if tall <= height else out[-1]
    return font, out, lh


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
    elif name == "back":
        d.line([(x * k, y * k) for x, y in ((66, 14), (30, 50), (66, 86))], fill=255, width=round(13 * k), joint="curve")
        for x, y in ((66, 14), (66, 86)):
            d.ellipse(((x - 6.5) * k, (y - 6.5) * k, (x + 6.5) * k, (y + 6.5) * k), fill=255)
    elif name in ("tick", "cross", "more", "less"):
        for stroke in {"tick": [((12, 54), (39, 80), (88, 22))], "cross": [((18, 18), (82, 82)), ((82, 18), (18, 82))],
                       "more": [((14, 32), (50, 68), (86, 32))], "less": [((14, 68), (50, 32), (86, 68))]}[name]:
            d.line([(x * k, y * k) for x, y in stroke], fill=255, width=round(14 * k), joint="curve")
            for x, y in (stroke[0], stroke[-1]):
                d.ellipse(((x - 7) * k, (y - 7) * k, (x + 7) * k, (y + 7) * k), fill=255)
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


@functools.lru_cache(maxsize=192)
def rounded(w, h, radius, colour, alpha=255):
    """A smooth-cornered rectangle, solid or see-through."""
    big = Image.new("L", (w * 4, h * 4), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), radius * 4, fill=alpha)
    return tinted(big.resize((w, h), Image.LANCZOS), colour)


@functools.lru_cache(maxsize=16)
def ring(parts, r_out, r_in, gap=0):
    """((share, colour), …) round a ring from 12 o'clock, clockwise; gap: degrees between them."""
    k, size = 4, 2 * r_out
    img = Image.new("RGBA", (size * k, size * k))
    draw, a, total = ImageDraw.Draw(img), -90.0, sum(p for p, _ in parts) or 1
    for share, colour in parts:
        sweep = 360 * share / total
        if sweep > gap:
            draw.pieslice((0, 0, size * k - 1, size * k - 1), a + gap / 2, a + sweep - gap / 2, fill=colour)
        a += sweep
    edge = (r_out - r_in) * k
    draw.ellipse((edge, edge, size * k - 1 - edge, size * k - 1 - edge), fill=(0, 0, 0, 0))
    return to_surface(_shrunk(img, (size, size)))


@functools.lru_cache(maxsize=16)
def strip(parts, w, h):
    """((share, colour), …) end to end along a bar with rounded ends."""
    k = 4
    img, x = Image.new("RGB", (w * k, h * k)), 0.0
    draw, total = ImageDraw.Draw(img), sum(p for p, _ in parts) or 1
    for share, colour in parts:
        if share > 0:
            draw.rectangle((round(x), 0, w * k, h * k), fill=colour)
            x += w * k * share / total
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * k - 1, h * k - 1), h * k // 2, fill=255)
    img = img.resize((w, h), Image.LANCZOS)
    img.putalpha(mask.resize((w, h), Image.LANCZOS))
    return to_surface(img)


def _shrunk(img, size):
    """A see-through picture scaled down without its clear parts darkening the edges."""
    return img.convert("RGBa").resize(size, Image.LANCZOS).convert("RGBA")
