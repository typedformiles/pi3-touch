"""Text for the pygame apps (common/pglook.py): cutting, wrapping, fitting, missing letters."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
try:
    import pglook
except ImportError:
    pglook = None

WORDS = "It was the best of times, it was the worst of times, it was the age of wisdom"


@unittest.skipUnless(pglook, "pygame not installed")
class TestText(unittest.TestCase):
    def setUp(self):
        self.font = pglook.Font(20, 550)

    def test_truncate(self):
        self.assertEqual(pglook.truncate("Short", self.font, 200), "Short")
        cut = pglook.truncate(WORDS, self.font, 200)
        self.assertTrue(cut.endswith("…") and WORDS.startswith(cut[:-1].rstrip()))
        self.assertLessEqual(self.font.size(cut)[0], 200)

    def test_wrap_keeps_every_word_and_fits(self):
        lines = pglook.wrap(WORDS, self.font, 180)
        self.assertEqual(" ".join(lines), WORDS)
        self.assertTrue(all(self.font.size(s)[0] <= 180 for s in lines))
        self.assertEqual(len(pglook.wrap(WORDS, self.font, 180, 2)), 2)

    def test_fitted_takes_the_biggest_that_fits(self):
        fonts = [pglook.Font(px, 550) for px in (60, 30, 12)]
        for height in (90, 400):
            f, lines, lh = pglook.fitted(WORDS, fonts, 300, height)
            self.assertLessEqual(len(lines) * lh, height)
        self.assertIs(pglook.fitted("Hi", fonts, 300, 200)[0], fonts[0])

    def test_symbols_the_font_lacks_still_draw(self):
        for s in ("♥ Winner", "ˈzē-nəth", "São Paulo"):
            self.assertEqual(self.font.render(s, True, (255, 255, 255)).get_width(), self.font.size(s)[0])
            self.assertGreater(self.font.size(s)[0], 40)


if __name__ == "__main__":
    unittest.main()
