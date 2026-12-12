# weather

Current conditions and a five-day strip for the Omarchy Quickshell stack, as a CLI and as one card.

Data comes from [MET Norway](https://api.met.no/) (**yr.no**) by default, with
[Open-Meteo](https://open-meteo.com/) as the alternative. Neither needs an API key. MET asks for an identifying
`User-Agent` with a contact address (the producer sends one) and does not allow the Yr name or logo, which is why the
card's footer says `met.no`. Both models refresh every ten to fifteen minutes, so a reading is cached for **ten
minutes**; the panel re-runs every thirty seconds and is served from that cache.

The place is **Trondheim** unless you choose another one. Five Norwegian places are curated with their coordinates and
time zone, so the first run needs no geocoder, and the options panel can find **any place in the world** with
Open-Meteo's geocoder (it works whatever service you read the weather from). A searched place is stored with its
coordinates, so it keeps working when the geocoder is unreachable.

## Usage

```bash
weather                       # Plain text, current reading and the strip
weather --json                # Machine-readable JSON (Quickshell, Waybar)
weather --offline             # Cached reading only, no network
weather --force               # Bypass the cache and refetch
weather --service open-meteo  # Read from the other service, without saving it
weather --place Bergen        # Another curated place, or anything the geocoder knows
weather --days 3              # Shorter strip

weather --options             # The choices and the current selection, as JSON (the panel)
weather --set-service met     # Save the service to use from now on
weather --set-place oslo      # Save a built-in place, or any name the geocoder knows
weather --search-place "Ulan Bator"   # Places matching a query, as JSON (the panel)
weather --set-place-id 2028462        # Save one of those results by id
```

`--json` prints everything the card reads, already formatted for display: temperatures as whole degrees, times as
`HH:MM` in the place's own zone (MET reports UTC, Open-Meteo is asked for `timezone=auto`), weather codes as words,
`source` as the attribution the footer shows, and `updated` as the observation time the model reported — not the
time of the run, so the card never claims fresher data than exists.
`stale` is true when the reading came from the cache because a refresh failed; `error` carries the reason in that
case. A place the geocoder does not know, a network failure and a malformed response are all reported the same way,
and the last good reading is preferred over a blank card.

## Card

`WeatherCard.qml` is one card of the desktop-cards stack (see the repository README): a `CardFrame` whose content is
one readout line (temperature, condition, feels-like), a details line (wind, humidity, sunrise–sunset), and a
five-column strip with fixed column widths so the digits line up. It uses `JsonSource` on a 30-second timer and only
the shared `Theme` measurements and palette. With no reading and no error it sets `visible: false`, so the stack
closes the gap instead of showing an empty frame.

## Options

`SUPER + ALT + W` opens `OptionsPanel.qml`, a focused layer-shell window at the top of the screen (or toggle it with
`qs -p <this checkout> ipc call cards options`, close it with `closeOptions`). It lists the services and the places,
highlights the current choices, and applies a click at once: the producer saves the choice to
`$XDG_CONFIG_HOME/desktop-cards/weather.json` and the card refetches. Escape closes the panel — while it is open it
holds the keyboard, because that is what a dialog is for.

The place search at the bottom of the panel is not limited to the curated list: type a name, press Enter, and the
matches come from Open-Meteo's geocoder anywhere in the world. Choosing one stores it next to the built-in places, so
it is offered again from then on (and still resolves with no network).

The saved file is small enough to edit by hand; a searched place is stored once, under a slug key:

```json
{
  "service": "met",
  "place": "ulaanbaatar",
  "places": {
    "ulaanbaatar": {"name": "Ulaanbaatar", "region": "Ulaanbaatar, Mongolia",
                    "latitude": 47.90771, "longitude": 106.88324, "timezone": "Asia/Ulaanbaatar"}
  }
}
```

### Layout

```
Trondheim                    SUPER+ALT+W to change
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
  clock. MET's forecast has no daylight window, so it is computed locally (NOAA's equations) from the place's
  coordinates and zone.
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

They cover the WMO and MET symbol wording (including unknown codes), the time and weekday formatting, the payloads
built from recorded responses, the text renderer, the daylight calculation against known Oslo times and polar night,
the options store (including a searched place kept without the geocoder), the geocoder's hits and id lookup, both
services' dispatch, every cache branch (fresh, forced, offline, failed refresh, corrupt cache) and contract tests that
the card and the panel only read fields the producer's JSON actually contains.
