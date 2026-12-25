#!/usr/bin/env python3
"""
Planes Overhead Display
The aircraft around home, fullscreen on the HyperPixel 4.0 (480x800 portrait).

Pages run along the bottom: Radar (a map of the sky around home - each aircraft pointing
the way it's flying, coloured by height, with the last few minutes of its track) and List
(every aircraft in range, nearest first). The card under the radar shows the selected
aircraft - the nearest, until you tap another: its flight, route, type, height, speed and
a photo. Tap the range buttons at the top to zoom. Swipe left/right to change page too. Data
is fetched in the background (planes_data.Store).
"""

import functools
import io
import math
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import planes_data as pd  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, DIM_AFTER, LEFT, PAD, RIGHT, SCREEN_H, SCREEN_W, TABS_Y  # noqa: E402,F401
from pglook import WHITE, backdrop, disc, fast, mix, to_surface, truncate  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
TAP_NEAR = 34               # px: a tap this close to an aircraft selects it
LABELS = 8                  # label at most this many aircraft (nearest first) on the radar
OVERHEAD_NM = 1.5           # "Overhead now" within this distance...
OVERHEAD_FT = 10000         # ...and below this height
STALE_AFTER = 180           # seconds without a fresh fetch before saying the picture is old
PAGES = ["Radar", "List"]

# ── Colours ───────────────────────────────────────────────────────────────────
SKY     = ((26, 66, 116), (14, 38, 78), (6, 14, 34))    # top to bottom
SOFT    = (214, 226, 244)   # second-rank text
FAINT   = (158, 178, 208)
LAND    = (168, 188, 216)   # places and runways
ACCENT  = (120, 208, 255)
GOLD    = (255, 208, 96)
BAD     = (255, 120, 120)
# Height bands, low to high (ft): the colour of an aircraft and its track
ALT_COLOURS = [(0, (255, 166, 94)), (2000, (255, 218, 96)), (5000, (164, 236, 134)),
               (10000, (104, 222, 240)), (20000, (150, 176, 255)), (30000, (216, 164, 255))]
GROUND = (170, 176, 188)

# ── Layout (portrait 480x800) ─────────────────────────────────────────────────
RADAR_C = (240, 298)    # centre of the radar (home)
RADAR_R = 228
CARD_Y  = 538
PHOTO_BOX = (152, 102)


def alt_colour(p):
    if p["ground"] or p["alt"] is None:
        return GROUND
    return [c for a, c in ALT_COLOURS if p["alt"] >= a][-1] if p["alt"] >= 0 else ALT_COLOURS[0][1]


def height(p):
    if p["ground"]:
        return "On the ground"
    return f"{p['alt']:,} ft" if p["alt"] is not None else "Unknown"


@functools.lru_cache(maxsize=256)
def plane(track, colour, size, ring):
    """An aircraft symbol pointing along its track (degrees, 0 = north)."""
    k, half = 4, 26
    img = Image.new("RGBA", (2 * half * k, 2 * half * k), colour + (0,))
    d = ImageDraw.Draw(img)
    a = math.radians(track)
    fwd, side = (math.sin(a), -math.cos(a)), (math.cos(a), math.sin(a))

    def shape(grow, fill):
        body = [(12, 0), (10, 1.6), (4, 1.9), (-1.5, 11), (-4, 11), (-2.5, 1.9), (-8, 1.5), (-10.5, 5), (-12, 5), (-11, 0)]
        body += [(f, -s) for f, s in reversed(body[1:-1])]
        pts = [((half + (fwd[0] * f + side[0] * s) * size) * k, (half + (fwd[1] * f + side[1] * s) * size) * k)
               for f, s in body]
        d.polygon(pts, fill=fill)
        if grow:
            d.line(pts + pts[:2], fill=fill, width=grow * k, joint="curve")
    if ring:
        r = 21 * k
        d.ellipse((half * k - r, half * k - r, half * k + r, half * k + r), fill=WHITE + (46,), outline=WHITE + (255,), width=2 * k)
    shape(3, (6, 16, 36, 255))
    shape(0, colour + (255,))
    return to_surface(img.convert("RGBa").resize((2 * half, 2 * half), Image.LANCZOS).convert("RGBA"))


