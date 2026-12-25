"""Off-Pi tests for Today: which cards and which sentence, and its screen when pygame is installed.

No network: the other apps' data is made up here (each has its own tests for fetching it).
"""
import itertools
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "common"), os.path.join(ROOT, "apps", "today")]
import today_data as td  # noqa: E402
try:
    import pygame
    import switcher
    import today_display
    from PIL import Image
except ImportError:
    today_display = None

TUE = datetime(2027, 1, 5, 7, 40, tzinfo=td.LOCAL)
SAT = datetime(2027, 1, 2, 16, 12, tzinfo=td.LOCAL)
KEYS = ("weather", "trains", "line", "power", "fpl", "deadline", "word", "picture", "floods")


def weather(now, codes=(3,), chance=80, low=4):
    start = now.replace(minute=0)
    hours = [{"time": start + timedelta(hours=i), "weather_code": codes[i % len(codes)], "is_day": 1, "temperature_2m": 6.4,
              "precipitation_probability": chance} for i in range(24)]
    day = {"date": now.date(), "weather_code": 3, "temperature_2m_max": 9.2, "temperature_2m_min": low, "wind_speed_10m_max": 11,
           "wind_direction_10m_dominant": 225, "sunrise": now.replace(hour=8, minute=5), "sunset": now.replace(hour=16, minute=5)}
    return {"current": {"weather_code": codes[0]}, "ahead": hours, "today": day, "tomorrow": dict(day, date=now.date() + timedelta(days=1))}


def power(now, wait=0):
    start = now.replace(minute=0) + timedelta(hours=wait)
    periods = [{"start": now.replace(minute=0) + timedelta(minutes=30 * i), "end": now.replace(minute=30) + timedelta(minutes=30 * i),
                "forecast": 50 + i} for i in range(48)]
    return {"best": {"start": start, "end": start + timedelta(hours=3), "avg": 60}, "periods": periods}


def trains(now, n=4):
    return {"title": "To London", "next": [{"vehicle": i, "time": now + timedelta(minutes=6 + 15 * i), "dest": "Abbey Wood",
                                            "platform": "4" if i else "", "direction": "inbound"} for i in range(n)]}


FPL = {"points": 43, "phase": "live", "playing": 7, "to_play": 1,
       "top": [{"name": "Haaland", "shown": 16}, {"name": "Alexander-Arnold", "shown": 8}]}
WORD = {"word": "genial", "short": "cheerful", "meaning": [{"runs": [("Genial", True), (" means cheerful.", False)], "example": False}]}


def facts(now, **kw):
    out = dict.fromkeys(KEYS)
    out.update(weather=weather(now), trains=trains(now), power=power(now, 5), word=WORD, floods=[])
    return dict(out, **kw)


class TestChoosing(unittest.TestCase):
    def test_cards_through_the_day(self):
        for now, want in ((TUE, ["trains", "day", "word"]), (SAT.replace(hour=9), ["day", "word", "power"]),
                          (TUE.replace(hour=13), ["day", "power", "word"]), (TUE.replace(hour=21), ["power", "tomorrow", "word"]),
                          (TUE.replace(hour=2), ["power", "tomorrow", "word"])):
            self.assertEqual(td.pick(facts(now), now), want, now)

    def test_a_match_goes_first(self):
        self.assertEqual(td.pick(facts(SAT, fpl=FPL), SAT)[0], "fpl")

    def test_what_is_missing_is_passed_over(self):
        self.assertEqual(td.pick(facts(TUE, trains=None), TUE), ["day", "word", "power"])
        self.assertEqual(td.pick(dict.fromkeys(KEYS), TUE), [])


class TestSentence(unittest.TestCase):
    def say(self, now, **kw):
        return td.sentence(facts(now, **kw), now)

    def test_most_important_first(self):
        flood = [{"severity": "Flood warning", "level": 2, "area": "", "message": ""}]
        wet = weather(TUE, (61,))
        self.assertIn("Flood warning", self.say(TUE, floods=flood, line="Severe Delays", fpl=FPL))
        self.assertEqual(self.say(TUE, line="Severe Delays", weather=wet), "Elizabeth line: severe delays.")
        self.assertEqual(self.say(SAT, fpl=FPL, weather=wet), "43 points so far. Haaland leads with 16.")
        self.assertEqual(self.say(TUE, deadline=TUE + timedelta(hours=3), weather=wet), "FPL deadline in 3 hours: is your team set?")

    def test_rain(self):
        self.assertEqual(self.say(TUE, weather=weather(TUE, (61,))), "Take a coat: rain for the rest of the day.")
        self.assertEqual(self.say(TUE, weather=weather(TUE, (61, 61, 61) + (3,) * 21)), "Take a coat: rain until 10:00.")
        self.assertEqual(self.say(TUE, weather=weather(TUE, (3, 3, 71, 71) + (3,) * 20)), "Take a coat: snow 09:00 to 11:00.")
        self.assertEqual(self.say(TUE, weather=weather(TUE, (61,), chance=20)), "Little sign of rain today, high of 9°.")
        self.assertNotIn("coat", self.say(TUE.replace(hour=21), weather=weather(TUE.replace(hour=21), (61,))))

    def test_evening(self):
        now = TUE.replace(hour=21)
        self.assertEqual(self.say(now, power=power(now, 16)), "Hold the dishwasher: power is greenest tomorrow at 13:00.")
        self.assertEqual(self.say(now, power=power(now, 2)), "Hold the dishwasher: power is greenest at 23:00.")
        self.assertEqual(self.say(now, power=power(now, 0)), "Good time for the dishwasher: power is at its greenest.")
        self.assertEqual(self.say(now, weather=weather(now, low=-3)), "Frost tonight, down to -3°.")

    def test_nothing_known(self):
        self.assertEqual(td.sentence(dict.fromkeys(KEYS), TUE), "")


