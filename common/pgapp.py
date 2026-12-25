"""What the full-screen pygame apps share: the top row, tabs, touch, dimming and the main loop.

An app is a class that draws itself and says what it depends on:

    class Weather(App):
        title = "Weather"
        pages = ["Now", "Week"]                    tabs or views; leave out for a single screen
        def paint(self, now): ...                  draw everything, filling self.buttons
        def state(self, now): ...                  anything that changes the picture (see look())
        def tapped(self, hit, pos): ...            a button's name, or None
    Weather().run()

Import this before pygame: it points SDL at the panel when there's no desktop.
"""
import os
import time
from datetime import datetime

# Use KMS/DRM driver on headless Pi (set before pygame.init)
if "DISPLAY" not in os.environ and "WAYLAND_DISPLAY" not in os.environ:
    os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
    os.environ.setdefault("SDL_KMSDRM_DEVICE_INDEX", "0")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402
import pgscreen  # noqa: E402
import switcher  # noqa: E402
from pglook import WHITE, Font, contrast, disc, icon, rounded, truncate  # noqa: E402

SCREEN_W, SCREEN_H = 480, 800
POLL = 0.05                 # seconds between checks for touches, new data and the time
DIM_AFTER = 300             # seconds of inactivity before dimming (5 min)
DIM_BRIGHTNESS = 120        # 0-255 (higher = brighter when dimmed)
CYCLE_IDLE = 60             # with cycle_seconds set: start turning pages after this idle time
SWIPE = 80                  # px of sideways travel that counts as a swipe
HOME_REQUEST = "/run/pi3-touch/request-home"   # Pi3 Touch launcher picks this up

# ── Layout (portrait 480x800) ─────────────────────────────────────────────────
PAD    = 26             # text on the background
CARD_X = 14             # cards run a little wider than the text
CARD_W = SCREEN_W - 2 * CARD_X
LEFT, RIGHT = 32, 448   # text inside a card
TOP_H  = 62             # the top row's buttons
TABS_Y = 738
INK    = (22, 24, 34)   # text on a light colour


def ink_on(colour):
    """White or near-black, whichever reads better on a colour."""
    return WHITE if contrast(WHITE, colour) > contrast(INK, colour) else INK


