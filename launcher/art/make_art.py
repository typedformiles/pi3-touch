#!/usr/bin/env python3
"""Render the launcher's menu pages and countdown banners from apps.json (needs Pillow).

Outputs menu-<page>.{png,rgb.gz} (480x800: a wide tile, then a cols x rows grid), a darker
menu-<page>-dim for behind the countdown, and banner-<app id>.{png,rgb.gz} (480 x
banner_height). Each app has an icon and a pair of colours below, by app id. The countdown bar
itself is drawn live by launcher.py, which works out the same tile positions: tile_rects().
"""
import gzip
import glob
import math
import os
import sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import launcher  # noqa: E402

FIGTREE = os.path.join(HERE, "..", "..", "common", "fonts", "Figtree.ttf")
W, H = 480, 800
S = 4                       # everything is drawn at this many times its size, then shrunk
BG = ((20, 16, 34), (8, 6, 16))
WHITE = (255, 255, 255); TXT = (240, 236, 250); CARD = (24, 14, 46); EDGE = (90, 150, 180); LILAC = (196, 155, 255); VIOLET = (126, 12, 247)
RADIUS = launcher.TILE_RADIUS

# Each app's tile: top left and bottom right colours
COLOURS = {"moode-remote": ((226, 72, 120), (92, 30, 120)), "weather": ((66, 152, 226), (24, 84, 166)),
           "departures": ((58, 92, 160), (26, 46, 98)), "world-clock": ((66, 72, 150), (30, 32, 84)),
           "energy": ((34, 120, 92), (12, 66, 56)), "planes": ((22, 96, 120), (10, 48, 72)),
           "fpl": ((92, 14, 98), (48, 0, 54)), "pihole": ((128, 44, 74), (70, 20, 46)),
           "wotd": ((140, 96, 64), (82, 50, 34)), "apod": ((52, 44, 104), (16, 14, 44)),
           "trivia": ((190, 84, 48), (122, 44, 30)), "swifty": ((196, 112, 170), (120, 58, 130)),
           "booth-display": ((112, 74, 190), (66, 38, 128)), "today": ((250, 150, 84), (104, 52, 140)),
           "river": ((40, 134, 170), (14, 60, 104)), "sleeve": ((206, 66, 96), (96, 26, 84))}
PLAIN = ((70, 66, 110), (36, 32, 66))       # an app with no colours yet


def font(size, weight=800):
    f = ImageFont.truetype(FIGTREE, round(size))
    f.set_variation_by_axes([weight])
    return f


def save(im, name):
    im.save(os.path.join(HERE, name + ".png"))
    with gzip.GzipFile(os.path.join(HERE, name + ".rgb.gz"), "wb", mtime=0) as g:
        g.write(im.tobytes())


# ── Tile icons: drawn 4x size on a transparent canvas, then scaled down (anti-aliasing) ──

def icon_booth(d, s):                       # a screen on a stand, showing a play mark
    d.rounded_rectangle([s * .12, s * .2, s * .88, s * .7], radius=s * .06, outline=LILAC, width=round(s * .06))
    d.polygon([(s * .43, s * .34), (s * .43, s * .56), (s * .62, s * .45)], fill=TXT)
    d.rectangle([s * .46, s * .7, s * .54, s * .8], fill=LILAC)
    d.rounded_rectangle([s * .32, s * .78, s * .68, s * .85], radius=s * .03, fill=LILAC)


def icon_moode(d, s):                       # two beamed quavers
    w = round(s * .06)
    for x in (.3, .68):
        d.ellipse([s * (x - .14), s * .64, s * (x + .04), s * .8], fill=TXT)
        d.rectangle([s * (x + .01), s * .25, s * (x + .01) + w, s * .72], fill=TXT)
    d.polygon([(s * .31, s * .2), (s * .75, s * .1), (s * .75, s * .2), (s * .31, s * .3)], fill=LILAC)


def icon_weather(d, s):                     # sun behind a cloud
    cx, cy, r = s * .36, s * .38, s * .14
    for i in range(8):
        a = math.radians(i * 45)
        d.line([(cx + math.cos(a) * r * 1.4, cy + math.sin(a) * r * 1.4),
                (cx + math.cos(a) * r * 1.95, cy + math.sin(a) * r * 1.95)], fill=(250, 196, 64), width=round(s * .045))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(250, 196, 64))
    for bx, by, br in ((.4, .64, .14), (.58, .55, .2), (.76, .66, .12)):
        d.ellipse([s * (bx - br), s * (by - br), s * (bx + br), s * (by + br)], fill=TXT)
    d.rectangle([s * .4, s * .62, s * .76, s * .78], fill=TXT)


