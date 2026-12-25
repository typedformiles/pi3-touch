#!/usr/bin/env python3
"""What the Today app shows, and when (no pygame here).

Nothing is fetched here that another app doesn't already know how to fetch: each of their data
modules' Stores is run with that app's own cache, so the two share what's been fetched. This
file picks the three cards for the moment and the one sentence worth reading.

On the Pi, see what it would say now with:
    python3 /opt/pi3-touch/apps/today/today_data.py --check
"""
import copy
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.realpath(__file__))
APPS = os.path.join(HERE, "..")
sys.path[:0] = [os.path.join(APPS, "..", "common")] + \
    [os.path.join(APPS, a) for a in ("departures", "weather", "energy", "fpl", "wotd", "apod", "river")]
import apod_data  # noqa: E402
import departures_data as dd  # noqa: E402
import energy_data as ed  # noqa: E402
import fpl_data as fd  # noqa: E402
import river_data as rd  # noqa: E402
import weather_data as wd  # noqa: E402
import wotd_data  # noqa: E402

LOCAL = ZoneInfo("Europe/London")
UTC = timezone.utc
STATE = os.environ.get("TODAY_STATE", "/var/lib")       # where every app's cache folder is
WET = 50                        # % chance that counts as rain coming
WET_KINDS = ("drizzle", "rain", "showers", "snow", "thunder")
DEADLINE_SOON = timedelta(hours=8)
CARDS = 3

# Which cards, best first, for each part of the day; the first three with something to show win
ORDER = {
    "workday": ("trains", "day", "word", "power", "picture"),
    "morning": ("day", "word", "picture", "power", "trains"),
    "afternoon": ("day", "power", "picture", "word", "trains"),
    "evening": ("power", "tomorrow", "picture", "word", "trains"),
}


def part_of_day(now):
    if 5 <= now.hour < 11:
        return "workday" if now.weekday() < 5 else "morning"
    return "afternoon" if 11 <= now.hour < 17 else "evening"


# ── The facts ─────────────────────────────────────────────────────────────────

class Sources:
    """The other apps' data. facts(now) is everything the cards and the sentence need."""

    def __init__(self, stores=None):
        self.stores = stores or self.open()
        self.kept = {}
        self.lock = threading.Lock()

    @staticmethod
    def open():
        def cache(app):
            return os.path.join(STATE, f"pi3-touch-{app}")
        trains = copy.deepcopy(dd.load_config())
        trains["stations"] = trains["stations"][:1]             # only the station at home
        energy = ed.load_config()
        energy["places"] = energy["places"][:1]
        return {"trains": dd.Store(trains), "power": ed.Store(energy["places"], cache("energy")),
                "weather": wd.Store(wd.load_config()["locations"][:1], cache("weather")),
                "fpl": fd.Store(fd.load_config(), cache("fpl")), "word": wotd_data.Store(cache("wotd")),
                "picture": apod_data.Store(cache("apod")),
                "river": rd.Store(rd.load_config(), cache("river"), parts=("floods",))}

    def start(self):
        for s in self.stores.values():
            s.start()
        return self

    def stamp(self):
        """Changes whenever anything new arrives."""
        s = self.stores
        weather, power = s["weather"].get(s["weather"].locations[0], "weather"), s["power"].get(s["power"].places[0])
        return (s["trains"].stamp(), s["fpl"].stamp(), s["word"].stamp(), s["picture"].stamp(), s["river"].stamp(),
                (weather or {}).get("fetched"), (power or {}).get("fetched"))

    def once(self, name, key, work):
        """work(), done again only when key changes (parsing is slow on a Pi 3)."""
        if key is None:
            return None
        if self.kept.get(name, (None,))[0] != key:
            self.kept[name] = key, work()
        return self.kept[name][1]

    def facts(self, now):
        out = {}
        for name in ("weather", "trains", "line", "power", "fpl", "deadline", "word", "picture", "floods"):
            try:
                out[name] = getattr(self, name)(now)
            except Exception as e:              # one app's trouble shouldn't take the others down
                print(f"[today] {name}: {type(e).__name__}: {e}", flush=True)
                out[name] = None
        return out

    def weather(self, now):
        s = self.stores["weather"]
        e = s.get(s.locations[0], "weather")
        w = self.once("weather", e and e["fetched"], lambda: wd.parse_weather(e["data"]))
        if not w or not wd.hours_ahead(w, now, 1) or not wd.today(w, now):
            return None                         # nothing, or so old it's run out
        return dict(w, ahead=wd.hours_ahead(w, now, 24), today=wd.today(w, now),
                    tomorrow=next((d for d in w["days"] if d["date"] == now.date() + timedelta(days=1)), None))

    def trains(self, now):
        """The next few from home, in the station's first direction."""
        s = self.stores["trains"]
        station = s.config["stations"][0]
        section = (station.get("sections") or [station])[0]
        e = s.get(station["stop"])
        if not e or now.timestamp() - e["fetched"] > 10 * 60:
            return None                         # old times are wrong times
        deps = [d for d in s.departures(station, now) if not section.get("direction") or d["direction"] == section["direction"]]
        return {"title": section.get("title", station["name"]), "next": deps[:5]} if deps else None

    def line(self, now):
        """The line's trouble, or None if it has none."""
        bad = [x for x in self.stores["trains"].status() or [] if x["severity"] != dd.GOOD_SERVICE]
        return bad[0]["text"] if bad else None

    def power(self, now):
        s = self.stores["power"]
        e = s.get(s.places[0])
        periods = self.once("power", e and e["fetched"], lambda: ed.parse_entry(e)["periods"])
        hours = ed.load_config().get("window_hours", 3) if "hours" not in self.kept else self.kept["hours"]
        self.kept["hours"] = hours
        best = ed.best_window(periods, now, hours) if periods else None
        return {"best": best, "periods": ed.ahead(periods, now)[:48]} if best else None

    def fpl(self, now):
        """The team while its games are on, or None."""
        s = self.stores["fpl"]
        static, picks, live = s.get("static"), s.get("picks"), s.get("live")
        if not (static and picks and live) or live["event"] != picks["event"]:
            return None
        phase = fd.phase(live["fixtures"], now)
        if phase not in ("live", "bonus"):
            return None
        key = s.fetched("static"), s.fetched("picks"), s.fetched("live"), now.strftime("%H%M")
        team = self.once("fpl", key, lambda: fd.squad(static, picks, live, now))
        counting = sorted((p for p in team if p["mult"] > 0), key=lambda p: -p["shown"])
        return {"points": fd.totals(team, picks)["points"], "top": [p for p in counting if p["shown"] > 0][:3], "phase": phase,
                "playing": sum(1 for p in counting if p["state"] == "playing"),
                "to_play": sum(1 for p in counting if p["state"] == "to play")}

    def deadline(self, now):
        static = self.stores["fpl"].get("static")
        nxt = fd.gameweeks(static, now)[1] if static else None
        return fd.api_time(nxt["deadline"]) if nxt else None

    def word(self, now):
        words = self.stores["word"].words()
        return words[0] if words else None

    def picture(self, now):
        """The newest picture that's been fetched: {"title", "path", "date"}."""
        s = self.stores["picture"]
        d = next((d for d in s.days()[:7] if s.picture(d["date"])), None)
        return {"title": d["title"], "path": s.picture(d["date"]), "date": d["date"]} if d else None

    def floods(self, now):
        return self.stores["river"].get("floods")


