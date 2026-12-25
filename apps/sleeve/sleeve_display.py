#!/usr/bin/env python3
"""
Sleeve Display
Guess the album from its cover, fullscreen on the HyperPixel 4.0 (480x800 portrait).

Ten covers from the Moode library, each starting as a few big blocks and slowly sharpening. Six
albums to choose from, picked to look alike or to be by the same artist. The sooner you get it
the more it's worth; a wrong guess costs points, and a second one ends it. The last few covers
are in black and white. Albums and covers come from sleeve_data.Store.
"""

import functools
import os
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import sleeve_data as sd  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, PAD, SCREEN_W  # noqa: E402
from pglook import WHITE, backdrop, contrast, mix, rounded, to_surface, truncate  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

# ── Look and layout (portrait 480x800) ────────────────────────────────────────
SOFT  = (228, 226, 236)
GOLD  = (255, 214, 110)
GREEN = (140, 236, 166)
RED   = (255, 140, 140)
NIGHT = (10, 10, 18)
PLUM  = ((92, 40, 84), (50, 24, 62), (20, 12, 32))      # behind the first and last screens
COVER_Y = 104
CHOICE_Y, CHOICE_W, CHOICE_H, GAP = 584, 222, 62, 8
SMALL = 82                  # the covers on the score screen


@functools.lru_cache(maxsize=2)
def corners(size, radius):
    m = Image.new("L", (size * 3, size * 3), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size * 3 - 1, size * 3 - 1), radius * 3, fill=255)
    return m.resize((size, size), Image.LANCZOS)


def picture(cover, size=sd.COVER, blocks=None, grey=False, radius=20):
    """A cover with rounded corners, in blocks if asked for."""
    im = cover
    if blocks:
        im = im.resize((blocks, blocks), Image.BOX)
        im = (im.convert("L").convert("RGB") if grey else im).resize((size, size), Image.NEAREST)
    elif im.size != (size, size):
        im = im.resize((size, size), Image.LANCZOS)
    im = im.copy()
    im.putalpha(corners(size, radius))
    return to_surface(im)


def wash(cover, grey=False):
    """The screen's background, from the cover's top and bottom colours, dark enough for white."""
    lo = cover.resize((3, 3), Image.BOX)
    lo = lo.convert("L").convert("RGB") if grey else lo
    top, bottom, t = lo.getpixel((1, 0)), lo.getpixel((1, 2)), .5
    while contrast(WHITE, mix(top, NIGHT, t)) < 7:
        t += .04
    return backdrop((mix(top, NIGHT, t), mix(bottom, NIGHT, max(t, .72)), mix(bottom, NIGHT, .88)))


