#!/usr/bin/env python3
"""
FPL Live Display
A Fantasy Premier League team, fullscreen on the HyperPixel 4.0 (480x800 portrait).

Pages run along the bottom: Live (the team on a pitch with this gameweek's points as they
come in), Leagues (the team's mini-league tables; tap a league along the top to switch) and
Next (the next deadline, injury news and five gameweeks of fixtures). Swipe left/right to
change page too. Data is fetched and cached in the background (fpl_data.Store).
"""

import functools
import os
import sys
import time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import fpl_data as fd  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, DIM_AFTER, INK, LEFT, PAD, RIGHT, SCREEN_H, SCREEN_W, TABS_Y, TOP_H  # noqa: E402,F401
from pglook import WHITE, backdrop, fast, mix, rounded, to_surface, truncate  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
FLASH = 180                 # seconds a player's new points stay highlighted
PAGES = ["Live", "Leagues", "Next"]

# ── Colours ───────────────────────────────────────────────────────────────────
PURPLE  = ((92, 24, 124), (56, 14, 84), (22, 8, 40))    # FPL's, top to bottom
GRASS   = ((22, 98, 60), (26, 110, 67))     # mown stripes
SOFT    = (232, 220, 244)       # second-rank text
FAINT   = (188, 168, 208)
GREEN   = (60, 255, 160)        # FPL green
PLATE   = (44, 10, 66)          # behind a player's name
GOLD    = (255, 212, 84)
WARN    = (255, 186, 90)
BAD     = (255, 116, 124)

# Shirts by team short name: (body, sleeves, stripes or None). Unknown teams get grey.
KITS = {
    "ARS": ((219, 0, 7), (255, 255, 255), None), "AVL": ((122, 0, 60), (149, 191, 229), None),
    "BOU": ((218, 41, 28), (20, 20, 20), (20, 20, 20)), "BRE": ((227, 6, 19), (227, 6, 19), (255, 255, 255)),
    "BHA": ((0, 87, 184), (0, 87, 184), (255, 255, 255)), "BUR": ((108, 29, 69), (153, 214, 234), None),
    "CHE": ((3, 70, 148), (3, 70, 148), None), "COV": ((119, 196, 236), (119, 196, 236), None),
    "CRY": ((27, 69, 143), (27, 69, 143), (196, 18, 46)), "EVE": ((0, 51, 153), (0, 51, 153), None),
    "FUL": ((245, 245, 245), (20, 20, 20), None), "HUL": ((245, 160, 30), (20, 20, 20), None),
    "IPS": ((0, 60, 140), (0, 60, 140), None), "LEE": ((245, 245, 245), (29, 66, 138), None),
    "LEI": ((0, 83, 160), (0, 83, 160), None), "LIV": ((200, 16, 46), (200, 16, 46), None),
    "LUT": ((247, 143, 30), (0, 32, 91), None), "MCI": ((108, 171, 221), (108, 171, 221), None),
    "MUN": ((218, 41, 28), (218, 41, 28), None), "NEW": ((245, 245, 245), (20, 20, 20), (20, 20, 20)),
    "NFO": ((221, 0, 0), (221, 0, 0), None), "SHU": ((238, 39, 55), (238, 39, 55), (255, 255, 255)),
    "SOU": ((215, 25, 32), (215, 25, 32), (255, 255, 255)), "SUN": ((235, 23, 43), (20, 20, 20), (255, 255, 255)),
    "TOT": ((245, 245, 245), (19, 34, 87), None), "WHU": ((122, 38, 58), (27, 177, 231), None),
    "WOL": ((253, 185, 19), (253, 185, 19), None), "NOR": ((255, 242, 0), (0, 166, 80), None),
    "WAT": ((251, 238, 35), (237, 33, 39), None), "MID": ((227, 6, 19), (227, 6, 19), None),
}
GREY_KIT = ((120, 130, 145), (120, 130, 145), None)
# FPL's fixture difficulty colours, 1 (easiest) to 5
FDR = {1: ((55, 85, 35), WHITE), 2: ((1, 252, 122), INK), 3: ((231, 231, 231), INK),
       4: ((255, 23, 81), WHITE), 5: ((128, 7, 45), WHITE)}
