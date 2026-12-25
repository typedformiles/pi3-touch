#!/usr/bin/env python3
"""Runs (as root) when an app asks for the menu or for another app: see common/switcher.py.

/run/pi3-touch/request-home means the menu; /run/pi3-touch/request-app holds an app's id. Only
apps in apps.json can be started. Anything unclear, or an app that keeps crashing, gets the menu.
"""
import os
import subprocess

import launcher
import pitouch

RUN = "/run/pi3-touch"
MENU = "pi3-launcher.service"


def take(name):
    """A request's text, removing it; None if there isn't one."""
    path = os.path.join(RUN, name)
    try:
        with open(path) as f:
            text = f.read(100).strip()
    except (OSError, ValueError):
        text = None
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    return text


def main():
    home, wanted = take("request-home"), take("request-app")
    cfg = launcher.load_config()
    app = None if home is not None else next((a for a in cfg["apps"] if a["id"] == wanted), None)
    if app:
        pitouch.log(f"switching to {app['name']}")
        launcher.write_last(app)
        launcher.switch_wifi(app.get("wifi") or cfg.get("wifi"))
    subprocess.run(["systemctl", "start", "--no-block", app["target"] if app else MENU], check=False)


if __name__ == "__main__":
    main()
