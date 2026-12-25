#!/usr/bin/env python3
"""
Departures Display
Live train times, fullscreen on the HyperPixel 4.0 (480x800 portrait).

Swipe sideways, or tap the station's name, to change station (departures.json). A station can
be split into sections by direction (Taplow: to London, to Reading), each with its next train
large and drawn as far down the line as it has minutes to run. Or it shows one direction with
the time each train gets to another station (Paddington westbound, and when it reaches Taplow).
Anything wrong on the line shows as a bar above the trains; tap it to read all of TfL's
message. Data is fetched in the background (departures_data.Store); a note under the line's
status says so when the times are old.
"""

import functools
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import departures_data as dd  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, LEFT, PAD, RIGHT, SCREEN_H, SCREEN_W, TOP_H  # noqa: E402
from pglook import WHITE, Font, backdrop, disc, mix, to_surface, truncate, wrap  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
STALE_AFTER = 120           # seconds without fresh predictions before saying the times are old
BACK_TO_TRAINS = 60         # seconds of inactivity before the line's message closes itself

# ── Colours ───────────────────────────────────────────────────────────────────
SOFT        = (228, 222, 244)   # second-rank text
FAINT       = (180, 169, 210)   # trains that don't stop where you're going
LILAC       = (204, 186, 255)   # minutes
LINE        = (150, 112, 232)   # Elizabeth line purple, brightened for a dark screen
DARK        = (28,  18,  56)    # text on a bright colour
OK_GREEN    = (112, 222, 146)
WARN        = (255, 196, 92)
BAD         = (255, 132, 122)

# Top, middle and bottom of the screen: running, and with no trains
EVENING     = ((92, 62, 164), (52, 34, 104), (20, 14, 44))
QUIET       = ((62, 54, 96), (38, 32, 66), (16, 13, 32))

# ── Layout constants (portrait 480x800) ───────────────────────────────────────
BOARD_T = 136
BOARD_B = SCREEN_H - 14
GAP     = 12
FAR     = 30            # minutes away at which a train is drawn at the far end of the line


def hhmm(t):
    return f"{t.astimezone(dd.LOCAL):%H:%M}"


def is_good(sev):
    return sev >= dd.GOOD_SERVICE and sev != 20             # 20: closed for the night


def severity_colour(sev):
    """Red when it has stopped or nearly; amber for delays and planned closures."""
    return OK_GREEN if is_good(sev) else BAD if sev in (1, 2, 3, 6, 16) else WARN


@functools.lru_cache(maxsize=4)
def train(w, right):
    """A little train w px long, facing right or left."""
    k = 4 * w / 92
    img = Image.new("RGBA", (w * 4, round(27 * k)), WHITE + (0,))
    d = ImageDraw.Draw(img)

    def box(x0, y0, x1, y1, r, colour):
        d.rounded_rectangle((x0 * k, y0 * k, x1 * k - 1, y1 * k - 1), r * k, fill=colour)
    box(0, 0, 62, 27, 5, WHITE)
    box(20, 0, 92, 27, 11, WHITE)
    box(73, 5, 87, 16, 5, DARK)                             # the driver's window
    for x in (7, 29, 51):
        box(x, 6, x + 14, 15, 2, (70, 52, 120))
    box(4, 20, 88, 24, 1, LINE)
    img = img.resize((w, round(27 * k / 4)), Image.LANCZOS)
    return to_surface(img if right else img.transpose(Image.FLIP_LEFT_RIGHT))


