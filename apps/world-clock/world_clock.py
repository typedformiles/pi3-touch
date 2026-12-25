#!/usr/bin/env python3
"""
World Clock
Six cities as analogue clocks on the HyperPixel 4.0 (480x800 portrait). Each has the colour of
that city's sky right now - navy at night, violet and rose at twilight, gold around sunrise and
sunset, blue by day - from where the sun actually is there.

Tap a clock for that city's pages, on its own sky - Now, Weather, News, Money - which turn every
15 s once left alone; the arrow at the top (or 3 minutes untouched) goes back to the clocks.
Data for the open city is fetched in the background and cached (city_data.CityStore); the
clocks fetch nothing.
"""

import functools
import math
import os
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import city_data as cd  # noqa: E402
import sky  # noqa: E402
from cities import CITIES  # noqa: E402
from wmo import describe  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, LEFT, PAD, RIGHT, SCREEN_W, TABS_Y, TOP_H  # noqa: E402
from pglook import WHITE, backdrop, contrast, disc, fast, mix, rounded, to_surface, truncate, wrap  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from pygame import gfxdraw  # noqa: E402
from weather_icons import small  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
HOME = ZoneInfo("Europe/London")
CITY_IDLE = 180             # a city page goes back to the clocks after this long untouched
CYCLE_IDLE = 20             # ... and turns its pages every CYCLE_EVERY s once untouched this long
CYCLE_EVERY = 15
PAGES = ["Now", "Weather", "News", "Money"]

# ── Colours ───────────────────────────────────────────────────────────────────
NIGHT       = ((26, 30, 48), (14, 17, 30), (6, 8, 16))      # behind the clocks
SOFT        = (226, 231, 242)
FAINT       = (186, 194, 212)
SECONDS     = (255, 128, 84)    # second hand
SUN         = (255, 218, 110)
MOON        = (232, 236, 248)
MOON_DARK   = (70,  78,  100)
GOOD        = (128, 236, 166)
WARN        = (255, 206, 108)
BAD         = (255, 150, 140)
RAIN        = (160, 208, 255)

# ── Layout (portrait 480x800) ─────────────────────────────────────────────────
TILE_W, TILE_H, TILE_GAP = 222, 236, 8      # clocks: 2 x 3 tiles
TILES_Y = 64
RADIUS  = 76
FACE_Y  = 92                # face centre, from the top of its tile

SYMBOLS = {"GBP": "£", "USD": "$", "EUR": "€", "JPY": "¥", "AUD": "A$", "AED": "AED "}


def polygon(surf, pts, colour):
    gfxdraw.aapolygon(surf, pts, colour)
    gfxdraw.filled_polygon(surf, pts, colour)


def dot(surf, x, y, r, colour):
    x, y, r = round(x), round(y), max(1, round(r))
    gfxdraw.aacircle(surf, x, y, r, colour)
    gfxdraw.filled_circle(surf, x, y, r, colour)


def hand(surf, cx, cy, degrees, length, width, colour, tail=0.0):
    """A tapered hand from `tail` behind the centre to `length` in front, pointing at degrees."""
    a = math.radians(degrees)
    dx, dy = math.sin(a), -math.cos(a)
    px, py = -dy * width / 2, dx * width / 2
    back = (cx - dx * tail, cy - dy * tail)
    tip = (cx + dx * length, cy + dy * length)
    polygon(surf, [(back[0] + px, back[1] + py), (tip[0] + px * .55, tip[1] + py * .55),
                   (tip[0] - px * .55, tip[1] - py * .55), (back[0] - px, back[1] - py)], colour)
    dot(surf, tip[0], tip[1], width * .28, colour)


