#!/usr/bin/env python3
"""
Word of the Day Display
Merriam-Webster's word of the day, fullscreen on the HyperPixel 4.0 (480x800 portrait).

The word as big as fits, how to say it, what it means and an example, with the start of its
story at the foot: tap that for where the word comes from and a quote from the press. Swipe
left for the day before and right for the day after, or tap "Past words" for every word kept.
Words are fetched in the background (wotd_data.Store).
"""

import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import wotd_data as wd  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, DIM_AFTER, LEFT, PAD, RIGHT, SCREEN_H, SCREEN_W, TOP_H  # noqa: E402,F401
from pglook import Serif, backdrop, rounded, truncate, wrap  # noqa: E402

# ── Config ────────────────────────────────────────────────────────────────────
PAGES = ["Word", "Story", "Past"]

# ── Look and layout (portrait 480x800) ────────────────────────────────────────
LEATHER = ((128, 70, 44), (82, 42, 36), (32, 17, 22))
CREAM   = (255, 246, 228)   # the word, and what it means
SOFT    = (240, 220, 198)   # second-rank text
AMBER   = (255, 200, 120)   # part of speech, headings, the bar beside an example
WIDE    = SCREEN_W - 2 * PAD
STORY_Y = 652               # the story card on the Word page
ROWS, ROW_H = 9, 72         # the past words
SIZES   = [32, 30, 28, 26, 25, 24, 23, 22, 21, 20, 19, 18, 17, 16, 15, 14]


def words_of(runs):
    """Runs of (text, italic) -> words, each a list of (text, italic) pieces (a word can
    change style part way, e.g. “bon vivant”)."""
    out, cur = [], []
    for text, it in runs:
        for k, part in enumerate(text.split(" ")):
            if k > 0 and cur:
                out.append(cur)
                cur = []
            if part:
                cur.append((part, it))
    return out + ([cur] if cur else [])


