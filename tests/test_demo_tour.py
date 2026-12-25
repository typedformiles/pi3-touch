"""The demo tour's tap positions (mac/demo_tour.py) still land on what they're meant to."""
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(ROOT, d) for d in ("tests", "common", "launcher", "mac")]

import demo_tour  # noqa: E402
import launcher  # noqa: E402
import test_moode  # noqa: E402
import test_weather  # noqa: E402
import test_world_clock  # noqa: E402


class TestTour(unittest.TestCase):
    def hit(self, app, pos):
        """The button at a position on the app's last frame."""
        return next((n for n, r in app.buttons.items() if r.collidepoint(pos)), None)

    def test_menu(self):
        cfg = launcher.load_config()
        for name, app_id in (("moode", "moode-remote"), ("weather", "weather"), ("clock", "world-clock")):
            x, y = demo_tour.TILE[name]
            self.assertEqual(launcher.app_at(cfg, 0, x / 480, y / 800)["id"], app_id)
        x, y = demo_tour.MENU_EDGE
        self.assertIsNone(launcher.app_at(cfg, 0, x / 480, y / 800))

    @unittest.skipUnless(test_weather.weather_display, "pygame not installed")
    def test_weather(self):
        screens = test_weather.TestScreens()
        screens.setUp()
        screens.fill()
        app, wd, at = screens.app, test_weather.weather_display, demo_tour.WEATHER
        app.loc_i = 1                                   # at the coast
        with test_weather.mock.patch.object(wd, "HOME_REQUEST", os.path.join(ROOT, "request-home")):
            app.draw(screens.now)
            self.assertEqual([self.hit(app, at[k]) for k in ("wind", "hours", "tide", "home")],
                             ["page:Wind", "page:Week", "page:Tides", "home"])
            app.page = "Tides"
            app.draw(screens.now)
            self.assertEqual([self.hit(app, at[k]) for k in ("back", "home")], ["back", "home"])

    @unittest.skipUnless(getattr(test_world_clock, "world_clock", None), "pygame not installed")
    def test_world_clock(self):
        screens = test_world_clock.TestScreen()
        screens.setUp()
        app, wc, at = screens.app, test_world_clock.world_clock, demo_tour.CLOCK
        names = [c["name"].lower() for c in test_world_clock.CITIES]
        with test_weather.mock.patch.object(wc.pgapp, "HOME_REQUEST", os.path.join(ROOT, "request-home")):
            app.draw(screens.now)
            for city in ("london", "tokyo", "dubai", "sydney"):
                self.assertEqual(self.hit(app, at[city]), f"city{names.index(city)}")
            app.open_city(0)
            app.draw(screens.now)
            self.assertEqual([self.hit(app, p) for p in (at["back"], at["home"], *at["tabs"])],
                             ["back", "home"] + [f"page:{p}" for p in wc.PAGES])

    @unittest.skipUnless(getattr(test_moode, "md", None), "pygame not installed")
    def test_moode(self):
        t = next(c for c in vars(test_moode).values()
                 if isinstance(c, type) and issubclass(c, unittest.TestCase) and hasattr(c, "controls"))()
        t.setUp()
        app, at = t.app, demo_tour.MOODE

        def tap(pos):
            app.touch_down(pos)
            app.touch_up(pos)
            app._drawn = None
            app.frame()

        app.frame()
        tap(at["cover"])
        self.assertTrue(app.controls_up())
        tap(at["up_next"])
        self.assertEqual(app.tab, test_moode.md.TABS[1])
        tap(at["row2"])
        self.assertIsNotNone(app.sheet)
        tap(at["close"])
        self.assertIsNone(app.sheet)
        tap(at["tabs"][2])
        self.assertEqual(app.tab, test_moode.md.TABS[2])
        tap(at["tabs"][0])
        self.assertEqual(app.tab, "Now")
        self.assertTrue(app.jobs.empty(), "the tour never plays or changes anything")


if __name__ == "__main__":
    unittest.main()
