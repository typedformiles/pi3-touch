"""Off-Pi tests for Sleeve: the library, the choices, scoring, and its screens when pygame is installed.

No network: the player is faked, and nothing is ever played.
"""
import io
import os
import random
import sys
import tempfile
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "common"), os.path.join(ROOT, "apps", "sleeve")]
try:
    from PIL import Image
    import sleeve_data as sd
except ImportError:
    raise unittest.SkipTest("Pillow not installed")
try:
    import pygame
    import sleeve_display
except ImportError:
    sleeve_display = None

CONFIG = {"player": "http://player.invalid", "covers": 10, "seconds_per_step": 2.5}


def library(n=80):
    """n albums, four to an artist; plus a compilation and a second disc to be left out."""
    names = [(f"Artist {i // 4}", f"Album {i}") for i in range(n)]
    names += [("Various Artists", "Hits"), ("Artist 0", "Album 0 [Disc 2]")]
    return {"albums": [[a, t, 0, 0, i] for i, (a, t) in enumerate(names)],
            "tracks": [[0, 0, 0, a, "Song", t, f"{i}.mp3", 1001, 1990 + i % 30, 200] for i, (a, t) in enumerate(names)]}


class FakePlayer:
    def __init__(self):
        self.raw, self.played, self.none, self.down, self.asked = library(), [], set(), False, []

    def picture(self, file, size):
        self.asked.append(file)
        if self.down:
            raise urllib.error.URLError("no route")
        if file in self.none:
            raise urllib.error.HTTPError(file, 404, "no art", {}, None)
        i = int(file.split(".")[0])
        b = io.BytesIO()
        Image.new("RGB", (size, size), (i * 3 % 256, i * 7 % 256, 90)).save(b, "JPEG")
        return b.getvalue()

    def library(self):
        if self.down:
            raise urllib.error.URLError("no route")
        return self.raw

    def small(self, file, size=64):
        return self.picture(file, size)

    def cover(self, file):
        return self.picture(file, 600)

    def play(self, album):
        self.played.append(album["key"])


class Base(unittest.TestCase):
    def setUp(self):
        self.player, self.t, self.dir = FakePlayer(), [1e9], tempfile.mkdtemp()
        self.store = self.make()

    def make(self):
        return sd.Store(CONFIG, self.player, self.dir, lambda: self.t[0], random.Random(4))

    def fill(self):
        while self.store.refresh():
            pass