def icon_clock(d, s):                       # a clock face with an orbit, for "world"
    c, r = s * .5, s * .3
    d.ellipse([c - r * 1.42, c - r * .55, c + r * 1.42, c + r * .55], outline=VIOLET, width=round(s * .035))
    d.ellipse([c - r, c - r, c + r, c + r], fill=TXT)
    for i in range(12):
        a = math.radians(i * 30)
        d.line([(c + math.sin(a) * r * .78, c - math.cos(a) * r * .78),
                (c + math.sin(a) * r * .92, c - math.cos(a) * r * .92)], fill=CARD, width=round(s * .025))
    d.line([(c, c), (c + r * .45, c - r * .3)], fill=CARD, width=round(s * .05))
    d.line([(c, c), (c - r * .1, c - r * .72)], fill=CARD, width=round(s * .035))
    d.ellipse([c - s * .03, c - s * .03, c + s * .03, c + s * .03], fill=VIOLET)


def icon_energy(d, s):                      # a green leaf with a lightning bolt over it
    pts = []
    for i in range(31):                     # two arcs from the stalk (bottom left) to the tip
        t = i / 30
        pts.append((s * (.16 + .68 * t) + s * .2 * math.sin(math.pi * t), s * (.84 - .68 * t) + s * .2 * math.sin(math.pi * t)))
    for i in range(30, -1, -1):
        t = i / 30
        pts.append((s * (.16 + .68 * t) - s * .2 * math.sin(math.pi * t), s * (.84 - .68 * t) - s * .2 * math.sin(math.pi * t)))
    d.polygon(pts, fill=(80, 200, 130))
    d.line([(s * .1, s * .9), (s * .3, s * .7)], fill=(80, 200, 130), width=round(s * .05))
    d.polygon([(s * .56, s * .14), (s * .3, s * .54), (s * .48, s * .54), (s * .4, s * .86),
               (s * .7, s * .42), (s * .52, s * .42), (s * .62, s * .14)], fill=(250, 204, 70))


def icon_pihole(d, s):                      # a shield with a "no entry" sign
    d.polygon([(s * .5, s * .08), (s * .84, s * .2), (s * .8, s * .56), (s * .5, s * .92),
               (s * .2, s * .56), (s * .16, s * .2)], fill=LILAC)
    c, r = (s * .5, s * .47), s * .2
    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=(232, 82, 96))
    d.rounded_rectangle([c[0] - r * .66, c[1] - r * .17, c[0] + r * .66, c[1] + r * .17], radius=s * .02, fill=TXT)


def icon_fpl(d, s):                         # an FPL-green shirt with a number, and a "live" dot
    green = (0, 255, 135)
    d.polygon([(s * .08, s * .32), (s * .3, s * .14), (s * .34, s * .44), (s * .16, s * .52)], fill=green)
    d.polygon([(s * .92, s * .32), (s * .7, s * .14), (s * .66, s * .44), (s * .84, s * .52)], fill=green)
    d.polygon([(s * .3, s * .14), (s * .41, s * .12), (s * .5, s * .2), (s * .59, s * .12), (s * .7, s * .14),
               (s * .7, s * .88), (s * .3, s * .88)], fill=green)
    d.polygon([(s * .41, s * .12), (s * .5, s * .2), (s * .59, s * .12), (s * .5, s * .27)], fill=(55, 0, 60))
    f = font(round(s * .36))
    d.text((s * .5 - d.textlength("7", font=f) / 2, s * .32), "7", font=f, fill=(55, 0, 60))
    d.ellipse([s * .78, s * .66, s * .96, s * .84], fill=(232, 82, 96), outline=CARD, width=round(s * .03))


def icon_departures(d, s):                  # the front of a purple train on its rails
    purple, glass = (105, 80, 161), (196, 220, 250)
    d.rounded_rectangle([s * .24, s * .1, s * .76, s * .74], radius=s * .12, fill=purple)
    d.rounded_rectangle([s * .31, s * .2, s * .69, s * .44], radius=s * .05, fill=glass)
    for x in (.35, .65):
        d.ellipse([s * (x - .05), s * .55, s * (x + .05), s * .65], fill=(250, 220, 120))
    d.line([(s * .34, s * .74), (s * .22, s * .92)], fill=TXT, width=round(s * .04))
    d.line([(s * .66, s * .74), (s * .78, s * .92)], fill=TXT, width=round(s * .04))
    d.line([(s * .29, s * .83), (s * .71, s * .83)], fill=TXT, width=round(s * .03))


