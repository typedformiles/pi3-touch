# Sleeve

Guess the album from its cover, on the HyperPixel (480x800 portrait). Ten covers from the Moode
library, each starting as a few big blocks and slowly sharpening.

Part of [Pi3 Touch](../../README.md). Install the whole project with `mac/deploy.sh`,
then pick **Sleeve** from the menu.

## The game

- Each cover starts 4 blocks across, worth 10 points. Every 2.5 seconds it sharpens and is worth one less, down
  to 1. It never gets sharp enough to read the title.
- Six albums to choose from: up to two others by the same artist, the rest with covers in similar colours.
- A wrong guess costs 3 points and is crossed out. A second ends the cover.
- The first four covers are the easiest, the next three sharpen more slowly, and the last three are in black and white.
- An album doesn't come up again for 60 covers. The best score and the fewest blocks are kept.

**Play it** on the answer screen plays that album straight away, after the track that's on; whatever
was queued stays queued. Nothing else here touches the music.

## Data

The [Moode web app's API](../moode-remote/) (`player` in `sleeve.json`): the album list once a day, a small copy of each cover
once ever, and the round's ten covers. The first time, it needs a minute to look at 60 covers before you can start.
Compilations by various artists are left out, and so are albums with no cover. Kept in `/var/lib/pi3-touch-sleeve`.
To check it: `python3 /opt/pi3-touch/apps/sleeve/sleeve_data.py --check`

## Service

```bash
journalctl -u pi3-sleeve -f
sudo systemctl restart pi3-sleeve
```

## Off-Pi

`python3 -m unittest discover tests` includes `tests/test_sleeve.py`. It covers the choices, scoring, covers that can't be had, and a whole round.
