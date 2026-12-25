#!/usr/bin/env python3
"""
Swifty Display
Taylor Swift games, fullscreen on the HyperPixel 4.0 (480x800 portrait).

The games run along the bottom: Swiftle (guess the day's song title, letter by letter),
Swiftie Quiz (rounds of ten questions about the songs) and Song Showdown (two songs at a
time: pick the one you love more, and it ranks them all). Everything comes from songs.json
in this folder - no network - and progress is kept on disk (swifty_data), so it carries on
after leaving the app.
"""

import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "common"))
import swifty_data as sd  # noqa: E402

import pgapp  # noqa: E402
import pygame  # noqa: E402
from pglook import backdrop  # noqa: E402
from quiz_screen import QuizScreen  # noqa: E402
from showdown_screen import ShowdownScreen  # noqa: E402
from swiftle_screen import SwiftleScreen  # noqa: E402
from swifty_ui import ACCENT, GOLD, SCREEN_W, TEXT_PRI, TEXT_SEC, Ui  # noqa: E402

GAMES = ["Swiftle", "Quiz", "Showdown"]


class SwiftyDisplay(pgapp.App):
    title = "Swifty"
    pages = GAMES
    soft = TEXT_SEC
    accent = ACCENT

    def __init__(self, albums, songs, saves, screen=None):
        super().__init__(screen)
        self.ui = Ui(self)
        self.swiftle = sd.SwiftleStore(albums, songs, saves)
        self.showdown = sd.ShowdownStore(albums, songs, saves)
        self.quiz = sd.QuizStore(albums, songs, saves)
        self.games = {
            "Swiftle": SwiftleScreen(self.ui, self.swiftle),
            "Quiz": QuizScreen(self.ui, self.quiz),
            "Showdown": ShowdownScreen(self.ui, self.showdown),
        }
        self.page = saves.section("app").get("game", "Swiftle")
        self.saves = saves

    @property
    def current(self):
        return self.games[self.page]

    def paint(self, now):
        ui = self.ui
        self.screen.blit(backdrop(self.current.sky(now)), (0, 0))
        self.draw_top(now)
        r = ui.text("Swifty", ui.serif(32, True, True), TEXT_PRI, (SCREEN_W // 2 - 6, 34), "center")
        ui.star(GOLD, (r.right + 8, 24), 8)
        self.current.draw(now)
        self.draw_tabs()

    # ── Touch ─────────────────────────────────────────────────────────────────

    def touch_down(self, pos):
        """A tap counts where the finger lands: there's no swiping here."""
        self.tap(pos)

    def touch_up(self, pos):
        pass

    def tap(self, pos):
        super().tap(pos)
        if self.saves.section("app").get("game") != self.page:       # start here next time
            self.saves.section("app")["game"] = self.page
            self.saves.save()

    def tapped(self, hit, pos):
        if hit:
            self.current.tap(hit, self.now())

    def handle(self, event):
        """Off the Pi, a keyboard works too."""
        if event.type == pygame.KEYDOWN and event.unicode.isalpha() and not self.wake():
            self.current.key(event.unicode.upper(), self.now())
        return super().handle(event)

    # ── Keeping up to date ────────────────────────────────────────────────────

    def tick(self):
        super().tick()
        if hasattr(self.current, "tick"):
            self.current.tick(self.now())

    def state(self, now):
        return self.current.state(now)


if __name__ == "__main__":
    albums, songs = sd.load_catalogue()
    SwiftyDisplay(albums, songs, sd.Saves()).run()
