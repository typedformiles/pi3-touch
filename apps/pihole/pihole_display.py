#!/usr/bin/env python3
"""
Pi-hole Display
What the network's Pi-hole is blocking, fullscreen on the HyperPixel 4.0 (480x800 portrait).

The screen is green while blocking is on, amber while it's paused and red when it's off, with a
Pause / Resume button at the top (pause for 30 s, 5 min, 30 min or an hour - the Pi-hole turns
blocking back on by itself). Pages run along the bottom: Now (today's numbers and the last 24
hours), Top (most blocked and allowed domains, busiest devices) and Live (the latest lookups).
Swipe left/right to change page too. The Pi-hole is polled in the background
(pihole_data.Monitor).
"""

import math
import os
import signal
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import pihole_data as pd  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, CYCLE_IDLE, DIM_AFTER, INK, LEFT, PAD, RIGHT, SCREEN_H, SCREEN_W, TABS_Y  # noqa: E402,F401
from pglook import WHITE, backdrop, disc, icon, ring, rounded, truncate  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
PAGES = ["Now", "Top", "Live"]
LISTS = [("blocked", "Blocked"), ("allowed", "Allowed"), ("clients", "Devices")]

# ── Colours ───────────────────────────────────────────────────────────────────
# The screen, top to bottom, by what blocking is up to
SKIES = {"on":     ((14, 104, 92), (10, 62, 66), (8, 22, 34)),
         "paused": ((138, 90, 14), (86, 54, 22), (32, 20, 18)),
         "off":    ((150, 36, 52), (92, 24, 46), (34, 12, 24)),
         None:     ((44, 62, 78), (28, 40, 54), (12, 18, 28))}
SOFT    = (222, 236, 234)   # second-rank text
FAINT   = (170, 194, 194)
BLOCKED = (255, 142, 148)
ALLOWED = (124, 232, 172)
CACHED  = (140, 206, 255)
GOLD    = (255, 206, 104)
KIND_COLOURS = {"blocked": BLOCKED, "allowed": ALLOWED, "cached": CACHED}

# ── Layout (portrait 480x800) ─────────────────────────────────────────────────
BODY_Y  = 132           # page content


def pause_label(seconds):
    """30 -> "30 seconds", 300 -> "5 minutes", 3600 -> "1 hour"."""
    if seconds % 3600 == 0:
        n, unit = seconds // 3600, "hour"
    elif seconds % 60 == 0:
        n, unit = seconds // 60, "minute"
    else:
        n, unit = seconds, "second"
    return f"{n} {unit}{'s' if n != 1 else ''}"