# ── Choosing ──────────────────────────────────────────────────────────────────

def pick(facts, now):
    """The three cards for now. A game in progress goes first, whatever the time."""
    have = {"trains": facts["trains"], "word": facts["word"], "power": facts["power"], "picture": facts["picture"],
            "day": facts["weather"], "tomorrow": (facts["weather"] or {}).get("tomorrow"), "fpl": facts["fpl"]}
    order = ORDER[part_of_day(now)]
    return [c for c in ("fpl",) + order if have[c]][:CARDS]


def is_wet(h):
    return wd.describe(h["weather_code"])[1] in WET_KINDS and (h.get("precipitation_probability") or 0) >= WET


def rain(hours, now):
    """Rain in the rest of today: "Take a coat: rain 08:00 to 13:00.", or None."""
    today = [h for h in hours if h["time"].date() == now.date() and h["time"].hour <= 21]
    first = next((i for i, h in enumerate(today) if is_wet(h)), None)
    if first is None:
        return None
    snow = wd.describe(today[first]["weather_code"])[1] == "snow"
    kind = "snow" if snow else "rain"
    dry = next((h for h in today[first:] if not is_wet(h)), None)
    start = f"{today[first]['time']:%H:%M}"
    if first == 0:
        when = f"until {dry['time']:%H:%M}" if dry else "for the rest of the day"
    else:
        when = f"{start} to {dry['time']:%H:%M}" if dry else f"from {start}"
    return f"Take a coat: {kind} {when}."


def span(delta):
    """"20 minutes", "3 hours"."""
    m = max(1, round(delta.total_seconds() / 60))
    n, unit = (m, "minute") if m < 90 else (round(m / 60), "hour")
    return f"{n} {unit}" + ("" if n == 1 else "s")


def sentence(facts, now):
    """The one thing worth knowing right now."""
    w, part, power = facts["weather"], part_of_day(now), facts["power"]
    if facts["floods"]:
        return f"{facts['floods'][0]['severity']} nearby: see River for the details."
    if part == "workday" and facts["line"]:
        return f"Elizabeth line: {facts['line'].lower()}."
    if facts["fpl"]:
        f = facts["fpl"]
        best = f" {f['top'][0]['name']} leads with {f['top'][0]['shown']}." if f["top"] else ""
        return f"{f['points']} points so far.{best}"
    if facts["deadline"] and timedelta(0) < facts["deadline"] - now <= DEADLINE_SOON:
        return f"FPL deadline in {span(facts['deadline'] - now)}: is your team set?"
    if w and now.hour < 20:
        wet = rain(w["ahead"], now)
        if wet:
            return wet
    if part == "evening" and w and w["tomorrow"] and w["tomorrow"]["temperature_2m_min"] <= 0:
        return f"Frost tonight, down to {round(w['tomorrow']['temperature_2m_min'])}°."
    if power and (part == "evening" or not w):
        start = power["best"]["start"].astimezone(LOCAL)
        if start - now <= timedelta(minutes=30):
            return "Good time for the dishwasher: power is at its greenest."
        day = "" if start.date() == now.date() else " tomorrow"
        return f"Hold the dishwasher: power is greenest{day} at {start:%H:%M}."
    if w:
        return f"Little sign of rain today, high of {round(w['today']['temperature_2m_max'])}°."
    return ""


def check():
    """Command-line look at what would be on screen now."""
    s = Sources()
    threads = [threading.Thread(target=x.refresh, daemon=True) for x in s.stores.values()]
    for t in threads:
        t.start()
    end = time.time() + 55
    for t in threads:
        t.join(max(0, end - time.time()))
    now = datetime.now(LOCAL)
    facts = s.facts(now)
    print(f"{now:%H:%M}  {sentence(facts, now)}")
    print("cards:", ", ".join(pick(facts, now)))
    print("nothing for:", ", ".join(k for k, v in facts.items() if v is None) or "-")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        print(__doc__)
