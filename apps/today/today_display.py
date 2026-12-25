#!/usr/bin/env python3
"""
Today Display
The screen for when nobody's using the screen, on the HyperPixel 4.0 (480x800 portrait).

The time big, the weather outside, one sentence worth reading, and three cards from the other
apps chosen for the time of day: trains in the morning, live points during a match, the best
time to plug in of an evening. Tap a card to open its app. Other apps give way to this one
after ten minutes untouched (common/switcher.py). What to show is decided in today_data.
"""

import functools
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import today_data as td  # noqa: E402
import weather_sky  # noqa: E402  (the Weather app's: today_data adds its folder)

import pgapp  # noqa: E402
import pygame  # noqa: E402
import switcher  # noqa: E402
from pgapp import CARD_W, CARD_X, DIM_AFTER, LEFT, PAD, RIGHT  # noqa: E402
from pglook import WHITE, Serif, rounded, to_surface, truncate, wrap  # noqa: E402
from PIL import Image, ImageDraw, ImageOps  # noqa: E402
from weather_icons import small  # noqa: E402

# ── Look and layout (portrait 480x800) ────────────────────────────────────────
SOFT  = (230, 236, 246)
GREEN = (140, 236, 166)
GOLD  = (255, 214, 110)
TOP, FOOT, GAP = 272, 786, 10
WIDTH = RIGHT - LEFT
# Each card: its colour, the height it needs, and the app it opens
CARDS = {"trains": ((92, 62, 164), 150, "departures"), "day": ((44, 92, 150), 144, "weather"),
         "tomorrow": ((44, 92, 150), 124, "weather"), "word": ((122, 72, 44), 150, "wotd"),
         "power": ((38, 108, 62), 150, "energy"), "fpl": ((74, 20, 98), 190, "fpl"),
         "picture": ((34, 38, 60), 140, "apod")}


@functools.lru_cache(maxsize=2)
def photo(path, h):
    """The space picture cropped to a card, darker towards the foot for its title."""
    im = Image.open(path)
    im.draft("RGB", (CARD_W * 2, h * 2))
    im = ImageOps.fit(im.convert("RGB"), (CARD_W, h), Image.LANCZOS)
    shade = Image.new("L", (1, h))
    for y in range(h):
        shade.putpixel((0, y), round(min(1, max(0, (y - h + 120) / 100)) * 215))
    im.paste((10, 12, 24), (0, 0), shade.resize((CARD_W, h)))
    mask = Image.new("L", (CARD_W * 3, h * 3), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, CARD_W * 3 - 1, h * 3 - 1), 66, fill=255)
    im.putalpha(mask.resize((CARD_W, h), Image.LANCZOS))
    return to_surface(im)