def clock(seconds):
    """Remaining time as "4:32" or "1:02:15"."""
    s = max(0, int(math.ceil(seconds)))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class PiholeDisplay(pgapp.App):
    title = "Pi-hole"
    pages = PAGES
    soft = SOFT
    accent = ALLOWED

    def __init__(self, config, monitor, screen=None):
        super().__init__(screen)
        self.monitor = monitor
        self.cycle_seconds = config.get("cycle_seconds", 0)
        self.pause_choices = config.get("pause_choices", [30, 300, 1800, 3600])
        self.top_list = "blocked"
        self.choosing = False        # the Pause choices are open

    # ── What the Pi-hole says ─────────────────────────────────────────────────

    def blocking(self):
        """("on" | "paused" | "off" | None, seconds left while paused)."""
        b = self.monitor.data("blocking")
        if not b:
            return None, None
        if b["state"] == "enabled":
            return "on", None
        if b["state"] == "disabled":
            left = b["until"] - time.time() if b["until"] else None
            return ("paused", left) if left and left > 0 else ("off", None)
        return b["state"], None

    def router(self):
        """The router's name if every lookup comes through it (see pihole_data.via_router)."""
        return pd.via_router((self.monitor.data("top") or {}).get("clients"))

    # ── The top: blocking, and the Pause button ───────────────────────────────

    def draw_blocking(self):
        state, left = self.blocking()
        words, note = {"on": ("Blocking on", "Ads and trackers are stopped"),
                       "paused": (f"Paused, {clock(left or 0)} left", "Blocking comes back by itself"),
                       "off": ("Blocking off", "Everything is let through")}.get(state, ("Pi-hole", ""))
        self.line(words, self.font(30, 700), WHITE, PAD, 92)
        err = self.monitor.error
        self.line(truncate(f"Can't reach it ({err})" if err and state else note, self.font(16), 290), self.font(16),
                  SOFT, PAD, 116)
        if state:
            resume = state != "on"
            self.pill("resume" if resume else "pause", (SCREEN_W - 14 - 122, 70, 122, 50),
                      "Resume" if resume else "Pause", WHITE if resume else None, self.font(20, 650))

    def draw_waiting(self):
        err = self.monitor.error
        if err and "password" in err:
            return self.draw_message(f"Pi-hole: {err}", "On the Mac: bash mac/set-pihole-key.sh")
        self.draw_message("Asking the Pi-hole…", f"({err} - retrying)" if err else "")

    def draw_choices(self):
        """Pause for how long? Over the page, with blocking still showing."""
        self.screen.blit(rounded(SCREEN_W, SCREEN_H - 126, 0, (0, 0, 0), 165), (0, 126))
        r = self.card(24, 176, SCREEN_W - 48, 440, 28, 255, (52, 58, 70))
        self.line("Pause blocking for", self.font(28, 700), WHITE, r.centerx, r.y + 52, "mid")
        self.line("It comes back on by itself", self.font(17), SOFT, r.centerx, r.y + 80, "mid")
        bw, bh = 184, 116
        for i, secs in enumerate(self.pause_choices[:4]):
            b = self.card(r.x + 26 + (i % 2) * (bw + 12), r.y + 104 + (i // 2) * (bh + 12), bw, bh, 20, 30)
            n, unit = pause_label(secs).split(" ", 1)
            self.line(n, self.font(48, 700), GOLD, b.centerx, b.y + 62, "mid")
            self.line(unit, self.font(18), WHITE, b.centerx, b.y + 92, "mid")
            self.buttons[f"pause:{secs}"] = b
        self.pill("cancel", (r.x + 26, r.bottom - 76, r.w - 52, 52), "Cancel")

    # ── Page: Now ─────────────────────────────────────────────────────────────

    def draw_now(self, now):
        s = self.monitor.data("summary")
        if not s:
            return self.draw_waiting()
        q = s["queries"]

        # Today's numbers, with the share blocked as a ring
        y = BODY_Y
        self.card(CARD_X, y, CARD_W, 236)
        pct = (q.get("percent_blocked") or 0) / 100
        cx, cy = 134, y + 118
        self.put(ring(((round(pct, 4), BLOCKED), (round(1 - pct, 4), ALLOWED)), 98, 74, 2), cx, cy)
        self.line(f"{pct * 100:.1f}%", self.font(38, 700), WHITE, cx, cy + 6, "mid")
        self.line("blocked", self.font(17), SOFT, cx, cy + 32, "mid")
        # Behind a router the Pi-hole sees one device, so count the domains looked up instead
        third = (("Different domains", f"{q.get('unique_domains', 0):,}") if self.router()
                 else ("Devices", f"{s['clients']['active']:,}"))
        for i, (label, val) in enumerate((("Lookups in 24 hours", f"{q['total']:,}"), ("Blocked", f"{q['blocked']:,}"), third)):
            by = y + 42 + i * 70
            self.line(label, self.font(16), SOFT, 256, by)
            self.line(val, self.font(32, 700), WHITE, 255, by + 32)

        # The last 24 hours, allowed and blocked, in 10-minute bars
        y += 248
        self.card(CARD_X, y, CARD_W, 226)
        self.line("The last 24 hours", self.font(19, 650), WHITE, LEFT, y + 34)
        x = RIGHT
        for label, colour in (("blocked", BLOCKED), ("allowed", ALLOWED)):
            r = self.line(label, self.font(15), SOFT, x, y + 33, "right")
            self.put(disc(10, colour), r.x - 11, y + 28)
            x = r.x - 32
        bars = self.monitor.data("history") or []
        x0, w, bottom, tall = LEFT, RIGHT - LEFT, y + 192, 134
        if bars:
            top = max(a + b for _, a, b in bars) or 1
            for i, (t, allowed, blocked) in enumerate(bars):
                bx = round(x0 + i * w / len(bars))
                bw = max(1, round(x0 + (i + 1) * w / len(bars)) - bx - (len(bars) < 160))
                ha, hb = round(tall * allowed / top), round(tall * blocked / top)
                pygame.draw.rect(self.screen, ALLOWED, (bx, bottom - ha - hb, bw, ha))
                pygame.draw.rect(self.screen, BLOCKED, (bx, bottom - hb, bw, hb))
            t0, t1 = bars[0][0], bars[-1][0]
            for t, _, _ in bars:                             # a time label every 6 hours
                lt = datetime.fromtimestamp(t)
                if lt.minute < 10 and lt.hour % 6 == 0 and t1 > t0:
                    lx = x0 + w * (t - t0) / (t1 - t0)
                    if x0 + 20 < lx < RIGHT - 20:                    # whole labels only
                        self.line(f"{lt:%H}:00", self.font(14), SOFT, lx, bottom + 21, "mid")
        self.screen.blit(rounded(w, 1, 0, WHITE, 90), (x0, bottom))

        # The blocklist, and how busy the network is
        y += 238
        h = TABS_Y - 10 - y
        self.card(CARD_X, y, CARD_W, h)
        g = s.get("gravity", {})
        self.line(f"{g.get('domains_being_blocked', 0):,}", self.font(24, 700), WHITE, LEFT, y + 50)
        note = "domains on the list"
        if g.get("last_update"):
            note = f"domains, list {pd.ago(time.time() - g['last_update'])} old"
        self.line(note, self.font(15), SOFT, LEFT, y + 74)
        self.line(f"{q.get('frequency', 0):.1f}", self.font(24, 700), WHITE, 298, y + 50)
        self.line("lookups a second", self.font(15), SOFT, 298, y + 74)

    # ── Page: Top ─────────────────────────────────────────────────────────────

    def draw_top_lists(self, now):
        top = self.monitor.data("top")
        w = (CARD_W - 16) / len(LISTS)
        for i, (key, label) in enumerate(LISTS):
            self.pill(f"list:{key}", (round(CARD_X + i * (w + 8)), BODY_Y, round(w), 44), label,
                      WHITE if key == self.top_list else None, self.font(17, 650))
        if not top:
            return self.draw_waiting()
        rows = top.get(self.top_list) or []
        if not rows:
            return self.draw_message("Nothing yet")
        y = BODY_Y + 56
        router = self.router() if self.top_list == "clients" else None
        if router:
            self.card(CARD_X, y, CARD_W, 92)
            for j, s in enumerate(("Every device's lookups come through the router",
                                   f"({router}), so the Pi-hole can't tell them apart.")):
                self.line(s, self.font(17), SOFT, LEFT, y + 38 + j * 26)
            y += 104
        rows = rows[:min(pd.TOP_ROWS, (TABS_Y - 14 - y) // 52)]
        most = max(r["count"] for r in rows) or 1
        colour = {"blocked": BLOCKED, "allowed": ALLOWED}.get(self.top_list, CACHED)
        step = min(60, (TABS_Y - 24 - y) // len(rows))
        self.card(CARD_X, y, CARD_W, step * len(rows) + 10)
        for i, row in enumerate(rows):
            by = y + 10 + i * step
            name = pd.client_name(row) if self.top_list == "clients" else row["domain"]
            r = self.line(f"{row['count']:,}", self.font(18, 700), WHITE, RIGHT, by + 22, "right")
            self.line(truncate(name, self.font(18), r.x - LEFT - 14), self.font(18), WHITE, LEFT, by + 22)
            self.screen.blit(rounded(RIGHT - LEFT, 6, 3, WHITE, 36), (LEFT, by + 33))
            self.screen.blit(rounded(max(8, round((RIGHT - LEFT) * row["count"] / most)), 6, 3, colour), (LEFT, by + 33))

    # ── Page: Live ────────────────────────────────────────────────────────────

    def draw_live(self, now):
        qs = self.monitor.data("queries")
        if qs is None:
            return self.draw_waiting()
        step = 46
        rows = qs[:min(pd.LIVE_ROWS, (TABS_Y - 20 - BODY_Y) // step)]
        self.card(CARD_X, BODY_Y, CARD_W, step * len(rows) + 12)
        for i, q in enumerate(rows):
            cy = BODY_Y + 6 + i * step + step // 2
            if i:
                self.screen.blit(rounded(RIGHT - LEFT, 1, 0, WHITE, 32), (LEFT, cy - step // 2))
            kind = pd.kind(q.get("status"))
            self.put(disc(16, KIND_COLOURS[kind]), LEFT + 8, cy)
            if kind == "blocked":
                self.put(icon("cross", 8, INK), LEFT + 8, cy)
            who = truncate(pd.client_name(q.get("client")), self.font(14), 120)
            a = self.line(f"{datetime.fromtimestamp(q['time']):%H:%M:%S}", self.font(14), FAINT, RIGHT, cy - 4, "right")
            b = self.line(who, self.font(14), SOFT, RIGHT, cy + 14, "right")
            self.line(truncate(q.get("domain") or "?", self.font(17), min(a.x, b.x) - LEFT - 38), self.font(17),
                      BLOCKED if kind == "blocked" else WHITE, LEFT + 26, cy + 6)

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        self.screen.blit(backdrop(SKIES.get(self.blocking()[0], SKIES[None])), (0, 0))
        self.draw_top(now)
        self.draw_blocking()
        {"Now": self.draw_now, "Top": self.draw_top_lists, "Live": self.draw_live}[self.page](now)
        self.draw_tabs()
        if self.choosing:
            self.buttons = {k: v for k, v in self.buttons.items() if k in ("sleep", "home")}
            self.draw_choices()

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def swiped(self, step):
        self.choosing = False
        self.turn_page(step)

    def tapped(self, hit, pos):
        if hit == "pause":
            self.choosing, self.buttons = True, {}       # nothing underneath to tap, even before the redraw
        elif hit and hit.startswith("pause:"):
            self.choosing = False
            self.monitor.pause(int(hit[6:]))
        elif hit == "resume":
            self.monitor.resume()
        elif hit == "cancel" or self.choosing:           # a tap outside the choices closes them
            self.choosing = False
        elif hit and hit.startswith("list:"):
            self.top_list = hit[5:]

    def tick(self):
        super().tick()
        if self.idle() > CYCLE_IDLE:
            self.choosing = False
        self.monitor.live = self.page == "Live" and not self.sleeping

    def state(self, now):
        """While paused the countdown ticks every second; otherwise the minute will do."""
        state, left = self.blocking()
        return (self.top_list, self.choosing, int(left) if state == "paused" else None, self.monitor.version,
                self.monitor.error, state)


if __name__ == "__main__":
    cfg = pd.load_config()
    mon = pd.Monitor(pd.Api(cfg["url"])).start()
    # systemd stops apps with SIGTERM: exit through `finally` so the Pi-hole session is freed
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    try:
        PiholeDisplay(cfg, mon).run()
    finally:
        mon.stop()