STATUS_COLOURS = {"live": BAD, "bonus": GOLD}

# ── Layout (portrait 480x800) ─────────────────────────────────────────────────
PITCH_Y, PITCH_B = 208, 650     # the pitch, from the goal line to the bench
SHIRT   = (54, 46)
TOKEN_W = 90            # a player on the pitch
BENCH_H = 76


def until(delta):
    """"3d 04h" / "5h 12m" / "12m" for a timedelta."""
    mins = max(0, int(delta.total_seconds() // 60))
    if mins >= 24 * 60:
        return f"{mins // 1440}d {mins % 1440 // 60:02d}h"
    return f"{mins // 60}h {mins % 60:02d}m" if mins >= 60 else f"{mins}m"


def rank_text(n):
    return f"{n:,}" if n else "–"


def money(tenths):
    return f"£{tenths / 10:.1f}m" if tenths is not None else "–"


def kit(short):
    return KITS.get(short, GREY_KIT)


@functools.lru_cache(maxsize=64)
def shirt(short, faded=False):
    """A football shirt in the team's colours."""
    k = 5
    body, sleeve, stripe = kit(short) if not faded else ((96, 112, 116), (96, 112, 116), None)
    img = Image.new("RGBA", (44 * k, 38 * k), body + (0,))
    d = ImageDraw.Draw(img)

    def poly(colour, *pts):
        d.polygon([(x * k, y * k) for x, y in pts], fill=colour)
    poly(sleeve, (0, 9), (11, 1), (13, 15), (4, 19))
    poly(sleeve, (44, 9), (33, 1), (31, 15), (40, 19))
    poly(body, (11, 1), (17, 0), (22, 4), (27, 0), (33, 1), (33, 38), (11, 38))
    for x in (15, 22, 29) if stripe else ():
        d.rectangle(((x - 2) * k, (5 if x == 22 else 3) * k, (x + 2) * k - 1, 38 * k), fill=stripe)
    poly(mix(body, (0, 0, 0), .4), (17, 0), (22, 4), (27, 0), (22, 7))      # collar
    return to_surface(img.resize(SHIRT, Image.LANCZOS))


@functools.lru_cache(maxsize=1)
def pitch():
    """The whole screen: FPL purple at the top running into a pitch."""
    k = 2
    img = Image.new("RGB", (SCREEN_W * k, SCREEN_H * k))
    d = ImageDraw.Draw(img)
    for y in range(SCREEN_H):
        grass = mix(GRASS[(y - PITCH_Y) // 55 % 2], (8, 40, 34), max(0, y - 420) / 700)
        t = min(1, max(0, (y - 120) / (PITCH_Y - 120)))
        purple = mix(PURPLE[0], PURPLE[1], y / PITCH_Y)
        d.rectangle((0, y * k, SCREEN_W * k, y * k + k), fill=mix(purple, grass, t * t * (3 - 2 * t)))
    lines = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(lines)

    def box(x0, y0, x1, y1):
        d.rectangle((x0 * k, y0 * k, x1 * k, y1 * k), outline=255, width=2 * k)
    box(8, PITCH_Y, 472, 900)
    box(110, PITCH_Y, 370, PITCH_Y + 96)
    box(180, PITCH_Y, 300, PITCH_Y + 38)
    d.arc((185 * k, 58 * k + PITCH_Y * k, 295 * k, 134 * k + PITCH_Y * k), 0, 180, fill=255, width=2 * k)
    d.arc((170 * k, 580 * k, 310 * k, 720 * k), 180, 360, fill=255, width=2 * k)
    d.line((8 * k, 650 * k, 472 * k, 650 * k), fill=255, width=2 * k)
    img.paste((255, 255, 255), mask=lines.point(lambda v: v * 46 // 255))
    return fast(to_surface(img.resize((SCREEN_W, SCREEN_H), Image.LANCZOS)))


class FplDisplay(pgapp.App):
    title = "FPL Live"
    pages = PAGES
    soft = SOFT
    accent = GREEN

    def __init__(self, config, store, screen=None):
        super().__init__(screen)
        self.config = config
        self.cycle_seconds = config.get("cycle_seconds", 0)
        self.store = store
        self.league_i = 0
        self.cache = {}             # stamp -> computed team
        self.seen = {}              # player id -> points last seen (for the flash on new points)
        self.flash = {}             # player id -> (points gained, when)

    # ── The team ──────────────────────────────────────────────────────────────

    def team(self, now):
        """(squad, totals, phase, gameweek) for the latest gameweek, or None - worked out once
        per new data (and per minute, for the kick-off times)."""
        static, picks, live = self.store.get("static"), self.store.get("picks"), self.store.get("live")
        if not (static and picks):
            return None
        key = (self.store.fetched("static"), self.store.fetched("picks"), self.store.fetched("live"),
               now.strftime("%Y%m%d%H%M"))
        if key not in self.cache:
            live = live if live and live["event"] == picks["event"] else None
            sq = fd.squad(static, picks, live, now)
            self.cache = {key: (sq, fd.totals(sq, picks), fd.phase(live["fixtures"], now) if live else None,
                                picks["event"])}
            self.note_points(sq, picks["event"])
        return self.cache[key]

    def note_points(self, squad, gw):
        """Flash players whose points went up since the last data (a goal, an assist...)."""
        now = time.time()
        for p in squad:
            k = (gw, p["id"])
            pts = p["pts"] + p["bonus"]
            if k in self.seen and pts > self.seen[k]:
                self.flash[p["id"]] = (pts - self.seen[k], now)
            self.seen[k] = pts
        self.flash = {k: v for k, v in self.flash.items() if now - v[1] < FLASH}

    def flashing(self):
        now = time.time()
        return {k: v[0] for k, v in self.flash.items() if now - v[1] < FLASH}

    def leagues(self):
        return fd.leagues_to_show(self.store.get("entry"), self.config)

    def rank_move(self):
        """+1 if the overall rank is better than after last gameweek, -1 if worse, 0 if not known."""
        entry, hist = self.store.get("entry"), self.store.get("history")
        if not (entry and hist and entry.get("rank")):
            return 0
        gw = (self.store.get("picks") or {}).get("event")
        before = [h["rank"] for h in hist if gw and h["event"] < gw and h["rank"]]
        if not before:
            return 0
        return (entry["rank"] < before[-1]) - (entry["rank"] > before[-1])

    # ── Shared bits ───────────────────────────────────────────────────────────

    def draw_waiting(self, what="your team"):
        err = self.store.error()
        self.draw_message(f"Fetching {what} from FPL…", f"({err} - retrying)" if err else "")

    def draw_badge(self, cx, cy, label, fill, ink=INK):
        f = self.font(13, 700)
        w = max(22, f.size(label)[0] + 12)
        self.card(round(cx - w / 2), cy - 11, w, 22, 11, 255, fill)
        self.text(label, f, ink, (cx, cy), "center")

    def draw_rank_arrow(self, cx, cy, move):
        if move:
            self.put(pgapp.icon("less" if move > 0 else "more", 14, GREEN if move > 0 else BAD), cx, cy)

    # ── Page: Live ────────────────────────────────────────────────────────────

    def draw_token(self, p, cx, top, flash):
        """One player: his shirt, and a plate with his name, points and game."""
        out, playing = p["sub"] == "out", p["state"] == "playing"
        self.screen.blit(shirt(p["short"], out), (cx - SHIRT[0] // 2, top))
        self.card(cx - TOKEN_W // 2, top + 41, TOKEN_W, 57, 10, 255 if playing else 225, GREEN if playing else PLATE)
        if p["captain"] or p["vice"]:
            self.draw_badge(cx + 32, top + 11, "C" if p["captain"] else "V", INK if p["captain"] else (74, 78, 92), WHITE)
        if p["id"] in flash:
            self.draw_badge(cx - 32, top + 11, f"+{flash[p['id']]}", GOLD)
        elif p["sub"]:
            self.draw_badge(cx - 32, top + 11, "IN" if p["sub"] == "in" else "OUT", GREEN if p["sub"] == "in" else BAD)

        ink, soft, gold = (INK, (12, 60, 44), (90, 40, 0)) if playing else (WHITE, SOFT, GOLD)
        f = self.fit(p["name"], TOKEN_W - 10, (15, 14, 13), 650)
        self.line(truncate(p["name"], f, TOKEN_W - 10), f, soft if out else ink, cx, top + 56, "mid")
        if p["state"] == "to play" and p["minutes"] == 0 and not p["pts"]:
            pts = "–"
        else:
            pts = str(p["shown"] if p["mult"] else p["pts"] + p["bonus"])
        f, b = self.font(20, 700), self.font(13, 650)
        bonus = f"({p['bonus']}b)" if p["bonus"] else ""
        x = cx - (f.size(pts)[0] + (b.size(bonus)[0] + 4 if bonus else 0)) // 2
        r = self.line(pts, f, ink, x, top + 76)
        if bonus:
            self.line(bonus, b, gold, r.right + 4, top + 75)
        self.line(truncate(p["label"], self.font(12, 600), TOKEN_W - 6), self.font(12, 600), soft, cx, top + 92, "mid")

    def draw_live(self, now):
        t = self.team(now)
        if not t:
            return self.draw_waiting()
        squad, tot, ph, gw = t
        ev = fd.event(self.store.get("static"), gw) or {}
        entry = self.store.get("entry") or {}

        # The points, what's going on, and how that compares
        r = self.line(str(tot["points"]), self.font(76, 700), WHITE, PAD - 3, 128)
        playing = f"{tot['to_play']} still to play" if tot["to_play"] else "everyone's played"
        x = r.right + 12
        self.line("points" + (f", less a {tot['hit']} hit" if tot["hit"] else ""), self.font(19, 650), WHITE, x, 100)
        self.line(playing, self.font(17), SOFT, x, 125)
        self.line(f"Gameweek {gw}", self.font(17, 650), WHITE, SCREEN_W - PAD, 100, "right")
        live = self.store.get("live")
        if ph == "waiting":
            k = fd.next_kickoff(live["fixtures"], now)
            label = f"Next {k.astimezone(fd.LOCAL):%a %H:%M}" if k else "Waiting"
        else:
            label = {"live": "Live", "bonus": "Bonus due",
                     "done": "Final" if ev.get("checked") else "Provisional"}.get(ph, "")
        lr = self.line(label, self.font(17, 650 if ph == "live" else 550), STATUS_COLOURS.get(ph, SOFT), SCREEN_W - PAD, 125, "right")
        if ph == "live":
            self.put(rounded(10, 10, 5, BAD), lr.x - 12, 119)
        parts = [("Average", str(ev.get("average") or "–")), ("Highest", str(ev.get("highest") or "–")),
                 ("Overall", rank_text(entry.get("rank")))]
        self.card(CARD_X, 146, CARD_W, 46, 16, 34)
        x = LEFT
        for i, (k, v) in enumerate(parts):
            kr = self.line(k, self.font(15), SOFT, x, 175)
            vr = self.line(v, self.font(19, 700), WHITE, kr.right + 7, 176)
            x += 128
        self.draw_rank_arrow(vr.right + 14, 170, self.rank_move())

        # The starting XI (with auto-subs in place) in rows by position
        flash = self.flashing()
        chip = (self.store.get("picks") or {}).get("chip")
        on = [p for p in squad if (p["slot"] <= 11 and p["sub"] != "out") or p["sub"] == "in"]
        if chip == "bboost":
            on = [p for p in squad if p["slot"] <= 11]
        row_h = (PITCH_B - PITCH_Y) / 4
        for pos in (1, 2, 3, 4):
            line = [p for p in on if p["pos"] == pos]
            step = min(112, (SCREEN_W - 12) / max(1, len(line)))
            for i, p in enumerate(line):
                self.draw_token(p, round(SCREEN_W / 2 + step * (i - (len(line) - 1) / 2)),
                                round(PITCH_Y + (pos - 1) * row_h) + 7, flash)

        # The bench, in order (players auto-subbed off join it)
        y = TABS_Y - 8 - BENCH_H
        self.card(CARD_X - 6, y, CARD_W + 12, BENCH_H, 16, 190, (10, 26, 30))
        bench = [p for p in squad if (p["slot"] > 11 and p["sub"] != "in") or p["sub"] == "out"]
        title = {"bboost": "Bench Boost", "3xc": "Triple Captain", "freehit": "Free Hit",
                 "wildcard": "Wildcard"}.get(chip)
        r = self.line(f"Bench, {tot['bench']} point{'s' * (tot['bench'] != 1)}", self.font(14, 650), SOFT, 22, y + 20)
        if title:
            self.line(title, self.font(14, 650), GOLD, r.right + 12, y + 20)
        step = (CARD_W - 4) / max(4, len(bench))
        for i, p in enumerate(bench):
            x, w = round(22 + i * step), round(step) - 10
            self.line(truncate(p["name"], self.font(16, 650), w), self.font(16, 650), BAD if p["sub"] == "out" else WHITE, x, y + 43)
            pts = "–" if p["state"] == "to play" and not p["pts"] else str(p["pts"] + p["bonus"])
            r = self.line(pts, self.font(17, 700), WHITE, x, y + 65)
            self.line(truncate(p["label"], self.font(13), w - r.w - 7), self.font(13), SOFT, r.right + 7, y + 64)

    # ── Page: Leagues ─────────────────────────────────────────────────────────

    def draw_leagues(self, now):
        leagues = self.leagues()
        if not leagues:
            return self.draw_waiting("your leagues") if not self.store.get("entry") else \
                self.draw_message("No mini-leagues", "Join one, or list league ids in fpl.json")
        self.league_i = min(self.league_i, len(leagues) - 1)
        y = 92
        lg = leagues[self.league_i]
        table = self.store.get(f"league:{lg['id']}")
        me = next((row for row in table["rows"] if row["me"]), None) if table else None
        place = f"{me['rank']} of {lg.get('size') or len(table['rows'])}" if me else ""
        r = self.line(place, self.font(22, 700), GREEN, SCREEN_W - PAD, y, "right")
        name = table["name"] if table else lg["name"]
        self.line(truncate(name, self.font(28, 700), r.x - PAD - 16), self.font(28, 700), WHITE, PAD, y)
        if len(leagues) > 1:
            w = (CARD_W - 8 * (len(leagues) - 1)) / len(leagues)
            for i, other in enumerate(leagues):
                label, f = self.short_name(other["name"], w - 20)
                self.pill(f"league{i}", (round(CARD_X + i * (w + 8)), 108, round(w), 44), label,
                          WHITE if i == self.league_i else None, f)
        top = 190 if len(leagues) > 1 else 138
        if not table:
            return self.draw_waiting(lg["name"])
        upd = fd.api_time(table["updated"]) if table.get("updated") else None
        if upd:
            self.line(f"Table from {upd.astimezone(fd.LOCAL):%a %H:%M}", self.font(14), SOFT, PAD, top - 14)
        self.line("Week", self.font(14, 650), SOFT, RIGHT - 66, top - 14, "right")
        self.line("Total", self.font(14, 650), SOFT, RIGHT, top - 14, "right")
        row_h = 54
        fits = (TABS_Y - 8 - top) // row_h
        for i, row in enumerate(self.table_rows(table["rows"], fits)):
            ry = top + i * row_h
            if row is None:
                for k in (-14, 0, 14):
                    self.put(rounded(5, 5, 2, WHITE, 150), SCREEN_W // 2 + k, ry + row_h // 2 - 2)
                continue
            if row["me"]:
                self.card(CARD_X, ry, CARD_W, row_h - 6, 14, 60, GREEN)
            else:
                self.card(CARD_X, ry, CARD_W, row_h - 6, 14, 26)
            cy = ry + (row_h - 6) // 2
            self.line(str(row["rank"]), self.font(20, 700), WHITE, 56, cy + 7, "right")
            self.draw_rank_arrow(72, cy, (row["last"] - row["rank"]) if row.get("last") else 0)
            self.line(truncate(row["team"], self.font(17, 650), 236), self.font(17, 650), WHITE, 90, cy - 1)
            self.line(truncate(row["manager"], self.font(14), 236), self.font(14), SOFT, 90, cy + 17)
            self.line(str(row["gw"] if row["gw"] is not None else "–"), self.font(18), WHITE, RIGHT - 66, cy + 6, "right")
            self.line(str(row["total"]), self.font(19, 700), WHITE, RIGHT, cy + 6, "right")

    def short_name(self, name, width):
        """(label, font) for a league button: the name, else its first words, else smaller."""
        words, f = name.split(), self.font(16, 650)
        for n in range(len(words), 0, -1):
            label = " ".join(words[:n])
            if f.size(label)[0] <= width:
                return label, f
        return truncate(name, self.font(13, 650), width), self.font(13, 650)

    @staticmethod
    def table_rows(rows, fits):
        """The rows to show when they don't all fit: the top three, a gap (None), then the
        team's own neighbourhood."""
        if len(rows) <= fits:
            return rows
        me = next((i for i, r in enumerate(rows) if r["me"]), None)
        if me is None or me < fits - 2:
            return rows[:fits]
        around = fits - 4                    # top three and the gap
        start = max(3, min(me - around // 2, len(rows) - around))
        return rows[:3] + [None] + rows[start:start + around]

    # ── Page: Next ────────────────────────────────────────────────────────────

    def draw_next(self, now):
        static, picks = self.store.get("static"), self.store.get("picks")
        if not static:
            return self.draw_waiting()
        _, nxt = fd.gameweeks(static, now)

        # The deadline, and what there is to spend
        if nxt:
            dl = fd.api_time(nxt["deadline"]).astimezone(fd.LOCAL)
            left = dl - now
            colour = BAD if left < timedelta(hours=6) else GOLD if left < timedelta(hours=24) else WHITE
            self.line(f"{nxt['name']} deadline", self.font(18, 650), SOFT, PAD, 92)
            self.line(until(left), self.font(50, 700), colour, PAD - 2, 142)
            self.line(f"{dl:%a} {dl.day} {dl:%b}, {dl:%H:%M}", self.font(18), WHITE, PAD, 170)
        else:
            self.line("No more deadlines this season", self.font(22, 650), WHITE, PAD, 120)
        if not picks:
            return
        for i, (label, v) in enumerate((("In the bank", picks.get("bank")), ("Squad value", picks.get("value")))):
            y = 92 + i * 47
            self.line(label, self.font(15), SOFT, SCREEN_W - PAD, y, "right")
            self.line(money(v), self.font(22, 700), WHITE, SCREEN_W - PAD, y + 24, "right")

        # Squad news: flags and price moves
        flags = fd.flagged(static, picks)
        moves = [static["players"][str(p["id"])] for p in picks["picks"]
                 if static["players"].get(str(p["id"]), {}).get("change")]
        flags = flags[:3 if moves else 4]
        y, h = 188, 46 + max(1, len(flags) + bool(moves)) * 28
        self.card(CARD_X, y, CARD_W, h)
        self.line("Squad news", self.font(18, 650), WHITE, LEFT, y + 30)
        ly = y + 58
        if not flags and not moves:
            self.line("All fifteen fit, no price changes", self.font(17), SOFT, LEFT, ly)
        for p, chance in flags:
            colour = BAD if (chance or 0) <= 25 else WARN if chance <= 50 else GOLD
            self.draw_badge(LEFT + 23, ly - 6, f"{chance}%" if chance is not None else "?", colour)
            r = self.line(p["name"], self.font(17, 650), WHITE, LEFT + 56, ly)
            news = p["news"].split(" - ")[0] if p["news"] else ""
            self.line(truncate(news, self.font(15), RIGHT - r.right - 10), self.font(15), SOFT, r.right + 10, ly)
            ly += 28
        x = LEFT
        for i, p in enumerate(moves):                           # as many as fit, each with its arrow
            words = f"{p['name']} {money(p['cost'])}"
            w = self.font(16).size(words)[0] + 18
            if x + w > RIGHT:
                self.line(f"+{len(moves) - i}", self.font(16), SOFT, RIGHT, ly, "right")
                break
            self.draw_rank_arrow(x + 7, ly - 6, p["change"])
            self.line(words, self.font(16), WHITE, x + 18, ly)
            x += w + 12

        # Fixtures for the next five gameweeks, by player
        future = self.store.get("future")
        if not (future and nxt):
            return
        y += h + 10
        h, weeks = TABS_Y - 8 - y, 5
        self.card(CARD_X, y, CARD_W, h)
        x0, cw = 136, (RIGHT + 6 - 136) / weeks
        for i in range(weeks):
            self.line(f"GW{nxt['id'] + i}", self.font(14, 650), SOFT, x0 + i * cw + cw / 2, y + 23, "mid")
        players = sorted(picks["picks"], key=lambda pk: (pk["slot"] > 11, static["players"].get(
            str(pk["id"]), {}).get("pos", 3), pk["slot"]))
        row_h = min(30, (h - 40) // len(players))
        for j, pk in enumerate(players):
            p = static["players"].get(str(pk["id"]))
            if not p:
                continue
            ry = y + 32 + j * row_h
            f = self.font(15, 650)
            self.line(truncate(p["name"], f, x0 - 26 - 8), f, WHITE if pk["slot"] <= 11 else FAINT, 26, ry + row_h // 2 + 5)
            for i, (gw, games) in enumerate(fd.difficulty(future, p["team"], nxt["id"], weeks)):
                cell = pygame.Rect(round(x0 + i * cw) + 2, ry + 1, round(cw) - 4, row_h - 3)
                if not games:
                    self.card(*cell, 5, 90, (0, 0, 0))
                part = cell.w / max(1, len(games))
                for k, (opp, home, diff) in enumerate(games):
                    fill, ink = FDR.get(diff, FDR[3])
                    c = pygame.Rect(round(cell.x + k * part), cell.y, round(part) - (k < len(games) - 1), cell.h)
                    self.card(*c, 5, 255, fill)
                    name = static["teams"].get(str(opp), {}).get("short", "?")
                    name = (name if home else name.lower())[:3 if len(games) == 1 else 2]
                    self.text(name, self.font(14 if row_h > 20 else 12, 650), ink, c.center, "center")

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        self.screen.blit(pitch() if self.page == "Live" else backdrop(PURPLE), (0, 0))
        self.draw_top(now)
        if self.store.error():                       # what's showing may be old
            f = self.font(15)
            self.line(truncate(f"({self.store.error()})", f, 240), f, self.soft, 106, 43)
        {"Live": self.draw_live, "Leagues": self.draw_leagues, "Next": self.draw_next}[self.page](now)
        self.draw_tabs()

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def tapped(self, hit, pos):
        if hit and hit.startswith("league"):
            self.league_i = int(hit[6:])

    def now(self):
        return datetime.now(fd.LOCAL)

    def state(self, now):
        """Which league, the data, and which players are flashing."""
        self.team(now)                      # notices new points even while another page shows
        return self.league_i, self.store.stamp(), self.store.error(), tuple(sorted(self.flashing()))


if __name__ == "__main__":
    cfg = fd.load_config()
    store = fd.Store(cfg).start()
    FplDisplay(cfg, store).run()
