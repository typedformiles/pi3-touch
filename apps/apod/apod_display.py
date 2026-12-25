#!/usr/bin/env python3
"""
Space Picture Display
NASA's Astronomy Picture of the Day, fullscreen on the HyperPixel 4.0 (480x800 portrait).

The day's picture as big as fits, over a soft blur of itself, with its title and credit at the
foot. Tap it to see it on its own, filling the screen. Swipe left for the day before and right
for the day after. "Read about it" opens the astronomer's explanation, "All days" a wall of the
last few weeks: tap one to see it, swipe for more. Pictures are fetched in the background
(apod_data.Store).
"""

import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import apod_data as ad  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import DIM_AFTER, PAD, SCREEN_H, SCREEN_W, TOP_H  # noqa: E402
from pglook import WHITE, backdrop, disc, fitted, icon, rounded, to_surface, truncate, wrap  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
PICTURES_KEPT = 4           # decoded pictures kept in memory (the one on show and its neighbours)
PAGES = ["Picture", "About", "Days"]

# ── Look and layout (portrait 480x800) ────────────────────────────────────────
SPACE   = ((22, 32, 74), (10, 14, 38), (4, 6, 16))      # behind everything until there's a picture
SOFT    = (214, 222, 238)   # second-rank text
WIDE    = SCREEN_W - 2 * PAD
BUTTONS_Y = 728             # the picture's two buttons
COLS, ROWS = 2, 3           # tiles on the wall
TILE_W, TILE_H, TILE_GAP = 221, 212, 10
WALL_Y  = 68


