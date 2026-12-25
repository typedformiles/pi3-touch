#!/usr/bin/env python3
"""
Moode Remote Display
A fullscreen pygame app for Pi 3B + HyperPixel 4.0 (480x800 portrait), driving Moode through
its web app's API on moode.lan:5005 (moode_api.py) - likes, Bliss and all.

Now is the album cover, edge to edge, on a panel coloured from it. A tap brings up the controls
for a few seconds. Up next (what's coming) and For you (one-tap moods, mixes, decades and
genres) have tabs along the bottom, and take their colours from the cover too.
"""

import os
import queue
import random
import sys
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import moode_api  # noqa: E402

# Use KMS/DRM driver on headless Pi (set before pygame.display.init)
if "DISPLAY" not in os.environ and "WAYLAND_DISPLAY" not in os.environ:
    os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
    # HyperPixel may appear as card0 or card1 — adjust if needed
    os.environ.setdefault("SDL_KMSDRM_DEVICE_INDEX", "0")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402
import pgscreen  # noqa: E402
import switcher  # noqa: E402
from moode_look import COVER, Look, load_cover, palette, top_fade  # noqa: E402
from pglook import Font, disc, icon, to_surface, truncate, wrap  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
SCREEN_W, SCREEN_H = 480, 800
FPS = 20                    # touch polling rate; the screen is only redrawn when something changes
POLL_INTERVAL = 1.0         # seconds between status polls
RETRY_INTERVAL = 5          # seconds between attempts while moode.lan:5005 can't be reached
LISTS_EVERY = 30 * 60       # likes / moods / decades / genres refresh
DIM_AFTER = 300             # seconds of inactivity before dimming (5 min)
DIM_BRIGHTNESS = 120        # 0-255 (higher = brighter when dimmed)
TOAST_FOR = 2.5             # seconds a message stays up
CONTROLS_FOR = 6            # seconds the controls stay up on Now after the last touch
HOME_REQUEST = "/run/pi3-touch/request-home"   # Pi3 Touch launcher picks this up
TABS = ["Now", "Next", "4U"]
TAB_NAMES = {"Next": "Up next", "4U": "For you"}

DANGER = (200, 50, 50)      # everything else is coloured from the cover: moode_look.Look

# ── Layout constants (portrait 480x800) ───────────────────────────────────────
PAD         = 16
EDGE        = 26                # Now: a wider margin
HEAD_H      = 56
TABS_Y      = 736
CONTROLS_Y  = 638               # Now: middle of the play button
ROW_H       = 76                # Up Next: one queue row
LIST_TOP    = HEAD_H + 52


def seconds_to_mmss(s):
    try:
        s = int(float(s))
        return f"{s // 60}:{s % 60:02d}"
    except Exception:
        return "0:00"


def per_page():
    """Up Next rows per page, below the current song's row."""
    return (TABS_Y - 8 - LIST_TOP - ROW_H) // ROW_H


