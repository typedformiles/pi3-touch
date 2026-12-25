"""The skies behind the Weather app, and its small weather icons - all drawn here, no image files.

    kind = sky_kind("rain", is_day=True, near_sun=False)    a key of SKIES
    sky(kind)          480x800 surface: the colours, with sun, moon, cloud, rain... on top
    plain(kind)        the same colours, darker and with nothing on them, for the detail pages
    small("rain", 38)  an icon for a row

Each is kept once drawn. A new sky takes a Pi 3 a moment, so the app draws the ones it will
probably need next while it's idle (WeatherDisplay.warm).
"""
import functools
import math
import random

from PIL import Image, ImageDraw, ImageFilter
from pglook import WHITE, mix, to_surface

W, H = 480, 800
S = 2                       # the pictures are drawn at twice the size, then shrunk to smooth them
TOP = 480                   # they stay in this much of the screen

# Top, middle and bottom colours: dark enough for white text
SKIES = {
    "clear": ((54, 140, 216), (28, 96, 176), (12, 52, 116)), "partly": ((68, 138, 200), (38, 95, 160), (18, 54, 106)),
    "cloud": ((98, 116, 138), (70, 88, 112), (36, 50, 72)), "rain": ((70, 88, 112), (46, 64, 90), (20, 32, 54)),
    "snow": ((108, 130, 164), (72, 95, 132), (36, 55, 92)), "fog": ((116, 122, 130), (88, 96, 104), (52, 60, 70)),
    "thunder": ((56, 50, 86), (38, 34, 64), (18, 16, 36)), "dusk": ((44, 50, 112), (164, 72, 84), (66, 30, 66)),
    "clear-night": ((9, 13, 40), (20, 28, 76), (46, 44, 104)), "partly-night": ((14, 19, 48), (26, 35, 80), (46, 46, 100)),
    "cloud-night": ((44, 52, 72), (32, 40, 60), (18, 24, 42)), "rain-night": ((36, 46, 66), (26, 36, 56), (12, 20, 38)),
    "snow-night": ((58, 72, 104), (42, 56, 88), (22, 34, 62)), "fog-night": ((62, 67, 76), (46, 51, 60), (28, 33, 42)),
    "thunder-night": ((40, 35, 64), (28, 25, 50), (14, 12, 30)),
}
SAME = {"drizzle": "rain", "showers": "rain"}
SUN, MOON, BOLT = (255, 208, 84), (244, 240, 220), (255, 214, 92)


def sky_kind(icon, is_day, near_sun=False):
    """The sky for a common/wmo.py icon kind; near_sun: within a little of sunrise or sunset."""
    kind = SAME.get(icon, icon)
    if near_sun and kind in ("clear", "partly"):
        return "dusk"
    return kind if is_day else kind + "-night"


def colours(kind):
    """The sky's 480x800 wash of colour."""
    a, b, c = SKIES[kind]
    col = Image.new("RGB", (1, H))
    for y in range(H):
        t = 2 * y / H
        col.putpixel((0, y), mix(a, b, t) if t < 1 else mix(b, c, t - 1))
    return col.resize((W, H))


