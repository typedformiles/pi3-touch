"""Small weather icons for the Weather and World Clock apps, drawn here: no image files.

    small("rain", 38)      a pygame surface for a common/wmo.py icon kind, kept once drawn
"""
import functools
import math

from PIL import Image, ImageDraw
from pglook import WHITE, to_surface

SUN, MOON, BOLT = (255, 208, 84), (244, 240, 220), (255, 214, 92)
SAME = {"drizzle": "rain", "showers": "rain"}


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
