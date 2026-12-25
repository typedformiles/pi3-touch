#!/usr/bin/env python3
"""
Energy & Grid Display
How clean the electricity is, fullscreen on the HyperPixel 4.0 (480x800 portrait).

The whole screen takes the colour of the grid, green when it's clean to red when it isn't, with
the carbon intensity now, the best few hours to run the washing machine or charge a car, and
where the power is coming from. Tap either card for more: the next 48 hours, or every fuel.
Swipe sideways, or tap the name, to change place (places.json). Data is fetched in the
background (energy_data.Store).
"""

import math
import os
import sys
import time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import energy_data as ed  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, LEFT, PAD, RIGHT, SCREEN_H, SCREEN_W, TOP_H  # noqa: E402
from pglook import WHITE, backdrop, disc, ring, rounded, strip, truncate  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
BACK_TO_NOW = 60            # seconds of inactivity before a detail page goes back to Now
STALE_AFTER = 3600          # say so when the data is older than this (seconds)
PAGES = ["Now", "Mix", "Forecast"]

# ── Colours ───────────────────────────────────────────────────────────────────
# Per band: the screen's top, middle and bottom, and the colour for bars and figures on it
SKIES = {"very low":  ((10, 116, 88), (8, 68, 62), (6, 26, 32)),
         "low":       ((56, 112, 44), (30, 70, 40), (10, 28, 24)),
         "moderate":  ((132, 96, 16), (86, 60, 22), (32, 22, 16)),
         "high":      ((156, 74, 18), (98, 44, 24), (36, 18, 18)),
         "very high": ((156, 38, 44), (94, 26, 42), (34, 12, 22))}
WAITING = ((44, 62, 78), (28, 40, 54), (12, 18, 28))
BAND_COLOURS = {"very low": (104, 230, 168), "low": (178, 228, 108), "moderate": (255, 216, 92),
                "high": (255, 166, 84), "very high": (255, 122, 112)}
FUEL_COLOURS = {"wind": (110, 196, 255), "solar": (255, 216, 92), "hydro": (92, 222, 222),
                "nuclear": (196, 160, 255), "biomass": (178, 208, 116), "imports": (186, 196, 214),
                "other": (148, 160, 180), "gas": (255, 146, 92), "coal": (196, 152, 134)}
SOFT  = (230, 236, 232)     # second-rank text
FAINT = (190, 200, 198)

# ── Layout (portrait 480x800) ─────────────────────────────────────────────────
BEST_Y, BEST_H = 362, 216   # Now: the best-time card
MIX_Y,  MIX_H  = 590, 196   # ... and the mix card


def band_colour(b):
    return BAND_COLOURS.get(b, WHITE)


def fuel_colour(f):
    return FUEL_COLOURS.get(f, FUEL_COLOURS["other"])