class TestSources(unittest.TestCase):
    def test_empty_stores_give_no_facts_and_no_errors(self):
        with mock.patch.object(td, "STATE", tempfile.mkdtemp()), mock.patch("builtins.print") as said:
            s = td.Sources()
            self.assertEqual(s.facts(TUE), dict.fromkeys(KEYS))
            s.stamp()
        said.assert_not_called()

    def test_one_apps_trouble_is_its_own(self):
        with mock.patch.object(td, "STATE", tempfile.mkdtemp()), mock.patch("builtins.print"):
            s = td.Sources()
            s.stores["word"] = mock.Mock(words=lambda: [WORD])
            s.stores["power"] = None
            f = s.facts(TUE)
        self.assertEqual((f["word"], f["power"]), (WORD, None))


@unittest.skipUnless(today_display, "pygame not installed")
class TestScreen(unittest.TestCase):
    def setUp(self):
        self.facts = {}
        self.app = today_display.TodayDisplay(mock.Mock(facts=lambda now: self.facts, stamp=lambda: 0), pygame.Surface((480, 800)))

    def show(self, now, **kw):
        self.facts = facts(now, **kw)
        self.app.draw(now)
        self.assertEqual(self.app.warned, set(), "every card drew")
        return [b for b in self.app.buttons if b.startswith("open:")]

    def test_draws_and_opens(self):
        path = os.path.join(tempfile.mkdtemp(), "picture")
        Image.new("RGB", (900, 700), (40, 60, 120)).save(path, "JPEG")
        pic = {"title": "A Very Long Title About a Nebula and Everything Near It, Twice Over", "path": path, "date": "2027-01-05"}
        self.assertEqual(self.show(TUE), ["open:departures", "open:weather", "open:wotd"])
        self.assertEqual(self.show(TUE.replace(hour=13), picture=pic), ["open:weather", "open:energy", "open:apod"])
        self.assertEqual(self.show(TUE.replace(hour=21), picture=pic), ["open:energy", "open:weather", "open:apod"])
        self.assertEqual(self.show(SAT, fpl=FPL)[0], "open:fpl")
        with mock.patch.object(switcher, "open_app") as opened:
            self.app.tap(self.app.buttons["open:fpl"].center)
        opened.assert_called_once_with("fpl")

    def test_one_train_or_one_due(self):
        self.show(TUE, trains=trains(TUE, 1))
        self.show(TUE, trains=trains(TUE - timedelta(minutes=6)))
        self.show(TUE, trains=trains(TUE + timedelta(hours=2)))

    def test_fits(self):
        combos = {c for order in td.ORDER.values() for n in (1, 2, 3) for c in itertools.combinations(("fpl",) + order, n)}
        for cards in combos:
            hs = today_display.heights(cards)
            self.assertLessEqual(sum(hs) + today_display.GAP * (len(hs) - 1), today_display.FOOT - today_display.TOP)
            self.assertTrue(all(h >= today_display.CARDS[c][1] for h, c in zip(hs, cards)), (cards, hs))

    def test_nothing_yet(self):
        self.facts = dict.fromkeys(KEYS)
        self.app.draw(TUE)

    def test_starts_dimmed_when_nobody_is_about(self):
        with mock.patch.object(switcher, "came_from_idle", lambda: True):
            app = today_display.TodayDisplay(mock.Mock(stamp=lambda: 0, facts=lambda now: self.facts), pygame.Surface((480, 800)))
        app.tick()
        self.assertTrue(app.dimmed)

    def test_never_gives_way_to_itself(self):
        self.facts = facts(TUE)
        self.app.last_touch -= 9999
        with mock.patch.object(switcher, "hand_over") as over:
            self.app.frame(TUE)
        over.assert_not_called()


if __name__ == "__main__":
    unittest.main()