def icon_planes(d, s):                      # an airliner climbing out over two radar rings
    blue = (90, 180, 240)
    for r in (.42, .26):
        d.ellipse([s * (.5 - r), s * (.5 - r), s * (.5 + r), s * (.5 + r)], outline=EDGE, width=round(s * .025))
    c, a = (s * .5, s * .5), math.radians(45)              # pointing north-east
    fwd, side = (math.sin(a), -math.cos(a)), (math.cos(a), math.sin(a))

    def pt(f, w):
        return (c[0] + (fwd[0] * f + side[0] * w) * s, c[1] + (fwd[1] * f + side[1] * w) * s)
    d.polygon([pt(.34, 0), pt(.25, .045), pt(.06, .05), pt(-.05, .32), pt(-.11, .32), pt(-.08, .05),
               pt(-.24, .04), pt(-.32, .14), pt(-.36, .14), pt(-.33, 0), pt(-.36, -.14), pt(-.32, -.14),
               pt(-.24, -.04), pt(-.08, -.05), pt(-.11, -.32), pt(-.05, -.32), pt(.06, -.05), pt(.25, -.045)],
              fill=blue)


def icon_trivia(d, s):                      # a gold speech bubble with a question mark
    gold = (255, 196, 60)
    d.rounded_rectangle([s * .1, s * .12, s * .9, s * .7], radius=s * .16, fill=gold)
    d.polygon([(s * .3, s * .66), (s * .26, s * .9), (s * .5, s * .68)], fill=gold)
    f = font(round(s * .5))
    d.text((s * .5 - d.textlength("?", font=f) / 2, s * .08), "?", font=f, fill=(30, 22, 6))


def icon_wotd(d, s):                        # an open dictionary with a violet ribbon
    paper, ink = (250, 244, 232), (150, 140, 170)
    d.polygon([(s * .5, s * .26), (s * .5, s * .84), (s * .1, s * .78), (s * .1, s * .2)], fill=paper)
    d.polygon([(s * .5, s * .26), (s * .5, s * .84), (s * .9, s * .78), (s * .9, s * .2)], fill=paper)
    d.line([(s * .5, s * .26), (s * .5, s * .84)], fill=ink, width=round(s * .02))
    for k in range(5):                      # lines of text on each page
        y = s * (.34 + k * .09)
        d.line([(s * .17, y), (s * .43, y + s * .015)], fill=ink, width=round(s * .025))
        d.line([(s * .57, y + s * .015), (s * .83 - (s * .1 if k == 4 else 0), y)], fill=ink, width=round(s * .025))
    d.polygon([(s * .64, s * .16), (s * .74, s * .16), (s * .74, s * .5), (s * .69, s * .44), (s * .64, s * .5)],
              fill=LILAC)


def icon_apod(d, s):                        # a ringed planet among stars, in a photo frame
    d.rounded_rectangle([s * .1, s * .14, s * .9, s * .86], radius=s * .08, fill=(14, 20, 48),
                        outline=(120, 170, 255), width=round(s * .035))
    for x, y, r in ((.22, .26, .018), (.74, .24, .022), (.8, .66, .016), (.3, .74, .02), (.62, .78, .014),
                    (.18, .5, .012), (.5, .22, .012)):
        d.ellipse([s * (x - r), s * (y - r), s * (x + r), s * (y + r)], fill=TXT)
    c, r = (s * .5, s * .5), s * .17
    d.ellipse([c[0] - s * .3, c[1] - s * .07, c[0] + s * .3, c[1] + s * .07], outline=(250, 200, 120),
              width=round(s * .03))
    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=(250, 170, 90))
    d.arc([c[0] - s * .3, c[1] - s * .07, c[0] + s * .3, c[1] + s * .07], 0, 180, fill=(250, 200, 120),
          width=round(s * .03))


