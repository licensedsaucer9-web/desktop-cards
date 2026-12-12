# weather

Current conditions and a five-day strip for the Omarchy Quickshell stack, as a CLI and as one card.

Data comes from [Open-Meteo](https://open-meteo.com/), which needs **no API key**: the free endpoint is for
non-commercial use and asks for attribution — *Weather data by Open-Meteo.com*, CC BY 4.0, which is what the card's
footer and this file carry. Its model refreshes about every fifteen minutes, so the snapshot is cached for **ten
minutes**; the panel re-runs every thirty seconds and is served from that cache.

## Usage

```bash
weather                       # Plain text, current reading and the strip
weather --json                # Machine-readable JSON (Quickshell, Waybar)
weather --offline             # Cached reading only, no network
weather --force               # Bypass the cache and refetch
weather --place Bergen        # Any place the Open-Meteo geocoder knows (default: Oslo)
weather --days 3              # Shorter strip
```

`--json` prints everything the card reads, already formatted for display: temperatures as whole degrees, times as
`HH:MM` in the place's own zone (the request asks for `timezone=auto`), weather codes as words, and `updated` as the
observation time the model reported — not the time of the run, so the card never claims fresher data than exists.
`stale` is true when the reading came from the cache because a refresh failed; `error` carries the reason in that
case. A place the geocoder does not know, a network failure and a malformed response are all reported the same way,
and the last good reading is preferred over a blank card.

## Card

`WeatherCard.qml` is one card of the desktop-cards stack (see the repository README): a `CardFrame` whose content is
one readout line (temperature, condition, feels-like), a details line (wind, humidity, today's high/low and
sunrise–sunset), and a five-column strip with fixed column widths so the digits line up. It uses `JsonSource` on a
30-second timer and only the shared `Theme` measurements and palette. With no reading and no error it sets
`visible: false`, so the stack closes the gap instead of showing an empty frame.

### Layout

```
Weather                          Oslo
 -1°  Partly cloudy
      feels -4°            stale
wind 3 km/h  humidity 80%  H 0°  L -6°  09:09–15:11
 Today   Sun    Mon    Tue    Wed
    0°    -4°     0°     0°     5°
   -6°    -7°    -6°    -4°    -4°
Cloudy  Snow   Snow   Drizzle Drizzle
```

- **One size for the readout**, derived from `Theme.fontTitle` — no new font size enters the stack.
- **`short` words** (`Cloudy`, `Snow`, `Drizzle`) are what fit a fifth of the card; the full wording is in
  `condition` for the terminal and any wider use.
- **Sunrise–sunset** appears only when the day has one: polar day and night leave it empty rather than inventing a
  clock.
- **`updated HH:MM`** is the model's observation time, and a cached reading also shows `stale` in the theme's yellow.

## Wiring

The stack is started and peeked by `desktop-cards` (see its README). The card runs
`python3 -m weather --json` from this directory; nothing is installed globally, and `pyproject.toml` only names the
`weather` entry point for anyone who wants it on `PATH`.

## Tests

Standard library only, no new dependency, and the network is stubbed throughout:

```bash
./test.sh                      # from the desktop-cards root: every card's tests and qmllint
(cd cards/weather && PYTHONPATH=. python3 -m unittest discover -s tests -v)   # just this card
```

They cover the WMO wording (including an unknown code), the time and weekday formatting, the payload built from a
recorded response, the text renderer, every cache branch (fresh, forced, offline, failed refresh, corrupt cache) and
a contract test that the QML only reads fields the producer's JSON actually contains.