def until(delta):
    """"1h 56m" / "12m" for a timedelta."""
    mins = max(0, int(delta.total_seconds() // 60))
    return f"{mins // 60}h {mins % 60:02d}m" if mins >= 60 else f"{mins}m"


def day_label(day, now):
    if day == now.date():
        return "Today"
    if day == now.date() + timedelta(days=1):
        return "Tomorrow"
    return f"{day:%A}"


def hhmm(t):
    return f"{t.astimezone(ed.LOCAL):%H:%M}"


def span(w):
    return f"{hhmm(w['start'])}–{hhmm(w['end'])}"


def percent(p):
    return f"{p:.1f}%" if 0 < p < 1 else f"{p:.0f}%"


def coloured(mix):
    """The mix for a ring or a strip, cleanest fuels first."""
    return tuple((mix.get(f, 0), fuel_colour(f)) for f in ed.FUELS + sorted(set(mix) - set(ed.FUELS)))


class EnergyDisplay(pgapp.App):
    title = "Energy & Grid"
    pages = PAGES
    soft = SOFT

    def __init__(self, config, store, screen=None):
        super().__init__(screen)
        self.places = config["places"]
        self.window_hours = config.get("window_hours", 3)
        self.store = store
        self.place_i = 0
        self.cache = {}             # (place, fetched) -> parsed data

    # ── What to show ──────────────────────────────────────────────────────────

    @property
    def place(self):
        return self.places[self.place_i]

    def data(self):
        """The current place's data, parsed once per fetch."""
        entry = self.store.get(self.place)
        if not entry:
            return None
        key = (self.place["name"], entry["fetched"])
        if key not in self.cache:
            try:
                self.cache[key] = ed.parse_entry(entry)
            except (KeyError, TypeError, ValueError) as e:
                print(f"[energy] bad data for {self.place['name']}: {e}", flush=True)
                self.cache[key] = None
            self.cache = {k: v for k, v in self.cache.items() if k[0] != key[0] or k == key}
        return self.cache[key]

    def current(self, now):
        """(this half hour, its band), or (None, None)."""
        d = self.data()
        cur = ed.current(d["periods"], now) if d else None
        return (cur, cur["index"] or ed.band(ed.value(cur), d["periods"])) if cur else (None, None)

    # ── The top ───────────────────────────────────────────────────────────────

    def draw_place(self, d):
        """The place, a dot for each one there is, and a note about its data."""
        self.line(truncate(self.place["name"], self.font(30, 700), 260), self.font(30, 700), WHITE, PAD, 92)
        self.draw_dots(len(self.places), self.place_i)
        self.buttons["place"] = pygame.Rect(0, TOP_H, 300, 64)
        entry = self.store.get(self.place)
        if entry and time.time() - entry["fetched"] > STALE_AFTER:
            note = f"From {datetime.fromtimestamp(entry['fetched'], ed.LOCAL):%H:%M}"
        else:
            note = d["region"] if d and d["region"] != self.place["name"] else ""
        self.line(truncate(note, self.font(17), 170), self.font(17), SOFT, SCREEN_W - PAD, 91, "right")

    def draw_waiting(self):
        err = self.store.error(self.place)
        self.draw_message(f"Fetching grid data for {self.place['name']}…", f"({err} - retrying)" if err else "")

    def draw_bars(self, ps, periods, x, w, bottom, h, top, best=()):
        """Half hours as bars in their band's colour; those outside the best windows (if any) dimmer."""
        step = w / len(ps)
        for i, p in enumerate(ps):
            colour = band_colour(p["index"] or ed.band(p["forecast"], periods))
            on = not best or any(b["start"] <= p["start"] < b["end"] for b in best)
            x0, tall = round(x + i * step), max(4, round(h * p["forecast"] / top))
            bar = rounded(max(2, round(x + (i + 1) * step) - x0 - (2 if step > 6 else 1)), tall, 2, colour, 255 if on else 105)
            self.screen.blit(bar, (x0, bottom - tall))

    # ── Now ───────────────────────────────────────────────────────────────────

    def draw_now(self, now):
        d = self.data()
        self.draw_place(d)
        cur, band = self.current(now)
        if not cur:
            return self.draw_waiting()
        periods = d["periods"]

        # The number, what that means, and where it's heading
        colour = band_colour(band)
        r = self.line(f"{ed.value(cur)}", self.font(120, 700), WHITE, PAD - 6, 232)
        self.line("grams of CO₂", self.font(20, 600), WHITE, r.right + 14, 200)
        self.line("per kWh" + (", measured" if cur["actual"] is not None else ""), self.font(20), SOFT, r.right + 14, 228)
        self.line(f"{(band or 'unknown').capitalize()} carbon", self.font(34, 700), colour, PAD, 284)
        tr = ed.trend(periods, now)
        if tr:
            words = {"falling": "Greener over the next 3 hours", "rising": "Dirtier over the next 3 hours",
                     "steady": "Steady for the next 3 hours"}[tr[0]]
            self.line(words, self.font(18), SOFT, PAD, 311)
        w = (SCREEN_W - 2 * PAD - 4 * 6) / 5
        for i, name in enumerate(ed.BANDS):
            on = name == band
            self.screen.blit(rounded(round(w), 10 if on else 6, 5 if on else 3, BAND_COLOURS[name] if on else WHITE,
                                     255 if on else 70), (round(PAD + i * (w + 6)), 330 if on else 332))

        self.draw_best(d, now)
        self.draw_sources(d, now)

    def draw_best(self, d, now):
        """The best hours to plug something in, on the next 24 hours' bars."""
        y = BEST_Y
        self.card(CARD_X, y, CARD_W, BEST_H)
        self.buttons["page:Forecast"] = pygame.Rect(CARD_X, y, CARD_W, BEST_H)
        self.line("Best time to plug in", self.font(20, 650), WHITE, LEFT, y + 36)
        self.chevron(RIGHT - 6, y + 29)
        best = ed.best_window(d["periods"], now, self.window_hours)
        if not best:
            return self.line("Not enough forecast yet", self.font(20), SOFT, LEFT, y + 80)
        r = self.line(span(best), self.font(38, 700), WHITE, LEFT - 1, y + 84)
        start = best["start"].astimezone(ed.LOCAL)
        when = "now" if best["start"] <= now else f"in {until(best['start'] - now)}"
        self.line(when, self.font(20, 650), band_colour(best["band"]), RIGHT, y + 66, "right")
        self.line(day_label(start.date(), now), self.font(17), SOFT, RIGHT, y + 87, "right")
        ps = ed.ahead(d["periods"], now)[:48]
        self.draw_bars(ps, d["periods"], LEFT, RIGHT - LEFT, y + 178, 74, max(p["forecast"] for p in ps) or 1, [best])
        for i, p in enumerate(ps):
            t = p["start"].astimezone(ed.LOCAL)
            if t.hour % 6 == 0 and t.minute == 0 and 1 < i < 45:
                self.line(f"{t:%H}:00", self.font(14), SOFT, LEFT + i * (RIGHT - LEFT) / len(ps), y + 199, "mid")

    def draw_sources(self, d, now):
        """What's making the power: the mix as a bar, and its biggest four."""
        y = MIX_Y
        self.card(CARD_X, y, CARD_W, MIX_H)
        self.buttons["page:Mix"] = pygame.Rect(CARD_X, y, CARD_W, MIX_H)
        self.line("Where it's coming from", self.font(20, 650), WHITE, LEFT, y + 36)
        self.chevron(RIGHT - 6, y + 29)
        mix, _ = ed.mix_now(d, now)
        if not mix:
            return self.line("Not known just now", self.font(20), SOFT, LEFT, y + 80)
        r = self.line(f"{ed.groups(mix)['zero carbon']:.0f}%", self.font(30, 700), WHITE, LEFT, y + 78)
        self.line("zero carbon", self.font(18), SOFT, r.right + 8, y + 78)
        self.screen.blit(strip(coloured(mix), RIGHT - LEFT, 18), (LEFT, y + 94))
        for i, (fuel, pct) in enumerate([(f, p) for f, p in ed.by_share(mix) if p > 0][:4]):
            x, by = LEFT + (i % 2) * 216, y + 143 + (i // 2) * 30
            self.put(disc(13, fuel_colour(fuel)), x + 7, by - 6)
            self.line(fuel.capitalize(), self.font(18), WHITE, x + 22, by)
            self.line(percent(pct), self.font(18, 700), WHITE, x + 188 + (i % 2) * 12, by, "right")

    # ── Every fuel ────────────────────────────────────────────────────────────

    def draw_mix(self, now):
        d = self.data()
        mix, when = ed.mix_now(d, now) if d else (None, None)
        self.draw_place(d)
        if not mix:
            return self.draw_waiting()
        cx, cy = 136, 252
        self.put(ring(coloured(mix), 110, 74, 1.5), cx, cy)
        g = ed.groups(mix)
        self.line(f"{g['zero carbon']:.0f}%", self.font(44, 700), WHITE, cx, cy + 8, "mid")
        self.line("zero carbon", self.font(16), SOFT, cx, cy + 32, "mid")
        for i, (name, words) in enumerate((("zero carbon", "wind, sun, water, nuclear"), ("fossil", "gas and coal"),
                                           ("other", "biomass, imports"))):
            y = 190 + i * 68
            r = self.line(f"{g[name]:.0f}%", self.font(28, 700), WHITE, 268, y)
            self.line(name.capitalize(), self.font(17, 650), WHITE, r.right + 8, y - 1)
            self.line(words, self.font(15), SOFT, 268, y + 22)

        # A bar per fuel, biggest first
        rows, top, y0 = ed.by_share(mix)[:10], max(mix.values()) or 1, 390
        self.card(CARD_X, y0, CARD_W, SCREEN_H - 14 - y0)
        step = min(44, (SCREEN_H - 34 - y0) // len(rows))
        for i, (fuel, pct) in enumerate(rows):
            cy = y0 + 10 + i * step + step // 2
            self.put(disc(13, fuel_colour(fuel)), LEFT + 7, cy)
            ink = WHITE if pct > 0 else FAINT
            self.line(fuel.capitalize(), self.font(18), ink, LEFT + 24, cy + 6)
            w = round(190 * pct / top)
            if w:
                self.screen.blit(rounded(max(w, 10), 10, 5, fuel_colour(fuel)), (166, cy - 5))
            self.line(percent(pct), self.font(18, 700), ink, RIGHT, cy + 6, "right")

    # ── The next 48 hours ─────────────────────────────────────────────────────

    def draw_forecast(self, now):
        d = self.data()
        self.draw_place(d)
        ps = ed.ahead(d["periods"], now) if d else []
        if not ps:
            return self.draw_waiting()
        periods = d["periods"]
        days = ed.best_by_day(periods, now, self.window_hours)

        self.card(CARD_X, 134, CARD_W, 336)
        chart = pygame.Rect(72, 206, RIGHT - 72, 216)
        top = max(p["forecast"] for p in ps)
        step = 50 if top <= 200 else 100
        top = step * math.ceil(max(top, 1) / step)
        t0, hours = ps[0]["start"], len(ps) / 2

        def px(t):
            return chart.x + chart.w * (t - t0).total_seconds() / 3600 / hours
        self.line(f"The next {round(hours)} hours", self.font(20, 650), WHITE, LEFT, 168)
        self.line("grams per kWh", self.font(15), SOFT, RIGHT, 167, "right")
        for g in range(0, top + 1, step):
            y = round(chart.bottom - chart.h * g / top)
            self.screen.blit(rounded(chart.w, 1, 0, WHITE, 50), (chart.x, y))
            self.line(f"{g}", self.font(14), SOFT, chart.x - 10, y + 5, "right")
        t = t0.astimezone(ed.LOCAL).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while px(t) < chart.right - 8:                         # the time every 6 hours, the day at midnight
            if t.hour % 6 == 0:
                x = round(px(t))
                if t.hour == 0:
                    self.screen.blit(rounded(1, chart.h + 14, 0, WHITE, 120), (x, chart.y - 14))
                    self.line(f"{t:%a}", self.font(15, 650), WHITE, x + 6, chart.y - 5)
                if x > chart.x + 14:
                    self.line(f"{t:%H}", self.font(14), SOFT, x, chart.bottom + 21, "mid")
            t += timedelta(hours=1)
        self.draw_bars(ps, periods, chart.x, chart.w, chart.bottom, chart.h, top, [w for _, w in days])

        # The best window each day, and the one to avoid
        h = self.window_hours
        rows = [(day_label(day, now), w, WHITE) for day, w in days[:3]]
        worst = ed.best_window(periods, now, h, worst=True)
        rows += [("Avoid", worst, WHITE)] if worst else []
        self.line(f"Greenest {f'{h:g} hours' if h != 1 else 'hour'}", self.font(20, 650), WHITE, PAD, 508)
        self.card(CARD_X, 524, CARD_W, 14 + 60 * len(rows))
        for i, (label, w, ink) in enumerate(rows):
            y = 531 + i * 60
            if i:
                self.screen.blit(rounded(RIGHT - LEFT, 1, 0, WHITE, 40), (LEFT, y))
            self.line(label, self.font(19), SOFT, LEFT, y + 37)
            self.line(span(w), self.font(24, 700), ink, 148, y + 38)
            self.put(disc(12, band_colour(w["band"])), 330, y + 30)
            self.line(f"{w['avg']:.0f} g", self.font(20, 650), WHITE, RIGHT, y + 37, "right")

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        self.screen.blit(backdrop(SKIES.get(self.current(now)[1], WAITING)), (0, 0))
        self.draw_top(now, {"Mix": "Where it's coming from", "Forecast": "Best times"}.get(self.page))
        {"Now": self.draw_now, "Mix": self.draw_mix, "Forecast": self.draw_forecast}[self.page](now)

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def swiped(self, step):
        self.place_i = (self.place_i + step) % len(self.places)

    def tapped(self, hit, pos):
        if hit == "place":
            self.swiped(1)
        elif hit == "back":
            self.page = "Now"

    def tick(self):
        super().tick()
        if self.idle() > BACK_TO_NOW:
            self.page = "Now"

    def now(self):
        return datetime.now(ed.LOCAL)

    def state(self, now):
        return self.place_i, (self.store.get(self.place) or {}).get("fetched"), self.store.error(self.place)


if __name__ == "__main__":
    cfg = ed.load_config()
    store = ed.Store(cfg["places"]).start()
    EnergyDisplay(cfg, store).run()
