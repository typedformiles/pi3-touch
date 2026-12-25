# Weather

Weather for a few saved places on the HyperPixel (480x800 portrait): conditions now,
wind for sailing, a 7-day forecast and, for coastal places, tides.

Part of [Pi3 Touch](../../README.md). Install the whole project with `mac/deploy.sh`,
then pick **Weather** from the menu.

## Screens

**Now** fills the screen with the sky as it is, day or night, at the place named at the top.
Swipe left or right, or tap the name, to change place. Tap a part of it for the detail, and
the arrow top left to come back (it goes back by itself after a minute).

| Screen | Tap | Shows |
|---|---|---|
| **Now** | | Temperature, conditions, the day's high and low, and what it feels like; the next 10 hours; wind speed, gusts, direction and Beaufort force; the next high or low tide at the coast, or the chance of rain in the next 3 hours inland; the next sunrise or sunset |
| **Wind** | the wind | A compass, and the next 12 hours in knots: a bar for the wind in its colour with the gusts paler above it, and an arrow for the direction; when it will be strongest |
| **Week** | the hours, or the rain | 7 days: conditions, chance of rain, low and high temperature on the week's scale, strongest wind |
| **Tides** | the tide | Only for places with a `tide_station`. Rising or falling, the height now and the next high or low; the day's tide curve with its highs and lows; tap a day along the bottom for the next 7 |

Wind colours (knots): grey under 5 · green 5–11 · yellow 12–17 · orange 18–24 · red 25+.
Wind arrows point the way the wind is blowing, as on weather maps. The text gives the
direction it comes from.

When the forecast is over an hour old, a note under the place's name says when it's from (the
app keeps showing what it has cached). The Home and moon (sleep) buttons work as they do in Moode.

## Places

Places are listed in `locations.json`:

```json
{"name": "Hunstanton", "lat": 52.938, "lon": 0.490, "tide_station": "Hunstanton"}
```

`tide_station` is an ADMIRALTY station name. The app looks the name up once and
remembers it. Deploy again after editing.

## Data

- **Weather:** [Open-Meteo](https://open-meteo.com/), free with no key (it uses the Met
  Office's UK model here). The app fetches it every 15 minutes for every place, so
  switching between places is instant.
- **Tides:** the [ADMIRALTY UK Tidal API](https://admiraltyapi.portal.azure-api.net/),
  *Discovery* tier, which is free with a key. It gives official high and low water times
  and heights (above chart datum, the same figures the BBC shows) for today and the next
  6 days. Between those points the curve is drawn as a cosine, the usual tide-table
  approximation. The app fetches tides every 6 hours. © Crown copyright, UKHO.
  - Save the key on the Pi with `bash mac/set-tide-key.sh`. Run it in your own Terminal,
    because the key is typed at a hidden prompt. It is stored in
    `/etc/pi3-touch/admiralty-key` and never goes into the repo.
  - To check the key and stations on the Pi:
    `python3 /opt/pi3-touch/apps/weather/weather_data.py --check`
- **Cache:** everything fetched is cached in `/var/lib/pi3-touch-weather`, so after a
  restart, or when you're offline, the screen shows the last data it had.

## Service

```bash
journalctl -u pi3-weather -f        # live logs ([weather] lines for fetch problems)
sudo systemctl restart pi3-weather
```

## Off-Pi

`python3 -m unittest discover tests` covers the data side. Its screen tests also draw
every page when pygame is installed.