def rounded_photo(pic, radius=14):
    """A picture with soft corners."""
    img = Image.frombytes("RGB", pic.get_size(), pygame.image.tostring(pic, "RGB"))
    mask = Image.new("L", (img.width * 3, img.height * 3), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), radius * 3, fill=255)
    img.putalpha(mask.resize(img.size, Image.LANCZOS))
    return to_surface(img)


class PlanesDisplay(pgapp.App):
    title = "Planes Overhead"
    pages = PAGES
    soft = SOFT
    accent = ACCENT

    def __init__(self, config, store, screen=None):
        super().__init__(screen)
        self.config = config
        self.ranges = config.get("ranges_nm", [5, 10, 20])
        self.range_nm = config.get("range_nm", self.ranges[len(self.ranges) // 2])
        self.show_ground = config.get("show_ground", False)
        self.store = store
        self.selected = None        # hex of the tapped aircraft (None: the nearest)
        self.spots = {}             # hex -> screen position on the radar, rebuilt every frame
        self.photos = {}            # hex -> Surface (or None if it wouldn't load)
        self.maps = {}              # range -> the radar with nothing flying

    # ── The aircraft ──────────────────────────────────────────────────────────

    def planes(self):
        return pd.visible(self.store.planes(), self.range_nm, self.show_ground)

    def focus(self, planes):
        """The aircraft the card shows: the tapped one while it's in range, else the nearest airborne."""
        by = {p["hex"]: p for p in planes}
        if self.selected in by:
            return by[self.selected]
        airborne = [p for p in planes if not p["ground"]]
        return airborne[0] if airborne else None

    def xy(self, lat, lon):
        e, n = pd.offset(self.config["home"], lat, lon)
        k = RADAR_R / self.range_nm
        return RADAR_C[0] + e * k, RADAR_C[1] - n * k

    def inside(self, x, y, margin=0):
        return math.hypot(x - RADAR_C[0], y - RADAR_C[1]) <= RADAR_R - margin

    def photo(self, hex_):
        """The aircraft's photo as a Surface, once fetched and decoded (None otherwise)."""
        if hex_ not in self.photos:
            data = self.store.photo(hex_)
            if data is None:
                return None
            try:
                pic = pygame.image.load(io.BytesIO(data)) if data else None
                if pic:                         # scaled once, to fit the card
                    k = min(PHOTO_BOX[0] / pic.get_width(), PHOTO_BOX[1] / pic.get_height())
                    pic = rounded_photo(pygame.transform.smoothscale(
                        pic.convert(), (max(1, round(pic.get_width() * k)), max(1, round(pic.get_height() * k)))))
                self.photos[hex_] = pic
            except (pygame.error, ValueError):
                self.photos[hex_] = None
            if len(self.photos) > pd.PHOTOS_KEPT:
                self.photos.pop(next(iter(self.photos)))
        return self.photos[hex_]

    def draw_plane(self, x, y, track, colour, size=1.0, ring=False):
        self.put(plane(round((track or 0) / 5) * 5 % 360, colour, size, ring), x, y)

    def draw_ranges(self):
        """How far out the radar looks, between the clock and the buttons."""
        w = 58
        x0 = 226 - (len(self.ranges) * (w + 4) - 4) // 2
        for i, nm in enumerate(self.ranges):
            on = nm == self.range_nm
            self.pill(f"range:{nm}", (x0 + i * (w + 4), 17, w, 36), f"{nm:g} nm", WHITE if on else None, self.font(15, 650))
            self.buttons[f"range:{nm}"] = pygame.Rect(x0 + i * (w + 4) - 2, 4, w + 4, 58)

    # ── Page: Radar ───────────────────────────────────────────────────────────

    def map(self):
        """The sky around home at this range, with nothing in it: drawn once."""
        if self.range_nm in self.maps:
            return self.maps[self.range_nm]
        k, (cx, cy) = 3, RADAR_C
        base = Image.frombytes("RGB", (SCREEN_W, SCREEN_H), pygame.image.tostring(backdrop(SKY), "RGB"))
        glow = Image.new("L", (SCREEN_W * k, CARD_Y * k), 0)
        d = ImageDraw.Draw(glow)

        def circle(r, **kw):
            d.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), **kw)
        circle(RADAR_R, fill=30)
        circle(RADAR_R / 2, fill=44)
        for r in (RADAR_R / 2, RADAR_R):
            circle(r, outline=96, width=k)
        for lm in self.config.get("landmarks", []):
            x, y = self.xy(lm["lat"], lm["lon"])
            if self.inside(x, y, 24):
                d.ellipse(((x - 2.5) * k, (y - 2.5) * k, (x + 2.5) * k, (y + 2.5) * k), fill=190)
        for rw in self.config.get("runways", []):
            p1, p2 = (self.xy(*end) for end in rw["ends"])
            if self.inside(*p1, 4) and self.inside(*p2, 4):
                d.line([(v * k) for v in (*p1, *p2)], fill=230, width=4 * k)
        glow = glow.resize((SCREEN_W, CARD_Y), Image.LANCZOS)
        base.paste((206, 226, 255), (0, 0), glow)
        surf = to_surface(base)

        screen, self.screen = self.screen, surf              # the words go on with the usual tools
        for frac in (0.5, 1.0):
            r = RADAR_R * frac
            self.text(f"{self.range_nm * frac:g} nm", self.font(13, 600), FAINT,
                      (cx + r * .71 + (4 if frac < 1 else -46), cy + r * .71 - (16 if frac < 1 else 30)))
        for i, name in enumerate("NESW"):
            a = math.radians(i * 90)
            self.text(name, self.font(15, 700), SOFT, (cx + math.sin(a) * (RADAR_R - 13), cy - math.cos(a) * (RADAR_R - 13)), "center")
        taken = [pygame.Rect(cx - 14, cy - 14, 28, 28)]       # names, each where it covers nothing else
        spots = [(lm["name"], *self.xy(lm["lat"], lm["lon"]), 7) for lm in self.config.get("landmarks", [])]
        spots += [(rw["name"], *self.xy(*rw["label"]), 0) for rw in self.config.get("runways", [])
                  if rw.get("label") and rw.get("name")]
        for name, x, y, out in spots:
            w, h = self.font(13).size(name)
            for box in (pygame.Rect(x + out, y - h / 2 - 1, w, h), pygame.Rect(x - out - w, y - h / 2 - 1, w, h)):
                if self.inside(x, y, 24 if out else 20) and box.right < SCREEN_W - 4 and not any(box.colliderect(t) for t in taken):
                    taken.append(box)
                    self.text(name, self.font(13), LAND, box.topleft)
                    break
        self.put(disc(22, mix(SKY[0], ACCENT, .45)), cx, cy)
        self.put(disc(11, WHITE), cx, cy)
        self.screen = screen
        self.maps[self.range_nm] = fast(surf)
        return self.maps[self.range_nm]

    def draw_radar(self, now):
        self.screen.blit(self.map(), (0, 0))
        self.draw_top(now)
        self.draw_ranges()
        self.spots = {}
        planes = self.planes()
        focus = self.focus(planes)
        labelled = {p["hex"] for p in planes[:LABELS]} | ({focus["hex"]} if focus else set())
        # Tracks first, then aircraft, then labels on top - the focus last of all
        order = sorted(planes, key=lambda p: (focus is not None and p["hex"] == focus["hex"], -p["dist"]))
        for p in order:
            pts = [self.xy(la, lo) for _, la, lo in self.store.trail(p["hex"])]
            pts = [q for q in pts if self.inside(*q)]
            if len(pts) > 1:
                pygame.draw.lines(self.screen, mix(SKY[1], alt_colour(p), .7), False, pts, 2)
        for p in order:
            x, y = self.xy(p["lat"], p["lon"])
            if not self.inside(x, y, 6):
                continue
            on = focus is not None and p["hex"] == focus["hex"]
            self.draw_plane(x, y, p["track"], BAD if p["emergency"] else alt_colour(p), 1.45 if on else 1.25, on)
            self.spots[p["hex"]] = (x, y)
        # Labels: the focus first, then nearest first; each goes right of its aircraft, or left if
        # that would run off the screen or cover another label or aircraft, or is left out
        taken = []
        symbols = {h: pygame.Rect(x - 10, y - 10, 20, 20) for h, (x, y) in self.spots.items()}
        for p in reversed(order):
            if p["hex"] not in labelled or p["hex"] not in self.spots:
                continue
            on = focus is not None and p["hex"] == focus["hex"]
            x, y = self.spots[p["hex"]]
            name = p["callsign"] or p["reg"] or p["hex"]
            alt = "ground" if p["ground"] else f"{p['alt'] or 0:,} ft"
            w = max(self.font(14, 650).size(name)[0], self.font(13).size(alt)[0]) + 10
            out = 24 if on else 16
            for box in (pygame.Rect(x + out, y - 18, w, 36), pygame.Rect(x - out - w, y - 18, w, 36)):
                if box.left < 4 or box.right > SCREEN_W - 4 or any(box.colliderect(t) for t in taken) or \
                        any(box.colliderect(r) for h, r in symbols.items() if h != p["hex"]):
                    continue
                taken.append(box)
                self.card(*box, 7, 150, (8, 22, 50))
                self.line(name, self.font(14, 650), WHITE, box.x + 5, box.y + 15)
                self.line(alt, self.font(13), alt_colour(p), box.x + 5, box.y + 31)
                break
        if self.store.fetched and time.time() - self.store.fetched > STALE_AFTER:
            self.line(f"As of {datetime.fromtimestamp(self.store.fetched):%H:%M}", self.font(15), SOFT, PAD, 84)
        self.draw_card(focus)

    def draw_card(self, p):
        """The aircraft in the ring: what it is, where it's going, how high and how far."""
        y = CARD_Y
        self.card(CARD_X, y, CARD_W, TABS_Y - 8 - y)
        if not p:
            err = self.store.error()
            msg = f"Nothing in the air within {self.range_nm:g} nm" if self.store.fetched else \
                f"Looking for aircraft… ({err} - retrying)" if err else "Looking for aircraft…"
            self.text(msg, self.font(19), SOFT, (SCREEN_W // 2, (y + TABS_Y - 8) // 2), "center")
            return
        self.store.want_photo = p["hex"]
        route = self.store.route(p["callsign"]) if p["callsign"] else {}
        info = self.store.aircraft(p["hex"]) or {}
        airline = (route or {}).get("airline", {}).get("name") or info.get("registered_owner") or ""
        kind = " · ".join(x for x in (pd.nice_type(p["desc"], p["type"]), p["reg"]) if x)

        # Photo on the right, if there is one
        w = RIGHT - LEFT
        img = self.photo(p["hex"])
        if img:
            r = self.screen.blit(img, img.get_rect(topright=(SCREEN_W - 26, y + 14)))
            w = r.x - 12 - LEFT
        name = p["callsign"] or p["reg"] or p["hex"].upper()
        f = self.fit(name, w, (30, 27, 24, 21), 700)
        r = self.line(name, f, BAD if p["emergency"] else alt_colour(p), LEFT, y + 38)
        tag = p["emergency"] or ("Overhead now" if p["dist"] <= OVERHEAD_NM and not p["ground"]
                                 and (p["alt"] or 0) < OVERHEAD_FT else "")
        sub = tag or airline
        self.line(truncate(sub, self.font(16, 650 if tag else 550), w), self.font(16, 650 if tag else 550),
                  BAD if p["emergency"] else GOLD if tag else SOFT, LEFT, y + 60)
        if route:
            ends = pd.place(route.get("origin")), pd.place(route.get("destination"))
            for i, s in enumerate((ends[0], f"to {ends[1]}")):
                f = self.fit(s, w, (20, 18, 16), 650)
                self.line(truncate(s, f, w), f, WHITE, LEFT, y + 87 + i * 25)
        else:
            looked_up = p["callsign"] and route is not None
            self.line("Route not known" if looked_up else "Looking up its route…" if p["callsign"] else "No callsign",
                      self.font(18), SOFT, LEFT, y + 94)
        self.line(truncate(kind, self.font(15), RIGHT - LEFT), self.font(15), SOFT, LEFT, y + 135)
        # Height, speed, where
        climb = {"up": "climbing", "down": "descending"}.get(pd.climb(p["rate"]), "level")
        cols = [(height(p), "" if p["ground"] else climb), (f"{round(p['speed'])} kt" if p["speed"] is not None else "–", "speed"),
                (f"{p['dist']:.1f} nm", f"away, {pd.compass(p['bearing'])}")]
        for x, (v, k) in zip((LEFT, 196, 330), cols):
            f = self.fit(v, 128, (21, 19, 17), 700)
            self.line(v, f, WHITE, x, y + 163)
            self.line(k, self.font(14), SOFT, x, y + 181)

    # ── Page: List ────────────────────────────────────────────────────────────

    def draw_list(self, now):
        self.screen.blit(backdrop(SKY), (0, 0))
        self.draw_top(now)
        self.draw_ranges()
        planes = self.planes()
        if not planes:
            return self.draw_message("Nothing in range just now" if self.store.fetched else "Looking for aircraft…")
        self.line(f"{len(planes)} aircraft", self.font(30, 700), WHITE, PAD, 94)
        self.line(f"within {self.range_nm:g} nm", self.font(17), SOFT, SCREEN_W - PAD, 94, "right")
        y, step = 112, 62
        fits = (TABS_Y - 6 - y) // step
        if len(planes) > fits:
            fits -= 1
            self.line(f"and {len(planes) - fits} more, further out", self.font(17), SOFT, SCREEN_W // 2, TABS_Y - 26, "mid")
        focus = self.focus(planes)
        for p in planes[:fits]:
            r = self.card(CARD_X, y, CARD_W, step - 6, 16, 58 if focus and p["hex"] == focus["hex"] else 26)
            colour = BAD if p["emergency"] else alt_colour(p)
            self.draw_plane(40, r.centery, p["track"], colour, 1.1)
            route = self.store.route(p["callsign"]) if p["callsign"] else None
            sub = ""
            if route:
                o, d = route.get("origin") or {}, route.get("destination") or {}
                sub = f"{o.get('iata_code') or o.get('icao_code') or '?'} → {d.get('iata_code') or d.get('icao_code') or '?'}"
            kind = pd.nice_type(p["desc"], p["type"])
            self.line(p["callsign"] or p["reg"] or p["hex"].upper(), self.font(19, 650), WHITE, 68, r.y + 25)
            self.line(truncate(" · ".join(x for x in (sub, kind) if x), self.font(15), 246), self.font(15), SOFT, 68, r.y + 46)
            arrow = {"up": " ↑", "down": " ↓"}.get(pd.climb(p["rate"]), "")
            self.line(("On the ground" if p["ground"] else f"{p['alt'] or 0:,} ft") + arrow, self.font(17, 650), colour,
                      RIGHT + 4, r.y + 25, "right")
            self.line(f"{p['dist']:.1f} nm {pd.compass(p['bearing'])}", self.font(15), SOFT, RIGHT + 4, r.y + 46, "right")
            self.buttons[f"plane:{p['hex']}"] = r
            y += step

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        {"Radar": self.draw_radar, "List": self.draw_list}[self.page](now)
        self.draw_tabs({"List": f"List ({len(self.planes())})"})

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def tapped(self, hit, pos):
        if hit and hit.startswith("range:"):
            self.range_nm = float(hit[6:]) if "." in hit[6:] else int(hit[6:])
        elif hit and hit.startswith("plane:"):
            self.selected, self.page = hit[6:], "Radar"
        elif self.page == "Radar" and self.spots:
            near = min(self.spots.items(), key=lambda kv: math.hypot(kv[1][0] - pos[0], kv[1][1] - pos[1]))
            if math.hypot(near[1][0] - pos[0], near[1][1] - pos[1]) <= TAP_NEAR:
                self.selected = near[0]
            elif math.hypot(pos[0] - RADAR_C[0], pos[1] - RADAR_C[1]) <= RADAR_R:
                self.selected = None                    # tap empty sky: back to the nearest

    def tick(self):
        """Fetch less often while dimmed."""
        super().tick()
        self.store.idle = self.dimmed or self.sleeping

    def state(self, now):
        return self.range_nm, self.selected, self.store.stamp()


if __name__ == "__main__":
    cfg = pd.load_config()
    store = pd.Store(cfg).start()
    PlanesDisplay(cfg, store).run()
