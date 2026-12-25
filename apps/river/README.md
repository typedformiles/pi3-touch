# River

How high the Thames is at Maidenhead, on the HyperPixel (480x800 portrait): the screen fills
with water to the river's real level, against a gauge board like the ones on lock walls.

Part of [Pi3 Touch](../../README.md). Install the whole project with `mac/deploy.sh`,
then pick **River** from the menu.

## What it shows

- The level, whether it's low, normal or high, and how fast it's rising or falling (over the last
  three hours). The board marks the normal range and the record.
- The last four days as a line, and the flow: a cubic metre of water weighs a tonne.
- Blue water normally, brown once it's above the top of normal.
- **Flood alerts and warnings** within 10 km, as a button. Tap to read it; swipe if there are more.
- When the last reading was, if it's more than three hours old.

## Data

The Environment Agency's [flood-monitoring service](https://environment.data.gov.uk/flood-monitoring/doc/reference)
(free, no key), every 15 minutes. It can take half a minute to answer, so it's asked in the background and
the last readings are kept in `/var/lib/pi3-touch-river`. This uses Environment Agency flood and river level data from the
real-time data API (Beta).

`river.json` has the gauge (its level and flow measures), its normal range and record, the board's
ends in metres, and where to look for warnings. They're on the gauge's page in the service.
To check it: `python3 /opt/pi3-touch/apps/river/river_data.py --check`

## Service

```bash
journalctl -u pi3-river -f
sudo systemctl restart pi3-river
```

## Off-Pi

`python3 -m unittest discover tests` includes `tests/test_river.py`. It covers the sums, fetching and failures, reading a warning, and drawing at every height.