class Picture:
    """The top of a sky at S times the size, and things to put in it (in screen pixels)."""

    def __init__(self, wash):
        self.im = wash.crop((0, 0, W, TOP)).resize((W * S, TOP * S))

    def paste(self, colour, mask, blur=0):
        """Colour (one, or a list with one per screen row) through a mask, working on only the
        part of the picture the mask covers: far quicker."""
        box = mask.getbbox()
        if not box:
            return
        pad = blur * S * 3
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(W * S, box[2] + pad), min(TOP * S, box[3] + pad))
        mask = mask.crop(box)
        if blur:
            mask = mask.filter(ImageFilter.GaussianBlur(blur * S))
        if isinstance(colour, list):
            column = Image.new("RGB", (1, mask.height))
            column.putdata([colour[y // S] for y in range(box[1], box[3])])
            colour = column.resize(mask.size)
        self.im.paste(colour, box, mask)

    def mask(self):
        m = Image.new("L", self.im.size, 0)
        return m, ImageDraw.Draw(m)

    def disc(self, x, y, r, colour):
        ImageDraw.Draw(self.im).ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=colour)

    def glow(self, x, y, r, colour, strength):
        m = Image.new("L", (W // 4, TOP // 4), 0)               # soft, so small will do
        box = [max(0, int(v)) for v in ((x - r) / 4 - 6, (y - r) / 4 - 6, (x + r) / 4 + 6, (y + r) / 4 + 6)]
        box = (box[0], box[1], min(W // 4, box[2]), min(TOP // 4, box[3]))
        d = ImageDraw.Draw(m)
        for i in range(40):
            k = r * (1 - i / 40)
            d.ellipse(((x - k) / 4, (y - k) / 4, (x + k) / 4, (y + k) / 4), fill=round(strength * (i / 40) ** 2))
        m = m.filter(ImageFilter.GaussianBlur(2)).crop(box)
        k = 4 * S
        self.im.paste(colour, tuple(v * k for v in box), m.resize((m.width * k, m.height * k), Image.BICUBIC))

    def sun(self, x, y, r):
        self.glow(x, y, r * 3.4, (255, 226, 150), 150)
        self.disc(x, y, r, SUN)

    def moon(self, x, y, r):
        self.glow(x, y, r * 3, (150, 166, 240), 90)
        m, d = self.mask()
        d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=255)
        d.ellipse(((x - r * .35) * S, (y - r * 1.2) * S, (x + r * 1.55) * S, (y + r * .7) * S), fill=0)
        self.paste(MOON, m)

    def stars(self, n):
        rnd = random.Random(4)                                  # the same stars every time
        for _ in range(n):
            x, y = rnd.uniform(2, W - 2), rnd.uniform(2, TOP - 2)
            here = self.im.getpixel((int(x * S), int(y * S)))
            self.disc(x, y, rnd.choice((.7, .9, 1.2, 1.7)), mix(here, WHITE, rnd.uniform(.35, .95)))

    def cloud(self, x, y, s, top, bottom, alpha=255, blur=0):
        """A cloud about 2.4 s wide, shaded from top to bottom, its flat base at y + s / 2."""
        m, d = self.mask()
        for dx, dy, r in ((-.72, .12, .38), (-.22, -.2, .58), (.42, -.02, .46), (.84, .2, .3)):
            cx, cy, r = x + dx * s, y + dy * s, r * s
            d.ellipse(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S), fill=alpha)
        d.rounded_rectangle(((x - 1.1 * s) * S, (y - .1 * s) * S, (x + 1.14 * s) * S, (y + .5 * s) * S), .3 * s * S, fill=alpha)
        self.paste([mix(top, bottom, min(1, max(0, (yy - (y - .8 * s)) / (1.3 * s)))) for yy in range(TOP)], m, blur)

    def falling(self, snow):
        m, d = self.mask()
        rnd = random.Random(7)
        for _ in range(26 if snow else 34):
            x, y = rnd.uniform(236, 446), rnd.uniform(276, 392)
            a = round(230 * (1 - (y - 276) / 150))              # fading out as it falls
            if snow:
                r = rnd.uniform(2, 4.2)
                d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=a)
            else:
                n = rnd.uniform(14, 26)
                d.line((x * S, y * S, (x - n * .32) * S, (y + n) * S), fill=a, width=round(2.4 * S))
        self.paste(WHITE if snow else (160, 206, 255), m)

    def bolt(self):
        self.glow(350, 320, 90, (255, 226, 140), 110)
        pts = ((352, 262), (318, 328), (344, 328), (326, 388), (384, 308), (356, 308), (376, 262))
        ImageDraw.Draw(self.im).polygon([(x * S, y * S) for x, y in pts], fill=BOLT)


def draw_sky(kind):
    wash = colours(kind)
    p = Picture(wash)
    what, night = kind.replace("-night", ""), kind.endswith("-night")

    def lit(c):                                                 # clouds are darker at night
        return mix(c, (14, 20, 44), .5) if night else c
    if what == "clear" and not night:
        p.sun(350, 232, 62)
    elif what == "partly" and not night:
        p.sun(318, 200, 56)
        p.cloud(352, 262, 78, WHITE, (196, 214, 234))
    elif what in ("clear", "partly"):
        p.stars(70 if what == "clear" else 45)
        p.moon(350, 220, 56) if what == "clear" else p.moon(318, 196, 52)
        if what == "partly":
            p.cloud(356, 262, 76, (150, 160, 194), (82, 92, 134))
    elif what == "dusk":
        p.sun(346, 300, 54)
        p.cloud(150, 214, 42, (236, 160, 150), (170, 90, 110), 150, 3)
        p.cloud(392, 322, 50, (250, 178, 150), (176, 88, 104), 235)
    elif what == "cloud":
        p.cloud(196, 190, 62, lit((150, 166, 186)), lit((112, 130, 152)), 200, 2)
        p.cloud(338, 246, 84, lit((222, 230, 240)), lit((150, 166, 186)))
    elif what == "fog":
        p.cloud(330, 206, 74, lit((206, 212, 218)), lit((150, 158, 166)), 210, 3)
        m, d = p.mask()
        for x, y, w, a in ((206, 252, 220, 170), (250, 280, 200, 130), (190, 308, 190, 95), (270, 336, 170, 60)):
            d.rounded_rectangle((x * S, y * S, (x + w) * S, (y + 13) * S), 7 * S, fill=a)
        p.paste(lit((236, 240, 244)), m)
    else:                                                       # rain, snow, thunder
        top, bottom = {"thunder": ((150, 146, 180), (84, 78, 118)), "snow": ((232, 238, 248), (170, 186, 210))}.get(
            what, ((184, 198, 216), (108, 126, 152)))
        top, bottom = lit(top), lit(bottom)
        p.cloud(190, 176, 60, mix(top, bottom, .6), mix(bottom, (0, 0, 0), .15), 190, 2)
        p.falling(snow=what == "snow")
        if what == "thunder":
            p.bolt()
        p.cloud(338, 232, 84, top, bottom)
    wash.paste(p.im.resize((W, TOP), Image.LANCZOS), (0, 0))
    return wash


@functools.lru_cache(maxsize=8)
def sky(kind):
    return to_surface(draw_sky(kind))


@functools.lru_cache(maxsize=4)
def plain(kind):
    return to_surface(Image.blend(colours(kind), Image.new("RGB", (W, H), (8, 14, 30)), .28))


# ── Small icons ───────────────────────────────────────────────────────────────

@functools.lru_cache(maxsize=64)
def small(icon, size, is_day=True):
    """A row's icon for a common/wmo.py icon kind."""
    kind, n = SAME.get(icon, icon), size * 4
    im = Image.new("RGBA", (n, n), WHITE + (0,))
    d, k = ImageDraw.Draw(im), n / 100

    def dot(x, y, r, c):
        d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=c)

    def crescent(x, y, r):
        dot(x, y, r, (255, 222, 140))
        dot(x + r * .47, y - r * .4, r * .9, WHITE + (0,))

    def cloud(dy, c=(236, 242, 250)):
        for x, y, r in ((30, 56, 17), (50, 44, 24), (72, 55, 18)):
            dot(x, y + dy, r, c)
        d.rounded_rectangle((13 * k, (46 + dy) * k, 90 * k, (73 + dy) * k), 13 * k, fill=c)

    if kind == "clear" and is_day:
        dot(50, 50, 22, SUN)
        for i in range(8):
            a = i * math.pi / 4
            d.line([((50 + math.cos(a) * q) * k, (50 + math.sin(a) * q) * k) for q in (31, 42)], fill=SUN, width=round(7 * k))
    elif kind == "clear":
        crescent(50, 50, 30)
    elif kind == "partly":
        dot(66, 34, 20, SUN) if is_day else crescent(64, 32, 22)
        cloud(6)
    elif kind == "fog":
        cloud(-14)
        for y in (70, 84):
            d.rounded_rectangle((16 * k, y * k, 84 * k, (y + 7) * k), 3 * k, fill=(206, 216, 228))
    elif kind in ("rain", "snow", "thunder"):
        cloud(-12)
        if kind == "thunder":
            d.polygon([(x * k, y * k) for x, y in ((54, 62), (36, 82), (49, 82), (42, 98), (66, 76), (53, 76), (62, 62))], fill=BOLT)
        else:
            for x in (32, 52, 72):
                if kind == "snow":
                    dot(x - 2, 80, 5, WHITE)
                else:
                    d.line(((x + 2) * k, 72 * k, (x - 5) * k, 92 * k), fill=(132, 190, 255), width=round(7 * k))
    else:
        cloud(0)
    return to_surface(im.resize((size, size), Image.LANCZOS))