class TestData(Base):
    def test_library(self):
        albums = sd.parse_library(library(8))
        self.assertEqual(len(albums), 8, "no compilation, no second disc")
        self.assertEqual(albums[1]["file"], "1.mp3")

    def test_titles(self):
        for t, want in (("Wrapped In Red (Deluxe Edition)", "Wrapped In Red"), ("Self Defence [Disc 1]", "Self Defence"),
                        ("(What's the Story) Morning Glory?", "(What's the Story) Morning Glory?"), ("(III)", "(III)")):
            self.assertEqual(sd.base_title(t), want)

    def test_choices(self):
        self.fill()
        albums = self.store.ready()
        for seed in range(30):
            a = albums[seed]
            got = sd.choices(a, albums, self.store.looks, random.Random(seed))
            self.assertEqual(len({c["title"] for c in got}), sd.CHOICES)
            self.assertEqual([c for c in got if c["key"] == a["key"]], [a])
            self.assertEqual(sum(1 for c in got if c["artist"] == a["artist"]), 3, "two more by the same artist")

    def test_wrong_answers_look_alike(self):
        self.fill()
        albums, looks = self.store.ready(), self.store.looks
        a = albums[20]
        near = [sd.unlike(looks[c["key"]], looks[a["key"]]) for c in sd.choices(a, albums, looks, random.Random(1))
                if c["artist"] != a["artist"]]
        usual = sorted(sd.unlike(looks[c["key"]], looks[a["key"]]) for c in albums)
        self.assertLess(max(near), usual[len(usual) // 3])

    def test_gets_harder(self):
        tiers = [sd.level(i, 10) for i in range(10)]
        self.assertEqual([t[1] for t in tiers], [False] * 7 + [True] * 3)
        for grids, _ in tiers:
            self.assertEqual((len(grids), grids[0], list(grids)), (sd.STEPS, 6, sorted(grids)))
            self.assertLessEqual(grids[-1], 32, "never sharp enough to read")

    def test_covers_missing_and_kept(self):
        self.player.none = {"3.mp3"}
        self.fill()
        self.assertEqual(len(self.store.ready()), 79)
        asked = len(self.player.asked)
        again = self.make()
        self.assertEqual(len(again.ready()), 79, "read back from disk")
        self.assertFalse(again.refresh())
        self.assertEqual(len(self.player.asked), asked, "nothing asked for twice")

    def test_player_off(self):
        self.player.down = True
        self.assertFalse(self.store.refresh())
        self.assertEqual(self.store.stamp()[0], "can't reach the player")
        self.assertFalse(self.store.enough())
        self.player.down = False
        self.t[0] += sd.RETRY_AFTER
        self.fill()
        self.assertIsNone(self.store.stamp()[0])

    def test_no_repeats_until_later(self):
        self.fill()
        first = self.store.new_round()
        self.store.finish(first, 10, 8)
        second = self.store.new_round()
        self.assertFalse({q["album"]["key"] for q in first} & {q["album"]["key"] for q in second})

    def test_scores(self):
        self.assertTrue(self.store.finish([], 40, 8))
        self.assertFalse(self.store.finish([], 30, None))
        self.assertTrue(self.store.finish([], 41, 5))
        s = self.make().scores
        self.assertEqual((s["best"], s["games"], s["quickest"]), (41, 3, 5))


@unittest.skipUnless(sleeve_display, "pygame not installed")
class TestGame(Base):
    def setUp(self):
        super().setUp()
        self.c = [0.0]
        self.app = sleeve_display.SleeveDisplay(self.store, CONFIG, pygame.Surface((480, 800)), lambda: self.c[0])

    def begin(self):
        self.fill()
        self.app.frame()
        self.press("begin")
        self.fill()
        self.app.frame()

    def press(self, name):
        self.app.tap(self.app.buttons[name].center)
        self.app.frame()

    def right(self):
        q = self.app.question
        return next(k for k, c in enumerate(q["choices"]) if c["key"] == q["album"]["key"])

    def wrong(self):
        return next(k for k in range(sd.CHOICES) if k != self.right() and k not in self.app.wrong)

    def test_cannot_start_before_there_are_covers(self):
        self.app.draw()
        self.assertNotIn("begin", self.app.buttons)

    def test_points_fall_as_it_sharpens(self):
        self.begin()
        self.c[0] += 2.5 * 3
        self.assertTrue(self.app.frame())
        self.press(f"guess:{self.right()}")
        self.assertEqual(self.app.results, [{"points": 7, "blocks": sd.EASY[3], "right": True}])

    def test_wrong_costs_and_two_end_it(self):
        self.begin()
        self.press(f"guess:{self.wrong()}")
        self.assertFalse(self.app.answered())
        self.assertNotIn(f"guess:{self.app.wrong[0]}", self.app.buttons, "can't be tried again")
        self.press(f"guess:{self.right()}")
        self.assertEqual(self.app.results[0]["points"], 10 - sd.MISS)
        self.press("next")
        self.press(f"guess:{self.wrong()}")
        self.press(f"guess:{self.wrong()}")
        self.assertEqual((self.app.results[1]["points"], self.app.results[1]["right"]), (-2 * sd.MISS, False))

    def test_stops_sharpening_at_one_point(self):
        self.begin()
        self.c[0] += 1000
        self.app.frame()
        self.press(f"guess:{self.right()}")
        self.assertEqual(self.app.results[0]["points"], 1)

    def test_a_whole_round(self):
        self.begin()
        for i in range(10):
            self.assertEqual(self.app.i, i)
            self.press(f"guess:{self.right()}")
            self.press("next")
        self.assertEqual((self.app.total(), self.app.best, self.store.scores["best"]), (100, True, 100))
        self.press("begin")
        self.assertEqual((self.app.i, self.app.results), (0, []))

    def test_clock_waits_for_the_cover(self):
        self.fill()
        self.app.frame()
        self.press("begin")
        self.c[0] += 60
        self.app.frame()
        self.assertEqual(self.app.step(), 0)
        self.fill()
        self.app.frame()
        self.assertEqual(self.app.step(), 0)

    def test_a_cover_that_cannot_be_had_is_swapped(self):
        self.fill()
        self.app.begin()
        gone = self.app.question["album"]
        self.player.none = {gone["file"]}
        for _ in range(4):
            self.fill()
            self.app.frame()
        self.assertNotEqual(self.app.question["album"]["key"], gone["key"])
        self.assertIsNotNone(self.app.began)

    def test_plays_only_when_asked(self):
        self.begin()
        self.press(f"guess:{self.right()}")
        self.assertEqual(self.player.played, [])
        self.store.play = lambda album, done: (self.player.play(album), done(True))
        self.press("play")
        self.assertEqual(self.player.played, [self.app.question["album"]["key"]])
        self.assertEqual(self.app.playing, "Playing now")


if __name__ == "__main__":
    unittest.main()
