#!/usr/bin/env python3
"""
River Display
How high the river is, fullscreen on the HyperPixel 4.0 (480x800 portrait).

The screen fills with water to the river's real level against a gauge board like the ones on
lock walls, marked with its normal range and its record. Blue normally, brown in flood. A flood
warning nearby shows as a button: tap to read it. Readings come from river_data.Store.
"""

import functools
import math
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import river_data as rd  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, LEFT, PAD, RIGHT, SCREEN_H, SCREEN_W  # noqa: E402
from pglook import WHITE, disc, fast, fitted, mix, rounded, to_surface  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

# ── Look and layout (portrait 480x800) ────────────────────────────────────────
SOFT = (230, 236, 246)
SKIES = {"night": ((22, 40, 82), (30, 58, 104), (40, 74, 122)), "day": ((34, 92, 152), (44, 104, 158), (58, 114, 160)),
         "flood": ((84, 92, 108), (100, 104, 112), (108, 108, 110))}
WATERS = {"night": ((36, 112, 150), (10, 48, 88)), "day": ((14, 72, 108), (6, 36, 70)), "flood": ((126, 106, 74), (58, 50, 42))}
LINE   = (170, 220, 255)    # the graph
AMBER, AMBER_INK = (255, 204, 104), (40, 26, 8)
RED    = (255, 96, 72)      # where the level is now
BOARD, BOARD_INK = (238, 240, 236), (24, 28, 36)
PANE   = (8, 26, 48)        # behind text that may be under water
FOOT, HEAD = 786, 268       # the gauge board's ends
BOARD_X, BOARD_W = 408, 34
CARDS_W = 286
GRAPH_Y, FLOW_Y = 390, 542


@functools.lru_cache(maxsize=2)
def scene(sky, surface):
    """Sky, and water up to this y with a couple of fainter waves behind its edge."""
    im = Image.new("RGB", (SCREEN_W, SCREEN_H))
    a, b, c = SKIES[sky]
    col = Image.new("RGB", (1, SCREEN_H))
    for y in range(SCREEN_H):
        t = y / SCREEN_H * 2
        col.putpixel((0, y), mix(a, b, t) if t < 1 else mix(b, c, t - 1))
    im.paste(col.resize(im.size), (0, 0))
    for y in range(SCREEN_H):
        col.putpixel((0, y), mix(*WATERS[sky], min(1, max(0, (y - surface) / 330))))
    sea = col.resize(im.size)
    for height, length, start, up, alpha in ((7, 150, .6, 15, 90), (6, 120, 2.4, 6, 150), (5, 170, 4.4, 0, 255)):
        band = Image.new("L", (SCREEN_W * 2, 80), 0)            # the wavy edge, at twice the size
        edge = [(x, 40 + (height * math.sin(x / 2 / length * 2 * math.pi + start)) * 2) for x in range(0, SCREEN_W * 2 + 4, 4)]
        ImageDraw.Draw(band).polygon(edge + [(SCREEN_W * 2, 80), (0, 80)], fill=alpha)
        mask = Image.new("L", im.size, 0)
        top = surface - up - 20
        mask.paste(band.resize((SCREEN_W, 40), Image.BILINEAR), (0, top))
        if top + 40 < SCREEN_H:
            mask.paste(alpha, (0, top + 40, SCREEN_W, SCREEN_H))
        im.paste(sea, (0, 0), mask)
    return fast(to_surface(im))


@functools.lru_cache(maxsize=2)
def graph(values, w, h):
    """A line through the values, first at the left and last at the right."""
    lo, hi = min(values), max(values)
    im = Image.new("RGBA", (w * 3, h * 3), LINE + (0,))
    pts = [(i * (w - 1) * 3 / max(1, len(values) - 1), (4 + (h - 8) * (1 - (v - lo) / max(hi - lo, .05))) * 3)
           for i, v in enumerate(values)]
    ImageDraw.Draw(im).line(pts, fill=LINE + (255,), width=9, joint="curve")
    return to_surface(im.resize((w, h), Image.LANCZOS)), pts[-1][1] / 3


