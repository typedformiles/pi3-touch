"""Off-Pi tests for the Moode Remote: its API client, and (when pygame is installed) its screens
driven by taps against a fake Moode web app - no network, nothing played.

Run on a Mac/PC:  python3 -m unittest discover tests
"""
import io
import json
import os
import sys
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "apps", "moode-remote"))
import moode_api  # noqa: E402

SONG = {"file": "A/one.flac", "title": "Hideaway", "artist": "Small Brown Bike", "album": "Dead Reckoning",
        "date": "2001", "id": "275", "pos": 0, "duration": 169}
QUEUE = [dict(SONG, by={"auto": False, "pid": 1})] + [
    {"file": f"B/{i}.flac", "title": f"Track {i}", "artist": "Artist", "album": "Album", "id": str(300 + i),
     "pos": i, "duration": 200, "by": {"auto": i % 2 == 0, "pid": 2}} for i in range(1, 15)]
PROFILES = [{"id": 1, "name": "Tim", "color": "#9a6bff", "avatar": None},
            {"id": 2, "name": "Joss", "color": "#ff6b9a", "avatar": None}]


class FakeApi:
    """Stands in for moode_api.Api: answers reads, records every action."""

    base = "http://moode.lan:5005"

    def __init__(self):
        self.profile = None
        self.calls = []
        self.state = {"state": "play", "elapsed": 28.0, "duration": 169, "random": False, "repeat": False,
                      "single": False, "station": False, "station_owner": None,
                      "kitchen": {"connected": True, "on": False}, "songid": "275", "version": "1",
                      "song": SONG}

    def status(self):
        return dict(self.state)

    def queue(self):
        return QUEUE

    def profiles(self):
        return PROFILES

    def likes(self):
        return ["A/one.flac"] if self.profile == 1 else []

    def moods(self):
        return ["Late night", "Chill", "Energetic"]

    def decades(self):
        return [{"decade": "2000s", "count": 1637}, {"decade": "1990s", "count": 1062}]

    def genres(self):
        return [{"genre": "Indie", "count": 587}, {"genre": "Emo", "count": 425}]

    def art(self, file):
        raise OSError("no art in tests")

    def __getattr__(self, name):                 # control, queue_op, bliss, station, kitchen, quickplay, like
        def record(*a, **kw):
            self.calls.append((name, a, kw))
            return {"ok": True, "on": True, "connected": True, "count": 42, "added": 20}
        return record


class TestApiClient(unittest.TestCase):
    def test_requests_carry_the_listener_and_json(self):
        api = moode_api.Api("http://moode.test:5005/")
        api.profile = 2
        seen = []

        class Resp:
            def __init__(self, body):
                self.body = body

            def read(self):
                return self.body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout):
            seen.append((req.full_url, req.get_method(), dict(req.header_items()), req.data, timeout))
            return Resp(b'{"ok": true}')

        with mock.patch.object(moode_api.urllib.request, "urlopen", urlopen):
            self.assertEqual(api.quickplay("genre", ["Indie"]), {"ok": True})
            api.control("repeatmode", mode="one")
            api.status()
        url, method, headers, data, _ = seen[0]
        self.assertEqual((url, method), ("http://moode.test:5005/api/quickplay", "POST"))
        self.assertEqual(headers.get("X-profile"), "2")
        self.assertEqual(json.loads(data), {"type": "genre", "value": ["Indie"]})
        self.assertEqual(json.loads(seen[1][3]), {"mode": "one", "cmd": "repeatmode"})
        self.assertEqual((seen[2][1], seen[2][4]), ("GET", 3), "status polls time out fast")

    def test_bliss_defaults_to_twenty(self):
        api = moode_api.Api()
        with mock.patch.object(api, "post", lambda path, body: (path, body)):
            self.assertEqual(api.bliss("append", file="x"), ("/api/bliss", {"n": 20, "file": "x", "action": "append"}))


try:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
    from PIL import Image
    import moode_display as md
    import moode_look as look
    import pglook
except ImportError:
    md = None