class MoodeDisplay:
    def __init__(self, api=None, screen=None, start_threads=True):
        if screen is None:
            self.display = pgscreen.Display(SCREEN_W, SCREEN_H, "Moode Display")
            screen = self.display.surface
        else:
            self.display = None
            pygame.font.init()
        self.screen = screen
        self.clock = pygame.time.Clock()
        self.api = api or moode_api.Api()

        # Fonts
        self.font_titles  = [Font(px, 750) for px in (48, 44, 40)]     # Now: the biggest that fits
        self.font_artist  = Font(27, 600)
        self.font_album   = Font(20, 450)
        self.font_foot    = Font(17, 500)
        self.font_title2  = Font(28, 750)       # Now with the controls up
        self.font_sub2    = Font(19, 500)
        self.font_button  = Font(17, 650)
        self.font_time    = Font(17, 550)
        self.font_clock   = Font(24, 700)
        self.font_sub     = Font(21, 500)
        self.font_head    = Font(25, 750)
        self.font_row     = Font(20, 650)
        self.font_rowsub  = Font(16, 450)
        self.font_tile    = Font(19, 650)
        self.font_small   = Font(15, 500)
        self.font_note    = Font(150, 400)
        self.font_tab     = Font(20, 500)
        self.font_tab_on  = Font(20, 700)

        # What the API says (written by the background threads, under self.lock)
        self.lock = threading.Lock()
        self.connected = False
        self.status = {}
        self.queue = []
        self.queue_version = None
        self.liked = set()
        self.lists = {"moods": [], "decades": [], "genres": []}
        self.lists_at = 0
        self.art_surface = None
        self.art_file = None
        self.art_n = 0              # goes up with each new cover
        self.look = Look()          # the colours, from the cover

        # Screen state
        self.tab = TABS[0]
        self.next_offset = 0        # Up Next: first row shown after the current song
        self.sheet = None           # open action sheet: {"title", "sub", "actions": [(mark, label, fn)]}
        self.controls_until = 0.0   # Now: the controls show until then
        self.confirm_clear = 0.0    # Up Next: when "Clear" was tapped (tap again to confirm)
        self.toast = ("", 0.0)      # (message, shown until)
        self.last_touch = time.time()
        self.dimmed = False
        self.sleeping = False
        self.down = None            # where the current touch started
        self.buttons = {}
        self._drawn = None          # drawn_state() of the frame on screen
        self._prev_song = None
        self._prev_state = None

        self.jobs = queue.Queue()   # actions, run one at a time off the UI thread
        if start_threads:
            for target in (self._poll_loop, self._job_loop):
                threading.Thread(target=target, daemon=True).start()

    # ── Background: polling, art, actions ─────────────────────────────────────

    def _poll_loop(self):
        while True:
            try:
                self.poll_once()
                time.sleep(POLL_INTERVAL)
            except Exception as e:
                with self.lock:
                    was, self.connected = self.connected, False
                if was:
                    print(f"[api] lost {self.api.base}: {e}", flush=True)
                time.sleep(RETRY_INTERVAL)

    def poll_once(self):
        if time.time() - self.lists_at > LISTS_EVERY:
            self._load_lists()
        st = self.api.status()
        with self.lock:
            self.status, self.connected = st, True
        if st.get("version") != self.queue_version:
            q = self.api.queue()
            with self.lock:
                self.queue, self.queue_version = q, st.get("version")
        song = st.get("song") or {}
        if song.get("file") != self.art_file:
            self._fetch_art(song.get("file"))

    def _load_lists(self):
        if self.api.profile is None:            # likes and mixes are the first listener's
            self.api.profile = next((p["id"] for p in self.api.profiles()), None)
        lists = {"moods": self.api.moods(), "decades": self.api.decades(), "genres": self.api.genres()}
        with self.lock:
            self.lists = lists
        self._load_likes()
        self.lists_at = time.time()

    def _load_likes(self):
        likes = set(self.api.likes()) if self.api.profile is not None else set()
        with self.lock:
            self.liked = likes

    def _fetch_art(self, file):
        self.art_file = file
        surf, look = None, Look()
        if file:
            try:
                cover = load_cover(self.api.art(file))
                surf, look = to_surface(cover), Look(*palette(cover))
            except Exception as e:
                print(f"[art] no art for {file}: {e}", flush=True)
        with self.lock:
            self.art_surface, self.look = surf, look
            self.art_n += 1

    def do(self, fn, done=None):
        """Run an API action in the background; done(result) gives the message to show (or None)."""
        self.jobs.put((fn, done))

    def _job_loop(self):
        while True:
            self.run_job(*self.jobs.get())

    def run_job(self, fn, done):
        try:
            result = fn()
            msg = done(result) if done else None
        except Exception as e:
            print(f"[api] action failed: {e}", flush=True)
            msg = "Couldn't reach Moode"
        if msg:
            self.say(msg)

    def say(self, msg):
        self.toast = (msg, time.time() + TOAST_FOR)

    # ── Drawing helpers ───────────────────────────────────────────────────────

    def text(self, s, font, colour, pos, anchor="topleft"):
        surf = font.render(s, True, colour)
        rect = surf.get_rect(**{anchor: pos})
        self.screen.blit(surf, rect)
        return rect

    def line(self, s, font, colour, x, baseline, right=False):
        """Text sitting on a baseline, from x (or ending at x)."""
        return self.text(s, font, colour, (x, baseline - font.ascent(s)), "topright" if right else "topleft")

    def icon(self, name, size, colour, centre):
        surf = icon(name, size, colour)
        self.screen.blit(surf, surf.get_rect(center=centre))

    def rrect(self, colour, rect, radius=12, width=0):
        pygame.draw.rect(self.screen, colour, rect, width=width, border_radius=radius)

    # ── Chrome: status bar, tabs, messages ────────────────────────────────────

    def _draw_top(self, colour):
        """The clock, sleep and Home, along the top of every screen but Now at rest."""
        self.line(time.strftime("%H:%M"), self.font_clock, colour, EDGE, 44)
        x = SCREEN_W - EDGE - 12
        if os.path.isdir(os.path.dirname(HOME_REQUEST)):     # only when the launcher is installed
            self.icon("home", 28, colour, (x, 35))
            self.buttons["home"] = pygame.Rect(x - 27, 0, 54, HEAD_H + 2)
            x -= 54
        self.icon("moon", 26, colour, (x, 35))
        self.buttons["sleep"] = pygame.Rect(x - 27, 0, 54, HEAD_H + 2)

    def _draw_tabs(self):
        look = self.look
        pygame.draw.rect(self.screen, look.card, (0, TABS_Y, SCREEN_W, SCREEN_H - TABS_Y))
        w = SCREEN_W / len(TABS)
        for i, t in enumerate(TABS):
            r = pygame.Rect(round(i * w), TABS_Y, round(w), SCREEN_H - TABS_Y)
            on = t == self.tab
            if on:
                pygame.draw.rect(self.screen, look.accent, (r.x + 20, TABS_Y, r.w - 40, 4), border_radius=2)
            self.text(TAB_NAMES.get(t, t), self.font_tab_on if on else self.font_tab,
                      look.ink if on else look.dim, r.center, "center")
            self.buttons[f"tab:{t}"] = r

    def _draw_no_connection(self):
        cy = (HEAD_H + TABS_Y) // 2
        self.text(f"Connecting to {self.api.base.split('//')[-1]}…", self.font_sub, self.look.ink, (SCREEN_W // 2, cy), "center")
        self.text("the Moode web app", self.font_time, self.look.dim, (SCREEN_W // 2, cy + 34), "center")

    def _draw_toast(self):
        msg, until = self.toast
        if msg and time.time() < until:
            surf = self.font_time.render(msg, True, self.look.panel)
            y = COVER - 38 if self.now_playing() else TABS_Y - 30      # on Now, clear of the controls
            r = surf.get_rect(center=(SCREEN_W // 2, y)).inflate(36, 18)
            self.rrect(self.look.ink, r, radius=r.h // 2)
            self.screen.blit(surf, surf.get_rect(center=r.center))

    # ── Now ───────────────────────────────────────────────────────────────────

    def now_playing(self):
        """Is the full-screen Now up? (Not while offline or with nothing playing.)"""
        return self.tab == "Now" and self.connected and bool(self.status.get("song"))

    def controls_up(self):
        return time.time() < self.controls_until

    def _draw_idle(self):
        cy = (HEAD_H + TABS_Y) // 2
        self.text("Nothing playing", self.font_head, self.look.ink, (SCREEN_W // 2, cy), "center")
        self.text("Pick something in For you", self.font_time, self.look.dim, (SCREEN_W // 2, cy + 36), "center")

    def _draw_now(self):
        st, song, look = self.status, self.status["song"], self.look
        if self.art_surface:
            self.screen.blit(self.art_surface, (0, 0))
        else:
            pygame.draw.rect(self.screen, look.card, (0, 0, SCREEN_W, COVER))
            self.text("♪", self.font_note, look.accent, (SCREEN_W // 2, COVER // 2), "center")
        title = song.get("title") or (song.get("file") or "Unknown").split("/")[-1]
        artist = song.get("artist") or song.get("albumartist") or ""
        elapsed, duration = float(st.get("elapsed") or 0), float(st.get("duration") or 0)
        ratio = min(elapsed / duration, 1.0) if duration else 0
        if self.controls_up():
            self._draw_controls(title, artist, elapsed, duration, ratio)
            return

        w = SCREEN_W - 2 * EDGE
        font = next((f for f in self.font_titles if f.size(title)[0] <= w), self.font_titles[-1])
        y = COVER + 60
        for part in wrap(title, font, w, 2):
            self.line(part, font, look.ink, EDGE, y)
            y += 46
        y -= 6
        self.line(truncate(artist, self.font_artist, w), self.font_artist, look.ink, EDGE, y)
        album, year = (song.get("album") or "").strip(), str(song.get("date") or "")[:4]
        year = f" · {year}" if album and year else year
        album = truncate(album, self.font_album, w - self.font_album.size(year)[0]) + year
        self.line(album, self.font_album, look.dim, EDGE, y + 31)

        self._draw_progress(738, 4, ratio)
        self.line(truncate(self.whats_next(), self.font_foot, 340), self.font_foot, look.dim, EDGE, 772)
        self.line(time.strftime("%H:%M"), self.font_foot, look.dim, SCREEN_W - EDGE, 772, right=True)

    def whats_next(self):
        st = self.status
        if st.get("state") != "play":
            return "Paused"
        if st.get("random"):
            return "Shuffle on"                 # Moode doesn't say which song it will pick
        if st.get("repeat") and st.get("single"):
            return "Repeating this song"
        rest = self.upcoming()[1]
        following = rest[0] if rest else self.queue[0] if self.queue and st.get("repeat") else {}
        name = following.get("artist") or following.get("title")
        return f"Next  {name}" if name else ""

    def _draw_progress(self, y, h, ratio, knob=0):
        w = SCREEN_W - 2 * EDGE
        self.rrect(self.look.faint, (EDGE, y, w, h), radius=h // 2)
        if ratio > 0:
            self.rrect(self.look.accent, (EDGE, y, max(h, round(w * ratio)), h), radius=h // 2)
        if knob:
            surf = disc(knob * 2, self.look.accent)
            self.screen.blit(surf, surf.get_rect(center=(EDGE + round(w * ratio), y + h // 2)))

    def _draw_controls(self, title, artist, elapsed, duration, ratio):
        st, song, look = self.status, self.status["song"], self.look
        self.screen.blit(top_fade(), (0, 0))
        self._draw_top((255, 255, 255))
        w = SCREEN_W - 2 * EDGE
        self.line(truncate(title, self.font_title2, w), self.font_title2, look.ink, EDGE, COVER + 38)
        sub = " · ".join(filter(None, [artist, song.get("album")]))
        self.line(truncate(sub, self.font_sub2, w), self.font_sub2, look.dim, EDGE, COVER + 66)
        self._draw_progress(566, 5, ratio, knob=9)
        self.line(seconds_to_mmss(elapsed), self.font_time, look.dim, EDGE, 597)
        self.line(seconds_to_mmss(duration), self.font_time, look.dim, SCREEN_W - EDGE, 597, right=True)

        # Like, previous, play, next, kitchen
        cx, cy = SCREEN_W // 2, CONTROLS_Y
        surf = disc(78, look.ink)
        self.screen.blit(surf, surf.get_rect(center=(cx, cy)))
        self.icon("pause" if st.get("state") == "play" else "play", 32, look.panel, (cx, cy))
        self.icon("prev", 34, look.ink, (cx - 116, cy))
        self.icon("next", 34, look.ink, (cx + 116, cy))
        liked = song.get("file") in self.liked
        self.icon("heart" if liked else "heart-off", 36, look.accent if liked else look.ink, (EDGE + 16, cy))
        hits = [("like", 0, 84), ("prev", 84, 190), ("play", 190, 290), ("next", 290, 396)]
        kitchen = st.get("kitchen")                          # None: Moode has no kitchen speaker
        if kitchen:
            on = kitchen.get("on")
            colour = look.ink if not on else look.accent if kitchen.get("connected") else look.dim
            self.icon("speaker" if on else "speaker-off", 38, colour, (SCREEN_W - EDGE - 16, cy))
            hits.append(("kitchen", 396, SCREEN_W))
        for name, x0, x1 in hits:
            self.buttons[name] = pygame.Rect(x0, cy - 42, x1 - x0, 84)

        gap = 8
        bw = (w + 12 - gap * 3) / 4
        for i, (name, label, on) in enumerate((("tab:Next", "Up next", False), ("tab:4U", "For you", False),
                                               ("bliss", "Bliss", False),
                                               ("station", "Keep going", bool(st.get("station"))))):
            r = pygame.Rect(round(EDGE - 6 + i * (bw + gap)), 706, round(bw), 62)
            self.rrect(look.ink if on else look.card_hi, r, radius=14)
            self.text(label, self.font_button, look.panel if on else look.ink, r.center, "center")
            self.buttons[name] = r

    def switch_kitchen(self):
        on = not (self.status.get("kitchen") or {}).get("on")

        def done(r):
            self.status["kitchen"] = r                       # show it before the next poll
            if not r.get("on"):
                return "Kitchen off"
            return "Kitchen on" if r.get("connected") else "Kitchen on, but its Pi isn't connected"
        self.do(lambda: self.api.kitchen(on), done)

    def switch_station(self):
        on = not self.status.get("station")

        def done(r):
            self.status["station"] = bool(r.get("on"))
            return "Similar songs will keep coming" if r.get("on") else "Stops at the end of the queue"
        self.do(lambda: self.api.station(on), done)

    def bliss_sheet(self):
        st = self.status
        song = st.get("song") or {}

        def bliss(action, ok_msg):
            return lambda: self.do(lambda: self.api.bliss(action),
                                   lambda r: (ok_msg.format(n=r.get("added") or 20)) if r.get("ok") else "Bliss couldn't do that")
        acts = []
        if song:
            acts += [("✦", "Start a station from this", bliss("station", "Station on")),
                     ("+", "Add 20 similar to the queue", bliss("append", "Added {n} similar")),
                     ("▶", "Play a mix now", bliss("playnow", "Fresh mix playing")),
                     ("◉", "More albums like this", bliss("album", "Queued similar albums"))]
        self.sheet = {"title": "Bliss", "sub": song.get("title", "Nothing playing"), "actions": acts}

    # ── Up Next ───────────────────────────────────────────────────────────────

    def upcoming(self):
        """(current track or None, the tracks after it) from the queue."""
        cur_id = str(self.status.get("songid") or "")
        i = next((n for n, t in enumerate(self.queue) if str(t.get("id")) == cur_id), None)
        if i is None:
            return None, self.queue
        return self.queue[i], self.queue[i + 1:]

    def _draw_next(self):
        look = self.look
        cur, rest = self.upcoming()
        n = per_page()
        self.next_offset = max(0, min(self.next_offset, max(0, len(rest) - 1) // n * n))
        hr = self.text("Up next", self.font_head, look.ink, (PAD, HEAD_H + 10))
        self.text(f"{len(rest)} track{'' if len(rest) == 1 else 's'}", self.font_time, look.dim, (hr.right + 10, HEAD_H + 15))

        # Clear (tap twice), page up / down
        confirming = time.time() - self.confirm_clear < 4
        r = pygame.Rect(SCREEN_W - PAD - 88, HEAD_H + 4, 88, 36)
        if rest:
            self.rrect(DANGER if confirming else look.card, r, radius=18)
            self.text("Sure?" if confirming else "Clear", self.font_time, (255, 255, 255) if confirming else look.ink, r.center, "center")
            self.buttons["clear"] = r
        for name, x, ok, up in (("page-up", r.x - 96, self.next_offset > 0, True),
                                ("page-down", r.x - 48, self.next_offset + n < len(rest), False)):
            pr = pygame.Rect(x, HEAD_H + 4, 40, 36)
            if ok:
                self.rrect(look.card, pr, radius=18)
                cx, cy, s = pr.centerx, pr.centery, 7
                pts = [(cx - s, cy + 3), (cx + s, cy + 3), (cx, cy - 5)] if up else [(cx - s, cy - 3), (cx + s, cy - 3), (cx, cy + 5)]
                pygame.draw.polygon(self.screen, look.ink, pts)
                self.buttons[name] = pr

        rows = [("now", cur)] if cur and self.next_offset == 0 else []
        rows += [("next", t) for t in rest[self.next_offset:self.next_offset + n + (1 - len(rows))]]
        if not rows:
            self.text("Nothing queued", self.font_sub, look.dim, (SCREEN_W // 2, LIST_TOP + 120), "center")
            self.text("Start something in For you", self.font_time, look.dim, (SCREEN_W // 2, LIST_TOP + 154), "center")
        y = LIST_TOP
        for kind, t in rows:
            r = pygame.Rect(PAD - 6, y, SCREEN_W - 2 * PAD + 12, ROW_H - 6)
            self.rrect(look.card_hi if kind == "now" else look.card, r, radius=12)
            if kind == "now":
                pygame.draw.rect(self.screen, look.accent, (r.x, r.y + 10, 4, r.h - 20), border_radius=2)
            x = r.x + 16
            dur = seconds_to_mmss(t.get("duration") or 0)
            dw = self.font_time.size(dur)[0]
            self.text(truncate(t.get("title") or "", self.font_row, r.right - x - dw - 22), self.font_row, look.ink, (x, r.y + 12))
            sub = " · ".join(filter(None, [t.get("artist"), t.get("album")]))
            if kind == "now":
                sub = "Now playing · " + sub
            self.text(truncate(sub, self.font_rowsub, r.right - x - 40), self.font_rowsub,
                      look.ink if kind == "now" else look.dim, (x, r.y + 42))
            self.text(dur, self.font_time, look.dim, (r.right - 14, r.y + 14), "topright")
            if (t.get("by") or {}).get("auto"):                # a Bliss pick
                self.text("✦", self.font_time, look.ink, (r.right - 14, r.y + 39), "topright")
            self.buttons[f"track:{t.get('id')}"] = r
            y += ROW_H

    def track_sheet(self, t):
        file, tid = t.get("file"), t.get("id")
        playing = str(tid) == str(self.status.get("songid"))
        liked = file in self.liked
        acts = [] if playing else [("▶", "Play now", lambda: self.do(lambda: self.api.control("playid", id=tid)))]
        if not playing:
            to = int((self.status.get("song") or {}).get("pos") or 0) + 1
            acts.append(("⇥", "Play next", lambda: self.do(lambda: self.api.queue_op("move", id=tid, to=to),
                                                          lambda r: "Playing next")))
        acts += [("♥" if liked else "♡", "Unlike" if liked else "Like", lambda: self.toggle_like(file)),
                 ("✦", "More like this", lambda: self.do(lambda: self.api.bliss("append", file=file),
                                                        lambda r: f"Added {r.get('added') or 20} similar" if r.get("ok") else "Couldn't build that mix"))]
        if not playing:
            acts.append(("✕", "Remove from the queue", lambda: self.do(lambda: self.api.queue_op("remove", id=tid),
                                                                      lambda r: "Removed")))
        self.sheet = {"title": t.get("title") or "", "sub": t.get("artist") or "", "actions": acts}

    # ── 4U ────────────────────────────────────────────────────────────────────

    def _draw_4u(self):
        look = self.look
        y = HEAD_H + 8
        self.text("For you", self.font_head, look.ink, (PAD, y))
        y += 38

        def section(title, tiles, cols, h):
            nonlocal y
            if not tiles:
                return
            self.text(title, self.font_small, look.dim, (PAD, y))
            y += 22
            gap = 10
            w = (SCREEN_W - 2 * PAD - gap * (cols - 1)) / cols
            for i, (key, label, sub, colour) in enumerate(tiles):
                row, col = divmod(i, cols)
                r = pygame.Rect(round(PAD + col * (w + gap)), y + row * (h + gap), round(w), h)
                self.rrect(colour or look.card, r, radius=12)
                if sub:
                    self.text(truncate(label, self.font_tile, r.w - 20), self.font_tile, look.ink, (r.x + 12, r.y + 10))
                    self.text(truncate(sub, self.font_small, r.w - 20), self.font_small, look.dim, (r.x + 12, r.bottom - 24))
                else:
                    self.text(truncate(label, self.font_tile, r.w - 14), self.font_tile, look.ink, r.center, "center")
                self.buttons[key] = r
            rows = -(-len(tiles) // cols)
            y += rows * h + (rows - 1) * gap + 16

        section("What's the mood?", [(f"mood:{m}", m, "", look.card_hi) for m in self.lists["moods"]], 3, 62)
        picks = []
        if self.liked:
            picks = [("q:likes", "Shuffle my Likes", f"{len(self.liked)} songs", look.card_hi),
                     ("q:likemix", "Mix from my Likes", "a Bliss mix", look.card_hi)]
        picks += [("q:randomalbum", "Random album", "start to finish", None),
                  ("q:randomsong", "Random song", "one to discover", None)]
        section("Quick picks", picks, 2, 64)
        section("By era", [(f"decade:{d['decade']}", d["decade"], "", None) for d in self.lists["decades"]], 3, 44)
        top = sorted(self.lists["genres"], key=lambda g: -g.get("count", 0))[:6]
        section("By genre", [(f"genre:{g['genre']}", g["genre"], "", None) for g in top], 3, 44)

    def quickplay(self, kind, value, label):
        self.say(f"Shuffling {label}…")
        self.tab = "Now"
        self.do(lambda: self.api.quickplay(kind, value),
                lambda r: f"Playing {label} · {r.get('count')} tracks" if r.get("ok") else "Nothing found")

    def like_mix(self):
        if not self.liked:
            return
        seed = random.choice(sorted(self.liked))
        self.tab = "Now"
        self.say("Building a mix from your Likes…")
        self.do(lambda: self.api.bliss("playnow", file=seed),
                lambda r: "Fresh mix from your Likes" if r.get("ok") else "Couldn't build that mix")

    def toggle_like(self, file):
        if not file or self.api.profile is None:
            return
        on = file not in self.liked
        with self.lock:                                      # show it straight away
            (self.liked.add if on else self.liked.discard)(file)
        self.say("♥ Added to Likes" if on else "Removed from Likes")
        self.do(lambda: self.api.like(file, on))

    # ── Overlay: action sheet ─────────────────────────────────────────────────

    def _shade(self, alpha):
        self.screen.fill((255 - alpha,) * 3, special_flags=pygame.BLEND_MULT)

    def sheet_rect(self):
        h = 84 + len(self.sheet["actions"]) * 62 + 12
        return pygame.Rect(8, SCREEN_H - h - 8, SCREEN_W - 16, h)

    def _draw_sheet(self):
        look = self.look
        self._shade(170)
        acts = self.sheet["actions"]
        r = self.sheet_rect()
        self.rrect(look.panel, r, radius=20)
        self.text(truncate(self.sheet["title"], self.font_head, r.w - 36), self.font_head, look.ink, (r.x + 18, r.y + 18))
        self.text(truncate(self.sheet["sub"], self.font_time, r.w - 36), self.font_time, look.dim, (r.x + 18, r.y + 50))
        self.buttons = {}
        y = r.y + 84
        for i, (mark, label, _) in enumerate(acts):
            row = pygame.Rect(r.x + 10, y, r.w - 20, 56)
            self.rrect(look.card_hi, row, radius=12)
            self.text(mark, self.font_tile, look.ink, (row.x + 30, row.centery), "center")
            self.text(truncate(label, self.font_sub, row.w - 70), self.font_sub, look.ink,
                      (row.x + 58, row.centery), "midleft")
            self.buttons[f"act:{i}"] = row
            y += 62

    # ── Dimming ───────────────────────────────────────────────────────────────

    def _update_dim(self):
        self.dimmed = time.time() - self.last_touch > DIM_AFTER

    def _apply_dim(self):
        if self.sleeping or self.dimmed:                     # darken in place (no alpha layer)
            level = 10 if self.sleeping else DIM_BRIGHTNESS
            self.screen.fill((level, level, level), special_flags=pygame.BLEND_MULT)

    # ── Touch handling ────────────────────────────────────────────────────────

    def touch_down(self, pos):
        self.down = pos
        if self.controls_up():                               # don't let them go from under a finger
            self.controls_until = time.time() + CONTROLS_FOR

    def touch_up(self, pos):
        """A touch ended: a sideways swipe changes tab, anything else is a tap where it started."""
        start, self.down = self.down or pos, None
        dx, dy = pos[0] - start[0], pos[1] - start[1]
        if abs(dx) > 80 and abs(dx) > abs(dy) and not (self.sleeping or self.dimmed or self.sheet):
            self.last_touch = time.time()
            self.tab = TABS[(TABS.index(self.tab) + (-1 if dx > 0 else 1)) % len(TABS)]
        else:
            self._handle_touch(start)

    def _handle_touch(self, pos):
        self.last_touch = time.time()
        if self.sleeping:
            self.sleeping = False
            return  # First touch just wakes from sleep
        if self.dimmed:
            self.dimmed = False
            self.controls_until = time.time() + CONTROLS_FOR
            return  # First touch just wakes from dim

        hit = next((n for n, r in self.buttons.items() if r.collidepoint(pos)), None)
        if self.sheet:
            if hit and hit.startswith("act:"):
                fn = self.sheet["actions"][int(hit[4:])][2]
                self.sheet = None
                fn()
            elif not self.sheet_rect().collidepoint(pos):
                self.sheet = None                            # tap outside closes it
            return
        st = self.status
        if self.now_playing():
            # Any touch brings the controls up or keeps them up; one on the cover puts them away
            away = self.controls_up() and not hit
            self.controls_until = 0.0 if away else time.time() + CONTROLS_FOR
        if hit == "sleep":
            self.sleeping = True
        elif hit == "home":
            try:
                open(HOME_REQUEST, "w").close()
            except OSError as e:
                print(f"[home] can't request menu: {e}", flush=True)
        elif hit and hit.startswith("tab:"):
            self.tab = hit[4:]
            self.controls_until = 0.0
        elif hit in ("play", "prev", "next"):
            cmd = {"play": "toggle"}.get(hit, hit)
            self.do(lambda: self.api.control(cmd))
        elif hit == "like":
            self.toggle_like((st.get("song") or {}).get("file"))
        elif hit == "bliss":
            self.bliss_sheet()
        elif hit == "station":
            self.switch_station()
        elif hit == "kitchen":
            self.switch_kitchen()
        elif hit == "clear":
            if time.time() - self.confirm_clear < 4:
                self.confirm_clear = 0
                self.do(lambda: self.api.queue_op("clearupnext"), lambda r: "Cleared up next")
            else:
                self.confirm_clear = time.time()
        elif hit in ("page-up", "page-down"):
            self.next_offset += per_page() if hit == "page-down" else -per_page()
        elif hit and hit.startswith("track:"):
            t = next((t for t in self.queue if str(t.get("id")) == hit[6:]), None)
            if t:
                self.track_sheet(t)
        elif hit and hit.startswith("mood:"):
            self.quickplay("mood", hit[5:], hit[5:])
        elif hit and hit.startswith("decade:"):
            self.quickplay("decade", hit[7:], hit[7:])
        elif hit and hit.startswith("genre:"):
            self.quickplay("genre", [hit[6:]], hit[6:])
        elif hit == "q:likes":
            self.quickplay("likes", None, "your Likes")
        elif hit == "q:likemix":
            self.like_mix()
        elif hit == "q:randomalbum":
            self.quickplay("randomalbum", None, "a random album")
        elif hit == "q:randomsong":
            self.quickplay("randomsong", None, "a random song")

    # ── Frames ────────────────────────────────────────────────────────────────

    def drawn_state(self):
        """Everything on screen depends on; the frame is redrawn only when this changes."""
        st, song = self.status, self.status.get("song") or {}
        msg, until = self.toast
        return (self.tab, self.connected, song.get("file"), st.get("state"), int(float(st.get("elapsed") or 0)),
                st.get("random"), st.get("repeat"), st.get("single"), st.get("station"), str(st.get("kitchen")),
                self.queue_version, song.get("file") in self.liked, len(self.liked), self.art_n,
                tuple(map(len, self.lists.values())), self.next_offset, self.controls_up(),
                id(self.sheet), time.time() - self.confirm_clear < 4,
                msg if time.time() < until else "", self.dimmed, self.sleeping, time.strftime("%H:%M"))

    def draw(self):
        self.buttons = {}
        self.screen.fill(self.look.panel)
        if self.now_playing():
            self._draw_now()
        else:
            self._draw_top(self.look.ink)            # always - it holds the Home button
            if not self.connected:
                self._draw_no_connection()
            else:
                {"Now": self._draw_idle, "Next": self._draw_next, "4U": self._draw_4u}[self.tab]()
            self._draw_tabs()
        self._draw_toast()
        if self.sheet:
            self._draw_sheet()
        self._apply_dim()

    def frame(self):
        """Redraw only if something on screen would change. Returns True if it drew."""
        # Wake screen on track change or play/pause state change
        # (but not from manual sleep — user deliberately chose that)
        song, state = (self.status.get("song") or {}).get("file"), self.status.get("state")
        if (song, state) != (self._prev_song, self._prev_state):
            if self._prev_song is not None and not self.sleeping:
                self.last_touch = time.time()
            self._prev_song, self._prev_state = song, state
        self._update_dim()
        if state != "play":
            switcher.hand_over(time.time() - self.last_touch, self.sleeping)
        with self.lock:
            drawn = self.drawn_state()
            if drawn == self._drawn:
                return False
            self.draw()
        self._drawn = drawn
        return True

    # ── Main loop ─────────────────────────────────────────────────────────────

    def run(self):
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
                    pygame.quit()
                    return
                # SDL also turns touches into mouse events; take the finger ones only
                if event.type == pygame.FINGERDOWN:
                    self.touch_down(self.display.point(event))
                elif event.type == pygame.FINGERUP:
                    self.touch_up(self.display.point(event))
                elif event.type == pygame.MOUSEBUTTONDOWN and not getattr(event, "touch", False):
                    self.touch_down(self.display.point(event))
                elif event.type == pygame.MOUSEBUTTONUP and not getattr(event, "touch", False):
                    self.touch_up(self.display.point(event))
            if self.frame():
                self.display.present()
            self.clock.tick(FPS)


if __name__ == "__main__":
    app = MoodeDisplay()
    app.run()