def icon_swifty(d, s):                      # a friendship bracelet with T S letter beads, round a sparkle
    beads = [(255, 150, 190), (255, 186, 130), (255, 226, 120), (150, 226, 170), (140, 200, 255),
             (200, 160, 255)]
    c, R, n = s * .5, s * .34, 16
    d.ellipse([c - R, c - R, c + R, c + R], outline=(150, 130, 190), width=round(s * .012))
    letters = {4: "T", 3: "S"}              # at the bottom of the ring (angles run clockwise)
    for k in range(n):
        a = math.pi / 2 + (k - 3.5) * 2 * math.pi / n
        x, y = c + R * math.cos(a), c + R * math.sin(a)
        if k in letters:
            h = s * .085
            d.rounded_rectangle([x - h, y - h, x + h, y + h], radius=s * .025, fill=TXT)
            f = font(round(s * .13))
            d.text((x - d.textlength(letters[k], font=f) / 2, y - s * .085), letters[k], font=f, fill=(60, 30, 90))
        else:
            r = s * .052
            d.ellipse([x - r, y - r, x + r, y + r], fill=beads[k % len(beads)])
    pts = []
    for k in range(8):                      # a gold four-pointed sparkle in the middle
        a = math.pi / 4 * k - math.pi / 2
        rr = s * (.2 if k % 2 == 0 else .06)
        pts.append((c + rr * math.cos(a), c - s * .02 + rr * math.sin(a)))
    d.polygon(pts, fill=(255, 214, 120))


def icon_today(d, s):                       # the sun coming up over two hills
    gold = (255, 222, 120)
    for i in range(7):
        a = math.radians(180 + i * 30)
        d.line([(s * .5 + math.cos(a) * s * r, s * .56 + math.sin(a) * s * r) for r in (.31, .42)], fill=gold, width=round(s * .05))
    d.ellipse([s * .27, s * .33, s * .73, s * .79], fill=gold)
    d.pieslice([s * -.14, s * .56, s * .7, s * 1.24], 180, 360, fill=TXT)
    d.pieslice([s * .34, s * .62, s * 1.12, s * 1.18], 180, 360, fill=LILAC)
    d.rectangle([0, s * .9, s, s], fill=(0, 0, 0, 0))


def icon_river(d, s):                       # a gauge board standing in the water
    d.rounded_rectangle([s * .36, s * .08, s * .64, s * .9], radius=s * .03, fill=TXT)
    for i in range(6):
        y = s * (.16 + i * .09)
        d.rectangle([s * .36, y, s * (.56 if i % 2 == 0 else .47), y + s * .035], fill=(24, 40, 70))
    for y, c in ((.6, (120, 206, 250)), (.74, (70, 160, 226))):
        top = [(s * (.06 + .88 * i / 40), s * (y + .035 * math.sin(i / 40 * 6 * math.pi))) for i in range(41)]
        d.polygon(top + [(s * .94, s * .92), (s * .06, s * .92)], fill=c)


