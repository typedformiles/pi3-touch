"""The Moode Remote's own look: covers cut to fit, and a colour scheme taken from each cover.
(Text, icons and shapes are the shared ones, in common/pglook.py.)

    cover = load_cover(jpeg_bytes)      480x480 image, or raises if it isn't one
    look  = Look(*palette(cover))       panel, ink, accent and the shades between
"""
import colorsys
import functools
import io

from PIL import Image, ImageFilter
from pglook import WHITE, contrast, luminance, mix, to_surface

COVER = 480                 # the cover fills the width of the screen
NEARLY_SQUARE = 1.12        # crop covers this close to square; others sit on a blurred copy
MIN_CONTRAST = 7.5          # text on the panel
BLACK = (18, 18, 20)


# ── Colour ────────────────────────────────────────────────────────────────────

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


@functools.lru_cache(maxsize=1)
def top_fade(height=110):
    """A dark fade that keeps the clock and buttons readable on top of any cover."""
    img = Image.new("RGBA", (1, height))
    for y in range(height):
        img.putpixel((0, y), (0, 0, 0, int(225 * (1 - y / height) ** 1.1)))
    return to_surface(img.resize((COVER, height)))
