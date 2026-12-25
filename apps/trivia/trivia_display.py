#!/usr/bin/env python3
"""
Trivia Display
A quiz, fullscreen on the HyperPixel 4.0 (480x800 portrait).

Rounds of ten questions from the Open Trivia Database. Tap an answer: it turns green if
it's right, red if not (and the right one turns green). Next moves on; after the last
question comes the score. Topics picks the subject and difficulty. Questions are stocked
in the background (trivia_data.Store), so a round starts straight away.
"""

import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import trivia_data as td  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pgapp import CARD_W, CARD_X, DIM_AFTER, LEFT, PAD, RIGHT, SCREEN_W  # noqa: E402,F401
from pglook import WHITE, backdrop, fitted, rounded, truncate  # noqa: E402

# ── Colours ───────────────────────────────────────────────────────────────────
SKY     = ((164, 70, 42), (104, 38, 32), (38, 14, 20))      # terracotta, like its tile on the menu
SOFT    = (255, 226, 208)       # second-rank text
GOLD    = (255, 206, 92)
CORRECT = (44, 140, 84)         # answer buttons
WRONG   = (190, 44, 62)
GOOD    = (120, 226, 156)       # marks and bars
BAD     = (255, 128, 128)
LEVEL_COLOURS = {"any": GOLD, "easy": (140, 226, 150), "medium": (255, 206, 92), "hard": (255, 184, 168)}

# ── Layout (portrait 480x800) ─────────────────────────────────────────────────
Q_Y, Q_H = 124, 222     # question card
ANS_Y    = 356          # answers
ANS_GAP  = 8
BAR_Y    = 716          # bottom buttons
BAR_H    = 68


