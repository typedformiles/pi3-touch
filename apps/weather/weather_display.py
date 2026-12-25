#!/usr/bin/env python3
"""
Weather Display
Conditions, wind and - at the coast - tides, fullscreen on the HyperPixel 4.0 (480x800 portrait).

Now fills the screen with the sky as it is (weather_sky.py). Its parts are the way in to the
detail: tap the wind for Wind (next 12 hours, for sailing), the hours for Week, the tide for
Tides (where the location has a tide station), and the arrow top left to come back. Swipe
sideways, or tap the place's name, to change location (locations.json). Left alone for a minute
it goes back to Now. Data is fetched and cached in the background (weather_data.Store); a note
under the place's name says so when it's old.
"""

import functools
import math
import os
import sys
import time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import weather_data as wd  # noqa: E402  (also puts common/ on the path)

# Use KMS/DRM driver on headless Pi (set before pygame.init)
if "DISPLAY" not in os.environ and "WAYLAND_DISPLAY" not in os.environ:
    os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
    os.environ.setdefault("SDL_KMSDRM_DEVICE_INDEX", "0")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402
import pgscreen  # noqa: E402
import switcher  # noqa: E402
import weather_sky  # noqa: E402
import wmo  # noqa: E402
from pglook import WHITE, Font, icon, mix, rounded, tinted, to_surface, truncate  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
SCREEN_W, SCREEN_H = 480, 800
POLL = 0.05                 # seconds between checks for touches, new data and the time
DIM_AFTER = 300             # seconds of inactivity before dimming (5 min)
DIM_BRIGHTNESS = 120        # 0-255 (higher = brighter when dimmed)
BACK_TO_NOW = 60            # seconds of inactivity before a detail page goes back to Now
STALE_AFTER = 3600          # say so when the forecast is older than this (seconds)
NEAR_SUN = timedelta(minutes=40)    # this close to sunrise or sunset, a clear sky glows
SWIPE = 80                  # px of sideways travel that counts as a swipe
HOME_REQUEST = "/run/pi3-touch/request-home"   # Pi3 Touch launcher picks this up

# ── Colours ───────────────────────────────────────────────────────────────────
SOFT        = (226, 234, 245)   # second-rank text
FAINT       = (184, 197, 216)   # tides that have been
DARK        = (16, 26, 44)      # text on a wind colour
RAIN        = (160, 208, 255)
COLD, WARM  = (120, 196, 255), (255, 196, 92)

# Wind colours by knots, for a dinghy on a lake: drifting, sailing, lively, hard work, stay ashore
WIND_BANDS = [(5, (176, 190, 210)), (12, (112, 222, 146)), (18, (250, 216, 84)),
              (25, (255, 164, 78)), (999, (255, 112, 104))]

# ── Layout constants (portrait 480x800) ───────────────────────────────────────
PAD     = 26
CARD_X  = 14            # cards run a little wider than the text
CARD_W  = SCREEN_W - 2 * CARD_X
TOP_H   = 62            # the top row's buttons


def wind_colour(knots):
    return next(c for limit, c in WIND_BANDS if (knots or 0) < limit)