def icon_sleeve(d, s):                      # a record coming out of a sleeve made of blocks
    d.ellipse([s * .36, s * .17, s * .98, s * .79], fill=(24, 16, 34))
    d.ellipse([s * .58, s * .39, s * .76, s * .57], fill=(255, 196, 92))
    c = ((255, 196, 92), (250, 130, 110), (240, 236, 250), (150, 110, 230), (255, 150, 170), (110, 190, 250))
    for i in range(16):
        x, y, q = s * (.06 + i % 4 * .155), s * (.17 + i // 4 * .155), s * .157
        d.rectangle([x, y, x + q, y + q], fill=c[(i * 5 + i // 4 * 3) % 6])


ICONS = {"booth-display": icon_booth, "moode-remote": icon_moode, "weather": icon_weather,
         "world-clock": icon_clock, "energy": icon_energy, "pihole": icon_pihole, "fpl": icon_fpl,
         "departures": icon_departures, "planes": icon_planes, "trivia": icon_trivia, "wotd": icon_wotd,
         "apod": icon_apod, "swifty": icon_swifty, "today": icon_today, "river": icon_river, "sleeve": icon_sleeve}


def icon(app, size):
    big = size * 4
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if app["id"] in ICONS:
        ICONS[app["id"]](d, big)
    else:                                   # no icon yet: the app's initial
        d.rounded_rectangle([big * .15, big * .15, big * .85, big * .85], radius=big * .16, fill=VIOLET)
        f = font(big // 2)
        letter = app["name"][:1].upper()
        d.text(((big - d.textlength(letter, font=f)) / 2, big * .2), letter, font=f, fill=TXT)
    return im.resize((size, size), Image.LANCZOS)


def wash(w, h, a, b):
    """w x h (times S) of colour running from a, top left, to b, bottom right."""
    n = 64
    g = Image.new("RGB", (n, n))
    g.putdata([tuple(round(p + (q - p) * (.35 * x + .65 * y) / (n - 1)) for p, q in zip(a, b)) for y in range(n) for x in range(n)])
    return g.resize((w * S, h * S), Image.BICUBIC)


def record(t, cx, cy, r):
    """A record, for the wide Moode tile."""
    d = ImageDraw.Draw(t)

    def disc(k, c, on=d):
        on.ellipse(((cx - k) * S, (cy - k) * S, (cx + k) * S, (cy + k) * S), fill=c)
    disc(r, (24, 16, 34))
    for i in range(6):
        disc(r - 9 - i * 9, (44, 32, 58) if i % 2 else (24, 16, 34))
    shine = Image.new("L", t.size, 0)
    ds = ImageDraw.Draw(shine)
    for a in (-62, 118):
        ds.pieslice(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S), a, a + 30, fill=46)
    t.paste(WHITE, (0, 0), shine.filter(ImageFilter.GaussianBlur(4 * S)))
    disc(38, (255, 196, 92))
    disc(6, (24, 16, 34))


def tile(app, w, h, wide):
    t = wash(w, h, *COLOURS.get(app["id"], PLAIN))
    d = ImageDraw.Draw(t)
    if wide:
        if app["id"] == "moode-remote":
            record(t, w - 92, h / 2 + 6, 104)
            ic = icon(app, 54 * S)
            t.paste(ic, (16 * S, 16 * S), ic)
        else:
            ic = icon(app, 120 * S)
            t.paste(ic, ((w - 150) * S, (h - 120) * S // 2), ic)
        d.text((22 * S, (h - 48) * S), app["name"], font=font(32 * S, 750), fill=WHITE, anchor="ls")
        d.text((22 * S, (h - 20) * S), app["blurb"], font=font(19 * S, 550), fill=(255, 238, 246), anchor="ls")
        return t
    n = min(74, h - 48)
    ic = icon(app, n * S)
    t.paste(ic, ((w - n) * S // 2, 12 * S), ic)
    size = 17
    while d.textlength(app["name"], font=font(size * S, 650)) > (w - 12) * S:
        size -= .5
    d.text((w * S / 2, (h - 15) * S), app["name"], font=font(size * S, 650), fill=WHITE, anchor="ms")
    return t


def menu(cfg, page, pages):
    im = wash(W, H, *BG)
    d = ImageDraw.Draw(im)
    for i, (app, (p, x, y, w, h)) in enumerate(zip(cfg["apps"], launcher.tile_rects(cfg))):
        if p != page:
            continue
        mask = Image.new("L", (w * S, h * S), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * S - 1, h * S - 1), RADIUS * S, fill=255)
        im.paste(tile(app, w, h, i % launcher.per_page(cfg) == 0), (x * S, y * S), mask)
    for i, (cx, cy) in enumerate(launcher.dot_centres(cfg)):
        d.ellipse(((cx - 4) * S, (cy - 4) * S, (cx + 4) * S, (cy + 4) * S), fill=WHITE if i == page else (90, 84, 120))
    return im.resize((W, H), Image.LANCZOS)


def dimmed(im):
    return Image.blend(im, Image.new("RGB", im.size, BG[1]), .45)


def banner(cfg, app):
    h = cfg["layout"]["banner_height"]
    im = wash(W, h, *COLOURS.get(app["id"], PLAIN))
    d = ImageDraw.Draw(im)
    ic = icon(app, 78 * S)
    im.paste(ic, (20 * S, 22 * S), ic)
    size = 29
    while d.textlength(f"Starting {app['name']}", font=font(size * S, 750)) > (W - 112 - 20) * S:
        size -= 1
    d.text((112 * S, 58 * S), f"Starting {app['name']}", font=font(size * S, 750), fill=WHITE, anchor="ls")
    d.text((112 * S, 88 * S), "Tap anywhere to stay on the menu", font=font(18 * S, 550), fill=WHITE, anchor="ls")
    return im.resize((W, h), Image.LANCZOS)


if __name__ == "__main__":
    cfg = launcher.load_config()
    pages = launcher.page_count(cfg)
    for old in glob.glob(os.path.join(HERE, "menu*.png")) + glob.glob(os.path.join(HERE, "menu*.rgb.gz")):
        os.remove(old)
    for page in range(pages):
        im = menu(cfg, page, pages)
        save(im, f"menu-{page + 1}")
        save(dimmed(im), f"menu-{page + 1}-dim")
    for app in cfg["apps"]:
        save(banner(cfg, app), f"banner-{app['id']}")
    print("launcher art written to", HERE)
