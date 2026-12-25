# Today

The screen for when nobody's using the screen, on the HyperPixel (480x800 portrait): the time,
the weather outside, one sentence worth reading, and three cards from the other apps, chosen
for the moment.

Part of [Pi3 Touch](../../README.md). Install the whole project with `mac/deploy.sh`,
then pick **Today** from the menu, or leave any other app alone for ten minutes.

## What it shows

| When | Cards, best first (the first three with something to show) |
|---|---|
| A Premier League match is on | Your FPL team's live points, then as below |
| Weekday mornings (5 to 11) | Trains, the day's weather, word of the day |
| Weekend mornings | The day's weather, word of the day, space picture |
| Afternoons (11 to 17) | The hours ahead, best time to plug in, space picture |
| Evenings and nights | Best time to plug in, tomorrow's weather, space picture |

A card with nothing to show (no trains on Christmas Day) is passed over for the next. Tap a card
to open its app.

The sentence is the first of these that applies: a flood warning nearby, trouble on the
Elizabeth line (weekday mornings), live FPL points, an FPL deadline within 8 hours, rain or snow
in the rest of the day, frost tonight, when to run the dishwasher (evenings), or how the day looks.

## Data

It fetches nothing of its own: it runs the other apps' data modules (Departures, Weather, Energy,
FPL, Word of the Day, Space Picture, River) with their settings, and shares their caches in
`/var/lib/pi3-touch-*`. It uses the first place or station in each app's settings. To see what it would say now:
`python3 /opt/pi3-touch/apps/today/today_data.py --check`

When it starts because nobody was about, it starts dimmed. See `common/switcher.py`.

## Service

```bash
journalctl -u pi3-today -f
sudo systemctl restart pi3-today
```

## Off-Pi

`python3 -m unittest discover tests` includes `tests/test_today.py`. It covers which cards and which sentence come up when, one app's data going wrong, and drawing every card.