class TriviaDisplay(pgapp.App):
    title = "Trivia"
    soft = SOFT
    accent = GOLD

    def __init__(self, config, store, screen=None):
        super().__init__(screen)
        self.round_len = config.get("round", 10)
        self.store = store
        choice = store.choice or {}
        self.category = choice.get("category", config.get("category", 0))
        self.difficulty = choice.get("difficulty", config.get("difficulty", "any"))
        self.store.want = td.key(self.category, self.difficulty)
        self.mode = "pick" if not store.choice else "question"   # "pick", "question" or "done"
        self.questions, self.i, self.picked, self.results = [], 0, None, []

    # ── The round ─────────────────────────────────────────────────────────────

    @property
    def topic(self):
        return td.key(self.category, self.difficulty)

    @property
    def question(self):
        return self.questions[self.i] if self.i < len(self.questions) else None

    def start_round(self):
        """Ten new questions from the stock (fewer if that's all there is), or wait for some."""
        self.store.want = self.topic
        self.questions = self.store.take(self.topic, self.round_len)
        self.i, self.picked, self.results = 0, None, []
        self.mode = "question"

    # ── Drawing helpers ───────────────────────────────────────────────────────

    def block(self, text, sizes, weight, colour, rect, centred=True):
        """Text as big as fits, in the middle of a rect (or from its left edge)."""
        f, lines, lh = fitted(text, [self.font(px, weight) for px in sizes], rect.w, rect.h, 1.25)
        y = rect.centery - lh * len(lines) / 2 + lh / 2
        for i, s in enumerate(lines):
            self.text(s, f, colour, (rect.centerx if centred else rect.x, round(y + i * lh)),
                      "center" if centred else "midleft")

    def draw_bar(self, label=None):
        """Topics on the left; the main action on the right."""
        self.pill("topics", (CARD_X, BAR_Y, 136, BAR_H), "Topics", radius=20)
        if label:
            self.pill("next", (CARD_X + 146, BAR_Y, CARD_W - 146, BAR_H), label, GOLD, self.font(26, 700), radius=20)

    # ── Question ──────────────────────────────────────────────────────────────

    def draw_question(self):
        q = self.question
        if not q:                               # waiting for the stock (tick() starts the round)
            err = self.store.error()
            if self.topic in self.store.exhausted:
                self.draw_message("You've seen every question",
                                  f"in {td.topic_name(self.category)} ({self.difficulty})", 330)
                self.pill("again", (80, 420, SCREEN_W - 160, 64), "Start them again", GOLD, self.font(22, 700))
            else:
                topic = f"{td.topic_name(self.category)} " if self.category else ""
                self.draw_message(f"Fetching {topic}questions…",
                                  f"({err} - retrying)" if err else "", 360)
            return self.draw_bar()

        # Where we are, the score, and a bar per question
        n = len(self.questions)
        self.line(f"Question {self.i + 1}", self.font(28, 700), WHITE, PAD, 92)
        self.line(f"Score {sum(self.results)}", self.font(22, 700), GOLD, SCREEN_W - PAD, 92, "right")
        w = (SCREEN_W - 2 * PAD - (n - 1) * 5) / n
        for k in range(n):
            col = (GOOD if self.results[k] else BAD) if k < len(self.results) else WHITE
            self.screen.blit(rounded(round(w), 6, 3, col, 255 if k <= self.i else 70), (round(PAD + k * (w + 5)), 106))

        r = self.card(CARD_X, Q_Y, CARD_W, Q_H)
        level = self.line(q["difficulty"].capitalize(), self.font(16, 650), LEVEL_COLOURS.get(q["difficulty"], SOFT),
                          RIGHT, r.y + 30, "right")
        f = self.font(16)
        self.line(truncate(q["topic"], f, level.x - 12 - LEFT), f, SOFT, LEFT, r.y + 30)
        self.block(q["q"], (30, 27, 25, 23, 21, 19, 17), 650, WHITE, pygame.Rect(LEFT, r.y + 42, RIGHT - LEFT, r.h - 54))

        # Answers: four buttons, or two big ones for true/false
        n = len(q["answers"])
        h = (BAR_Y - 10 - ANS_Y - (n - 1) * ANS_GAP) // n if n > 2 else 140
        for k, ans in enumerate(q["answers"]):
            fill, alpha, ink = WHITE, 48, WHITE
            right = ans == q["correct"]
            if self.picked is not None:
                fill, alpha = (CORRECT, 255) if right else (WRONG, 255) if k == self.picked else (WHITE, 18)
                ink = WHITE if alpha == 255 else SOFT
            br = self.card(CARD_X, ANS_Y + k * (h + ANS_GAP), CARD_W, h, 20, alpha, fill)
            x0 = br.x + 18
            if n > 2:
                cx = br.x + 34
                if alpha == 255:
                    self.mark(right, cx, br.centery, 34, WHITE)
                else:
                    self.put(rounded(34, 34, 17, (40, 12, 16), 110), cx, br.centery)
                    self.text("ABCD"[k], self.font(17, 700), GOLD, (cx, br.centery), "center")
                x0 = br.x + 64
            self.block(ans, (25, 22, 20, 18, 16) if n > 2 else (44, 34), 650, ink,
                       pygame.Rect(x0, br.y + 6, br.right - 16 - x0, br.h - 12), n <= 2)
            if self.picked is None:
                self.buttons[f"answer{k}"] = br
        last = self.i == len(self.questions) - 1
        self.draw_bar(None if self.picked is None else "Results" if last else "Next")

    # ── Results ───────────────────────────────────────────────────────────────

    def draw_done(self):
        score, total = sum(self.results), len(self.results)
        r = self.line(f"{score}", self.font(104, 700), GOLD, PAD - 4, 156)
        self.line(f"/ {total}", self.font(32, 700), SOFT, r.right + 8, 156)
        x = r.right + 100
        words = td.verdict(score, total)
        self.line(words, self.fit(words, SCREEN_W - PAD - x, (30, 26, 23, 20, 18), 700), WHITE, x, 116)
        level = "all levels" if self.difficulty == "any" else self.difficulty
        words = f"{td.topic_name(self.category)}, {level}"
        self.line(words, self.fit(words, SCREEN_W - PAD - x, (18, 16, 14), 550), SOFT, x, 146)
        y = 178
        self.card(CARD_X, y, CARD_W, BAR_Y - 10 - y)
        step = min(56, (BAR_Y - 22 - y) / max(1, total))
        f, fb = self.font(16), self.font(16, 700)
        for k, (q, ok) in enumerate(zip(self.questions, self.results)):
            ry = y + 6 + k * step
            self.mark(ok, LEFT + 11, ry + step / 2, 22, GOOD if ok else BAD)
            self.line(truncate(q["q"], f, RIGHT - 70), f, SOFT, 70, round(ry + step / 2 - 4))
            self.line(truncate(q["correct"], fb, RIGHT - 70), fb, WHITE, 70, round(ry + step / 2 + 16))
        self.draw_bar("Play again")

    # ── Topics ────────────────────────────────────────────────────────────────

    def draw_pick(self):
        self.line("Pick a topic", self.font(30, 700), WHITE, PAD, 96)
        gap, top, ch = 8, 116, 47
        cw = (CARD_W - 2 * gap) // 3
        for k, (cat, name) in enumerate(td.TOPICS):
            row, col = divmod(k, 3)
            self.pill(f"cat:{cat}", (CARD_X + col * (cw + gap), top + row * (ch + gap), cw, ch), name,
                      GOLD if cat == self.category else None, self.fit(name, cw - 16, (18, 17, 16, 15)), radius=16)
        y = top + (len(td.TOPICS) + 2) // 3 * (ch + gap) + 32
        self.line("How hard?", self.font(17), SOFT, PAD, y - 10)
        w = (CARD_W - 3 * gap) // 4
        for k, lv in enumerate(td.DIFFICULTIES):
            on = lv == self.difficulty
            self.pill(f"level:{lv}", (CARD_X + k * (w + gap), y, w, 48), lv.capitalize(),
                      LEVEL_COLOURS[lv] if on else None, self.font(18, 650), None if on else LEVEL_COLOURS[lv], radius=16)
        stocked = self.store.count(self.topic)
        self.pill("start", (CARD_X, BAR_Y, CARD_W, BAR_H), "Start" if stocked else "Start (fetching…)", GOLD,
                  self.font(26, 700), radius=20)

    # ── Drawing a frame ───────────────────────────────────────────────────────

    def paint(self, now):
        self.screen.blit(backdrop(SKY), (0, 0))
        self.draw_top(now)
        if self.mode != "question" or self.question:            # (else it's said on the page)
            err = self.store.error()
            if err and not self.store.count(self.topic):
                self.line(truncate(f"({err})", self.font(15), 230), self.font(15), SOFT, 106, 43)
        {"pick": self.draw_pick, "question": self.draw_question, "done": self.draw_done}[self.mode]()

    # ── Touch ─────────────────────────────────────────────────────────────────

    def touch_down(self, pos):
        """A tap counts where the finger lands: there's no swiping here."""
        self.tap(pos)

    def touch_up(self, pos):
        pass

    def tapped(self, hit, pos):
        if not hit:
            return
        if hit == "topics":
            self.mode = "pick"
        elif hit.startswith("cat:"):
            self.category = int(hit[4:])
            self.store.want = self.topic
        elif hit.startswith("level:"):
            self.difficulty = hit[6:]
            self.store.want = self.topic
        elif hit == "start":
            self.store.remember(self.category, self.difficulty)
            self.start_round()
        elif hit == "again":
            self.store.reset_topic(self.topic)
        elif hit.startswith("answer"):
            if self.picked is None and self.question:           # (a double tap before the redraw)
                self.picked = int(hit[6:])
                q = self.question
                self.results.append(q["answers"][self.picked] == q["correct"])
        elif hit == "next":
            if self.mode == "done":
                self.start_round()
            elif self.i + 1 < len(self.questions):
                self.i, self.picked = self.i + 1, None
            else:
                self.mode = "done"

    def tick(self):
        """Starting a round once questions arrive."""
        super().tick()
        if self.mode == "question" and not self.questions and self.store.count(self.topic):
            self.start_round()

    def state(self, now):
        """Where we are in the round, and the stock."""
        return (self.mode, self.category, self.difficulty, self.i, self.picked, len(self.questions), self.store.stamp())


if __name__ == "__main__":
    cfg = td.load_config()
    store = td.Store().start()
    TriviaDisplay(cfg, store).run()
