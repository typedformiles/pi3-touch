#!/usr/bin/env python3
"""Albums, covers and questions for Sleeve, the guess-the-album game (no pygame here).

The albums and their covers come from the Moode web app's API (see apps/moode-remote): reading
only, apart from play(), for the "Play it" button. A small copy of each cover is boiled down to
a few colours, so that the wrong answers can be albums that look alike when they're blocks.

On the Pi, check the library with:
    python3 /opt/pi3-touch/apps/sleeve/sleeve_data.py --check
"""
import gzip
import io
import json
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.realpath(__file__))
CONFIG = os.path.join(HERE, "sleeve.json")
CACHE_DIR = os.environ.get("STATE_DIRECTORY", "/var/lib/pi3-touch-sleeve")
USER_AGENT = "pi3-touch-sleeve/1.0"
LIBRARY_EVERY = 24 * 3600
RETRY_AFTER = 60
LOOK_PAUSE = 0.5                # seconds between small covers, to go easy on the player
COVER = 452                     # px: a cover as shown
CHOICES = 6
ENOUGH = 60                     # covers looked at before the first game
RECENT = 60                     # albums that won't come up again for a while
MISS = 3                        # points off for a wrong guess
GUESSES = 2                     # wrong guesses that end a question

# How many blocks across the cover is at each step; a step is worth one point less than the
# one before. At 4 every cover looked the same; at 28 a title still can't
# be read. Harder as the round goes on.
EASY = (6, 7, 8, 10, 12, 14, 17, 20, 24, 28)
HARD = (6, 7, 7, 8, 9, 10, 12, 14, 17, 20)
STEPS = len(EASY)


def log(*a):
    print("[sleeve]", *a, flush=True)


def load_config(path=CONFIG):
    with open(path) as f:
        return json.load(f)


def level(i, n):
    """(blocks across at each step, in black and white?) for question i of n."""
    return (EASY, False) if i < n * .4 else (HARD, False) if i < n * .7 else (EASY, True)


# ── The library ───────────────────────────────────────────────────────────────

def base_title(title):
    """An album's title without "(Deluxe Edition)", "[Disc 1]" and the like."""
    return re.sub(r"\s*[(\[][^)\]]*[)\]]\s*$", "", title).strip() or title


def parse_library(raw):
    """The player's map of the library -> [{"key", "artist", "album", "title", "year", "file"}].
    Compilations are left out: there's no one to name, and their covers are all alike."""
    out = {}
    for artist, album, _, _, central in raw["albums"]:
        track = raw["tracks"][central]
        if not artist or not album or artist.lower().startswith("various"):
            continue
        a = {"key": f"{artist}\n{album}", "artist": artist, "album": album, "title": base_title(album),
             "year": track[8] or None, "file": track[6]}
        out.setdefault((artist.lower(), a["title"].lower()), a)     # one disc of a set is enough
    return list(out.values())


def look_of(im):
    """A cover boiled down to 4 x 4 colours: 48 numbers."""
    return list(im.convert("RGB").resize((4, 4), Image.BOX).tobytes())


def unlike(a, b):
    """How different two looks are."""
    return sum((p - q) ** 2 for p, q in zip(a, b))


def choices(album, albums, looks, rng=random, n=CHOICES):
    """The album and n - 1 wrong answers, shuffled: up to two more by the same artist, the rest
    from the covers most like it."""
    others = [a for a in albums if a["key"] != album["key"] and a["title"].lower() != album["title"].lower()]
    same = [a for a in others if a["artist"].lower() == album["artist"].lower()]
    picked = rng.sample(same, min(2, len(same)))
    taken = {a["key"] for a in picked}
    alike = sorted((a for a in others if looks.get(a["key"]) and a["key"] not in taken and a not in same),
                   key=lambda a: unlike(looks[a["key"]], looks[album["key"]]))[:12]
    rng.shuffle(alike)
    titles = {a["title"].lower() for a in picked}
    for a in alike + rng.sample(others, len(others)):
        if len(picked) >= n - 1:
            break
        if a["key"] not in taken and a["title"].lower() not in titles:
            picked.append(a)
            taken.add(a["key"])
            titles.add(a["title"].lower())
    out = picked + [album]
    rng.shuffle(out)
    return out