@unittest.skipUnless(md, "pygame not installed")
class TestScreens(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi()
        self.app = md.MoodeDisplay(api=self.api, screen=pygame.Surface((480, 800)), start_threads=False)
        self.app.poll_once()

    def controls(self):
        """Tap the cover to bring the controls up."""
        self.app.frame()
        self.app.touch_down((240, 300))
        self.app.touch_up((240, 300))
        self.assertTrue(self.app.controls_up())

    def tap(self, name):
        self.app._drawn = None
        self.app.frame()
        r = self.app.buttons[name]
        self.app.touch_down(r.center)
        self.app.touch_up(r.center)
        self.app.frame()                              # the loop redraws before the next touch

    def run_jobs(self):
        while not self.app.jobs.empty():
            self.app.run_job(*self.app.jobs.get())

    def test_likes_are_the_first_profiles(self):
        self.assertEqual(self.api.profile, 1)
        self.assertEqual(self.app.liked, {"A/one.flac"})

    def test_every_tab_and_overlay_draws(self):
        for tab in md.TABS:
            self.app.tab = tab
            self.app.draw()
        self.app.bliss_sheet()
        self.app.draw()

    def test_gives_way_to_today_but_never_while_playing(self):
        self.app.last_touch -= 9999
        with mock.patch.object(md.switcher, "hand_over") as over:
            self.app.frame()
            over.assert_not_called()
            self.api.state["state"] = "pause"
            self.app.poll_once()
            self.app.frame()                          # a change wakes it: idle starts again from here
            self.assertLess(over.call_args[0][0], 60)
            self.app.last_touch -= 9999
            self.app.frame()
            self.assertGreater(over.call_args[0][0], 9000)

    def test_offline_draws(self):
        self.app.connected = False
        self.app.draw()

    def test_nothing_playing_still_offers_home_and_tabs(self):
        self.api.state["song"] = {}
        self.app.poll_once()
        self.app.draw()
        self.assertIn("tab:4U", self.app.buttons)
        self.assertIn("sleep", self.app.buttons)

    def test_a_tap_brings_the_controls_up_and_they_go_away(self):
        self.app.frame()
        self.assertEqual(self.app.buttons, {}, "nothing over the cover at rest")
        self.controls()
        self.assertEqual(self.api.calls, [], "that tap does nothing else")
        self.assertTrue(self.app.frame())
        self.assertIn("play", self.app.buttons)
        self.app.controls_until = time.time() - 1     # left alone for a few seconds
        self.assertTrue(self.app.frame())
        self.assertEqual(self.app.buttons, {})
        self.controls()
        self.app.frame()
        self.app.touch_down((240, 300))               # or put away with a tap on the cover
        self.app.touch_up((240, 300))
        self.assertFalse(self.app.controls_up())

    def test_transport_and_modes(self):
        self.controls()
        for name in ("play", "next", "station", "kitchen"):
            self.tap(name)
        self.run_jobs()
        self.assertEqual(self.api.calls, [("control", ("toggle",), {}), ("control", ("next",), {}),
                                          ("station", (True,), {}), ("kitchen", (True,), {})])
        self.assertTrue(self.app.status["station"], "shown before the next poll")
        self.assertEqual(self.app.toast[0], "Kitchen on")
        self.tap("kitchen")
        self.run_jobs()
        self.assertEqual(self.api.calls[-1], ("kitchen", (False,), {}))

    def test_no_kitchen_button_without_a_kitchen(self):
        self.api.state["kitchen"] = None
        self.app.poll_once()
        self.controls()
        self.app.frame()
        self.assertNotIn("kitchen", self.app.buttons)

    def test_whats_next(self):
        self.assertEqual(self.app.whats_next(), "Next  Artist")
        for change, says in (({"random": True}, "Shuffle on"), ({"repeat": True, "single": True}, "Repeating this song"),
                             ({"state": "pause"}, "Paused"), ({"songid": "314"}, "")):
            with mock.patch.dict(self.app.status, change):
                self.assertEqual(self.app.whats_next(), says)

    def test_like_shows_at_once_then_tells_moode(self):
        self.controls()
        self.tap("like")                              # already liked -> unlike
        self.assertNotIn("A/one.flac", self.app.liked)
        self.run_jobs()
        self.assertEqual(self.api.calls[-1], ("like", ("A/one.flac", False), {}))

    def test_bliss_sheet_adds_similar(self):
        self.controls()
        self.tap("bliss")
        self.assertEqual(len(self.app.sheet["actions"]), 4)
        self.tap("act:1")                             # add 20 similar
        self.assertIsNone(self.app.sheet)
        self.run_jobs()
        self.assertEqual(self.api.calls[-1][0], "bliss")
        self.assertEqual(self.app.toast[0], "Added 20 similar")

    def test_tapping_outside_a_sheet_closes_it(self):
        self.controls()
        self.tap("bliss")
        self.app.touch_down((240, 100))
        self.app.touch_up((240, 100))
        self.assertIsNone(self.app.sheet)
        self.assertEqual(self.api.calls, [])

    def test_up_next_rows_paging_and_track_actions(self):
        self.controls()
        self.tap("tab:Next")
        self.assertIn("track:275", self.app.buttons, "the current song leads")
        self.tap("page-down")
        self.assertNotIn("track:275", self.app.buttons)
        self.tap("page-up")
        self.tap("track:303")
        self.assertEqual([a[1] for a in self.app.sheet["actions"]],
                         ["Play now", "Play next", "Like", "More like this", "Remove from the queue"])
        self.tap("act:1")                             # play next -> after the current song
        self.run_jobs()
        self.assertEqual(self.api.calls[-1], ("queue_op", ("move",), {"id": "303", "to": 1}))

    def test_top_buttons_stay_clear_of_the_list_buttons(self):
        with mock.patch.object(md, "HOME_REQUEST", os.path.join(ROOT, "request-home")):
            self.app.tab = "Next"
            self.app.draw()
        for name in ("home", "sleep"):
            for other in ("clear", "page-down"):
                self.assertFalse(self.app.buttons[name].colliderect(self.app.buttons[other]), (name, other))

    def test_controls_stay_while_a_finger_is_down(self):
        self.controls()
        self.app.frame()
        self.app.controls_until = time.time() + .05
        self.app.touch_down(self.app.buttons["play"].center)
        time.sleep(.1)
        self.app.frame()
        self.app.touch_up(self.app.buttons["play"].center)
        self.run_jobs()
        self.assertEqual(self.api.calls, [("control", ("toggle",), {})])

    def test_clear_needs_two_taps(self):
        self.controls()
        self.tap("tab:Next")
        self.tap("clear")
        self.run_jobs()
        self.assertEqual(self.api.calls, [])
        self.tap("clear")
        self.run_jobs()
        self.assertEqual(self.api.calls[-1], ("queue_op", ("clearupnext",), {}))

    def test_4u_tiles_play_and_go_to_now(self):
        self.controls()
        self.tap("tab:4U")
        self.tap("mood:Chill")
        self.assertEqual(self.app.tab, "Now")
        self.controls()
        self.tap("tab:4U")
        self.tap("genre:Indie")
        self.run_jobs()
        self.assertEqual([c[:2] for c in self.api.calls],
                         [("quickplay", ("mood", "Chill")), ("quickplay", ("genre", ["Indie"]))])
        self.assertEqual(self.app.toast[0], "Playing Indie · 42 tracks")

    def test_swipes_change_tab(self):
        self.app.frame()
        self.app.touch_down((400, 400))
        self.app.touch_up((100, 400))
        self.assertEqual(self.app.tab, "Next")

    def test_redraws_only_on_change(self):
        self.assertTrue(self.app.frame())
        self.assertFalse(self.app.frame())
        self.api.state["elapsed"] = 29.0              # a second on
        self.app.poll_once()
        self.assertTrue(self.app.frame())
        self.app.say("hello")
        self.assertTrue(self.app.frame())
        self.app.toast = ("hello", time.time() - 1)   # message gone
        self.assertTrue(self.app.frame())

    def test_a_cover_fills_the_width_and_sets_the_colours(self):
        self.api.art = lambda file: cover_bytes((1400, 1380), (200, 30, 60))
        self.app._fetch_art("A/two.flac")
        self.assertEqual(self.app.art_surface.get_size(), (480, 480))
        self.assertNotEqual(self.app.look.panel, md.Look().panel)
        self.assertTrue(self.app.frame())
        self.app._fetch_art(None)
        self.assertIsNone(self.app.art_surface)
        self.assertEqual(self.app.look.panel, md.Look().panel)


def cover_bytes(size, colour):
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG")
    return out.getvalue()


@unittest.skipUnless(md, "pygame not installed")
class TestLook(unittest.TestCase):
    def test_text_is_readable_on_any_cover(self):
        steps = (0, 60, 120, 180, 255)
        for c in [(r, g, b) for r in steps for g in steps for b in steps]:
            lk = look.Look(*look.palette(Image.new("RGB", (480, 480), c)))
            self.assertGreaterEqual(pglook.contrast(lk.panel, lk.ink), 7, c)
            for back in (lk.panel, lk.card):
                self.assertGreaterEqual(pglook.contrast(back, lk.dim), 3.5, c)
            self.assertGreaterEqual(pglook.contrast(lk.card_hi, lk.ink), 4.5, c)
            self.assertGreaterEqual(pglook.contrast(lk.panel, lk.accent), 3, c)

    def test_odd_shaped_covers_keep_their_shape(self):
        cover = look.load_cover(cover_bytes((300, 900), (250, 250, 250)))
        self.assertEqual(cover.size, (480, 480))
        self.assertGreater(cover.getpixel((240, 240))[0], 240)
        self.assertLess(cover.getpixel((20, 240))[0], 160, "a darker copy either side")

    def test_wrapping(self):
        font = pglook.Font(40, 750)
        lines = pglook.wrap("Have Yourself a Merry Little Christmas and Then Quite a Lot More Besides", font, 428, 2)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[1].endswith("…"))
        for text in lines + pglook.wrap("Llanfairpwllgwyngyllgogerychwyrndrobwll", font, 428, 2):
            self.assertLessEqual(font.size(text)[0], 428)

    def test_letters_figtree_lacks_come_from_dejavu(self):
        self.assertTrue(pglook._in_figtree("é"))
        self.assertFalse(pglook._in_figtree("Ж"))


if __name__ == "__main__":
    unittest.main()