class SleeveDisplay(pgapp.App):
    title = "Sleeve"
    soft = SOFT

    def __init__(self, store, config, screen=None, clock=time.monotonic):
        super().__init__(screen)
        self.store, self.clock = store, clock
        self.step_time = config["seconds_per_step"]
        self.questions = []         # the round; none: the first screen
        self.i = 0
        self.results = []           # {"points", "blocks", "right"} for each cover answered
        self.wrong = []             # the choices already tried, by number
        self.began = None           # when this cover appeared, once it has
        self.best = False           # this round was the best yet
        self.playing = ""           # what became of "Play it"
        self.shown = {}             # pictures made for this cover

    # ── The game ──────────────────────────────────────────────────────────────

    def begin(self):
        self.questions, self.i, self.results, self.best = self.store.new_round(), 0, [], False
        self.fresh()

    def fresh(self):
        self.wrong, self.began, self.playing, self.shown = [], None, "", {}

    @property
    def question(self):
        return self.questions[self.i] if self.i < len(self.questions) else None

    def answered(self):
        return len(self.results) > self.i

    def step(self):
        """How far this cover has sharpened: 0, then one more every few seconds."""
        return 0 if self.began is None else min(sd.STEPS - 1, int((self.clock() - self.began) / self.step_time))

    def total(self):
        return max(0, sum(r["points"] for r in self.results))

    def guess(self, k):
        q = self.question
        if self.began is None or self.answered() or k in self.wrong:
            return
        blocks = sd.level(self.i, len(self.questions))[0][self.step()]
        if q["choices"][k]["key"] == q["album"]["key"]:
            points = sd.STEPS - self.step() - sd.MISS * len(self.wrong)
            self.results.append({"points": points, "blocks": blocks, "right": True})
            return
        self.wrong.append(k)
        if len(self.wrong) >= sd.GUESSES:
            self.results.append({"points": -sd.MISS * len(self.wrong), "blocks": blocks, "right": False})

    def next(self):
        self.i += 1
        self.fresh()
        if not self.question:
            right = [r["blocks"] for r in self.results if r["right"]]
            self.best = self.store.finish(self.questions, self.total(), min(right, default=None))

    # ── The first screen ──────────────────────────────────────────────────────

    def draw_start(self, now):
        self.screen.blit(backdrop(PLUM), (0, 0))
        self.draw_top(now)
        self.line("Sleeve", self.font(64, 700), WHITE, PAD - 3, 150)
        self.line("Guess the album from its cover.", self.font(22, 600), SOFT, PAD, 190)
        rows = ("Covers start as a few big blocks", "The sooner you know, the more points",
                f"A wrong guess costs {sd.MISS}, and two end it", "The last few are in black and white")
        for k, s in enumerate(rows):
            self.card(CARD_X, 226 + k * 66, CARD_W, 58, 18, 26)
            for j in range(4):                      # a bullet of four blocks
                c = mix(GOLD, (220, 90, 130), ((j * 3 + k) % 4) / 3)
                pygame.draw.rect(self.screen, c, (34 + j % 2 * 12, 243 + k * 66 + j // 2 * 12, 12, 12))
            self.line(s, self.font(19, 600), WHITE, 74, 262 + k * 66)
        s = self.store.scores
        if s.get("games"):
            for x, n, label in ((130, s["best"], "Best score"), (350, s.get("quickest") or "–", "Fewest blocks")):
                self.line(str(n), self.font(54, 700), GOLD, x, 566, "mid")
                self.line(label, self.font(17), SOFT, x, 594, "mid")
        if self.store.enough():
            self.pill("begin", (CARD_X, 660, CARD_W, 84), "Start", GOLD, self.font(30, 700), radius=24)
        else:
            err, n = self.store.stamp()[0], len(self.store.ready())
            self.draw_message("Looking through your covers…", err or (f"{n} so far" if n else ""), 690)

    # ── A cover ───────────────────────────────────────────────────────────────

    def draw_question(self, now):
        q, n = self.question, len(self.questions)
        cover, done = self.store.cover(q["album"]["key"]), self.answered()
        if not cover:
            self.screen.blit(backdrop(PLUM), (0, 0))
            self.draw_top(now)
            return self.draw_message("Fetching the cover…")
        grids, grey = sd.level(self.i, n)
        step = self.step()
        if "wash" not in self.shown:                # in colour only once it's answered
            self.shown["wash"] = wash(cover, grey)
        key = "all" if done else step
        if key not in self.shown:
            self.shown = {"wash": wash(cover) if done else self.shown["wash"],
                          key: picture(cover, blocks=None if done else grids[step], grey=grey)}
        self.screen.blit(self.shown["wash"], (0, 0))
        self.draw_top(now)
        self.line(f"Cover {self.i + 1} of {n}", self.font(24, 700), WHITE, PAD, 88)
        self.line(f"{self.total()} points", self.font(20, 700), GOLD, SCREEN_W - PAD, 87, "right")
        self.screen.blit(self.shown[key], (CARD_X, COVER_Y))
        if done:
            self.draw_answer(q)
        else:
            self.draw_choices(q, step)

    def draw_choices(self, q, step):
        worth = sd.STEPS - step - sd.MISS * len(self.wrong)
        self.card(CARD_X, 566, CARD_W, 8, 4, 50)
        self.screen.blit(rounded(round(CARD_W * (sd.STEPS - step) / sd.STEPS), 8, 4, GOLD), (CARD_X, 566))
        self.card(362, 116, 92, 40, 20, 190, (0, 0, 0))
        self.text(f"{worth:+d}" if worth else "0", self.font(23, 700), GOLD, (408, 136), "center")
        for k, a in enumerate(q["choices"]):
            gone = k in self.wrong
            r = self.card(CARD_X + k % 2 * (CHOICE_W + GAP), CHOICE_Y + k // 2 * (CHOICE_H + GAP), CHOICE_W, CHOICE_H, 16,
                          16 if gone else 46)
            f, small = self.fit(a["title"], CHOICE_W - 26, (20, 18, 16), 700), self.font(15)
            ink = mix(SOFT, NIGHT, .45) if gone else WHITE
            self.line(truncate(a["title"], f, CHOICE_W - 26), f, ink, r.x + 13, r.y + 28)
            self.line(truncate(a["artist"], small, CHOICE_W - 26), small, ink if gone else SOFT, r.x + 13, r.y + 49)
            if gone:
                self.mark(False, r.right - 18, r.y + 18, 22, RED)
            else:
                self.buttons[f"guess:{k}"] = r

    def draw_answer(self, q):
        a, r = q["album"], self.results[self.i]
        self.mark(r["right"], 44, 603, 44, GREEN if r["right"] else RED)
        f = self.fit(a["title"], 290, (30, 26, 22), 700)
        self.line(truncate(a["title"], f, 290), f, WHITE, 78, 603)
        by = f"{a['artist']}, {a['year']}" if a["year"] else a["artist"]
        self.line(truncate(by, self.font(18), 290), self.font(18), SOFT, 78, 630)
        self.line(f"{r['points']:+d}" if r["points"] else "0", self.font(38, 700), GOLD, SCREEN_W - PAD, 616, "right")
        words = self.playing or (f"You got it at {r['blocks']} blocks across." if r["right"] else
                                 f"It got to {r['blocks']} blocks across.")
        self.card(CARD_X, 654, CARD_W, 50, 16, 34)
        self.line(words, self.font(16), SOFT, SCREEN_W // 2, 685, "mid")
        self.pill("play", (CARD_X, 716, 176, 68), "Play it", None, self.font(21, 650), radius=20)
        last = self.i + 1 == len(self.questions)
        self.pill("next", (200, 716, 266, 68), "Your score" if last else "Next cover", GOLD, self.font(24, 700), radius=20)

    # ── The score ─────────────────────────────────────────────────────────────

    def draw_score(self, now):
        self.screen.blit(backdrop(PLUM), (0, 0))
        self.draw_top(now)
        total, out_of = self.total(), sd.STEPS * len(self.questions)
        r = self.line(str(total), self.font(120, 700), GOLD, PAD - 4, 184)
        self.line(f"out of {out_of}", self.font(24, 650), WHITE, r.right + 14, 184)
        got = sum(1 for x in self.results if x["right"])
        self.line("Your best yet" if self.best else f"Your best is {self.store.scores.get('best', total)}",
                  self.font(24, 700), WHITE, PAD, 232)
        self.line(f"{got} of {len(self.questions)} covers", self.font(20), SOFT, PAD, 262)
        for k, (q, res) in enumerate(zip(self.questions, self.results)):
            x, y = CARD_X + 6 + k % 5 * 90, 300 + k // 5 * 136
            cover = self.store.cover(q["album"]["key"])
            if cover:
                if k not in self.shown:
                    self.shown[k] = picture(cover, SMALL, radius=12)
                self.screen.blit(self.shown[k], (x, y))
            self.line(f"{res['points']:+d}" if res["points"] else "0", self.font(20, 700), GREEN if res["right"] else RED,
                      x + SMALL // 2, y + SMALL + 24, "mid")
        self.pill("begin", (CARD_X, 660, CARD_W, 84), "Play again", GOLD, self.font(30, 700), radius=24)

    def paint(self, now):
        (self.draw_start if not self.questions else self.draw_question if self.question else self.draw_score)(now)

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def tapped(self, hit, pos):
        if hit == "begin":
            self.begin()
        elif hit == "next":
            self.next()
        elif hit == "play" and not self.playing:
            self.playing = "Asking the player…"
            q = self.question

            def done(ok):
                if self.question is q:
                    self.playing = "Playing now" if ok else "Couldn't reach the player"
            self.store.play(q["album"], done)
        elif hit and hit.startswith("guess:"):
            self.guess(int(hit[6:]))

    def tick(self):
        super().tick()
        q = self.question if self.questions else None
        if q and self.began is None:
            cover = self.store.cover(q["album"]["key"])
            if cover is False:
                self.store.swap(self.questions, self.i)
            elif cover:
                self.began = self.clock()       # the clock starts once there's something to see

    def state(self, now):
        return (self.i, len(self.questions), len(self.results), len(self.wrong), self.playing, self.began,
                None if self.question is None or self.answered() else self.step(), self.store.stamp())


if __name__ == "__main__":
    config = sd.load_config()
    SleeveDisplay(sd.Store(config).start(), config).run()
