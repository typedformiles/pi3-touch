"""Moving between apps without going through the menu (standard library only).

An app asks by leaving a file in /run/pi3-touch; pi3-home.path notices and launcher/home.py
does the switching, as root. Off the Pi, or without the launcher installed, nothing happens.

    open_app("weather")          start another app in place of this one
    hand_over(idle, sleeping)    left alone a good while: let Today have the screen
"""
import os
import time

RUN = "/run/pi3-touch"
TODAY = "today"
TODAY_AFTER = 600               # seconds untouched before Today takes over
ASK_AGAIN = 60                  # and how long to give it before asking again

_asked = -ASK_AGAIN


def installed():
    return os.path.isdir(RUN)


def _leave(name, text=""):
    """Write a file whole, so nobody can read it half written."""
    tmp = os.path.join(RUN, f".{name}.tmp")
    try:
        with open(tmp, "w") as f:
            f.write(text)
        os.replace(tmp, os.path.join(RUN, name))
        return True
    except OSError as e:
        print(f"[switcher] can't write {name}: {e}", flush=True)
        return False


def open_app(app):
    return installed() and _leave("request-app", app)


def hand_over(idle, sleeping=False):
    """Call every frame. A screen put to sleep by hand stays asleep: Today would light it up."""
    global _asked
    now = time.monotonic()
    if idle < TODAY_AFTER or sleeping or now - _asked < ASK_AGAIN or not installed():
        return False
    _asked = now
    return _leave("today-idle") and open_app(TODAY)


def came_from_idle():
    """True once if Today was started because nobody was about (so it can start dimmed)."""
    try:
        os.remove(os.path.join(RUN, "today-idle"))
        return True
    except OSError:
        return False