class DeparturesDisplay(pgapp.App):
    title = "Departures"
    soft = SOFT

    def __init__(self, config, store, screen=None):
        super().__init__(screen)
        self.stations = config["stations"]
        self.line_name = {"elizabeth": "Elizabeth line"}.get(config.get("line", "elizabeth"),
                                                             config.get("line", "").title())
        self.store = store
        self.station_i = 0
        self.status_open = False

        self.f_mins  = Font(108, 700)
        self.f_hours = Font(66, 700)
        self.f_title = Font(60, 700)
        self.f_home  = Font(52, 700)
        self.f_time  = Font(40, 700)
        self.f_place = Font(30, 700)
        self.f_unit  = Font(30, 650)
        self.f_later = Font(28, 700)
        self.f_clock = Font(24, 700)
        self.f_num   = Font(22, 700)
        self.f_dest  = Font(21, 650)
        self.f_head  = Font(20, 650)
        self.f_text  = Font(20, 550)
        self.f_label = Font(18, 550)
        self.f_note  = Font(17, 550)
        self.f_tag   = Font(17, 650)
        self.f_small = Font(16, 550)

    # ── Helpers ───────────────────────────────────────────────────────────────

    @property
    def station(self):
        return self.stations[self.station_i]

    def stop(self, x, y, size=20):
        """A station on the line: a ring."""
        self.put(disc(size, WHITE), x, y)
        self.put(disc(round(size * .55), DARK), x, y)

    # ── The top: clock, buttons, station, line status ─────────────────────────

    def draw_place(self, now):
        """The station, a dot for each one there is, and a note if the times are old."""
        self.line(truncate(self.station["name"], self.f_place, 240), self.f_place, WHITE, PAD, 92)
        self.draw_dots(len(self.stations), self.station_i)
        self.buttons["place"] = pygame.Rect(0, TOP_H, 280, 64)
        entry = self.store.get(self.station["stop"])
        if entry and self.old(entry):
            err = self.store.error()
            note = f"Times from {datetime.fromtimestamp(entry['fetched'], dd.LOCAL):%H:%M}" + (f" ({err})" if err else "")
            self.line(truncate(note, self.f_note, 340), self.f_note, SOFT, SCREEN_W - PAD, 117, "right")

    def old(self, entry):
        return self.store.clock() - entry["fetched"] > STALE_AFTER

    def line_status(self):
        """What's up with the line: (words, colour, TfL's message). Words are "" until we know."""
        statuses = self.store.status()
        if statuses is None:
            return "", OK_GREEN, ""
        bad = [s for s in statuses if not is_good(s["severity"])]
        words = ", ".join(dict.fromkeys(s["text"].lower() for s in bad)).capitalize() or "Good service"
        return words, severity_colour(bad[0]["severity"]) if bad else OK_GREEN, \
            " ".join(dict.fromkeys(s["reason"] for s in bad if s["reason"]))

    def draw_line_status(self):
        """"Good service" beside the station, or a bar with what's wrong. Returns where the trains start."""
        words, colour, reason = self.line_status()
        if colour == OK_GREEN:
            if words:
                r = self.line(words, self.f_note, SOFT, SCREEN_W - PAD, 90, "right")
                self.put(disc(10, colour), r.x - 14, 84)
            return BOARD_T
        h = 66 if reason else 46
        self.card(CARD_X, 128, CARD_W, h, 18, 255, colour)
        self.line(truncate(words, self.f_head, 390), self.f_head, DARK, LEFT, 155 if reason else 158)
        if reason:
            self.line(truncate(reason, self.f_note, 390), self.f_note, DARK, LEFT, 180)
            self.chevron(440, 161, 20, DARK)
            self.buttons["status"] = pygame.Rect(0, 126, SCREEN_W, h + 6)
        return 128 + h + GAP

    def draw_waiting(self):
        err = self.store.error()
        self.text(f"Fetching trains for {self.station['name']}…", self.f_text, WHITE, (SCREEN_W // 2, 440), "center")
        if err:
            self.text(f"({err} - retrying)", self.f_note, SOFT, (SCREEN_W // 2, 474), "center")

    # ── Boards ────────────────────────────────────────────────────────────────

    def draw_mins(self, d, now, baseline):
        """The minutes until a train, as big as they go."""
        cd = dd.countdown(d["time"], now)
        if cd.endswith(" min"):
            r = self.line(cd[:-4], self.f_mins, WHITE, LEFT - 4, baseline)
            self.line("min", self.f_unit, WHITE, r.right + 8, baseline)
        else:
            self.line(cd, self.f_mins if cd == "Due" else self.f_hours, WHITE, LEFT - 2, baseline)

    def draw_card_head(self, y, title, d):
        self.line(truncate(title, self.f_head, 270), self.f_head, WHITE, LEFT, y)
        if d and d["platform"]:
            self.line(f"Platform {d['platform']}", self.f_label, SOFT, RIGHT, y, "right")

    def draw_section(self, sec, deps, y, h, now):
        """One direction: the next train coming along the line to this station, then the ones after it."""
        self.card(CARD_X, y, CARD_W, h)
        roomy = min(1, max(0, (h - 284) / 35))              # there's less room under a status bar

        def at(tight, loose):
            return y + round(tight + (loose - tight) * roomy)
        self.draw_card_head(at(34, 38), sec["title"], deps[0] if deps else None)
        rail = at(170, 194)
        right = sec["direction"] == "inbound"               # to London is eastwards: drawn left to right
        pygame.draw.rect(self.screen, LINE, (LEFT, rail - 2, RIGHT - LEFT, 5))
        self.stop(RIGHT - 10 if right else LEFT + 10, rail)
        if not deps:
            self.line("None in the next hour or two", self.f_text, SOFT, LEFT, at(100, 108))
            return
        d = deps[0]
        self.draw_mins(d, now, at(128, 136))
        self.line(hhmm(d["time"]), self.f_time, WHITE, RIGHT, at(94, 102), "right")
        self.line(truncate(d["dest"], self.f_text, 170), self.f_text, SOFT, RIGHT, at(126, 134), "right")

        carriage = train(92, right)
        away = min(1, max(0, (d["time"] - now).total_seconds() / 60 / FAR))
        travel = round(away * (RIGHT - LEFT - 26 - carriage.get_width()))
        self.screen.blit(carriage, (RIGHT - 26 - carriage.get_width() - travel if right else LEFT + 26 + travel, rail - 29))
        for i, d in enumerate(deps[1:4]):
            x = LEFT + i * (RIGHT - LEFT) // 3
            self.line(hhmm(d["time"]), self.f_clock, WHITE, x, at(216, 248))
            self.line(truncate(d["dest"], self.f_note, 130), self.f_note, SOFT, x, at(240, 273))
            self.line(dd.countdown(d["time"], now), self.f_tag, LILAC, x, at(264, 298))

    def draw_sections(self, deps, top, now):
        """A station by direction, a card for each."""
        sections = self.station["sections"]
        h = (BOARD_B - top - GAP * (len(sections) - 1)) // len(sections)
        for k, sec in enumerate(sections):
            self.draw_section(sec, [d for d in deps if d["direction"] == sec["direction"]], top + k * (h + GAP), h, now)

    def draw_journey(self, deps, top, now):
        """One direction, with when each train gets to the "to" station."""
        to = self.station["to"]["name"]
        first = next((d for d in deps if d["calls"]), None)
        self.card(CARD_X, top, CARD_W, 246)
        self.draw_card_head(top + 38, f"Next train to {to}", first)
        rail = top + 184
        pygame.draw.rect(self.screen, LINE, (42, rail - 2, 396, 5))
        self.stop(42, rail)
        self.stop(438, rail)
        if first:
            self.draw_mins(first, now, top + 136)
            self.line(f"{to} at", self.f_label, SOFT, RIGHT, top + 82, "right")
            self.line(self.home_time(first), self.f_home, WHITE, RIGHT, top + 134, "right")
            self.screen.blit(train(92, True), (62, rail - 29))
            r = self.line(hhmm(first["time"]), self.f_head, WHITE, LEFT, top + 223)
            self.line(truncate(f"{first['dest']} train", self.f_note, 220), self.f_note, SOFT, r.right + 8, top + 223)
            mins = round((first["home"] - first["time"]).total_seconds() / 60)
            self.line(f"{mins} min ride", self.f_note, SOFT, RIGHT, top + 223, "right")
            rest = deps[deps.index(first) + 1:]
        else:
            self.line("None in the next hour or two", self.f_text, SOFT, LEFT, top + 108)
            rest = deps

        # The trains after it, as stops down the line
        y, x, rows = top + 300, 112, []
        for d in rest:
            h = 62 if d["calls"] else 34
            if y + h > BOARD_B + 6:
                break
            rows.append((d, y + h // 2))
            y += h
        if not rows:
            return
        self.line("After that" if first else "Other trains", self.f_head, WHITE, PAD, top + 284)
        if any(d["calls"] for d, _ in rows):
            self.line(f"at {to}", self.f_note, SOFT, SCREEN_W - PAD, top + 284, "right")
        pygame.draw.rect(self.screen, LINE, (x - 2, top + 300, 5, rows[-1][1] - top - 300))
        for d, cy in rows:
            if d["calls"]:
                self.line(hhmm(d["time"]), self.f_num, WHITE, PAD, cy + 8)
                self.stop(x, cy, 18)
                self.line(truncate(d["dest"], self.f_dest, 200), self.f_dest, WHITE, 136, cy - 1)
                self.line(dd.countdown(d["time"], now), self.f_note, LILAC, 136, cy + 22)
                self.line(self.home_time(d), self.f_later, WHITE, SCREEN_W - PAD, cy + 9, "right")
            else:
                self.line(hhmm(d["time"]), self.f_small, FAINT, PAD, cy + 6)
                self.put(disc(8, FAINT), x, cy)
                self.line(truncate(f"{d['dest']}, doesn't stop", self.f_small, 310), self.f_small, FAINT, 136, cy + 6)

    @staticmethod
    def home_time(d):
        return ("~" if d["estimated"] else "") + hhmm(d["home"])

    # ── No trains, and the line's message ─────────────────────────────────────

    def draw_message(self, text, y, bottom):
        """TfL's message, wrapped from baseline y. Returns whether all of it fitted."""
        n = (bottom - y) // 30 + 1
        lines = wrap(text, self.f_text, SCREEN_W - 2 * PAD, n + 1)
        for i, s in enumerate(wrap(text, self.f_text, SCREEN_W - 2 * PAD, n)):
            self.line(s, self.f_text, SOFT, PAD, y + i * 30)
        return len(lines) <= n

    def draw_checked(self):
        entry = self.store.get("status")
        if entry:
            self.line(f"From TfL, checked {datetime.fromtimestamp(entry['fetched'], dd.LOCAL):%H:%M}", self.f_note, FAINT, PAD, 770)

    def draw_no_trains(self):
        """Nothing to show at this station: say so, and why if TfL says."""
        words, colour, reason = self.line_status()
        pygame.draw.rect(self.screen, mix(LINE, QUIET[1], .5), (0, 328, SCREEN_W, 5))
        self.stop(240, 330, 24)
        self.screen.blit(train(156, True), (58, 281))
        entry = self.store.get(self.station["stop"])
        if self.old(entry):                                  # we can't say there are none
            self.line("No live times", self.f_title, WHITE, PAD, 440)
            self.line("They'll be back when TfL answers", self.f_text, SOFT, PAD, 478)
            return
        self.line("No trains", self.f_title, WHITE, PAD, 440)
        if colour == OK_GREEN:
            self.line("None in the next hour or two", self.f_text, SOFT, PAD, 478)
        else:
            self.line(truncate(words, self.f_clock, SCREEN_W - 2 * PAD), self.f_clock, colour, PAD, 478)
            if not self.draw_message(reason, 520, 730):
                self.buttons["status"] = pygame.Rect(0, 400, SCREEN_W, SCREEN_H - 400)
        self.draw_checked()

    def draw_status_page(self):
        """All of TfL's message."""
        words, colour, reason = self.line_status()
        y = 124
        for s in wrap(words, self.f_time, SCREEN_W - 2 * PAD, 3):
            self.line(s, self.f_time, colour, PAD, y)
            y += 46
        self.draw_message(reason, y + 4, 730)
        self.draw_checked()

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        if self.status_open and not self.line_status()[2]:   # it's over
            self.status_open = False
        deps = self.store.departures(self.station, now)
        self.screen.blit(backdrop(EVENING if deps or deps is None else QUIET), (0, 0))
        self.draw_top(now, self.status_open and self.line_name)
        if self.status_open:
            self.draw_status_page()
        else:
            self.draw_place(now)
            if deps is None:
                self.draw_waiting()
            elif not deps:
                self.draw_no_trains()
            elif self.station.get("sections"):
                self.draw_sections(deps, self.draw_line_status(), now)
            else:
                self.draw_journey(deps, self.draw_line_status(), now)

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def turn(self, step):
        self.station_i = (self.station_i + step) % len(self.stations)
        self.status_open = False

    def swiped(self, step):
        self.turn(step)

    def tapped(self, hit, pos):
        if hit == "status":
            self.status_open = True
        elif hit == "back":
            self.status_open = False
        elif hit == "place":
            self.turn(1)

    def tick(self):
        """Idle bookkeeping: dimming, and closing the line's message."""
        super().tick()
        if self.idle() > BACK_TO_TRAINS:
            self.status_open = False

    def now(self):
        return datetime.now(dd.LOCAL)

    def state(self, now):
        return self.station_i, self.status_open, self.store.stamp(), self.store.error()


if __name__ == "__main__":
    cfg = dd.load_config()
    store = dd.Store(cfg).start()
    DeparturesDisplay(cfg, store).run()
