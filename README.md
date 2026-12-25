# Pi3 Touch

A Raspberry Pi 3 with a Pimoroni HyperPixel 4.0 touch screen that boots into a menu of
apps. Pick one and it runs; each app has a way back to the menu. After a power cut it
counts down and restarts whatever was running last; otherwise the menu waits for a tap.

| App | What it does |
|---|---|
| [Today](apps/today/) | The time, the weather, one sentence worth knowing and three cards from the other apps, chosen for the time of day. The others give way to it when left alone. |
| [Booth Display](apps/booth-display/) | Slides full screen on an HDMI monitor; the HyperPixel becomes a Previous / Pause / Next remote. |
| [Moode Remote](apps/moode-remote/) | "Now playing" screen and controls for a [Moode Audio](https://moodeaudio.org/) player on the network. |
| [Weather](apps/weather/) | Conditions, wind for sailing, 7-day forecast and - at the coast - tides, for a few saved places. |
| [River](apps/river/) | How high the Thames is at Maidenhead, as water filling the screen, with any flood warnings nearby. |
| [World Clock](apps/world-clock/) | Six cities as analogue clocks, each face coloured by that city's sky right now. |
| [Energy & Grid](apps/energy/) | How clean the electricity is now, the generation mix, and the greenest hours of the next two days to plug in. |
| [Pi-hole](apps/pihole/) | What the network's Pi-hole is blocking - today's numbers, top domains and devices, live lookups - with a button to pause blocking. |
| [FPL Live](apps/fpl/) | A Fantasy Premier League team's points as the games go on, its mini-league tables, and the next deadline with injury news and fixtures. |
| [Departures](apps/departures/) | Live Elizabeth line trains from Taplow both ways, and westbound from Paddington with each train's time home. |
| [Planes Overhead](apps/planes/) | The aircraft around home on a radar-style map, with each one's route, type, height and photo. |
| [Trivia](apps/trivia/) | Quiz rounds of ten questions in 24 topics, from the Open Trivia Database. |
| [Word of the Day](apps/wotd/) | Merriam-Webster's word of the day: meaning, examples, where it comes from, and the words before it. |
| [Space Picture](apps/apod/) | NASA's Astronomy Picture of the Day, full screen, with the explanation and the weeks before it. |
| [Swifty](apps/swifty/) | Taylor Swift games: Swiftle (guess the day's song title, letter by letter), a quiz, and Song Showdown (pick between two songs to rank them all). |
| [Sleeve](apps/sleeve/) | Guess the album from its cover: the Moode library's covers as big blocks that slowly sharpen. |

## Layout

```
launcher/       the boot menu (launcher.py, apps.json, art/)
apps/<app>/     one folder per app
common/         pitouch.py - shared touch input + framebuffer drawing (stdlib only); pglook.py -
                text, icons and shapes for the pygame apps; pgapp.py - what most of them
                are built on: top row, tabs, touch, dimming, redrawing on change;
                switcher.py - moving between apps without the menu; fonts/
pi/             install.sh, systemd units, udev rule - runs on the Pi
mac/            tools you run on the Mac: deploy, find the Pi, send slides, status
tests/          off-Pi tests (python3 -m unittest discover tests; lua tests/test_rotate.lua)
```

## How it works on the Pi

- Everything installs to `/opt/pi3-touch`.
- `pi3-launcher.service` starts at boot and draws the menu: every app as a tile, the first
  in `launcher/apps.json` across the top (past 16 apps it adds pages: swipe sideways or tap
  the dots). Choosing an app starts its
  systemd target (`pi3-app-<id>.target`), which conflicts with the launcher and with every
  other app's target (the installer writes those) - so exactly one thing owns the screens
  at a time, however an app was started. That matters: only one program can drive the
  Pi's display hardware, which is also why HyperPixel panels are drawn straight into
  the framebuffer (`/dev/fb0`) instead of through a graphics library.
- An app asks for the menu by creating `/run/pi3-touch/request-home`, or for another app by
  writing its id to `/run/pi3-touch/request-app`; `pi3-home.path` notices and
  `launcher/home.py` does it (only apps in `apps.json` can be started).
- Ten minutes after the last touch, any app gives way to Today, except Moode while music is
  playing, Booth Display, and a screen put to sleep with the moon button. The menu stays put.
- The last app is remembered in `/var/lib/pi3-touch/last-app`, and the menu opens on its
  page. Just after power-up the menu also counts down 10 s and starts it again (so a booth
  display recovers from a power cut by itself); a tap anywhere stops that and stays on
  the menu. Coming back via an app's Home button there's no countdown. The menu notes
  that it has run in `/run/pi3-touch/menu-shown`, which disappears at every boot.
- An app that keeps crashing falls back to the menu rather than leaving a dead screen.

## Setting up a Pi

1. **Flash** Raspberry Pi OS Lite (32-bit) with Raspberry Pi Imager. In the settings:
   hostname `mooderemote`, user `tim`, SSH on, your Wi-Fi.
   (Phone hotspot? The Pi 3B is 2.4 GHz only - on an iPhone turn on *Maximise Compatibility*,
   and avoid curly apostrophes in the network name.)
2. **SSH key** (once, from the Mac):
   `ssh-keygen -t ed25519 -f ~/.ssh/mooderemote_ed25519 -N ""` then
   `ssh-copy-id -i ~/.ssh/mooderemote_ed25519.pub tim@mooderemote.local`
3. **Deploy**: `bash mac/deploy.sh` - installs packages (roughly 150 MB, mostly mpv and
   pygame), enables the HyperPixel, installs the launcher and apps, reboots if needed.
   Re-run it any time to update; it's safe to repeat.

Name not resolving (common on hotspots)? `bash mac/pi-find.sh` finds the Pi's address;
then prefix any tool with it, e.g. `PI=172.20.10.3 bash mac/deploy.sh`.

## Day to day

```bash
bash mac/status.sh            # what's running, recent logs, power
bash mac/slides.sh [folder]   # replace the Booth Display slides
bash mac/add-wifi.sh <SSID>   # save a Wi-Fi network on the Pi
bash mac/set-tide-key.sh      # save the ADMIRALTY tide API key on the Pi (Weather's tides)
bash mac/set-pihole-key.sh    # save the Pi-hole's app password on the Pi (the Pi-hole app)
bash mac/demo-tour.sh [delay] # hands-free ~80 s tour of the apps for filming (taps injected on the Pi)
```

## Wi-Fi per app

The menu (and any app without its own setting) uses the top-level `"wifi"` network in
`launcher/apps.json`; an app can name its own (Booth Display uses the phone hotspot, so
`mac/slides.sh` can reach it at a show). The launcher switches with `pi/bin/pi3-wifi`, and
only when the network is in range and saved on the Pi - otherwise it stays put.

- Save a network (password typed at a hidden prompt, sent straight to the Pi):
  `bash mac/add-wifi.sh <SSID> [priority]` - run it in your own Terminal.
- The Mac has to be on whichever network the Pi is on to manage it.
- Wi-Fi region: channels 12-13 (common on UK routers) need `cfg80211.ieee80211_regdom=GB`
  in `/boot/firmware/cmdline.txt`; a US region can see those networks but can't join them.

## Adding an app

1. `apps/<id>/` with the app.
2. `pi/systemd/pi3-app-<id>.target` (`Wants=` its services, `Conflicts=pi3-launcher.service`)
   and its services (`PartOf=` the target) - copy Moode's.
3. An entry in `launcher/apps.json`, then `python3 launcher/art/make_art.py` (needs Pillow) to
   redraw the menu - add an icon and a pair of colours for the app id in `make_art.py`
   (without them it gets its initial on a plain tile).
4. Give the app a way to create `/run/pi3-touch/request-home`, and call `hand_over()` from
   `common/switcher.py` if it should give way to Today. (`App` in `common/pgapp.py` does both.)
5. pygame apps: start only what you use (`pygame.display.init()` and `pygame.font.init()`,
   not `pygame.init()`, which also starts audio threads) and redraw only when something on
   screen changes - a Pi 3 repainting at 30 FPS spends over half a core on it. An app made
   from `App` in `common/pgapp.py` gets all this: write `paint()`, `state()` and `tapped()`.

## Hardware notes

- HyperPixel 4.0 rectangular: `dtoverlay=vc4-kms-dpi-hyperpixel4` (added by the installer).
- Its Goodix touch controller advertises landscape ranges (x 0-799, y 0-479), but raw x
  runs left-right and raw y top-bottom on the portrait panel - normalise each by its own
  range. (Assuming the long axis was vertical sent every tap to the middle button.)
- Mounted upside down? Set `"display": {"rotate": 180}` in `launcher/apps.json` (0 for upright)
  and deploy. Everything drawn on the HyperPixel turns over, and touches with it: the
  framebuffer and touch reading in `common/pitouch.py`, and the pygame apps through
  `common/pgscreen.py`. The HDMI output isn't affected.

## License

[MIT](LICENSE)
