"""Off-Pi tests for the River app: the sums, fetching, and its screens when pygame is installed.

No network: the Environment Agency's service is faked.
"""
import os
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "common"), os.path.join(ROOT, "apps", "river")]
import river_data as rd  # noqa: E402
try:
    import pygame
    import river_display
except ImportError:
    river_display = None

NOW = datetime(2026, 12, 25, 21, 20, tzinfo=rd.LOCAL)
NORMAL = [2.27, 3.55]


def readings(level=lambda h: 2.33, hours=96):
    """The service's reply: a reading every 15 minutes, level(hours ago)."""
    end = NOW.astimezone(rd.UTC).replace(minute=15)
    return {"items": [{"dateTime": f"{end - timedelta(minutes=15 * i):%Y-%m-%dT%H:%M:%SZ}", "value": level(i / 4)}
                      for i in range(hours * 4)]}


def flood(level, name="Flood alert"):
    return {"severity": name, "severityLevel": level, "description": "River Thames at Maidenhead", "message": "Levels  are high.\n\nTake care."}


class FakeService:
    def __init__(self):
        self.calls, self.level, self.floods, self.fail = [], readings(), {"items": []}, set()

    def __call__(self, url):
        part = "floods" if "/floods" in url else "flow" if "-flow-" in url else "level"
        self.calls.append(part)
        if part in self.fail:
            raise urllib.error.URLError("timed out")
        return {"floods": self.floods, "flow": readings(lambda h: 40, 6), "level": self.level}[part]


class TestSums(unittest.TestCase):
    def test_readings_in_order_without_the_gaps(self):
        raw = readings(hours=1)
        raw["items"][1]["value"] = None
        raw["items"][2]["value"] = [2.3, 2.4]           # it does this now and then
        got = rd.parse_readings(raw)
        self.assertEqual(len(got), 2)
        self.assertLess(got[0][0], got[1][0])

    def test_rate(self):
        self.assertAlmostEqual(rd.rate(rd.parse_readings(readings(lambda h: 3 - h * .03))), 3, places=3)
        self.assertAlmostEqual(rd.rate(rd.parse_readings(readings(lambda h: 3 + h * .02))), -2, places=3)
        self.assertIsNone(rd.rate(rd.parse_readings(readings(hours=1))))
        self.assertIsNone(rd.rate([]))

    def test_headline(self):
        for level, rate, words in ((2.33, .1, "Low, and barely moving"), (2.9, None, "Normal"), (3.4, 3.2, "High, up 3 cm an hour"),
                                   (3.62, -.6, "Very high, down 1 cm an hour"), (1.9, 0, "Very low, and barely moving")):
            self.assertEqual(rd.headline(level, NORMAL, rate), words)

    def test_beside_normal(self):
        self.assertEqual(rd.beside_normal(3.62, NORMAL), "7 cm above the top of normal")
        self.assertEqual(rd.beside_normal(2.2, NORMAL), "7 cm below the bottom of normal")
        self.assertIsNone(rd.beside_normal(3, NORMAL))

    def test_floods_worst_first_and_only_those_in_force(self):
        got = rd.parse_floods({"items": [flood(4, "Warning no longer in force"), flood(3), flood(2, "Flood warning")]})
        self.assertEqual([f["severity"] for f in got], ["Flood warning", "Flood alert"])
        self.assertEqual(got[0]["message"], "Levels are high.\nTake care.")

    def test_pool_time(self):
        self.assertEqual(rd.pool_time(40), "every 62 seconds")
        self.assertEqual(rd.pool_time(5), "every 8 minutes")


class TestStore(unittest.TestCase):
    def setUp(self):
        self.net, self.t, self.dir = FakeService(), [NOW.timestamp()], tempfile.mkdtemp()
        self.store = self.make()

    def make(self, **kw):
        return rd.Store(rd.load_config(), self.dir, self.net, lambda: self.t[0], **kw)

    def test_fetches_when_due_and_keeps(self):
        self.assertEqual(self.store.refresh(), 3)
        self.assertEqual(self.store.refresh(), 0)
        self.t[0] += rd.FETCH_EVERY
        self.assertEqual(self.store.refresh(), 3)
        self.assertEqual(self.make().get("level")[-1][1], 2.33, "read back from disk")

    def test_a_failure_keeps_the_old_reading_and_waits(self):
        self.store.refresh()
        self.net.fail = {"level"}
        self.t[0] += rd.FETCH_EVERY
        self.store.refresh()
        self.assertEqual((self.store.get("level")[-1][1], self.store.error()), (2.33, "too slow"))
        self.assertEqual(self.store.refresh(), 0)
        self.net.fail = set()
        self.t[0] += rd.RETRY_AFTER
        self.store.refresh()
        self.assertIsNone(self.store.error())

    def test_only_the_parts_asked_for(self):
        self.make(parts=("floods",)).refresh()
        self.assertEqual(self.net.calls, ["floods"])


@unittest.skipUnless(river_display, "pygame not installed")
class TestScreens(TestStore):
    def setUp(self):
        super().setUp()
        self.app = river_display.RiverDisplay(self.store, rd.load_config(), pygame.Surface((480, 800)))

    def test_waiting_then_the_river(self):
        self.app.draw(NOW)
        self.store.refresh()
        self.app.draw(NOW)
        self.app.draw(NOW.replace(hour=12))
        self.assertNotIn("floods", self.app.buttons)

    def test_every_height_draws(self):
        for level in (0, 1.2, 2.0, 2.27, 3, 3.56, 3.9, 5):
            self.net.level = readings(lambda h: level)
            self.t[0] += rd.FETCH_EVERY
            self.store.refresh()
            self.app.draw(NOW)
            self.assertTrue(river_display.HEAD <= self.app.y_of(level) <= river_display.FOOT)

    def test_read_a_warning(self):
        self.net.floods = {"items": [flood(3), flood(2, "Flood warning")]}
        self.store.refresh()
        self.app.frame(NOW)
        self.app.tap(self.app.buttons["floods"].center)
        self.assertEqual(self.app.reading, 0)
        self.assertTrue(self.app.frame(NOW))
        self.app.swiped(1)
        self.assertEqual(self.app.reading, 1)
        self.app.frame(NOW)
        self.app.tap(self.app.buttons["back"].center)
        self.assertIsNone(self.app.reading)

    def test_a_warning_that_ends_while_being_read(self):
        self.net.floods = {"items": [flood(3)]}
        self.store.refresh()
        self.app.reading = 0
        self.net.floods = {"items": []}
        self.t[0] += rd.FETCH_EVERY
        self.store.refresh()
        self.app.frame(NOW)
        self.assertIsNone(self.app.reading)

    def test_draws_only_on_change(self):
        self.store.refresh()
        self.assertTrue(self.app.frame(NOW))
        self.assertFalse(self.app.frame(NOW))


if __name__ == "__main__":
    unittest.main()