class App:
    title = ""
    pages = []
    soft = (222, 228, 240)              # second-rank text
    accent = WHITE                      # the chosen tab's line
    rests = True                        # gives way to Today once left alone (see switcher)
    cycle_seconds = 0                   # turn the pages by itself this often once left alone (0: don't)

    def __init__(self, screen=None):
        if screen is None:
            self.display = pgscreen.Display(SCREEN_W, SCREEN_H, self.title)
            screen = self.display.surface
        else:
            self.display = None
            pygame.font.init()
        self.screen = screen
        self.fonts = {}
        self.page = self.pages[0] if self.pages else None
        self.last_touch = self.last_cycle = time.time()
        self.dimmed = False
        self.sleeping = False
        self.down = None            # where the current touch started
        self.buttons = {}           # name -> Rect, rebuilt every frame
        self.drawn = None           # look() of the frame on screen

    # ── For each app ──────────────────────────────────────────────────────────

    def paint(self, now):
        """Draw the whole screen (dimming is put on top afterwards)."""

    def state(self, now):
        """What the picture depends on, beyond the page, dimming and the minute."""
        return ()

    def tapped(self, hit, pos):
        """A tap that wasn't sleep, home or a tab: the button's name, or None."""

    def swiped(self, step):
        """A sideways swipe: 1 for leftwards (on), -1 for rightwards (back)."""
        self.turn_page(step)

    def tick(self):
        """Idle bookkeeping."""
        self.dimmed = self.idle() > DIM_AFTER
        if self.cycle_seconds and self.idle() > CYCLE_IDLE and time.time() - self.last_cycle > self.cycle_seconds:
            self.last_cycle = time.time()
            self.turn_page(1)

    def now(self):
        return datetime.now()

    def idle(self):
        return time.time() - self.last_touch

    # ── Drawing ───────────────────────────────────────────────────────────────

    def font(self, px, weight=550):
        if (px, weight) not in self.fonts:
            self.fonts[px, weight] = Font(px, weight)
        return self.fonts[px, weight]

    def text(self, s, font, colour, pos, anchor="topleft"):
        surf = font.render(s, True, colour)
        rect = surf.get_rect(**{anchor: pos})
        self.screen.blit(surf, rect)
        return rect

    def line(self, s, font, colour, x, baseline, align="left"):
        """Text sitting on a baseline: from x, ending at x ("right") or centred on it ("mid")."""
        anchor = {"left": "topleft", "right": "topright", "mid": "midtop"}[align]
        return self.text(s, font, colour, (x, baseline - font.ascent(s)), anchor)

    def fit(self, s, width, sizes, weight=650):
        """The biggest of these sizes that gets s into width (or the smallest there is)."""
        return next((f for f in (self.font(px, weight) for px in sizes) if f.size(s)[0] <= width),
                    self.font(sizes[-1], weight))

    def card(self, x, y, w, h, radius=22, alpha=28, colour=WHITE):
        """A pane of lighter background."""
        self.screen.blit(rounded(w, h, radius, colour, alpha), (x, y))
        return pygame.Rect(x, y, w, h)

    def put(self, surf, cx, cy):
        return self.screen.blit(surf, surf.get_rect(center=(round(cx), round(cy))))

    def pill(self, name, rect, label, fill=None, font=None, ink=None, radius=None):
        """A button with rounded ends: solid in a colour, or see-through."""
        r = pygame.Rect(rect)
        self.card(*r, radius or r.h // 2, 255 if fill else 40, fill or WHITE)
        self.text(label, font or self.font(19, 650), ink or (ink_on(fill) if fill else WHITE), r.center, "center")
        self.buttons[name] = r
        return r

    def draw_top(self, now, back=None, label=None):
        """The clock, or a way back (back: where to); then sleep and Home."""
        f = self.font(24, 700)
        if back:
            self.put(icon("back", 26, WHITE), PAD + 8, 35)
            self.line(truncate(back, f, 290), f, WHITE, 54, 44)
            self.buttons["back"] = pygame.Rect(0, 0, 340, TOP_H)
        else:
            self.line(label or now.strftime("%H:%M"), f, WHITE, PAD, 44)
        x = SCREEN_W - PAD - 12
        if os.path.isdir(os.path.dirname(HOME_REQUEST)):     # only when the launcher is installed
            self.put(icon("home", 28, WHITE), x, 35)
            self.buttons["home"] = pygame.Rect(x - 27, 0, 54, TOP_H)
            x -= 54
        self.put(icon("moon", 26, WHITE), x, 35)
        self.buttons["sleep"] = pygame.Rect(x - 27, 0, 54, TOP_H)

    def draw_dots(self, n, i, x=PAD, y=112):
        """A dot for each place to swipe to, from x; nothing if there's only one."""
        for k in range(n if n > 1 else 0):
            self.put(rounded(9, 9, 4, WHITE) if k == i else rounded(7, 7, 3, WHITE, 130), x + 5 + k * 16, y)

    def draw_pager(self, pages, i, y=764):
        """"Newer" and "Older" along the bottom (buttons "up" and "down"), a dot per page between."""
        self.draw_dots(pages, i, SCREEN_W // 2 - pages * 8, y)
        f = self.font(19, 650)
        if i > 0:
            self.put(icon("back", 26, WHITE), PAD + 8, y)
            self.line("Newer", f, WHITE, PAD + 28, y + 7)
            self.buttons["up"] = pygame.Rect(0, y - 30, 150, 66)
        if i + 1 < pages:
            self.chevron(SCREEN_W - PAD - 8, y, 26)
            self.line("Older", f, WHITE, SCREEN_W - PAD - 28, y + 7, "right")
            self.buttons["down"] = pygame.Rect(SCREEN_W - 150, y - 30, 150, 66)

    def draw_tabs(self, labels=None):
        """The pages along the bottom, as buttons "page:<name>" (labels: other words for them)."""
        self.screen.blit(rounded(SCREEN_W, SCREEN_H - TABS_Y + 30, 24, (0, 0, 0), 120), (0, TABS_Y))
        w = SCREEN_W / len(self.pages)
        for i, p in enumerate(self.pages):
            r = pygame.Rect(round(i * w), TABS_Y, round(w), SCREEN_H - TABS_Y)
            on = p == self.page
            if on:
                self.screen.blit(rounded(r.w - 60, 4, 2, self.accent), (r.x + 30, TABS_Y))
            self.text((labels or {}).get(p, p), self.font(20, 700 if on else 550), WHITE if on else self.soft,
                      (r.centerx, r.centery + 1), "center")
            self.buttons[f"page:{p}"] = r

    def chevron(self, x, cy, size=20, colour=WHITE):
        """Tap for more."""
        self.put(pygame.transform.flip(icon("back", size, colour), True, False), x, cy)

    def draw_message(self, line1, line2="", y=420):
        """Something to say in the middle of an empty screen."""
        self.text(line1, self.fit(line1, SCREEN_W - 2 * PAD, (22, 20, 18), 600), WHITE, (SCREEN_W // 2, y), "center")
        if line2:
            self.text(line2, self.fit(line2, SCREEN_W - 2 * PAD, (17, 15, 13), 550), self.soft,
                      (SCREEN_W // 2, y + 34), "center")

    def mark(self, good, cx, cy, size, colour):
        """A tick or a cross in a disc."""
        self.put(disc(size, colour), cx, cy)
        self.put(icon("tick" if good else "cross", round(size * .56), ink_on(colour)), cx, cy)

    def draw(self, now=None):
        self.buttons = {}
        self.paint(now or self.now())
        if self.sleeping or self.dimmed:                      # darken in place (no alpha layer)
            level = 10 if self.sleeping else DIM_BRIGHTNESS
            self.screen.fill((level, level, level), special_flags=pygame.BLEND_MULT)

    # ── Touch ─────────────────────────────────────────────────────────────────

    def turn_page(self, step):
        if self.pages:
            self.page = self.pages[(self.pages.index(self.page) + step) % len(self.pages)]

    def touch_down(self, pos):
        self.down = pos

    def touch_up(self, pos):
        """A touch ended: a sideways swipe, or else a tap where it started."""
        start, self.down = self.down or pos, None
        dx, dy = pos[0] - start[0], pos[1] - start[1]
        if abs(dx) > SWIPE and abs(dx) > abs(dy) and not (self.sleeping or self.dimmed):
            self.last_touch = time.time()
            self.swiped(-1 if dx > 0 else 1)
        else:
            self.tap(start)

    def wake(self):
        """Note a touch. True if all it did was wake the screen."""
        self.last_touch = time.time()
        asleep = self.sleeping or self.dimmed
        self.sleeping = self.dimmed = False
        return asleep

    def tap(self, pos):
        if self.wake():
            return
        hit = next((name for name, r in self.buttons.items() if r.collidepoint(pos)), None)
        if hit == "sleep":
            self.sleeping = True
        elif hit == "home":
            try:
                open(HOME_REQUEST, "w").close()
            except OSError as e:
                print(f"[home] can't request menu: {e}", flush=True)
        elif hit and hit.startswith("page:"):
            self.page = hit[5:]
        else:
            self.tapped(hit, pos)

    # ── Main loop ─────────────────────────────────────────────────────────────

    def look(self, now):
        """Everything on screen depends on this."""
        return (self.page, self.dimmed, self.sleeping, now.strftime("%Y-%m-%d %H:%M"), self.state(now))

    def frame(self, now=None):
        """Redraw only if something on screen would change (a Pi 3 at 10 FPS runs warm).
        Returns True if it drew."""
        now = now or self.now()
        self.tick()
        if self.rests:
            switcher.hand_over(self.idle(), self.sleeping)
        if self.look(now) == self.drawn:
            return False
        self.draw(now)
        self.drawn = self.look(now)
        return True

    def handle(self, event):
        """One pygame event. Returns False to quit."""
        if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
            return False
        # SDL also turns touches into mouse events; take the finger ones only
        if event.type == pygame.FINGERDOWN:
            self.touch_down(self.display.point(event))
        elif event.type == pygame.FINGERUP:
            self.touch_up(self.display.point(event))
        elif event.type == pygame.MOUSEBUTTONDOWN and not getattr(event, "touch", False):
            self.touch_down(self.display.point(event))
        elif event.type == pygame.MOUSEBUTTONUP and not getattr(event, "touch", False):
            self.touch_up(self.display.point(event))
        return True

    def run(self):
        while True:
            for event in pygame.event.get():
                if not self.handle(event):
                    pygame.quit()
                    return
            if self.frame():
                self.display.present()
            # Plain sleep: SDL's event.wait() spins on KMS/DRM (no native wait), costing ~8% CPU
            time.sleep(POLL)
