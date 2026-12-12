# weather

Current conditions and a five-day strip for the Omarchy Quickshell stack, as a CLI and as one card.

Data comes from [MET Norway](https://api.met.no/) (**yr.no**) by default, with
[Open-Meteo](https://open-meteo.com/) as the alternative. Neither needs an API key. MET asks for an identifying
`User-Agent` with a contact address, does not allow the Yr name or logo, and asks to be credited: the card's footer
therefore says **Data from MET Norway**. A reading is cached according to each provider's terms (see below), and a
failed fetch backs off instead of asking again every thirty seconds.

The place is **Trondheim** unless you choose another one. Five Norwegian places are curated with their coordinates and
time zone, so the first run needs no geocoder, the options panel can find **any place in the world** with
Open-Meteo's geocoder, and the panel can follow this connection's IP location instead (**Automatic**, opt-in). A
searched place is stored with its coordinates, so it keeps working when the geocoder is unreachable.

## Caching and rate limits

MET's terms are the reason the numbers below are not negotiable:

| | MET Norway (`met`) | Open-Meteo |
| --- | --- | --- |
| Fresh for, Nordic coordinates | 30 minutes | 10 minutes |
| Fresh for, everywhere else | 3 hours | 10 minutes |
| After a failure | 30 minutes / 3 hours by region, longer if `Retry-After` says so | the same backoff |

- **Nordic** means the box MET covers best: latitude 54–72, longitude 4–32.
- The response's own `Expires` header can only lengthen those TTLs: the producer will not refetch before it, and an
  `Expires` already in the past (a skewed clock) does not shorten them. `--interval` cannot shorten MET's either.
- An expired entry is revalidated with `If-Modified-Since`; a `304 Not Modified` keeps the reading and only
  refreshes its fetch time.
- After a failure (a 429, a 403, an outage) the attempt is recorded and no new request is made until the backoff
  ends — serving the last reading, marked `stale`, is correct; retrying is not. Backoff carries a little jitter so
  two cards never retry in lockstep, and a `Retry-After` (seconds or a date) longer than the regional minimum is
  honoured. A 429 without one waits twice the minimum. A failed IP location lookup backs off the same way.
- Responses are requested with `Accept-Encoding: gzip` and decompressed with the standard library.
- Every entry is keyed by **service, place and day count**, so a failure for a newly chosen place can never show the
  previous place's weather; `--days` cannot poison the card's cache either.

MET also wants a reachable contact in the `User-Agent`. This repository is private, so a GitHub URL would not be one:
set `WEATHER_CONTACT` to the address you want MET to write to (an env var is enough, nothing is committed):

```bash
WEATHER_CONTACT=you@example.org weather --force
```

Without it the card identifies itself by name only. The card only sees the variable if it is set in Quickshell's own
environment (the one it is started from); exporting it in a shell affects only the command line.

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
weather --set-place auto      # Follow this connection's IP location (opt-in)
weather --search-place "Ulan Bator"   # Places matching a query, as JSON (the panel)
weather --set-place-id 2028462        # Save one of those results by id
```

`--json` prints everything the card reads, already formatted for display: temperatures as whole degrees, times as
`HH:MM` in the place's own zone (MET reports UTC, Open-Meteo is asked for `timezone=auto`), weather codes as words,
`source` as the attribution the footer shows, and `updated` as the time the reading was **fetched** (so a cached
reading truthfully shows its age), never the first forecast hour.
`stale` is true when the reading came from the cache because a refresh failed or is backing off; `error` carries the
reason in that case. A place the geocoder does not know, a network failure and a malformed response are all reported
the same way, and a reading is only ever shown for the place it belongs to.
`auto` says whether the Automatic choice is active and whether it had to fall back.

## Card

`WeatherCard.qml` is one card of the desktop-cards stack (see the repository README): a `CardFrame` whose content is
one readout line (temperature, condition, feels-like), a details line (wind, humidity, sunrise–sunset), and a
five-column strip with fixed column widths so the digits line up. It uses `JsonSource` on a 30-second timer and only
the shared `Theme` measurements and palette. With no reading and no error it sets `visible: false`, so the stack
closes the gap instead of showing an empty frame.

"Feels like" on yr.no is computed, not copied: the compact forecast has no apparent temperature, so the standard
shade-temperature formula (temperature, wind and humidity; Australian BoM) is used, and the tests check it against a
worked example.

## Options

`SUPER + ALT + W` opens `OptionsPanel.qml`, a focused layer-shell window at the top of the screen (or toggle it with
`qs -p <this checkout> ipc call cards options`, close it with `closeOptions`). It lists the services and the places,
highlights the current choices, and applies a click at once: the producer saves the choice to
`$XDG_CONFIG_HOME/desktop-cards/weather.json` and the card refetches. Escape closes the panel — while it is open it
holds the keyboard, because that is what a dialog is for. If the save fails, the panel shows the reason and keeps the
choices on screen instead of blanking itself.

### Automatic location

**Automatic** sits first among the places and is never chosen for you. It asks **ipwho.is** — a free, keyless, HTTPS
service — where this connection is, and uses the city it returns. It sees the public IP address and nothing else;
that is the whole privacy cost, and it is why the choice is opt-in rather than the default. The answer is cached for
six hours, so a desktop that opens and closes the panel does not keep asking. `--offline` uses the last detected place,
however old, else the manual one, and asks nothing.

A wrong answer is normal (an ISP can register a whole block in another town, a VPN exits elsewhere), so the header
names the detected place and marks it: `Lorenskog · auto`. If detection fails, the card falls back to the last manual
place — else Trondheim — and says so: `Trondheim · auto (fallback)`. Choosing a place manually always wins and is
remembered, so switching back to a manual choice restores the one that was active before Automatic.

### Place search

The search at the bottom of the panel is not limited to the curated list: type a name, press Enter, and the matches
come from Open-Meteo's geocoder anywhere in the world. Choosing one stores it next to the built-in places, so it is
offered again from then on (and still resolves with no network). Choosing the same spot twice reuses its key, even if
the geocoder words the region differently.

The saved file is small enough to edit by hand; `manual` is what Automatic falls back to and what a manual choice
writes:

```json
{
  "service": "met",
  "place": "ulaanbaatar",
  "manual": "ulaanbaatar",
  "places": {
    "ulaanbaatar": {"name": "Ulaanbaatar", "region": "Ulaanbaatar, Mongolia",
                    "latitude": 47.90771, "longitude": 106.88324, "timezone": "Asia/Ulaanbaatar"}
  }
}
```

A file that is not valid JSON, or not even UTF-8, falls back to the defaults and the panel shows the reason instead
of the producer printing a traceback.

### Layout

```
Trondheim                    SUPER+ALT+W to change
 -1°  Partly cloudy
      feels -9°            stale
wind 3 km/h  humidity 80%  09:09–15:11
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
- **`updated HH:MM`** is when the reading was fetched, and a cached reading also shows `stale` in the theme's yellow.

## Wiring

The stack is started and peeked by `desktop-cards` (see its README). The card runs
`python3 -m weather --json` from this directory; nothing is installed globally, and `pyproject.toml` only names the
`weather` entry point for anyone who wants it on `PATH`. The stack itself stays click-through and keyboard-less
(`mask: Region {}`, `keyboardFocus: None`); only the options surface takes input, and only while it is open.

## Tests

Standard library only, no new dependency, and the network is stubbed throughout:

```bash
./test.sh                      # from the desktop-cards root: every card's tests and qmllint
(cd cards/weather && PYTHONPATH=. python3 -m unittest discover -s tests -v)   # just this card
```

They cover the WMO and MET symbol wording (every symbol MET documents, enumerated), the time and weekday
formatting, the payloads built from recorded responses, the computed comfort temperature, the text renderer, the
daylight calculation against known Oslo times and polar night, the options store (a searched place kept without the
geocoder, Automatic preserving the manual place, unreadable files, failed saves, duplicate places), the geocoder's
hits and id lookup, IP geolocation (success, refusal, garbage, cached), both services' dispatch, every cache branch
(fresh, expired, forced, offline, another place, failed refresh, backoff, Retry-After, 304 revalidation, corrupt
cache, per-day keys) and contract tests that the card and the panel only read fields the producer's JSON contains.