@functools.lru_cache(maxsize=16)
def moon(size, age, southern):
    """The moon as seen tonight: lit from the right while waxing (mirrored down south)."""
    n = size * 4
    img = Image.new("RGBA", (n, n), MOON + (0,))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, n - 1, n - 1), fill=MOON_DARK + (255,))
    r, k = n / 2, math.cos(2 * math.pi * age)
    for y in range(n):
        half = math.sqrt(max(0, r * r - (y + .5 - r) ** 2))
        a, b = (k * half, half) if age < 0.5 else (-half, -k * half)
        if southern:
            a, b = -b, -a
        if b - a > 0.5:
            d.line((r + a, y, r + b - 1, y), fill=MOON + (255,))
    return to_surface(img.resize((size, size), Image.LANCZOS))


@functools.lru_cache(maxsize=512)
def deep(colour, ratio):
    """A sky colour, darkened until white stands out from it by this contrast ratio."""
    t, out = 0, colour
    while contrast(WHITE, out) < ratio and t < 1:
        t += .02
        out = mix(colour, (8, 10, 24), t)
    return out


def until(delta):
    """"2h 05m" / "12m" / "3d 4h" for a timedelta."""
    mins = max(0, int(delta.total_seconds() // 60))
    if mins >= 48 * 60:
        return f"{mins // 1440}d {mins % 1440 // 60}h"
    return f"{mins // 60}h {mins % 60:02d}m" if mins >= 60 else f"{mins}m"


def ago(iso, now):
    if not iso:
        return ""
    mins = int((now - datetime.fromisoformat(iso)).total_seconds() // 60)
    if mins < 60:
        return f"{max(mins, 1)}m ago"
    return f"{mins // 60}h ago" if mins < 48 * 60 else f"{mins // 1440}d ago"


def money(amount, currency):
    sym = SYMBOLS.get(currency, currency + " ")
    return f"{sym}{amount:,.0f}" if amount >= 1000 else f"{sym}{amount:,.2f}"


class WorldClock(pgapp.App):
    title = "World Clock"
    pages = PAGES
    soft = SOFT
    accent = SECONDS

    def __init__(self, screen=None, store=None):
        super().__init__(screen)
        self.store = store or cd.CityStore(CITIES)
        self.cities = [(c["name"], ZoneInfo(c["tz"]), c["lat"], c["lon"]) for c in CITIES]
        self.faces = {}             # (colour, sun up) -> pre-drawn tile
        self.base = None            # clocks: everything but the hands, redrawn once a minute
        self.base_minute = None
        self.base_buttons = {}
        self.hands_at = []          # (cx, cy, tz) per clock, from the base
        self.city = None            # index of the open city, or None for the clocks
        self.days = {}              # (city, date) -> its sky through our day

    # ── Faces ─────────────────────────────────────────────────────────────────

    def face(self, colour, sun_up):
        """A clock without its hands: a tile of sky with the hour marks, and the sun or moon."""
        key = (colour, sun_up)
        if key in self.faces:
            return self.faces[key]
        k = 3
        tile = Image.new("RGB", (TILE_W * k, TILE_H * k))
        d = ImageDraw.Draw(tile)
        top, bottom = deep(mix(colour, WHITE, .1), 2.9), deep(mix(colour, (0, 0, 0), .16), 5.2)
        for y in range(TILE_H * k):                          # deeper towards the words
            d.line((0, y, TILE_W * k, y), fill=mix(top, bottom, min(1, y / (TILE_H * k * .8))))
        self.draw_marks(d, k, TILE_W / 2, FACE_Y, RADIUS, mix(top, bottom, .5))
        mx, my = TILE_W / 2, FACE_Y + RADIUS * .46            # sun or moon, below the centre

        def dot(x, y, r, c):
            d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=c)
        here = mix(top, bottom, my / (TILE_H * .8))
        if sun_up:
            dot(mx, my, 9, mix(here, SUN, .4))
            dot(mx, my, 6.5, SUN)
        else:
            dot(mx, my, 7.5, MOON)
            dot(mx + 3.6, my - 2.8, 6.5, here)
        mask = Image.new("L", tile.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, tile.width - 1, tile.height - 1), 22 * k, fill=255)
        out = tile.resize((TILE_W, TILE_H), Image.LANCZOS)
        out.putalpha(mask.resize((TILE_W, TILE_H), Image.LANCZOS))
        if len(self.faces) > 60:
            self.faces.clear()
        self.faces[key] = to_surface(out)
        return self.faces[key]

    @staticmethod
    def draw_marks(d, k, cx, cy, r, behind):
        """Twelve bars round a face (d: a Pillow drawing at k times the size)."""
        d.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), outline=mix(behind, WHITE, .4), width=k)
        for i in range(12):
            quarter = i % 3 == 0
            a = math.radians(i * 30)
            r0, r1 = r - (18 if quarter else 13), r - 7
            d.line([((cx + math.sin(a) * q) * k, (cy - math.cos(a) * q) * k) for q in (r0, r1)],
                   fill=mix(behind, WHITE, .92 if quarter else .62), width=round((4 if quarter else 2.2) * k))

    def dial(self, colour):
        """A see-through face for a city's own page."""
        k, n = 4, 2 * RADIUS + 4
        if ("dial", colour) not in self.faces:
            img = Image.new("RGBA", (n * k, n * k), WHITE + (0,))
            d = ImageDraw.Draw(img)
            d.ellipse((2 * k, 2 * k, (n - 2) * k, (n - 2) * k), fill=mix(colour, WHITE, .14) + (255,))
            self.draw_marks(d, k, n / 2, n / 2, RADIUS, mix(colour, WHITE, .14))
            self.faces["dial", colour] = to_surface(img.resize((n, n), Image.LANCZOS))
        return self.faces["dial", colour]

    def sky_now(self, i, now):
        """(colour, sun up) for city i at now."""
        _, _, lat, lon = self.cities[i]
        elevation = sky.sun_elevation(lat, lon, now)
        return sky.sky_colour(elevation), elevation > -0.8

    # ── The clocks ────────────────────────────────────────────────────────────

    def draw_base(self, now):
        """Everything but the hands - date, tiles, names, times - for this minute."""
        self.screen.blit(backdrop(NIGHT), (0, 0))
        self.hands_at = []
        home = now.astimezone(HOME)
        self.draw_top(home, label=f"{home:%A} {home.day} {home:%B}")
        for i, (name, tz, _, _) in enumerate(self.cities):
            r = pygame.Rect(CARD_X + i % 2 * (TILE_W + TILE_GAP), TILES_Y + i // 2 * (TILE_H + TILE_GAP), TILE_W, TILE_H)
            self.screen.blit(self.face(*self.sky_now(i, now)), r)
            self.hands_at.append((r.centerx, r.y + FACE_Y, tz))
            local = now.astimezone(tz)
            self.line(f"{local:%H:%M}", self.font(24, 700), WHITE, r.right - 14, r.y + 199, "right")
            self.line(name, self.fit(name, 124, (20, 18, 17), 650), WHITE, r.x + 14, r.y + 198)
            away = sky.offset_label(now, tz, HOME).replace("h", " h ").rstrip()
            info = ", ".join(filter(None, [away and f"{away}", sky.day_label(now, tz, HOME)])) or "Home"
            self.line(info, self.font(15), SOFT, r.x + 14, r.y + 220)
            self.buttons[f"city{i}"] = r
        self.base_buttons = dict(self.buttons)
        self.base = fast(self.screen.copy())

    def draw_hands(self, cx, cy, local, seconds=True):
        h, m, s = local.hour % 12, local.minute, local.second
        hand(self.screen, cx, cy, (h + m / 60) * 30, RADIUS * .5, 7, WHITE)
        hand(self.screen, cx, cy, (m + (s / 60 if seconds else 0)) * 6, RADIUS * .76, 5.5, WHITE)
        if seconds:
            hand(self.screen, cx, cy, s * 6, RADIUS * .84, 2.5, SECONDS, tail=18)
        dot(self.screen, cx, cy, 5, SECONDS)
        dot(self.screen, cx, cy, 2, WHITE)

    def draw_clocks(self, now):
        minute = int(now.timestamp() // 60)
        if minute != self.base_minute or self.base is None:
            self.draw_base(now)
            self.base_minute = minute
        else:
            self.screen.blit(self.base, (0, 0))
            self.buttons = dict(self.base_buttons)
        for cx, cy, tz in self.hands_at:
            self.draw_hands(cx, cy, now.astimezone(tz))

    # ── A city ────────────────────────────────────────────────────────────────

    def get(self, kind):
        entry = self.store.get(CITIES[self.city], kind)
        return entry["data"] if entry else None

    def waiting(self, kind, rect):
        err = self.store.error(CITIES[self.city], kind)
        self.text(f"({err} - retrying)" if err else "Fetching…", self.font(17), SOFT, rect.center, "center")

    def draw_city(self, now):
        colour, _ = self.sky_now(self.city, now)
        self.screen.blit(backdrop((deep(mix(colour, WHITE, .06), 5.2), deep(mix(colour, (0, 0, 0), .2), 8),
                                   deep(mix(colour, (0, 0, 0), .55), 13))), (0, 0))
        self.draw_top(now, CITIES[self.city]["name"])
        {"Now": self.page_now, "Weather": self.page_weather, "News": self.page_news,
         "Money": self.page_money}[self.page](now)
        self.draw_tabs()

    # Now: the time there, weather now, sun and moon, best time to call (and nearby quakes)
    def page_now(self, now):
        c, tz = CITIES[self.city], self.cities[self.city][1]
        local = now.astimezone(tz)
        colour, sun_up = self.sky_now(self.city, now)

        self.line(f"{local:%H:%M}", self.font(88, 700), WHITE, PAD - 3, 148)
        self.line(f"{local:%A} {local.day} {local:%B}", self.font(20, 650), WHITE, PAD, 184)
        away = sky.offset_label(now, tz, HOME).replace("h", " h ").rstrip()
        rel = ", ".join(filter(None, [f"{away} from London" if away else "London time", sky.day_label(now, tz, HOME)]))
        self.line(rel, self.font(17), SOFT, PAD, 210)
        cx, cy = SCREEN_W - 14 - RADIUS - 2, 150
        self.put(self.dial(deep(colour, 4)), cx, cy)
        self.draw_hands(cx, cy, local, seconds=False)

        # Weather now
        w = self.get("weather")
        r = self.card(CARD_X, 240, CARD_W, 96)
        if w:
            cur, day = w["current"], w["daily"]
            self.put(small(describe(cur["weather_code"])[1], 68, bool(cur["is_day"])), 66, r.centery)
            t = self.line(f"{round(cur['temperature_2m'])}°", self.font(48, 700), WHITE, 112, r.y + 65)
            x = max(218, t.right + 14)
            self.line(describe(cur["weather_code"])[0], self.font(20, 650), WHITE, x, r.y + 42)
            self.line(f"High {round(day['temperature_2m_max'][0])}°, low {round(day['temperature_2m_min'][0])}°, "
                      f"{round(cur['wind_speed_10m'])} kn", self.font(16), SOFT, x, r.y + 68)
        else:
            self.waiting("weather", r)

        # Sun and moon
        r = self.card(CARD_X, 346, CARD_W, 116)
        if w:
            rise, set_ = (datetime.fromisoformat(w["daily"][k][0]) for k in ("sunrise", "sunset"))
            day_len = int(w["daily"]["daylight_duration"][0] // 60)
            for j, (k, v) in enumerate((("Sunrise", f"{rise:%H:%M}"), ("Sunset", f"{set_:%H:%M}"),
                                        ("Daylight", f"{day_len // 60}h {day_len % 60:02d}m"))):
                self.line(k, self.font(18), SOFT, LEFT, r.y + 34 + j * 31)
                self.line(v, self.font(20, 700), WHITE, 124, r.y + 34 + j * 31)
        age, lit, phase = cd.moon(now)
        self.put(moon(64, round(age, 2), c["lat"] < 0), 270, r.centery)
        for j, s in enumerate(wrap(phase, self.font(18, 650), 130, 2)):
            self.line(s, self.font(18, 650), WHITE, 318, r.y + 48 + j * 21)
        self.line(f"{round(lit * 100)}% lit", self.font(16), SOFT, 318, r.y + 72 + 21 * j)

        # Our day under their sky, with the best time to call; and any earthquake nearby
        r = self.card(CARD_X, 472, CARD_W, TABS_Y - 10 - 472)
        good, window = cd.call_window(now, tz, HOME)
        away = c["tz"] != "Europe/London"
        if away:
            self.put(disc(14, GOOD if good else WARN), LEFT + 7, r.y + 32)
            self.line("Good time to call" if good else f"Not the time to call, it's {local:%H:%M}", self.font(20, 650), WHITE,
                      LEFT + 24, r.y + 39)
            if window:
                a, b = window
                self.line(f"Best {a:%H:%M}–{b:%H:%M} here, {a.astimezone(tz):%H:%M}–{b.astimezone(tz):%H:%M} there",
                          self.font(16), SOFT, LEFT, r.y + 67)
        else:
            self.line("Today's sky", self.font(20, 650), WHITE, LEFT, r.y + 39)
            self.line("Home, from midnight to midnight", self.font(16), SOFT, LEFT, r.y + 67)
        x0, w, y = LEFT, RIGHT - LEFT, r.y + 104
        home = now.astimezone(HOME)
        midnight = home.replace(hour=0, minute=0, second=0, microsecond=0)

        def px(t):
            return round(x0 + w * min(1, max(0, (t - midnight).total_seconds() / 86400)))
        self.screen.blit(self.day_strip(midnight, w), (x0, y))
        if away and window:                                    # brackets the window
            a, b = px(window[0]), px(window[1])
            self.screen.blit(rounded(max(4, b - a), 5, 2, GOOD), (a, y - 11))
        x = px(home)
        self.screen.blit(rounded(5, 66, 2, (12, 14, 26)), (x - 2, y - 6))
        self.screen.blit(rounded(3, 64, 1, WHITE), (x - 1, y - 5))
        for h in (0, 6, 12, 18, 24):
            s = f"{h % 24:02d}:00"
            self.line(s, self.font(14), SOFT, x0 + w * h / 24, y + 77, {0: "left", 24: "right"}.get(h, "mid"))
        note = "Their sky through a London day" if away else ""
        quakes = cd.nearby_quakes(self.get("quakes") or {}, c["lat"], c["lon"])
        if quakes:
            qk = quakes[0]
            note = f"Earthquake M{qk['mag']:.1f}, {qk['km']} km away, {ago(qk['time'].isoformat(), now)}"
        self.line(note, self.font(16, 650 if quakes else 550), WARN if quakes else SOFT, LEFT, y + 116)

    def day_strip(self, midnight, w):
        """The open city's sky from midnight to midnight here, as a bar."""
        key = (self.city, midnight.date())
        if key not in self.days:
            _, _, lat, lon = self.cities[self.city]
            k = 3
            img = Image.new("RGB", (96, 1))
            for i in range(96):
                img.putpixel((i, 0), sky.sky_colour(sky.sun_elevation(lat, lon, midnight + timedelta(minutes=15 * i))))
            img = img.resize((w, 54), Image.BILINEAR)
            mask = Image.new("L", (w * k, 54 * k), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * k - 1, 54 * k - 1), 10 * k, fill=255)
            img.putalpha(mask.resize((w, 54), Image.LANCZOS))
            self.days = {key: to_surface(img)}
        return self.days[key]

    # Weather: now, the next 12 hours, 5 days, air quality / UV / sea
    def page_weather(self, now):
        w = self.get("weather")
        if not w:
            return self.waiting("weather", self.screen.get_rect())
        tz = self.cities[self.city][1]
        cur, daily = w["current"], w["daily"]
        self.put(small(describe(cur["weather_code"])[1], 92, bool(cur["is_day"])), 74, 118)
        t = self.line(f"{round(cur['temperature_2m'])}°", self.font(76, 700), WHITE, 134, 144)
        x = t.right + 14
        self.line(truncate(describe(cur["weather_code"])[0], self.font(22, 650), SCREEN_W - 14 - x), self.font(22, 650), WHITE, x, 112)
        self.line(f"Feels {round(cur['apparent_temperature'])}°, wind {round(cur['wind_speed_10m'])} kn", self.font(17), SOFT, x, 138)

        # Next 12 hours, every 2
        r = self.card(CARD_X, 176, CARD_W, 142)
        start = now.astimezone(tz).replace(minute=0, second=0, microsecond=0, tzinfo=None)
        hours = [dict(zip(w["hourly"], vals)) for vals in zip(*w["hourly"].values())]
        hours = [h for h in hours if datetime.fromisoformat(h["time"]) >= start][:12:2]
        cw = (r.w - 12) / max(1, len(hours))
        for j, h in enumerate(hours):
            cx = r.x + 6 + cw * j + cw / 2
            self.line("Now" if j == 0 else h["time"][11:13] + ":00", self.font(15, 650 if j == 0 else 550), SOFT, cx, r.y + 26, "mid")
            self.put(small(describe(h["weather_code"])[1], 42, bool(h["is_day"])), cx, r.y + 58)
            self.line(f"{round(h['temperature_2m'])}°", self.font(21, 700), WHITE, cx + 3, r.y + 104, "mid")
            pct = h["precipitation_probability"] or 0
            self.line(f"{pct}%", self.font(14, 650 if pct >= 30 else 550), RAIN if pct >= 30 else SOFT, cx, r.y + 126, "mid")

        # 5 days
        rows = range(1, min(6, len(daily["time"])))
        r = self.card(CARD_X, 328, CARD_W, 46 * len(rows) + 10)
        for j in rows:
            cy = r.y + 5 + 46 * (j - 1) + 23
            if j > 1:
                self.screen.blit(rounded(RIGHT - LEFT, 1, 0, WHITE, 36), (LEFT, cy - 23))
            day = datetime.fromisoformat(daily["time"][j])
            self.line("Tomorrow" if j == 1 else f"{day:%A}", self.font(18), WHITE, LEFT, cy + 6)
            self.put(small(describe(daily["weather_code"][j])[1], 36), 178, cy)
            self.line(f"{round(daily['temperature_2m_max'][j])}°", self.font(20, 700), WHITE, 252, cy + 7, "right")
            self.line(f"{round(daily['temperature_2m_min'][j])}°", self.font(18), SOFT, 304, cy + 6, "right")
            pct = daily["precipitation_probability_max"][j] or 0
            self.line(f"{pct}% rain", self.font(16, 650 if pct >= 30 else 550), RAIN if pct >= 30 else SOFT, RIGHT, cy + 6, "right")

        # Air quality, UV, sea
        air, sea = self.get("air"), self.get("sea") if CITIES[self.city].get("sea") else None
        chips = []
        if air:
            aqi = air["current"]["us_aqi"]
            chips.append(("Air quality", f"{aqi}", cd.band(aqi, cd.AQI), GOOD if aqi < 51 else WARN if aqi < 151 else BAD))
        uv = daily["uv_index_max"][0]
        chips.append(("UV today", f"{uv:.0f}", cd.band(uv, cd.UV), GOOD if uv < 3 else WARN if uv < 8 else BAD))
        if sea and sea["current"].get("sea_surface_temperature") is not None:
            chips.append(("Sea", f"{sea['current']['sea_surface_temperature']:.0f}°",
                          f"Waves {sea['current'].get('wave_height') or 0:.1f} m", RAIN))
        y = r.bottom + 10
        cw = (CARD_W - 10 * (len(chips) - 1)) / len(chips)
        for j, (label, value, sub, colour) in enumerate(chips):
            cr = self.card(round(CARD_X + j * (cw + 10)), y, round(cw), TABS_Y - 10 - y)
            self.line(label, self.font(16), SOFT, cr.x + 16, cr.y + 40)
            self.line(value, self.font(38, 700), WHITE, cr.x + 15, cr.y + 84)
            self.put(disc(12, colour), cr.x + 22, cr.y + 109)
            self.line(truncate(sub, self.font(15, 650), cr.w - 46), self.font(15, 650), WHITE, cr.x + 34, cr.y + 114)

    # News: the city's top headlines
    def page_news(self, now):
        c = CITIES[self.city]
        items, entry = self.get("news"), self.store.get(c, "news")
        self.line(c["news"][0], self.font(28, 700), WHITE, PAD, 96)
        if entry:
            self.line(f"at {datetime.fromtimestamp(entry['fetched']):%H:%M}", self.font(16), SOFT, SCREEN_W - PAD, 95, "right")
        if not items:
            return self.waiting("news", self.screen.get_rect())
        f, y, bottom = self.font(19, 600), 114, TABS_Y - 10
        rows = []
        for item in items:                                     # as many as fit
            lines = wrap(item["title"], f, RIGHT - LEFT, 3)
            h = len(lines) * 24 + 42
            if y + sum(r[2] for r in rows) + h > bottom:
                break
            rows.append((lines, ago(item["time"], now), h))
        self.card(CARD_X, y, CARD_W, sum(r[2] for r in rows))
        for i, (lines, when, h) in enumerate(rows):
            if i:
                self.screen.blit(rounded(RIGHT - LEFT, 1, 0, WHITE, 40), (LEFT, y))
            for j, s in enumerate(lines):
                self.line(s, f, WHITE, LEFT, y + 29 + j * 24)
            self.line(when, self.font(14), SOFT, LEFT, y + h - 13)
            y += h

    # Money: £1 in the local currency, the stock exchange, public holidays
    def page_money(self, now):
        c = CITIES[self.city]
        tz = self.cities[self.city][1]
        rates = self.get("rates")
        if rates:
            if c["currency"] == "GBP":
                usd, eur = cd.rate(rates, "USD"), cd.rate(rates, "EUR")
                big = f"£1 = {money(usd, 'USD')}"
                sub = f"or {money(eur, 'EUR')}. $1 = {money(1 / usd, 'GBP')}, €1 = {money(1 / eur, 'GBP')}"
            else:
                per = cd.rate(rates, c["currency"])
                big, unit = f"£1 = {money(per, c['currency'])}", 1000 if per > 50 else 10
                sub = f"{money(unit, c['currency'])} is {money(unit / per, 'GBP')}"
            self.line(big, self.fit(big, SCREEN_W - 2 * PAD, (60, 54, 48, 42), 700), WHITE, PAD - 2, 132)
            self.line(sub, self.font(19), WHITE, PAD, 166)
            note = "ECB rate" + (", by the dollar peg" if c["currency"] == "AED" else "")
            self.line(f"{note}, {rates.get('date', '')}", self.font(15), SOFT, PAD, 192)
        else:
            self.waiting("rates", pygame.Rect(0, TOP_H, SCREEN_W, 140))

        # Stock exchange
        hols = self.get("holidays") if c.get("holidays") else None
        today = now.astimezone(tz).date().isoformat()
        holiday_today = next((h["name"] for h in hols or [] if h["date"] == today), None)
        ex = c["exchange"]
        st = cd.exchange_status(now, ex)
        r = self.card(CARD_X, 214, CARD_W, 132)
        self.line(f"{ex['name']} stock exchange", self.font(18), SOFT, LEFT, r.y + 34)
        label, colour = {"open": ("Open", GOOD), "break": ("Lunch break", WARN), "closed": ("Closed", WHITE)}[st["state"]]
        if holiday_today and st["state"] != "closed":
            label, colour = "Public holiday", WARN
        self.line(label, self.font(36, 700), colour, LEFT, r.y + 76)
        verb, when = "Closes" if st["state"] == "open" else "Opens", st["until"]
        same_day = when.date() == now.astimezone(ZoneInfo(ex["tz"])).date()
        words = f"{verb} in {until(when - now)}, at {when:%H:%M}" + ("" if same_day else f" {when:%a}") + \
            ("" if ex["tz"] == c["tz"] else f" {ex['tz'].split('/')[-1].replace('_', ' ')} time")
        self.line(truncate(words, self.font(17), RIGHT - LEFT), self.font(17), SOFT, LEFT, r.y + 108)

        # Public holidays
        r = self.card(CARD_X, 356, CARD_W, TABS_Y - 10 - 356 if c.get("holidays") else 128)
        self.line("Public holidays", self.font(18), SOFT, LEFT, r.y + 34)
        if not c.get("holidays"):
            self.line(f"Weekend: {c.get('weekend', '')}", self.font(20, 650), WHITE, LEFT, r.y + 72)
            return self.line("Holiday dates aren't published for here", self.font(17), SOFT, LEFT, r.y + 102)
        if hols is None:
            return self.waiting("holidays", r)
        y = r.y + 72
        for h in hols:
            if y + 12 > r.bottom:
                break
            d = datetime.fromisoformat(h["date"]).date()
            days = (d - now.astimezone(tz).date()).days
            if days < 0:                                       # fetched before midnight there
                continue
            colour = WARN if days == 0 else WHITE
            self.line(f"{d:%a} {d.day} {d:%b}", self.font(17), SOFT if days else WARN, LEFT, y)
            w = self.line("today" if days == 0 else "tomorrow" if days == 1 else f"{days} days", self.font(16), SOFT, RIGHT, y, "right").w
            self.line(truncate(h["name"], self.font(18, 650), RIGHT - w - 12 - 142), self.font(18, 650), colour, 142, y)
            y += 39

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        if self.city is None:
            self.draw_clocks(now)
        else:
            self.draw_city(now)

    def now(self):
        return datetime.now(sky.UTC)

    def state(self, now):
        """The clocks change every second, city pages every minute (or with their data)."""
        if self.city is None:
            return now.replace(microsecond=0)
        c = CITIES[self.city]
        return (self.city, tuple((self.store.get(c, k) or {}).get("fetched") for k in cd.kinds(c)),
                tuple(self.store.error(c, k) for k in cd.kinds(c)))

    def tick(self):
        """On a city: turning its pages, and going back to the clocks."""
        super().tick()
        if self.city is not None and not self.sleeping:
            if self.idle() > CITY_IDLE:
                self.close_city()
            elif self.idle() > CYCLE_IDLE and time.time() - self.last_cycle > CYCLE_EVERY:
                self.turn_page(1)

    # ── Touch ─────────────────────────────────────────────────────────────────

    def open_city(self, i):
        self.city, self.page, self.last_cycle = i, PAGES[0], time.time()
        self.store.set_active(CITIES[i])

    def close_city(self):
        self.city = None
        self.store.set_active(None)

    def turn_page(self, step):
        super().turn_page(step)
        self.last_cycle = time.time()

    def swiped(self, step):
        if self.city is not None:
            self.turn_page(step)

    def tapped(self, hit, pos):
        self.last_cycle = time.time()
        if hit == "back":
            self.close_city()
        elif hit and hit.startswith("city"):
            self.open_city(int(hit[4:]))


if __name__ == "__main__":
    WorldClock(store=cd.CityStore(CITIES).start()).run()
