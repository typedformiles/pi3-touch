#!/usr/bin/env python3
"""River levels for the River app: fetching and the sums (no pygame here).

From the Environment Agency's flood-monitoring service (environment.data.gov.uk, free, no key):
one gauge's level and flow every 15 minutes, and the flood warnings around it. The gauge and its
normal range and record are in river.json: they hardly ever change, and the service can take
half a minute to answer, so the app doesn't ask for them.

On the Pi, check the gauge with:
    python3 /opt/pi3-touch/apps/river/river_data.py --check
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.realpath(__file__))
CONFIG = os.path.join(HERE, "river.json")
CACHE_DIR = os.environ.get("STATE_DIRECTORY", "/var/lib/pi3-touch-river")
LOCAL = ZoneInfo("Europe/London")
UTC = timezone.utc
API = "https://environment.data.gov.uk/flood-monitoring/id"
USER_AGENT = "pi3-touch-river/1.0 (+https://github.com/typedformiles/pi3-touch)"
FETCH_EVERY = 15 * 60           # the gauge reports this often
RETRY_AFTER = 5 * 60
TIMEOUT = 60                    # it's often slow
DAYS = 4                        # of levels to keep, for the graph
STEADY = 0.5                    # cm an hour that counts as not moving
OLD = timedelta(hours=3)        # a last reading older than this is worth saying so
IN_FORCE = 3                    # severity: 1 severe warning, 2 warning, 3 alert, 4 no longer in force


def log(*a):
    print("[river]", *a, flush=True)


def load_config(path=CONFIG):
    with open(path) as f:
        return json.load(f)


def http_json(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def explain(err):
    if isinstance(err, urllib.error.HTTPError):
        return f"HTTP {err.code}"
    if isinstance(err, TimeoutError) or "timed out" in str(err):
        return "too slow"
    if isinstance(err, urllib.error.URLError):
        return "offline"
    return str(err)[:60] or type(err).__name__


# ── Making sense of it ────────────────────────────────────────────────────────

def parse_readings(raw):
    """The service's readings -> [[epoch seconds, value]], oldest first. Gauges drop out now and
    then: readings that aren't numbers are left out."""
    out = {}
    for r in raw.get("items", []):
        if isinstance(r.get("value"), (int, float)):
            t = datetime.strptime(r["dateTime"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=UTC)
            out[int(t.timestamp())] = r["value"]
    return [[t, out[t]] for t in sorted(out)]


def parse_floods(raw):
    """Warnings in force -> [{"severity", "level", "area", "message"}], worst first."""
    out = [{"severity": f.get("severity") or "Flood alert", "level": f["severityLevel"],
            "area": f.get("description") or "", "message": "\n".join(" ".join(s.split()) for s in (f.get("message") or "").splitlines() if s.strip())}
           for f in raw.get("items", []) if f.get("severityLevel", 9) <= IN_FORCE]
    return sorted(out, key=lambda f: f["level"])


def rate(readings, hours=3):
    """Centimetres an hour, up or down, over the last few hours (from an hour's average at each
    end, as boats and locks make the level wobble). None without enough readings."""
    if not readings:
        return None
    end = readings[-1][0]

    def average(upto):
        vs = [v for t, v in readings if upto - 3600 < t <= upto]
        return sum(vs) / len(vs) if vs else None
    a, b = average(end - hours * 3600), average(end)
    return None if a is None or b is None else (b - a) * 100 / hours


def headline(level, normal, per_hour):
    """"Low, and barely moving", "High, up 3 cm an hour"."""
    lo, hi = normal
    third = (hi - lo) / 3
    where = ("Very low" if level < lo else "Low" if level < lo + third else
             "Normal" if level < hi - third else "High" if level <= hi else "Very high")
    if per_hour is None:
        return where
    if abs(per_hour) < STEADY:
        return where + ", and barely moving"
    n = round(abs(per_hour))
    return f"{where}, {'up' if per_hour > 0 else 'down'} {n if n else 1} cm an hour"


def beside_normal(level, normal):
    """How far outside its normal range the river is, or None inside it."""
    lo, hi = normal
    if level > hi:
        return f"{round((level - hi) * 100) or 1} cm above the top of normal"
    if level < lo:
        return f"{round((lo - level) * 100) or 1} cm below the bottom of normal"
    return None


def pool_time(flow):
    """How long this flow takes to fill an Olympic pool (2,500 cubic metres)."""
    s = 2500 / flow
    return f"every {round(s)} seconds" if s < 90 else f"every {round(s / 60)} minutes"


# ── Fetching and keeping ──────────────────────────────────────────────────────

class Store:
    """Keeps the level, flow and warnings fresh, cached on disk, fetched in the background.

    get("level") and get("flow") are readings, get("floods") the warnings; None before any.
    parts: which of the three to fetch (Today only wants the warnings).
    """

    def __init__(self, config, cache_dir=CACHE_DIR, fetch=http_json, clock=time.time,
                 parts=("level", "floods", "flow")):
        self.config, self.cache_dir, self.fetch, self.clock, self.parts = config, cache_dir, fetch, clock, parts
        self.lock = threading.Lock()
        self.entries, self.errors, self.retry_at = {}, {}, {}
        for part in parts if cache_dir else ():
            try:
                with open(self.path(part)) as f:
                    self.entries[part] = json.load(f)
            except (OSError, ValueError):
                pass

    def path(self, part):
        return os.path.join(self.cache_dir, f"{part}.json")

    def get(self, part):
        with self.lock:
            return (self.entries.get(part) or {}).get("data")

    def error(self, part="level"):
        with self.lock:
            return self.errors.get(part)

    def stamp(self):
        """Changes whenever anything arrives (or fails) - for knowing when to redraw."""
        with self.lock:
            return tuple(sorted((k, v["fetched"]) for k, v in self.entries.items())), tuple(sorted(self.errors.items()))

    def url(self, part, now):
        c = self.config
        if part == "floods":
            return f"{API}/floods?" + urllib.parse.urlencode({"lat": c["lat"], "long": c["lon"], "dist": c["warnings_km"]})
        since = datetime.fromtimestamp(now, UTC) - (timedelta(days=DAYS) if part == "level" else timedelta(hours=6))
        return f"{API}/measures/{c[part]}/readings?since={since:%Y-%m-%dT%H:%M:%SZ}&_limit=1000"

    def refresh(self):
        """One pass: fetch whatever is due. Returns how many parts were tried."""
        n = 0
        for part in self.parts:
            now = self.clock()
            entry = self.entries.get(part)
            if (entry and now - entry["fetched"] < FETCH_EVERY) or now < self.retry_at.get(part, 0):
                continue
            n += 1
            try:
                raw = self.fetch(self.url(part, now))
                data = parse_floods(raw) if part == "floods" else parse_readings(raw)
                if part != "floods" and not data:
                    raise ValueError("no readings")
            except Exception as e:              # network, HTTP, bad JSON: keep the old data
                with self.lock:
                    self.errors[part] = explain(e)
                self.retry_at[part] = now + RETRY_AFTER
                log(f"{part}: {explain(e)} ({e})")
                continue
            entry = {"fetched": now, "data": data}
            with self.lock:
                self.entries[part] = entry
                self.errors.pop(part, None)
            self._save(part, entry)
        return n

    def _save(self, part, entry):
        if not self.cache_dir:
            return
        try:
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(self.path(part) + ".tmp", "w") as f:
                json.dump(entry, f)
            os.replace(self.path(part) + ".tmp", self.path(part))
        except OSError as e:
            log("can't cache:", e)

    def run(self, every=15):
        while True:
            self.refresh()
            time.sleep(every)

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
        return self


def check():
    """Command-line check of the gauge against the live service."""
    cfg = load_config()
    store = Store(cfg, cache_dir=None)
    store.refresh()
    for part in store.parts:
        data = store.get(part)
        if store.error(part):
            print(f"{part}: FAILED - {store.error(part)}")
        elif part == "floods":
            print(f"warnings within {cfg['warnings_km']} km: {len(data)}", *(f"{f['severity']}: {f['area']}" for f in data))
        else:
            when = datetime.fromtimestamp(data[-1][0], LOCAL)
            print(f"{part}: {data[-1][1]} at {when:%H:%M on %a %d %b} ({len(data)} readings)")
    level = store.get("level")
    if level:
        print(cfg["name"] + ":", headline(level[-1][1], cfg["normal"], rate(level)))


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        print(__doc__)