def until(delta):
    """"1h 56m" / "12m" for a timedelta."""
    mins = max(0, int(delta.total_seconds() // 60))
    return f"{mins // 60}h {mins % 60:02d}m" if mins >= 60 else f"{mins}m"


def day_label(day, now):
    if day == now.date():
        return "Today"
    return f"{day:%a}"


@functools.lru_cache(maxsize=256)
def arrow(length, bearing, colour, width):
    """A smooth arrow through the middle of a square surface (bearing: degrees, 0 = up)."""
    n, k = (length + 8) * 4, 4
    m = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(m)
    dx, dy = math.sin(math.radians(bearing)), -math.cos(math.radians(bearing))
    tip, tail = ((n / 2 + s * dx * length * k / 2, n / 2 + s * dy * length * k / 2) for s in (1, -1))
    head = length * k * .42
    bx, by = tip[0] - dx * head, tip[1] - dy * head
    d.line((tail, (bx + dx * head * .3, by + dy * head * .3)), fill=255, width=width * k)
    d.polygon([tip, (bx - dy * head * .55, by + dx * head * .55), (bx + dy * head * .55, by - dx * head * .55)], fill=255)
    return tinted(m.resize((n // k, n // k), Image.LANCZOS), colour)


@functools.lru_cache(maxsize=2)
def dial(r):
    """The compass face behind the wind arrow."""
    n = r * 2 * 4
    m = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(m)
    d.ellipse((0, 0, n - 1, n - 1), fill=26)
    for i in range(24):
        a, main = math.radians(i * 15), i % 6 == 0
        d.line([(n / 2 + math.sin(a) * q * 4, n / 2 - math.cos(a) * q * 4) for q in (r - (16 if main else 9), r - 4)],
               fill=200 if main else 100, width=8)
    return tinted(m.resize((r * 2, r * 2), Image.LANCZOS), WHITE)


@functools.lru_cache(maxsize=32)
def warmth(w, x, length):
    """Part of a cold-to-warm bar w wide: length px of it from x."""
    row = Image.new("RGB", (w, 1))
    for i in range(w):
        row.putpixel((i, 0), mix(COLD, WARM, i / max(1, w - 1)))
    m = Image.new("L", (w * 4, 32), 0)
    ImageDraw.Draw(m).rounded_rectangle((x * 4, 0, (x + length) * 4 - 1, 31), 16, fill=255)
    img = row.resize((w, 8))
    img.putalpha(m.resize((w, 8), Image.LANCZOS))
    return to_surface(img)


SEA_Y = 240


@functools.lru_cache(maxsize=2)
def sea(curve):
    """The tide curve filled down to the bottom of the screen, with a bright edge."""
    h = SCREEN_H - SEA_Y
    pts = [(x * 2, (y - SEA_Y) * 2) for x, y in curve]
    m = Image.new("L", (SCREEN_W * 2, h * 2), 0)
    ImageDraw.Draw(m).polygon(pts + [(pts[-1][0], h * 2), (pts[0][0], h * 2)], fill=255)
    ImageDraw.Draw(m).rectangle((0, (560 - SEA_Y) * 2, SCREEN_W * 2, h * 2), fill=255)    # below any tide, even past the data's end
    water = Image.new("RGB", (1, h))
    for y in range(h):
        water.putpixel((0, y), mix((70, 164, 214), (10, 46, 84), min(1, max(0, (y + SEA_Y - 300) / 270))))
    water = water.resize((SCREEN_W * 2, h * 2))
    d = ImageDraw.Draw(water)
    d.line(pts, fill=(190, 232, 255), width=9, joint="curve")
    water.putalpha(m)
    return to_surface(water.resize((SCREEN_W, h), Image.LANCZOS))


class WeatherDisplay:
    def __init__(self, config, store, screen=None):
        self.locations = config["locations"]
        self.store = store

        if screen is None:
            self.display = pgscreen.Display(SCREEN_W, SCREEN_H, "Weather")
            screen = self.display.surface
        else:
            self.display = None
            pygame.font.init()
        self.screen = screen

        self.f_temp  = Font(150, 600)
        self.f_hero  = Font(104, 700)
        self.f_title = Font(60, 700)
        self.f_big   = Font(56, 700)
        self.f_mid   = Font(40, 700)
        self.f_place = Font(30, 700)
        self.f_clock = Font(24, 700)
        self.f_num   = Font(22, 700)
        self.f_text  = Font(20, 550)
        self.f_label = Font(18, 600)
        self.f_note  = Font(17, 550)
        self.f_tag   = Font(16, 650)
        self.f_tiny  = Font(14, 550)

        self.loc_i = 0
        self.page = "Now"
        self.tide_day = 0           # days ahead on the Tides page
        self.last_touch = time.time()
        self.dimmed = False
        self.sleeping = False
        self.down = None            # where the current touch started
        self.buttons = {}           # name -> Rect, rebuilt every frame
        self.cache = {}             # (location, kind, fetched) -> parsed data
        self.drawn = None           # state() of the frame on screen
        self.to_warm = []           # locations whose skies to draw while idle

    # ── Helpers ───────────────────────────────────────────────────────────────

    @property
    def loc(self):
        return self.locations[self.loc_i]

    def pages(self, loc=None):
        loc = loc or self.loc
        return ["Now", "Wind", "Week"] + (["Tides"] if loc.get("tide_station") else [])

    def text(self, s, font, colour, pos, anchor="topleft"):
        surf = font.render(s, True, colour)
        rect = surf.get_rect(**{anchor: pos})
        self.screen.blit(surf, rect)
        return rect

    def line(self, s, font, colour, x, baseline, align="left"):
        """Text sitting on a baseline: from x, ending at x ("right") or around it ("mid")."""
        return self.text(s, font, colour, (x, baseline - font.ascent(s)), {"left": "topleft", "right": "topright", "mid": "midtop"}[align])

    def card(self, x, y, w, h, radius=20, alpha=30, colour=WHITE):
        """A pane of lighter sky."""
        self.screen.blit(rounded(w, h, radius, colour, alpha), (x, y))

    def put(self, surf, cx, cy):
        self.screen.blit(surf, surf.get_rect(center=(cx, cy)))

    def parsed(self, kind, parse, loc=None):
        """A location's data (the current one's, unless given), parsed once per fetch."""
        loc = loc or self.loc
        entry = self.store.get(loc, kind)
        if not entry:
            return None
        key = (loc["name"], kind, entry["fetched"])
        if key not in self.cache:
            try:
                self.cache[key] = parse(entry)
            except (KeyError, TypeError, ValueError) as e:
                print(f"[weather] bad {kind} data for {loc['name']}: {e}", flush=True)
                self.cache[key] = None
            self.cache = {k: v for k, v in self.cache.items() if k[:2] != key[:2] or k == key}
        return self.cache[key]

    def weather(self, loc=None):
        return self.parsed("weather", lambda e: wd.parse_weather(e["data"]), loc)

    def tides(self):
        return self.parsed("tides", lambda e: (wd.parse_tides(e["events"]), e["station"])) or (None, None)

    def sky(self, now, loc=None):
        """The kind of sky over a location now."""
        w = self.weather(loc)
        if not w:
            return "cloud"
        cur, day = w["current"], wd.today(w, now)
        near = bool(day) and any(abs(now - day[k]) < NEAR_SUN for k in ("sunrise", "sunset"))
        return weather_sky.sky_kind(wmo.describe(cur["weather_code"])[1], cur["is_day"], near)

    def draw_arrow(self, cx, cy, length, bearing, colour, width=4):
        """Arrow centred on (cx, cy) pointing towards bearing (degrees, 0 = up/north)."""
        self.put(arrow(length, round(bearing) % 360, colour, width), cx, cy)

    def draw_wind_arrow(self, cx, cy, length, from_deg, colour, width=4):
        """Wind arrows point the way the wind blows (from_deg + 180), as on weather maps."""
        self.draw_arrow(cx, cy, length, (from_deg or 0) + 180, colour, width)

    def draw_icon(self, code, is_day, cx, cy, size):
        self.put(weather_sky.small(wmo.describe(code)[1], size, bool(is_day)), cx, cy)

    # ── The top row ───────────────────────────────────────────────────────────

    def draw_top(self, now):
        """The clock on Now, or the way back from a detail page; then sleep and Home."""
        if self.page == "Now":
            self.line(now.strftime("%H:%M"), self.f_clock, WHITE, PAD, 44)
        else:
            self.put(icon("back", 26, WHITE), PAD + 8, 35)
            r = self.line({"Week": "This week"}.get(self.page, self.page), self.f_clock, WHITE, 54, 44)
            self.line(truncate(self.loc["name"], self.f_text, 360 - r.right - 12), self.f_text, SOFT, r.right + 12, 44)
            self.buttons["back"] = pygame.Rect(0, 0, 340, TOP_H)
        x = SCREEN_W - PAD - 12
        if os.path.isdir(os.path.dirname(HOME_REQUEST)):     # only when the launcher is installed
            self.put(icon("home", 28, WHITE), x, 35)
            self.buttons["home"] = pygame.Rect(x - 27, 0, 54, TOP_H)
            x -= 54
        self.put(icon("moon", 26, WHITE), x, 35)
        self.buttons["sleep"] = pygame.Rect(x - 27, 0, 54, TOP_H)

    def draw_place(self, now):
        """The location, a dot for each one there is, and a note if the forecast is old."""
        self.line(self.loc["name"], self.f_place, WHITE, PAD, 92)
        n = len(self.locations)
        for i in range(n if n > 1 else 0):
            on = i == self.loc_i
            self.put(rounded(9, 9, 4, WHITE) if on else rounded(7, 7, 3, WHITE, 130), PAD + 5 + i * 16, 112)
        self.buttons["place"] = pygame.Rect(0, TOP_H, 320, 64)
        entry = self.store.get(self.loc, "weather")
        if entry and time.time() - entry["fetched"] > STALE_AFTER:
            at = datetime.fromtimestamp(entry["fetched"], wd.LOCAL)
            when = f"{at:%H:%M}" if at.date() == now.date() else f"{at:%a %H:%M}"
            err = self.store.error(self.loc, "weather")
            self.line(f"Forecast from {when}" + (f" ({err})" if err else ""), self.f_note, SOFT, PAD, 142)

    def draw_message(self, line1, line2=""):
        self.text(truncate(line1, self.f_text, CARD_W), self.f_text, WHITE, (SCREEN_W // 2, 440), "center")
        if line2:
            self.text(truncate(line2, self.f_note, CARD_W), self.f_note, SOFT, (SCREEN_W // 2, 474), "center")

    def draw_waiting(self, kind="weather"):
        err = self.store.error(self.loc, kind)
        self.draw_message(f"Fetching {kind} for {self.loc['name']}…", f"({err} - retrying)" if err else "")

    # ── Page: Now ─────────────────────────────────────────────────────────────

    def draw_now(self, now):
        self.draw_place(now)
        w = self.weather()
        if not w:
            return self.draw_waiting()
        cur, day = w["current"], wd.today(w, now)
        self.line(f"{round(cur['temperature_2m'])}°", self.f_temp, WHITE, PAD - 6, 430)
        self.line(wmo.describe(cur["weather_code"])[0], self.f_place, WHITE, PAD, 474)
        right = SCREEN_W - PAD
        if day:
            self.line(f"{round(day['temperature_2m_max'])}° / {round(day['temperature_2m_min'])}°", self.f_num, WHITE, right, 430, "right")
        self.line(f"Feels {round(cur['apparent_temperature'])}°", self.f_text, SOFT, right, 474, "right")

        # Every other hour
        self.card(CARD_X, 496, CARD_W, 116)
        self.buttons["page:Week"] = pygame.Rect(0, 490, SCREEN_W, 128)
        for i, h in enumerate(wd.hours_ahead(w, now, 11)[::2]):
            x = round(CARD_X + CARD_W / 6 * (i + .5))
            h = dict(h, **{k: cur[k] for k in ("temperature_2m", "weather_code", "is_day")}) if i == 0 else h
            self.line("Now" if i == 0 else f"{h['time']:%H}", self.f_tag, SOFT, x, 521, "mid")
            self.draw_icon(h["weather_code"], h["is_day"], x, 549, 38)
            self.line(f"{round(h['temperature_2m'] or 0)}°", self.f_num, WHITE, x, 598, "mid")

        # Wind
        x = CARD_X + 18
        kn, gust, frm = cur["wind_speed_10m"] or 0, cur["wind_gusts_10m"] or 0, cur["wind_direction_10m"]
        self.card(CARD_X, 624, 220, 162)
        self.buttons["page:Wind"] = pygame.Rect(0, 618, SCREEN_W // 2, SCREEN_H - 618)
        self.line("Wind", self.f_label, SOFT, x, 654)
        self.draw_wind_arrow(204, 654, 34, frm, WHITE, 4)
        r = self.line(f"{round(kn)}", self.f_big, WHITE, x, 712)
        self.line("kn", self.f_num, WHITE, r.right + 4, 712)
        self.line(f"from {wd.compass(frm)}, gusts {round(gust)}", self.f_note, SOFT, x, 738)
        force, name = wd.beaufort(kn)
        tag = f"F{force} {name}"
        self.screen.blit(rounded(self.f_tag.size(tag)[0] + 20, 24, 12, wind_colour(kn)), (x, 749))
        self.line(tag, self.f_tag, DARK, x + 10, 767)

        # The tide at the coast, else the chance of rain; then the next sunrise or sunset
        x = 264
        self.card(246, 624, 220, 162)
        coast = "Tides" in self.pages()
        self.buttons["page:Tides" if coast else "rain"] = pygame.Rect(SCREEN_W // 2, 618, SCREEN_W // 2, SCREEN_H - 618)
        events, _ = self.tides() if coast else (None, None)
        nxt = wd.next_event(events, now) if events else None
        if nxt:
            self.line(f"Tide {wd.tide_state(events, now)}", self.f_label, SOFT, x, 654)
            self.line(f"{nxt['time'].astimezone(wd.LOCAL):%H:%M}", self.f_mid, WHITE, x, 708)
            self.line(f"{nxt['kind']}, in {until(nxt['time'] - now)}", self.f_note, SOFT, x, 738)
        elif coast:
            self.line("Tide", self.f_label, SOFT, x, 654)
            self.line("–", self.f_mid, WHITE, x, 708)
            self.line(truncate(self.store.error(self.loc, "tides") or "fetching", self.f_note, 188), self.f_note, SOFT, x, 738)
        else:
            pct = max((h["precipitation_probability"] or 0 for h in wd.hours_ahead(w, now, 3)), default=0)
            self.line("Rain", self.f_label, SOFT, x, 654)
            self.line(f"{pct}%", self.f_big, WHITE, x, 712)
            self.line("next 3 hours", self.f_note, SOFT, x, 738)
        sun = next(((k, d[k]) for d in w["days"] for k in ("sunrise", "sunset") if d[k] > now), None)
        if sun:
            self.line(f"{sun[0].title()} {sun[1]:%H:%M}", self.f_note, SOFT, x, 767)

    # ── Page: Wind (next 12 hours) ────────────────────────────────────────────

    def draw_wind(self, now):
        w = self.weather()
        if not w:
            return self.draw_waiting()
        cur, hours = w["current"], wd.hours_ahead(w, now, 12)
        if hours:                                            # the first bar is the wind right now, too
            hours[0] = dict(hours[0], **{k: cur[k] for k in ("wind_speed_10m", "wind_gusts_10m", "wind_direction_10m")})
        kn, gust, frm = cur["wind_speed_10m"] or 0, cur["wind_gusts_10m"] or 0, cur["wind_direction_10m"]

        # Compass dial and the wind now
        cx, cy, r = 122, 172, 82
        self.put(dial(r), cx, cy)
        self.line("N", self.f_tag, WHITE, cx, cy - r + 34, "mid")
        self.draw_wind_arrow(cx, cy + 4, 92, frm, wind_colour(kn), 9)
        n = self.line(f"{round(kn)}", self.f_hero, WHITE, 236, 190)
        self.line("kn", self.f_place, WHITE, n.right + 6, 190)
        force, name = wd.beaufort(kn)
        self.line(f"from {wd.compass(frm)}, gusting {round(gust)}", self.f_text, SOFT, 238, 226)
        self.line(f"F{force} {name}", self.f_text, SOFT, 238, 254)

        # A bar an hour: the wind in its colour, the gusts paler above it
        self.line("Next 12 hours", self.f_num, WHITE, PAD, 318)
        self.line("knots", self.f_note, SOFT, SCREEN_W - PAD, 318, "right")
        base, tall = 640, 270
        steady = [h["wind_speed_10m"] or 0 for h in hours]
        gusts = [max(h["wind_gusts_10m"] or 0, k) for h, k in zip(hours, steady)]
        top = max(25, 5 * math.ceil(max(gusts, default=0) / 5))
        for i, h in enumerate(hours):
            x = round(18 + (SCREEN_W - 36) / 12 * (i + .5))
            sh = max(26, round(steady[i] / top * tall))      # room for its number, however light
            gh = max(sh, round(gusts[i] / top * tall))
            self.card(x - 12, base - gh, 24, gh, 8, 46)
            self.screen.blit(rounded(24, sh, 8, wind_colour(steady[i])), (x - 12, base - sh))
            self.line(f"{round(steady[i])}", self.f_label, DARK, x, base - sh + 21, "mid")
            self.line(f"{round(gusts[i])}", self.f_tag, SOFT, x, base - gh - 7, "mid")
            self.draw_wind_arrow(x, base + 24, 24, h["wind_direction_10m"], WHITE, 3)
            self.line("Now" if i == 0 else f"{h['time']:%H}", self.f_tag, WHITE if i == 0 else SOFT, x, base + 60, "mid")
        if hours:
            i = max(range(len(hours)), key=lambda j: (round(steady[j]), round(gusts[j])))
            self.card(CARD_X, 722, CARD_W, 60)
            self.line("Strongest now" if i == 0 else f"Strongest at {hours[i]['time']:%H:%M}", self.f_text, WHITE, CARD_X + 18, 759)
            self.line(f"{round(steady[i])} kn, gusting {round(gusts[i])}", self.f_text, SOFT, SCREEN_W - CARD_X - 18, 759, "right")

    # ── Page: Week ────────────────────────────────────────────────────────────

    def draw_week(self, now):
        w = self.weather()
        if not w:
            return self.draw_waiting()
        days = [d for d in w["days"] if d["date"] >= now.date()][:7]
        if not days:
            return self.draw_waiting()
        lo = min(d["temperature_2m_min"] for d in days)
        hi = max(max(d["temperature_2m_max"] for d in days), lo + 1)
        x0, x1, row_h = 234, 338, 101
        for i, d in enumerate(days):
            y = 72 + i * row_h
            cy = y + row_h // 2
            if d["date"] == now.date():
                self.card(CARD_X, y + 2, CARD_W, row_h - 6)
            pct = d["precipitation_probability_max"] or 0
            self.line(day_label(d["date"], now), self.f_clock, WHITE, 30, cy + (0 if pct else 8))
            if pct:
                self.line(f"{pct}% rain", self.f_tag, RAIN, 30, cy + 24)
            self.draw_icon(d["weather_code"], True, 158, cy, 58)

            # The day's temperatures, on the week's scale
            a, b = d["temperature_2m_min"], d["temperature_2m_max"]
            self.line(f"{round(a)}°", self.f_num, SOFT, 224, cy + 8, "right")
            self.card(x0, cy - 4, x1 - x0, 8, 4, 40)
            xa, xb = (round(x0 + (t - lo) / (hi - lo) * (x1 - x0)) for t in (a, b))
            self.screen.blit(warmth(x1 - x0, xa - x0, max(8, xb - xa)), (x0, cy - 4))
            self.line(f"{round(b)}°", self.f_num, WHITE, x1 + 10, cy + 8)

            kn = d["wind_speed_10m_max"] or 0
            self.draw_wind_arrow(398, cy, 24, d["wind_direction_10m_dominant"], wind_colour(kn), 4)
            self.line(f"{round(kn)}", self.f_num, wind_colour(kn), 442, cy + 8, "right")
            self.line("kn", self.f_tiny, SOFT, 445, cy + 8)

    # ── Page: Tides ───────────────────────────────────────────────────────────

    def draw_tides(self, now):
        events, _ = self.tides()
        if not events:
            if self.store.error(self.loc, "tides") == "no tide key":
                return self.draw_message("Tide times need an ADMIRALTY key", "On the Mac: bash mac/set-tide-key.sh")
            return self.draw_waiting("tides")
        days = sorted({t.date() for t in (e["time"].astimezone(wd.LOCAL) for e in events) if t.date() >= now.date()})
        self.tide_day = max(0, min(self.tide_day, len(days) - 1))
        day = days[self.tide_day] if days else now.date()
        pts, right = wd.curve_points(events), SCREEN_W - PAD

        # Today: which way it's going, and how high it is. Other days: the date
        nxt, h_now = wd.next_event(events, now), wd.height_at(pts, now)
        if day == now.date():
            self.line((wd.tide_state(events, now) or "Tides").title(), self.f_title, WHITE, PAD, 132)
            if nxt:
                self.line(f"{nxt['kind'].title()} at {nxt['time'].astimezone(wd.LOCAL):%H:%M}, in {until(nxt['time'] - now)}",
                          self.f_text, SOFT, PAD, 168)
            if h_now is not None:
                self.line(f"{h_now:.1f} m", self.f_mid, WHITE, right, 132, "right")
                self.line("now", self.f_text, SOFT, right, 168, "right")
        else:
            self.line(f"{day:%A}", self.f_title, WHITE, PAD, 132)
            self.line(f"{day.day} {day:%B}", self.f_text, SOFT, PAD, 168)
        self.line("© Crown copyright, UKHO", self.f_tiny, SOFT, right, 200, "right")

        # The day's curve as the sea, on a scale fixed across the week
        heights = [e["height"] for e in events if e["height"] is not None] or [0]
        lo, hi = min(heights), max(max(heights), min(heights) + 1)
        start = datetime(day.year, day.month, day.day, tzinfo=wd.LOCAL)
        span = (datetime(*(day + timedelta(days=1)).timetuple()[:3], tzinfo=wd.LOCAL).astimezone(wd.UTC)
                - start.astimezone(wd.UTC)).total_seconds()

        def px(t):
            return SCREEN_W * (t.astimezone(wd.UTC) - start.astimezone(wd.UTC)).total_seconds() / span

        def py(h):
            return 530 - 270 * (h - lo) / (hi - lo)

        curve = []
        for i in range(0, 24 * 6 + 1):                  # 145 points across the day
            t = start.astimezone(wd.UTC) + timedelta(seconds=span * i / 144)
            h = wd.height_at(pts, t)
            if h is not None:
                curve.append((round(px(t), 1), round(py(h), 1)))
        if len(curve) > 1:
            self.screen.blit(sea(tuple(curve)), (0, SEA_Y))
        for hr in (6, 12, 18):
            self.line(f"{hr:02d}:00", self.f_tag, SOFT, px(start.replace(hour=hr)), 582, "mid")
        if day == now.date() and h_now is not None:
            x, y = round(px(now)), round(py(h_now))
            for yy in range(y + 16, 562, 9):
                pygame.draw.line(self.screen, SOFT, (x, yy), (x, yy + 4), 2)
            self.put(rounded(24, 24, 12, WHITE), x, y)
            self.put(rounded(16, 16, 8, (30, 104, 160)), x, y)

        # The day's highs and lows
        for i, e in enumerate(wd.day_events(events, day)[:4]):
            x, y, past = CARD_X + i % 2 * 232, 602 + i // 2 * 70, e["time"] <= now
            self.card(x, y, 220, 62, 16, 16 if past else 34)
            self.line(e["kind"].title(), self.f_label, FAINT if past else SOFT, x + 16, y + 39)
            self.line(f"{e['time'].astimezone(wd.LOCAL):%H:%M}", self.f_clock, FAINT if past else WHITE, x + 70, y + 40)
            self.line(f"{e['height']:.1f} m" if e["height"] is not None else "–", self.f_label, FAINT if past else SOFT,
                      x + 206, y + 39, "right")

        # Pick a day
        w = CARD_W / 7
        for i, d in enumerate(days[:7]):
            x, on = round(CARD_X + w * (i + .5)), i == self.tide_day
            r = self.line(day_label(d, now), self.f_text, WHITE if on else SOFT, x, 772, "mid")
            if on:
                self.screen.blit(rounded(r.w, 4, 2, WHITE), (r.x, 781))
            self.buttons[f"day{i}"] = pygame.Rect(round(CARD_X + w * i), 742, round(w), SCREEN_H - 742)

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def draw(self, now=None):
        now = now or datetime.now(wd.LOCAL)
        self.buttons = {}
        if self.page not in self.pages():
            self.page = "Now"
        kind = self.sky(now)
        self.screen.blit(weather_sky.sky(kind) if self.page == "Now" else weather_sky.plain(kind), (0, 0))
        self.draw_top(now)
        {"Now": self.draw_now, "Wind": self.draw_wind, "Week": self.draw_week,
         "Tides": self.draw_tides}[self.page](now)
        self._apply_dim()

    def _apply_dim(self):
        if self.sleeping:
            alpha = 245                                  # manual sleep - near-black
        elif self.dimmed:
            alpha = 255 - DIM_BRIGHTNESS
        else:
            return
        dim = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, alpha))
        self.screen.blit(dim, (0, 0))

    # ── Touch handling ────────────────────────────────────────────────────────

    def change_place(self, step):
        self.loc_i, self.tide_day = (self.loc_i + step) % len(self.locations), 0
        if self.page not in self.pages():
            self.page = "Now"

    def touch_down(self, pos):
        self.down = pos

    def touch_up(self, pos):
        """A touch ended: a sideways swipe changes place, anything else is a tap where it started."""
        start, self.down = self.down or pos, None
        dx, dy = pos[0] - start[0], pos[1] - start[1]
        if abs(dx) > SWIPE and abs(dx) > abs(dy) and not (self.sleeping or self.dimmed):
            self.last_touch = time.time()
            self.change_place(-1 if dx > 0 else 1)
        else:
            self.tap(start)

    def tap(self, pos):
        self.last_touch = time.time()
        if self.sleeping:
            self.sleeping = False
            return  # First touch just wakes from sleep
        if self.dimmed:
            self.dimmed = False
            return  # First touch just wakes from dim

        hit = next((name for name, r in self.buttons.items() if r.collidepoint(pos)), None)
        if hit == "sleep":
            self.sleeping = True
        elif hit == "home":
            try:
                open(HOME_REQUEST, "w").close()
            except OSError as e:
                print(f"[home] can't request menu: {e}", flush=True)
        elif hit == "place":
            self.change_place(1)
        elif hit == "back":
            self.page = "Now"
        elif hit == "rain":
            self.page = "Week"
        elif hit and hit.startswith("page:"):
            self.page, self.tide_day = hit[5:], 0
        elif hit and hit.startswith("day"):
            self.tide_day = int(hit[3:])

    def tick(self):
        """Idle bookkeeping: dimming, and going back to Now."""
        idle = time.time() - self.last_touch
        self.dimmed = idle > DIM_AFTER
        if idle > BACK_TO_NOW:
            self.page = "Now"

    def warm(self, now):
        """Nothing to do: draw another location's sky, so that swiping to it is instant."""
        if self.to_warm:
            weather_sky.sky(self.sky(now, self.to_warm.pop()))

    # ── Main loop ─────────────────────────────────────────────────────────────

    def state(self, now):
        """Everything on screen depends on: what's selected, dimming, the minute and the data."""
        data = tuple((self.store.get(self.loc, k) or {}).get("fetched") for k in ("weather", "tides"))
        errors = tuple(self.store.error(self.loc, k) for k in ("weather", "tides"))
        return (self.loc_i, self.page, self.tide_day, self.dimmed, self.sleeping,
                now.strftime("%Y-%m-%d %H:%M"), data, errors)

    def frame(self, now=None):
        """Redraw only if something on screen would change (a Pi 3 at 10 FPS runs warm).
        Returns True if it drew."""
        now = now or datetime.now(wd.LOCAL)
        self.tick()
        switcher.hand_over(time.time() - self.last_touch, self.sleeping)
        if self.state(now) == self.drawn:
            self.warm(now)
            return False
        self.draw(now)
        self.to_warm = [loc for i, loc in enumerate(self.locations) if i != self.loc_i]
        self.drawn = self.state(now)            # after drawing: draw() can settle page / tide_day
        return True

    def handle(self, event):
        """One pygame event. Returns False to quit."""
        if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
            return False
        # SDL also turns touches into mouse events; take the finger ones only
        if event.type == pygame.FINGERDOWN:
            self.touch_down(self.display.point(event))
        elif event.type == pygame.FINGERUP:
            self.touch_up(self.display.point(event))
        elif event.type == pygame.MOUSEBUTTONDOWN and not getattr(event, "touch", False):
            self.touch_down(self.display.point(event))
        elif event.type == pygame.MOUSEBUTTONUP and not getattr(event, "touch", False):
            self.touch_up(self.display.point(event))
        return True

    def run(self):
        while True:
            for event in pygame.event.get():
                if not self.handle(event):
                    pygame.quit()
                    return
            if self.frame():
                self.display.present()
            # Plain sleep: SDL's event.wait() spins on KMS/DRM (no native wait), costing ~8% CPU
            time.sleep(POLL)


if __name__ == "__main__":
    cfg = wd.load_config()
    store = wd.Store(cfg["locations"]).start()
    WeatherDisplay(cfg, store).run()