def shade(h, top, bottom):
    """A black band across the screen fading from top to bottom (0-255)."""
    column = Image.new("RGBA", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        column.putpixel((0, y), (0, 0, 0, round(top + (bottom - top) * t * t * (3 - 2 * t))))
    return to_surface(column.resize((SCREEN_W, h)))


class ApodDisplay(pgapp.App):
    title = "Space Picture"
    pages = PAGES
    soft = SOFT

    def __init__(self, store, screen=None):
        super().__init__(screen)
        self.store = store
        self.shade_top = shade(110, 150, 0)
        self.shade_bottom = shade(360, 0, 235)
        self.shade_tile = shade(150, 0, 240).subsurface((0, 0, TILE_W, 150))
        self.date = None            # the day on show (None: the newest)
        self.fill = False           # just the picture, filling the screen (cropped)
        self.days_from = 0          # first day on the wall
        self.pictures = {}          # (date, mtime) -> {"fit", "fill", "backdrop"} Surfaces, or None
        self.laid_out = None, None  # the explanation on show, wrapped
        self.tiles = {}             # date -> Surface, or None

    # ── The days and their pictures ───────────────────────────────────────────

    def days(self):
        return self.store.days()

    def current(self):
        ds = self.days()
        return next((d for d in ds if d["date"] == self.date), ds[0] if ds else None)

    def step(self, older):
        ds, cur = self.days(), self.current()
        if not cur:
            return
        i = ds.index(cur) + (1 if older else -1)
        if 0 <= i < len(ds):
            self.date = ds[i]["date"]

    def prepared(self, day):
        """The day's picture decoded and scaled for the screen - fit, fill and a blurred
        backdrop - or None (no picture yet, or one that won't load)."""
        path = self.store.picture(day["date"])
        if not path:
            return None
        k = (day["date"], os.path.getmtime(path))
        if k not in self.pictures:
            try:
                img = pygame.image.load(path).convert()
            except (pygame.error, OSError) as e:
                print(f"[apod] can't show {path}: {e}", flush=True)
                self.pictures[k] = None
                return None
            scale = pygame.transform.smoothscale
            w, h = img.get_size()
            fit = min(SCREEN_W / w, SCREEN_H / h)
            cover = max(SCREEN_W / w, SCREEN_H / h)              # the middle of it, screen-shaped
            crop = pygame.Rect(0, 0, min(w, round(SCREEN_W / cover)), min(h, round(SCREEN_H / cover)))
            crop.center = w // 2, h // 2
            crop.clamp_ip(img.get_rect())
            back = scale(scale(scale(img, (30, 50)), (120, 200)), (SCREEN_W, SCREEN_H))
            back.fill((92, 92, 92), special_flags=pygame.BLEND_MULT)     # darker, so the picture stands out
            self.pictures[k] = {"fit": scale(img, (max(1, round(w * fit)), max(1, round(h * fit)))),
                                "fill": scale(img.subsurface(crop), (SCREEN_W, SCREEN_H)), "backdrop": back}
            while len(self.pictures) > PICTURES_KEPT:
                self.pictures.pop(next(iter(self.pictures)))
        return self.pictures[k]

    def tile(self, day):
        """The day's picture as a tile with soft corners, its title over the foot of it."""
        if day["date"] not in self.tiles:
            path = self.store.thumb(day["date"])
            if not path:
                return None
            try:
                img = pygame.image.load(path).convert()
                w, h = img.get_size()
                k = min(w / TILE_W, h / TILE_H)
                crop = pygame.Rect(0, 0, int(TILE_W * k), int(TILE_H * k))
                crop.center = w // 2, h // 2
                pic = pygame.transform.smoothscale(img.subsurface(crop.clamp(img.get_rect())), (TILE_W, TILE_H))
                pic.blit(self.shade_tile, (0, TILE_H - 150))
                mask = Image.new("L", (TILE_W * 2, TILE_H * 2), 0)
                ImageDraw.Draw(mask).rounded_rectangle((0, 0, TILE_W * 2 - 1, TILE_H * 2 - 1), 32, fill=255)
                out = Image.frombytes("RGB", (TILE_W, TILE_H), pygame.image.tostring(pic, "RGB"))
                out.putalpha(mask.resize((TILE_W, TILE_H), Image.LANCZOS))
                self.tiles[day["date"]] = to_surface(out)
            except (pygame.error, OSError, ValueError) as e:
                print(f"[apod] can't show {path}: {e}", flush=True)
                self.tiles[day["date"]] = None
        return self.tiles[day["date"]]

    @staticmethod
    def when(day, today):
        """"Today", "Yesterday" or "Fri 16 Oct"."""
        d = date.fromisoformat(day)
        return {0: "Today", 1: "Yesterday"}.get((today - d).days, f"{d:%a} {d.day} {d:%b}")

    # ── The picture ───────────────────────────────────────────────────────────

    def draw_waiting(self):
        err = self.store.error()
        self.draw_message("Fetching the space picture…", f"({err} - retrying)" if err else "")

    def draw_play(self, cx, cy, size):
        self.put(disc(size, WHITE), cx, cy)
        self.put(icon("play", round(size * .42), SPACE[1]), cx + size * .03, cy)

    def draw_picture(self, now):
        d = self.current()
        if not d:
            self.draw_top(now)
            return self.draw_waiting()
        pic = self.prepared(d)
        if self.fill and pic:                                  # nothing but the picture
            self.screen.blit(pic["fill"], (0, 0))
            self.buttons["picture"] = self.screen.get_rect()
            return
        if pic:
            self.screen.blit(pic["backdrop"], (0, 0))
            h = pic["fit"].get_height()                        # in the space above the title, if it's short enough
            self.screen.blit(pic["fit"], pic["fit"].get_rect(center=(SCREEN_W // 2, 324 if h <= 520 else 400)))
            self.screen.blit(self.shade_top, (0, 0))
        else:
            if d["video"] and not d["picture"]:
                self.draw_play(SCREEN_W // 2, 290, 96)
                self.draw_message("This one's a video", "Watch it at science.nasa.gov/apod", 384)
            else:
                self.draw_message("Fetching the picture…", y=340)
        self.screen.blit(self.shade_bottom, (0, SCREEN_H - self.shade_bottom.get_height()))
        self.draw_top(now)

        f = self.font(31, 700)
        lines = wrap(d["title"], f, WIDE, 3)
        y = BUTTONS_Y - 56 - 36 * (len(lines) - 1)
        for i, s in enumerate(lines):
            self.line(s, f, WHITE, PAD, y + i * 36)
        meta = self.when(d["date"], now.date())
        meta += " · still from a video" if d["video"] and d["picture"] else ""
        meta += f" · {ad.credit_line(d['credit'])}" if d["credit"] else ""
        self.line(truncate(meta, self.font(17), WIDE), self.font(17), SOFT, PAD, BUTTONS_Y - 24)
        self.pill("page:About", (PAD, BUTTONS_Y, 209, 50), "Read about it")
        self.pill("page:Days", (PAD + 219, BUTTONS_Y, 209, 50), "All days")
        if pic:
            self.buttons["picture"] = pygame.Rect(0, TOP_H, SCREEN_W, y - 40 - TOP_H)

    # ── The explanation ───────────────────────────────────────────────────────

    def draw_about(self, now):
        self.draw_top(now, "Picture")
        d = self.current()
        if not d:
            return self.draw_waiting()
        y, f = 108, self.font(30, 700)
        for s in wrap(d["title"], f, WIDE, 3):
            self.line(s, f, WHITE, PAD, y)
            y += 36
        meta = self.when(d["date"], now.date()) + (f" · {ad.credit_line(d['credit'])}" if d["credit"] else "")
        for s in wrap(meta, self.font(16), WIDE, 2):
            self.line(s, self.font(16), SOFT, PAD, y - 4)
            y += 21
        y += 20
        key = (d["date"], d["explanation"], y)
        if key != self.laid_out[0]:                             # as big as fits
            self.laid_out = key, fitted(d["explanation"], [self.font(px, 500) for px in range(22, 13, -1)], WIDE,
                                        SCREEN_H - 12 - y)
        f, lines, lh = self.laid_out[1]
        for s in lines:
            if s:
                self.line(s, f, WHITE, PAD, y)
            y += lh if s else lh // 2

    # ── The wall of days ──────────────────────────────────────────────────────

    def draw_days(self, now):
        ds, n = self.days(), COLS * ROWS
        self.days_from = max(0, min(self.days_from, (len(ds) - 1) // n * n))
        self.draw_top(now, "Picture")
        if not ds:
            return self.draw_waiting()
        x0 = (SCREEN_W - COLS * TILE_W - (COLS - 1) * TILE_GAP) // 2
        f = self.font(17, 650)
        for k, d in enumerate(ds[self.days_from:self.days_from + n]):
            r = pygame.Rect(x0 + k % COLS * (TILE_W + TILE_GAP), WALL_Y + k // COLS * (TILE_H + TILE_GAP), TILE_W, TILE_H)
            pic = self.tile(d)
            if pic:
                self.screen.blit(pic, r)
            else:
                self.card(*r, 16)
            if d["video"]:
                self.draw_play(*((r.right - 26, r.y + 26, 32) if pic else (r.centerx, r.y + 70, 56)))
            lines = wrap(d["title"], f, TILE_W - 24, 2)
            for i, s in enumerate(lines):
                self.line(s, f, WHITE, r.x + 12, r.bottom - 14 - 20 * (len(lines) - 1 - i))
            self.line(self.when(d["date"], now.date()), self.font(14, 600), SOFT, r.x + 12,
                      r.bottom - 14 - 20 * len(lines) - 2)
            self.buttons[f"day:{d['date']}"] = r
        self.draw_pager((len(ds) + n - 1) // n, self.days_from // n)

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        d = self.current() if self.page != "Picture" else None
        pic = d and self.prepared(d)
        if pic:                                                # its colours, dark enough to read over
            self.screen.blit(pic["backdrop"], (0, 0))
            self.screen.blit(rounded(SCREEN_W, SCREEN_H, 0, (0, 0, 0), 60), (0, 0))
        else:
            self.screen.blit(backdrop(SPACE), (0, 0))
        {"Picture": self.draw_picture, "About": self.draw_about, "Days": self.draw_days}[self.page](now)

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def swiped(self, step):
        if self.page == "Days":
            self.days_from = max(0, self.days_from + step * COLS * ROWS)
        else:
            self.step(older=step > 0)

    def tapped(self, hit, pos):
        if hit == "picture":
            self.fill = not self.fill
        elif hit == "back":
            self.page = "Picture"
        elif hit in ("up", "down"):
            self.swiped(1 if hit == "down" else -1)
        elif hit and hit.startswith("day:"):
            self.date, self.page = hit[4:], "Picture"

    def tick(self):
        """Back to today's picture once left alone."""
        super().tick()
        if self.dimmed:
            self.date, self.page, self.days_from, self.fill = None, "Picture", 0, False

    def state(self, now):
        return self.date, self.fill, self.days_from, self.store.stamp()


if __name__ == "__main__":
    store = ad.Store().start()
    ApodDisplay(store).run()
