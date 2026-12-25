"""Colours, fonts and drawing helpers shared by Swifty's games (pygame)."""
import functools
import math

import pygame
from pglook import Font, Serif, contrast, disc, icon, mix, rounded, to_surface, truncate, wrap  # noqa: F401
from PIL import Image, ImageDraw

SCREEN_W, SCREEN_H = 480, 800
PAD = 16
SEG_Y, SEG_H = 58, 42       # a game's views, under the clock

# ── Colours: midnight purple, with the era's colour once it's known ─────────────
# Four numbers are see-through (the last is how solid, out of 255)
BG          = (16,  11,  32)
BG_CARD     = (255, 255, 255, 28)
BG_CARD_HI  = (255, 255, 255, 50)
SHADE       = (6,   3,   16, 90)
TEXT_PRI    = (255, 255, 255)
TEXT_SEC    = (234, 222, 246)
TEXT_DIM    = (204, 188, 224)
ACCENT      = (232, 192, 255)   # lilac
GOLD        = (255, 214, 120)
RIGHT       = (44,  140, 88)    # behind white words
WRONG       = (192, 46,  84)
GOOD        = (128, 230, 164)   # marks
BAD         = (255, 132, 150)
SKY         = ((128, 58, 136), (62, 30, 90), (20, 13, 40))       # top to bottom
BEADS       = [(255, 150, 190), (255, 186, 130), (255, 226, 120), (150, 226, 170), (140, 200, 255),
               (200, 160, 255)]  # a friendship bracelet


def ink_on(colour):
    """Dark or light text, whichever stands out more on colour."""
    return BG if contrast(colour, BG) > contrast(colour, TEXT_PRI) else TEXT_PRI


def era_sky(colour):
    """The backdrop in an era's colour."""
    return mix(BG, colour, 0.46), mix(BG, colour, 0.2), mix(BG, colour, 0.06)


@functools.lru_cache(maxsize=16)
def outline(w, h, radius, width, colour):
    """A smooth rounded frame."""
    big = Image.new("RGBA", (w * 4, h * 4), colour + (0,))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), radius * 4, outline=colour + (255,), width=width * 4)
    return to_surface(big.resize((w, h), Image.LANCZOS))


@functools.lru_cache(maxsize=64)
def sparkle(colour, r):
    """A four-pointed star."""
    big = Image.new("RGBA", (r * 8, r * 8), colour + (0,))
    pts = []
    for k in range(8):
        a, rr = math.pi / 4 * k - math.pi / 2, (r if k % 2 == 0 else r * 0.32) * 4
        pts.append((r * 4 + rr * math.cos(a), r * 4 + rr * math.sin(a)))
    ImageDraw.Draw(big).polygon(pts, fill=colour + (255,))
    return to_surface(big.resize((r * 2, r * 2), Image.LANCZOS))


class Ui:
    """The games' way of drawing on the app's screen (pgapp.App) and adding to its buttons."""

    def __init__(self, app):
        self.app = app
        self.screen = app.screen
        self.text = app.text
        self.mark = app.mark
        self.serifs = {}

    @property
    def buttons(self):
        return self.app.buttons

    def font(self, size, bold=False):
        return self.app.font(size, 700 if bold else 550)

    def serif(self, size, bold=False, italic=False):
        if (size, bold, italic) not in self.serifs:
            self.serifs[size, bold, italic] = Serif(size, bold, italic)
        return self.serifs[size, bold, italic]

    def card(self, rect, colour=BG_CARD, radius=14, width=0):
        r, colour = pygame.Rect(rect), tuple(colour)        # (a list, from a saved quiz)
        surf = outline(r.w, r.h, radius, width, colour[:3]) if width else rounded(r.w, r.h, radius, colour[:3], *colour[3:])
        self.screen.blit(surf, r)

    def edge(self, rect, colour, radius, width):
        """The left edge of a card, in a colour."""
        self.screen.blit(rounded(rect.w, rect.h, radius, tuple(colour)), rect, (0, 0, width, rect.h))

    def dot(self, colour, centre, r):
        self.app.put(rounded(2 * r, 2 * r, r, colour[:3], *colour[3:]), *centre)

    def button(self, name, rect, label, fill, ink, font=None, radius=14):
        self.card(rect, fill, radius=radius)
        self.text(label, font or self.font(20, True), ink, rect.center, "center")
        self.buttons[name] = rect

    def shrink(self, s, width, sizes, bold=True, serif=False, italic=False):
        """The biggest font of sizes that fits s in width (the smallest, cut, if none)."""
        for size in sizes:
            f = self.serif(size, bold, italic) if serif else self.font(size, bold)
            if f.size(s)[0] <= width:
                return f, s
        return f, truncate(s, f, width)

    def segments(self, views, current, accent):
        """A game's views as a row of pills, the current one filled; buttons "view:<name>"."""
        w = (SCREEN_W - 2 * PAD) / len(views)
        self.card(pygame.Rect(PAD, SEG_Y, SCREEN_W - 2 * PAD, SEG_H), SHADE, radius=22)
        for i, v in enumerate(views):
            r = pygame.Rect(round(PAD + i * w) + 3, SEG_Y + 3, round(w) - 6, SEG_H - 6)
            sel = v == current
            if sel:
                self.card(r, accent, radius=19)
            self.text(v, self.font(18, True), ink_on(accent) if sel else TEXT_SEC, r.center, "center")
            self.buttons[f"view:{v}"] = r

    def era_grid(self, albums, selected, top):
        """"Any era" and every album, two to a row, as buttons "era:<album>" ("era:" for any).
        selected (an album, None for any, False for neither) is outlined."""
        options = [None] + [a["title"] for a in albums]
        cols, gap, h = 2, 8, 50
        w = (SCREEN_W - 2 * PAD - gap) / cols
        for k, era in enumerate(options):
            row, col = divmod(k, cols)
            r = pygame.Rect(round(PAD + col * (w + gap)), top + row * (h + gap), round(w), h)
            if era is None:
                self.card(r, BG_CARD_HI, radius=12)
                for j, c in enumerate(BEADS):
                    self.dot(c, (r.x + 18 + j * 9, r.centery), 5)
                self.text("Any era", self.font(18, True), TEXT_PRI, (r.x + 80, r.centery), "midleft")
            else:
                a = next(x for x in albums if x["title"] == era)
                self.card(r, SHADE, radius=12)
                self.edge(r, a["colour"], 12, 9)
                f, s = self.shrink(a["short"], r.w - 80, [19, 18, 17, 16, 15])
                self.text(s, f, TEXT_PRI, (r.x + 22, r.centery), "midleft")
                self.text(str(a["year"]), self.font(14), TEXT_SEC, (r.right - 12, r.centery), "midright")
            if selected is not False and era == selected:
                self.card(r, TEXT_PRI, radius=12, width=2)
            self.buttons[f"era:{era or ''}"] = r

    def star(self, colour, centre, r):
        self.app.put(sparkle(colour, r), *centre)