def open_cover(data, size=COVER):
    """Cover bytes -> a square RGB picture. Big JPEGs are shrunk as they're read (a Pi 3 is slow)."""
    im = Image.open(io.BytesIO(data))
    im.draft("RGB", (size, size))
    return ImageOps.fit(im.convert("RGB"), (size, size))


# ── The player ────────────────────────────────────────────────────────────────

class Player:
    def __init__(self, base):
        self.base = os.environ.get("MOODE_API", base).rstrip("/")

    def request(self, path, params=None, body=None, timeout=20):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                     headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip",
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            return gzip.decompress(data) if r.headers.get("Content-Encoding") == "gzip" else data

    def library(self):
        return json.loads(self.request("/api/map", timeout=60))

    def small(self, file, size=64):
        return self.request("/api/thumb", {"file": file, "s": size})

    def cover(self, file):
        return self.request("/api/art", {"file": file})

    def play(self, album):
        """Straight away, after the track that's on: what was queued stays queued."""
        self.request("/api/entity/play", body={"albumartist": album["artist"], "album": album["album"], "mode": "now"})


class Store:
    """The library, each cover's look, the round's covers, and the scores.

    A background thread (start()) keeps the library fresh, looks at covers not seen before, and
    fetches the covers a round is waiting for first. cover(key) is a picture, None (not here yet)
    or False (there isn't one).
    """

    def __init__(self, config, player=None, cache_dir=CACHE_DIR, clock=time.time, rng=random):
        self.config, self.cache_dir, self.clock, self.rng = config, cache_dir, clock, rng
        self.player = player or Player(config["player"])
        self.lock = threading.Lock()
        lib = self._load("library") or {}
        self.albums, self.fetched = lib.get("albums", []), lib.get("fetched", 0)
        self.looks = self._load("looks") or {}          # key -> look, or None for no cover
        self.scores = self._load("scores") or {}
        self.wanted, self.covers = [], {}
        self.err, self.retry_at, self.unsaved = None, 0, 0

    # ── For the screens ───────────────────────────────────────────────────────

    def ready(self):
        """Albums that can come up."""
        with self.lock:
            return [a for a in self.albums if self.looks.get(a["key"])]

    def enough(self):
        with self.lock:
            left = sum(1 for a in self.albums if a["key"] not in self.looks)
        n = len(self.ready())
        return n >= CHOICES and (n >= ENOUGH or not left)

    def stamp(self):
        with self.lock:
            return self.err, len(self.albums), min(len(self.looks), ENOUGH), len(self.covers)

    def new_round(self):
        """The round's questions: [{"album", "choices"}], with their covers on the way."""
        ready, recent = self.ready(), self.scores.get("recent", [])
        fresh = [a for a in ready if a["key"] not in recent]
        n = min(self.config["covers"], len(ready))
        picks = self.rng.sample(fresh, n) if len(fresh) >= n else self.rng.sample(ready, n)
        questions = [self.question(a) for a in picks]
        with self.lock:
            self.covers = {}
            self.wanted = [a for a in picks]
        return questions

    def question(self, album):
        return {"album": album, "choices": choices(album, self.ready(), self.looks, self.rng)}

    def swap(self, questions, i):
        """Another album for question i, whose cover couldn't be had."""
        used = {q["album"]["key"] for q in questions}
        left = [a for a in self.ready() if a["key"] not in used]
        if left:
            questions[i] = self.question(self.rng.choice(left))
            with self.lock:
                self.wanted.insert(0, questions[i]["album"])

    def cover(self, key):
        with self.lock:
            return self.covers.get(key)

    def finish(self, questions, total, quickest):
        """Keep the score. True if it's the best yet."""
        s = self.scores
        best = total > s.get("best", 0)
        recent = s.get("recent", []) + [q["album"]["key"] for q in questions]
        self.scores = {"best": max(total, s.get("best", 0)), "games": s.get("games", 0) + 1, "recent": recent[-RECENT:],
                       "quickest": min((x for x in (quickest, s.get("quickest")) if x), default=None)}
        self._save("scores", self.scores)
        return best

    # ── Fetching ──────────────────────────────────────────────────────────────

    def refresh(self):
        """The most useful thing to do next: a cover the round needs, the library, or a look at
        another cover. True if it did anything."""
        with self.lock:
            album = self.wanted.pop(0) if self.wanted else None
        if album:
            cover = False
            for get in (self.player.cover, lambda f: self.player.small(f, 320)):
                try:
                    cover = open_cover(get(album["file"]))
                    break
                except Exception as e:
                    log(f"cover for {album['album']}: {e}")
            with self.lock:
                self.covers[album["key"]] = cover
            return True
        now = self.clock()
        if now < self.retry_at:
            return False
        try:
            if now - self.fetched >= LIBRARY_EVERY:
                albums = parse_library(self.player.library())
                if not albums:
                    raise ValueError("no albums")
                with self.lock:
                    self.albums, self.fetched, self.err = albums, now, None
                self._save("library", {"albums": albums, "fetched": now})
                return True
            unseen = [a for a in self.albums if a["key"] not in self.looks]
            album = self.rng.choice(unseen) if unseen else None     # any order: the first games need a mixture
            if not album:
                if self.unsaved:
                    self._save_looks()
                return False
            try:
                look = look_of(Image.open(io.BytesIO(self.player.small(album["file"]))))
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                look = None                     # it has no cover
            except (OSError, ValueError) as e:
                if isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
                    raise
                look = None                     # not a picture
            with self.lock:
                self.looks[album["key"]], self.err = look, None
            self.unsaved += 1
            if self.unsaved >= 25:
                self._save_looks()
            return True
        except Exception as e:                  # the player's off, or busy: try again in a while
            with self.lock:
                self.err = "can't reach the player" if isinstance(e, OSError) else str(e)[:50]
            self.retry_at = now + RETRY_AFTER
            log(f"{self.err} ({e})")
            return False

    def play(self, album, done):
        """Play an album, in the background; done(True or False) when the player has answered."""
        def go():
            try:
                self.player.play(album)
                done(True)
            except Exception as e:
                log(f"can't play {album['album']}: {e}")
                done(False)
        threading.Thread(target=go, daemon=True).start()

    def _save_looks(self):
        self._save("looks", self.looks)
        self.unsaved = 0

    def _load(self, name):
        try:
            with open(os.path.join(self.cache_dir, name + ".json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _save(self, name, data):
        path = os.path.join(self.cache_dir, name + ".json")
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(path + ".tmp", "w") as f:
                json.dump(data, f)
            os.replace(path + ".tmp", path)
        except OSError as e:
            log("can't save:", e)

    def run(self):
        while True:
            busy = self.refresh()
            with self.lock:
                hurry = bool(self.wanted) or (busy and len(self.looks) < ENOUGH)
            time.sleep(0.05 if hurry else LOOK_PAUSE)

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        return self


def check():
    """Command-line check that the player answers."""
    player = Player(load_config()["player"])
    albums = parse_library(player.library())
    print(f"{len(albums)} albums at {player.base}")
    for a in random.sample(albums, 3):
        try:
            im = open_cover(player.cover(a["file"]))
            print(f"  {a['artist']} - {a['title']} ({a['year']}): cover {im.size}")
        except Exception as e:
            print(f"  {a['artist']} - {a['title']}: no cover ({e})")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        print(__doc__)