class RiverDisplay(pgapp.App):
    title = "River"
    soft = SOFT

    def __init__(self, store, config, screen=None):
        super().__init__(screen)
        self.store, self.config = store, config
        self.reading = None         # which warning is being read, or None

    def now(self):
        return datetime.now(rd.LOCAL)

    def y_of(self, level):
        lo, hi = self.config["board"]
        return round(FOOT - (min(hi, max(lo, level)) - lo) / (hi - lo) * (FOOT - HEAD))

    # ── The river ─────────────────────────────────────────────────────────────

    def draw_river(self, now):
        levels, normal, floods = self.store.get("level"), self.config["normal"], self.store.get("floods")
        level = levels[-1][1] if levels else normal[0]
        high = level > normal[1]
        sky = "flood" if high else "day" if 7 <= now.hour < 17 else "night"
        self.screen.blit(scene(sky, self.y_of(level)), (0, 0))
        self.draw_top(now)
        self.line(self.config["name"], self.font(20, 650), WHITE, PAD, 86)
        if not levels:
            err = self.store.error()
            return self.draw_message("Asking the river…", f"({err} - retrying)" if err else "The service can take a minute")
        r = self.line(f"{level:.2f}", self.font(92, 700), WHITE, PAD - 4, 172)
        self.line("m", self.font(32, 700), WHITE, r.right + 8, 172)
        words = rd.headline(level, normal, rd.rate(levels))
        self.line(words, self.fit(words, SCREEN_W - 2 * PAD, (26, 24, 22), 700), WHITE, PAD, 212)
        when = datetime.fromtimestamp(levels[-1][0], rd.LOCAL)
        if now - when > rd.OLD:
            sub = f"Last reading {when:%H:%M}" + ("" if when.date() == now.date() else f" on {when:%A}")
        else:
            sub = rd.beside_normal(level, normal) or (
                "" if floods is None else "No flood warnings nearby" if not floods else "Within its normal range")
        self.line(sub, self.font(18), SOFT, PAD, 240)
        self.draw_board(level)
        if floods:
            r = self.card(CARD_X, 262, 246, 62, 16, 255, AMBER)
            self.line(floods[0]["severity"], self.fit(floods[0]["severity"], 214, (19, 17), 700), AMBER_INK, CARD_X + 16, 289)
            more = f"Tap to read it, and {len(floods) - 1} more" if len(floods) > 1 else "Tap to read it"
            self.line(more, self.font(15, 600), AMBER_INK, CARD_X + 16, 311)
            self.buttons["floods"] = r
        self.draw_graph(levels)
        flow = self.store.get("flow")
        if flow and flow[-1][1] > 0 and now.timestamp() - flow[-1][0] < 86400:
            self.card(CARD_X, FLOW_Y, CARDS_W, 100, 20, 140, PANE)
            self.line(f"{flow[-1][1]:.0f} tonnes a second", self.font(21, 700), WHITE, LEFT, FLOW_Y + 38)
            self.line("An Olympic pool", self.font(17), SOFT, LEFT, FLOW_Y + 64)
            self.line(rd.pool_time(flow[-1][1]), self.font(17), SOFT, LEFT, FLOW_Y + 86)

    def draw_board(self, level):
        """The gauge board, with the river's usual limits and its record beside it."""
        self.card(BOARD_X - 4, HEAD - 14, BOARD_W + 8, FOOT - HEAD + 28, 8, 255, BOARD)
        lo, hi = self.config["board"]
        n = round((hi - lo) * 10)
        for q in range(n + 1):
            v, big = lo + q / 10, q % 5 == 0
            y = self.y_of(v)
            pygame.draw.rect(self.screen, BOARD_INK, (BOARD_X, y - (2 if big else 1), BOARD_W if big else 14, 4 if big else 3))
            if big and 0 < q < n:
                self.line(f"{v:.1f}", self.font(15, 700), BOARD_INK, BOARD_X + BOARD_W - 1, y - 6, "right")
        record, when = self.config["record"]
        for v, label in ((record, f"Record, {when}"), (self.config["normal"][1], "Top of normal"),
                         (self.config["normal"][0], "Bottom of normal")):
            y = self.y_of(v)
            for x in range(BOARD_X - 118, BOARD_X - 8, 11):
                self.screen.blit(rounded(6, 2, 1, WHITE, 170), (x, y))
            self.line(label, self.font(14, 600), WHITE, BOARD_X - 12, y - 6, "right")
        y, x = self.y_of(level), BOARD_X + BOARD_W + 5
        pygame.draw.polygon(self.screen, RED, [(x, y), (x + 20, y - 11), (x + 20, y + 11)])

    def draw_graph(self, levels):
        """The last few days, a point an hour, with the days named under it."""
        self.card(CARD_X, GRAPH_Y, CARDS_W, 142, 20, 140, PANE)
        self.line("Last four days", self.font(16, 650), WHITE, LEFT, GRAPH_Y + 28)
        end, hours, w = levels[-1][0], {}, CARDS_W - 36
        for t, v in levels:
            hours.setdefault((end - t) // 3600, []).append(v)
        hours = [sum(vs) / len(vs) for h, vs in sorted(hours.items(), reverse=True) if h < rd.DAYS * 24]
        line, y = graph(tuple(hours), w, 74)
        self.screen.blit(line, (LEFT, GRAPH_Y + 38))
        self.put(disc(11, WHITE), LEFT + w - 1, GRAPH_Y + 38 + y)
        first = end - (len(hours) - 1) * 3600
        for t in range(int(first), int(end), 3600):              # each noon in the graph
            d = datetime.fromtimestamp(t, rd.LOCAL)
            x = LEFT + (t - first) / max(1, end - first) * w
            if d.hour == 12 and LEFT + 12 < x < LEFT + w - 12:
                self.line(f"{d:%a}", self.font(13), SOFT, x, GRAPH_Y + 132, "mid")

    # ── A flood warning ───────────────────────────────────────────────────────

    def draw_warning(self, now, floods):
        f = floods[min(self.reading, len(floods) - 1)]
        self.screen.blit(scene("flood", 760), (0, 0))
        self.draw_top(now, "River")
        self.card(CARD_X, 78, CARD_W, 640, 22, 150, (20, 22, 30))
        self.line(f["severity"], self.font(28, 700), AMBER, LEFT, 122)
        y = 156
        for text, colour, fonts, height in ((f["area"], WHITE, [self.font(20, 650), self.font(17, 650)], 60),
                                            (f["message"], SOFT, [self.font(px) for px in range(22, 12, -1)], 480)):
            font, lines, lh = fitted(text, fonts, RIGHT - LEFT, height)
            for s in lines:
                self.line(s, font, colour, LEFT, y)
                y += lh if s else lh // 2
            y += 12
        self.draw_dots(len(floods), self.reading, SCREEN_W // 2 - len(floods) * 8, 770)

    def paint(self, now):
        floods = self.store.get("floods")
        if self.reading is not None and floods:
            self.draw_warning(now, floods)
        else:
            self.draw_river(now)

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def swiped(self, step):
        floods = self.store.get("floods") or []
        if self.reading is not None and floods:
            self.reading = (self.reading + step) % len(floods)

    def tapped(self, hit, pos):
        if hit == "back":
            self.reading = None
        elif hit == "floods":
            self.reading = 0

    def tick(self):
        super().tick()
        if self.dimmed or not self.store.get("floods"):
            self.reading = None
        elif self.reading is not None:
            self.reading = min(self.reading, len(self.store.get("floods")) - 1)

    def state(self, now):
        return self.reading, self.store.stamp()


if __name__ == "__main__":
    config = rd.load_config()
    RiverDisplay(rd.Store(config).start(), config).run()