def heights(cards):
    """How tall each card is: what it needs, with the room left over shared out (all of it to
    the picture, if there is one)."""
    need = [CARDS[c][1] for c in cards]
    spare = FOOT - TOP - GAP * (len(cards) - 1) - sum(need)
    if "picture" in cards:
        need[list(cards).index("picture")] += spare
        return need
    return [h + min(40, spare // len(cards)) for h in need]


class TodayDisplay(pgapp.App):
    title = "Today"
    soft = SOFT
    rests = False               # it's where the others go

    def __init__(self, sources, screen=None):
        super().__init__(screen)
        self.sources = sources
        self.serifs = {}
        self.warned = set()
        if switcher.came_from_idle():           # nobody about: start dimmed, as the last app was
            self.last_touch = time.time() - DIM_AFTER - 1

    def now(self):
        return datetime.now(td.LOCAL)

    def serif(self, size, bold=False):
        if (size, bold) not in self.serifs:
            self.serifs[size, bold] = Serif(size, bold)
        return self.serifs[size, bold]

    # ── The top ───────────────────────────────────────────────────────────────

    def draw_head(self, facts, now):
        w = facts["weather"]
        kind, day = "cloud-night" if not 7 <= now.hour < 18 else "cloud", True
        if w:
            icon, day = td.wd.describe(w["current"]["weather_code"])[1], w["ahead"][0]["is_day"]
            near = any(abs((now - w["today"][k]).total_seconds()) < 40 * 60 for k in ("sunrise", "sunset"))
            kind = weather_sky.sky_kind(icon, day, near)
        self.screen.blit(weather_sky.plain(kind), (0, 0))
        self.draw_top(now, label=f"{now:%A} {now.day} {now:%B}")
        self.line(f"{now:%H:%M}", self.font(102, 700), WHITE, PAD - 4, 165)
        if w:
            self.put(small(icon, 58, bool(day)), 350, 120)
            self.line(f"{round(w['ahead'][0]['temperature_2m'])}°", self.font(46, 700), WHITE, 456, 137, "right")
        for i, s in enumerate(wrap(td.sentence(facts, now), self.font(24, 600), 428, 2)):
            self.line(s, self.font(24, 600), WHITE, PAD, 214 + i * 31)

    # ── The cards: each draws itself from y, h tall ───────────────────────────

    def tile(self, name, y, h, label):
        self.card(CARD_X, y, CARD_W, h, 22, 215, CARDS[name][0])
        self.line(label, self.font(16, 650), SOFT, LEFT, y + 30)
        self.chevron(RIGHT - 2, y + 25, 18)

    def draw_trains(self, facts, now, y, h):
        t = facts["trains"]
        first, rest = t["next"][0], t["next"][1:4]
        self.tile("trains", y, h, t["title"])
        m = y + (h - 150) // 2                  # the middle part, when there's room to spare
        mins = td.dd.countdown(first["time"], now)
        big, unit = (mins.split(" ") + [""])[:2] if mins.endswith("min") else (mins, "")
        r = self.line(big, self.fit(big, 200, (72, 60, 48), 700), WHITE, LEFT - 2, m + 100)
        self.line(unit, self.font(22, 650), WHITE, r.right + 8, m + 100)
        self.line(f"{first['time'].astimezone(td.LOCAL):%H:%M}", self.font(30, 700), WHITE, RIGHT, m + 74, "right")
        where = first["dest"] + (f", platform {first['platform']}" if first["platform"] else "")
        self.line(truncate(where, self.font(17), 230), self.font(17), SOFT, RIGHT, m + 100, "right")
        if rest:
            times = [f"{d['time'].astimezone(td.LOCAL):%H:%M}" for d in rest]
            words = "Then " + (", ".join(times[:-1]) + " and " if len(times) > 1 else "") + times[-1]
            self.line(words, self.font(18), SOFT, LEFT, y + h - 20)

    def draw_day(self, facts, now, y, h):
        self.tile("day", y, h, "The day ahead" if now.hour < 12 else "The hours ahead")
        m = y + (h - 144) // 2 - 2
        for i, hour in enumerate(facts["weather"]["ahead"][1:12:2]):
            x = LEFT + 30 + i * 71
            self.line(f"{hour['time']:%H:%M}", self.font(14), SOFT, x, m + 56, "mid")
            self.put(small(td.wd.describe(hour["weather_code"])[1], 38, bool(hour["is_day"])), x, m + 82)
            self.line(f"{round(hour['temperature_2m'])}°", self.font(20, 700), WHITE, x + 3, m + 130, "mid")

    def draw_tomorrow(self, facts, now, y, h):
        d = facts["weather"]["tomorrow"]
        words, icon = td.wd.describe(d["weather_code"])
        self.tile("tomorrow", y, h, "Tomorrow")
        m = y + (h - 124) // 2
        self.put(small(icon, 60), LEFT + 32, m + 78)
        r = self.line(f"{round(d['temperature_2m_max'])}°", self.font(44, 700), WHITE, 112, m + 94)
        x = max(212, r.right + 20)
        self.line(truncate(words, self.font(20, 650), RIGHT - x), self.font(20, 650), WHITE, x, m + 74)
        wind = f"{round(d['wind_speed_10m_max'])} knots {td.wd.compass(d['wind_direction_10m_dominant'])}"
        self.line(f"Low {round(d['temperature_2m_min'])}°, {wind}", self.font(17), SOFT, x, m + 100)

    def draw_word(self, facts, now, y, h):
        w = facts["word"]
        self.tile("word", y, h, "Word of the day")
        f = next((f for f in (self.serif(px, True) for px in (50, 44, 38, 32)) if f.size(w["word"])[0] <= WIDTH), self.serif(28, True))
        self.line(truncate(w["word"], f, WIDTH), f, WHITE, LEFT, y + 80)
        text = td.wotd_data.plain(w["meaning"][0]["runs"]) if w["meaning"] else w["short"]
        small_serif = self.serif(20)
        for i, s in enumerate(wrap(text[:1].upper() + text[1:], small_serif, WIDTH, (h - 100) // 25)):
            self.line(s, small_serif, SOFT, LEFT, y + 112 + i * 25)

    def draw_power(self, facts, now, y, h):
        best, periods = facts["power"]["best"], facts["power"]["periods"]
        self.tile("power", y, h, "Best time to plug in")
        a, b = (best[k].astimezone(td.LOCAL) for k in ("start", "end"))
        self.line(f"{a:%H:%M}–{b:%H:%M}", self.font(38, 700), WHITE, LEFT, y + 76)
        wait = int((a - now).total_seconds() // 60)
        words = "now" if wait <= 0 else f"in {wait // 60}h {wait % 60:02d}m" if wait >= 60 else f"in {wait} min"
        self.line(words, self.font(18, 650), GREEN, RIGHT, y + 72, "right")
        room = h - 164 + 62                     # the bars: taller is dirtier
        top = max(p["forecast"] for p in periods) or 1
        step = WIDTH / 48
        for i, p in enumerate(periods):
            on = best["start"] <= p["start"] < best["end"]
            bar = max(4, round(room * p["forecast"] / top))
            self.screen.blit(rounded(7, bar, 2, GREEN if on else WHITE, 255 if on else 90), (LEFT + i * step, y + h - 16 - bar))

    def draw_fpl(self, facts, now, y, h):
        f = facts["fpl"]
        self.tile("fpl", y, h, "Your team, live" if f["phase"] == "live" else "Your team, waiting for bonus points")
        m = y + (h - 190) // 2
        r = self.line(str(f["points"]), self.font(88, 700), WHITE, LEFT - 3, m + 112)
        self.line("points", self.font(22, 650), WHITE, r.right + 10, m + 112)
        self.line(f"{f['playing']} playing now", self.font(18, 650), GREEN, RIGHT, m + 84, "right")
        self.line(f"{f['to_play']} still to play", self.font(17), SOFT, RIGHT, m + 110, "right")
        for i, p in enumerate(f["top"]):
            x = LEFT + i * 142
            self.card(x, m + 134, 134, 48, 14, 40)
            r = self.line(f"+{p['shown']}", self.font(18, 700), GOLD, x + 124, m + 165, "right")
            room = r.x - x - 17
            name = self.fit(p["name"], room, (16, 15, 14), 600)
            self.line(truncate(p["name"], name, room), name, WHITE, x + 11, m + 164)

    def draw_picture(self, facts, now, y, h):
        p = facts["picture"]
        self.screen.blit(photo(p["path"], h), (CARD_X, y))
        label = "Today's space picture" if p["date"] == now.date().isoformat() else "Space picture"
        f = self.fit(p["title"], WIDTH - 30, (22, 20, 18), 700)
        lines = wrap(p["title"], f, WIDTH - 30, 2)
        self.line(label, self.font(15, 650), SOFT, LEFT, y + h - 24 - 24 * len(lines))
        for i, s in enumerate(lines):
            self.line(s, f, WHITE, LEFT, y + h - 20 - 24 * (len(lines) - 1 - i))
        self.chevron(RIGHT - 2, y + h - 27, 18)

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        facts = self.sources.facts(now)
        self.draw_head(facts, now)
        cards = td.pick(facts, now)
        if not cards:
            return self.draw_message("Gathering the day…")
        y = TOP
        for c, h in zip(cards, heights(cards)):
            under = self.screen.subsurface((CARD_X, y, CARD_W, h)).copy()
            try:
                getattr(self, f"draw_{c}")(facts, now, y, h)
                self.buttons[f"open:{CARDS[c][2]}"] = pygame.Rect(CARD_X, y, CARD_W, h)
            except Exception as e:              # a card that can't be drawn leaves a gap, not a crash
                self.screen.blit(under, (CARD_X, y))
                if (c, str(e)) not in self.warned:
                    self.warned.add((c, str(e)))
                    print(f"[today] can't draw {c}: {type(e).__name__}: {e}", flush=True)
            y += h + GAP

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def tapped(self, hit, pos):
        if hit and hit.startswith("open:"):
            switcher.open_app(hit[5:])

    def state(self, now):
        return self.sources.stamp()


if __name__ == "__main__":
    TodayDisplay(td.Sources().start()).run()