class WotdDisplay(pgapp.App):
    title = "Word of the Day"
    pages = PAGES
    soft = SOFT

    def __init__(self, store, screen=None):
        super().__init__(screen)
        self.store = store
        self.serifs = {}
        self.date = None            # the word on show (None: the newest)
        self.past_from = 0          # first word on the Past page
        self.laid_out = None, None  # the text on show, wrapped

    # ── Setting text ──────────────────────────────────────────────────────────

    def serif(self, size, bold=False, italic=False):
        k = (size, bold, italic)
        if k not in self.serifs:
            self.serifs[k] = Serif(size, bold, italic)
        return self.serifs[k]

    def flow(self, runs, width, size, italic=False):
        """A paragraph wrapped to width: [[(x, text, font)]] lines. italic=True sets it all
        in italics (and its own italics upright, as books do)."""
        lines, line, x = [], [], 0
        space = self.serif(size).length(" ")
        for word in words_of(runs):
            pieces = [(t, self.serif(size, italic=it != italic)) for t, it in word]
            w = sum(f.length(t) for t, f in pieces)
            if line and x + space + w > width:
                lines.append(line)
                line, x = [], 0
            new = bool(line)
            x += space if new else 0
            for t, f in pieces:
                if line and line[-1][2] is f:                # one piece of text per style, to draw fast
                    line[-1][1] += (" " if new else "") + t
                else:
                    line.append([x, t, f])
                x += f.length(t)
                new = False
        return lines + ([line] if line else [])

    def lay_out(self, blocks, width, height, sizes=SIZES):
        """(line height, [(lines, block)]) at the biggest size at which the blocks fit, one under
        another. A block is {"runs", "italic"?, "colour"?, "gap"?, "bar"?, "head"?}; a heading is
        one line of plain text, always the same size."""
        def lay(size):
            lh = round(size * 1.3)
            laid = [(b["head"] if "head" in b else
                     self.flow(b["runs"], width - (18 if b.get("bar") else 0), size, b.get("italic", False)), b)
                    for b in blocks]
            total = sum(34 if "head" in b else len(ls) * lh + round(lh * .55) for ls, b in laid)
            return lh, laid, total
        lo, hi = 0, len(sizes) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            lo, hi = (lo, mid) if lay(sizes[mid])[2] <= height else (mid + 1, hi)
        return lay(sizes[lo])[:2]

    def draw_blocks(self, key, blocks, y, bottom):
        """The blocks between y (the top) and bottom, laid out once per key."""
        key += (y, bottom)
        if self.laid_out[0] != key:
            self.laid_out = key, self.lay_out(blocks, WIDE, bottom - y)
        lh, laid = self.laid_out[1]
        for lines, b in laid:
            if "head" in b:
                self.line(lines, self.font(20, 650), AMBER, PAD, y + 20)
                y += 34
                continue
            top, x = y, PAD + (18 if b.get("bar") else 0)
            for line in lines:
                if y + lh > bottom + 4:
                    return
                for lx, t, f in line:
                    self.line(t, f, b.get("colour", CREAM), x + lx, y + round(lh * .76))
                y += lh
            if b.get("bar"):
                self.screen.blit(rounded(4, y - top - 4, 2, AMBER), (PAD, top + 2))
            y += round(lh * .55)

    # ── The words ─────────────────────────────────────────────────────────────

    def words(self):
        return self.store.words()

    def current(self):
        """The word on show: the chosen day's, else the newest."""
        ws = self.words()
        return next((w for w in ws if w["date"] == self.date), ws[0] if ws else None)

    def step(self, older):
        ws, cur = self.words(), self.current()
        if not cur:
            return
        i = ws.index(cur) + (1 if older else -1)
        if 0 <= i < len(ws):
            self.date = ws[i]["date"]

    @staticmethod
    def when(day, today):
        """"Today", "Yesterday" or "Friday 16 October"."""
        d = date.fromisoformat(day)
        return {0: "Today", 1: "Yesterday"}.get((today - d).days, f"{d:%A} {d.day} {d:%B}")

    # ── The word ──────────────────────────────────────────────────────────────

    def draw_word(self, now):
        w = self.current()
        self.draw_top(now)
        if not w:
            err = self.store.error()
            return self.draw_message("Fetching the word of the day…", f"({err} - retrying)" if err else "")
        self.line(self.when(w["date"], now.date()), self.font(20, 650), CREAM, PAD, 94)
        r = self.line("Past words", self.font(18), SOFT, SCREEN_W - PAD - 20, 94, "right")
        self.chevron(SCREEN_W - PAD - 6, 88, 17, SOFT)
        self.buttons["page:Past"] = pygame.Rect(r.x - 14, TOP_H, SCREEN_W - r.x + 14, 48)

        # The word, as big as fits on a line (or two); how to say it; what it is
        lines = [w["word"]]
        f = next((f for f in (self.serif(px, bold=True) for px in range(92, 46, -4)) if f.size(w["word"])[0] <= WIDE), None)
        if not f:
            f = self.serif(46, bold=True)
            lines = wrap(w["word"], f, WIDE, 2)
        y = 118 + round(f.px * .8)
        for s in lines:
            self.line(s, f, CREAM, PAD - 2, y)
            y += round(f.px * .96)
        y += 28 + round(f.px * .2) - round(f.px * .96)
        x = PAD
        if w["say"]:
            say = self.fit_say(f"\\{w['say']}\\")
            x = self.line(say, self.font(20), SOFT, x, y).right + 14
        if w["pos"]:
            self.line(truncate(w["pos"], self.serif(25, italic=True), SCREEN_W - PAD - x), self.serif(25, italic=True),
                      AMBER, x, y)
        y += 26

        # Similar words, the story, and the meaning in all the space between
        bottom = STORY_Y - 16
        if w.get("similar"):
            f = self.serif(21, italic=True)
            r = self.line("Similar", self.font(16, 650), AMBER, PAD, bottom - 4)
            self.line(truncate(", ".join(w["similar"]), f, SCREEN_W - PAD - r.right - 12), f, CREAM, r.right + 12, bottom - 4)
            bottom -= 40
        if w["story"]:
            self.card(CARD_X, STORY_Y, CARD_W, SCREEN_H - 14 - STORY_Y)
            self.buttons["page:Story"] = pygame.Rect(CARD_X, STORY_Y, CARD_W, SCREEN_H - 14 - STORY_Y)
            self.line("Did you know?", self.font(19, 650), CREAM, LEFT, STORY_Y + 34)
            self.chevron(RIGHT - 6, STORY_Y + 27)
            f = self.serif(21)
            for i, s in enumerate(wrap(wd.plain(w["story"][0]), f, RIGHT - LEFT, 3)):
                self.line(s, f, SOFT, LEFT, STORY_Y + 64 + i * 26)
        else:
            bottom += SCREEN_H - 14 - STORY_Y
        blocks = [{"runs": m["runs"], "italic": True, "colour": SOFT, "bar": True} if m["example"]
                  else {"runs": m["runs"]} for m in w["meaning"]]
        self.draw_blocks((w["date"], w["word"], "meaning"), blocks, y, bottom)

    def fit_say(self, say):
        return truncate(say, self.font(20), WIDE - 110)

    # ── Its story ─────────────────────────────────────────────────────────────

    def draw_story(self, now):
        w = self.current()
        self.draw_top(now, w["word"] if w else "Word")
        if not w:
            return
        blocks = [{"head": "Did you know?"}] + [{"runs": p} for p in w["story"]] if w["story"] else []
        if w["quotes"]:
            blocks += [{"head": "In the news"}] + [{"runs": p, "colour": SOFT, "bar": True} for p in w["quotes"]]
        if not blocks:
            return self.draw_message("No story for this word")
        self.draw_blocks((w["date"], w["word"], "story"), blocks, 78, SCREEN_H - 20)

    # ── Past words ────────────────────────────────────────────────────────────

    def draw_past(self, now):
        ws = self.words()
        self.past_from = max(0, min(self.past_from, (len(ws) - 1) // ROWS * ROWS))
        self.draw_top(now, "Past words")
        for k, w in enumerate(ws[self.past_from:self.past_from + ROWS]):
            y = 70 + k * ROW_H
            r = self.card(CARD_X, y, CARD_W, ROW_H - 8, 16, 52 if w is self.current() else 26)
            d = date.fromisoformat(w["date"])
            self.line(f"{d.day}", self.font(24, 700), CREAM, 54, y + 32, "mid")
            self.line(f"{d:%b}", self.font(14, 600), SOFT, 54, y + 51, "mid")
            f = self.serif(27, bold=True)
            self.line(truncate(w["word"], f, RIGHT - 92), f, CREAM, 92, y + 31)
            self.line(truncate(w["short"] or w["pos"], self.font(15), RIGHT - 92), self.font(15), SOFT, 92, y + 52)
            self.buttons[f"word:{w['date']}"] = r
        self.draw_pager((len(ws) + ROWS - 1) // ROWS, self.past_from // ROWS)

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        self.screen.blit(backdrop(LEATHER), (0, 0))
        {"Word": self.draw_word, "Story": self.draw_story, "Past": self.draw_past}[self.page](now)

    # ── Touch, and keeping up to date ─────────────────────────────────────────

    def swiped(self, step):
        if self.page == "Past":
            self.past_from = max(0, self.past_from + step * ROWS)
        else:
            self.step(older=step > 0)

    def tapped(self, hit, pos):
        if hit == "back":
            self.page = "Word"
        elif hit in ("up", "down"):
            self.swiped(1 if hit == "down" else -1)
        elif hit and hit.startswith("word:"):
            self.date, self.page = hit[5:], "Word"

    def tick(self):
        """Back to today's word once left alone."""
        super().tick()
        if self.dimmed:
            self.date, self.page, self.past_from = None, "Word", 0

    def state(self, now):
        return self.date, self.past_from, self.store.stamp()


if __name__ == "__main__":
    store = wd.Store().start()
    WotdDisplay(store).run()
