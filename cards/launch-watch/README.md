# launch-watch

The three most recent rocket launches plus everything due in the next two
weeks, always in **Europe/Oslo time**, as a CLI/TUI and as an Omarchy
Quickshell underlay that sits above the `ai-usage` panel.

Data comes from [Launch Library 2](https://thespacedevs.com/llapi) (thespacedevs),
which needs no API key. Anonymous access allows roughly 15 requests per hour, so
the snapshot is cached for **two hours**; the outcome labels are re-derived from
that cache on every run, so they never go stale between network refreshes.

## Usage

```bash
launch-watch                 # Live TUI (q=quit, r=refresh, h=HUD toggle)
launch-watch --once          # Print once and exit
launch-watch --hud           # Compact borderless HUD layout
launch-watch --json          # Machine-readable JSON (Quickshell, Waybar)
launch-watch --offline       # Cached snapshot only, no network
launch-watch --force         # Bypass the cache
launch-watch --limit 5       # Show more recent launches (default 3)
```

`--json` emits each launch with both the raw UTC `net` and preformatted Oslo
fields (`oslo_date`, `oslo_clock`, `oslo_label`, `exact`), so consumers never
have to reason about time zones themselves. `exact` is false when T-0 is only
known to the day, in which case `oslo_clock` is `—`; that keeps Long March
placeholders from being presented as real launch times.

`outcome` is one of `launched`, `cancelled`, `delayed`, `today` or `scheduled`.
Launch Library has no outcome field, so it is derived: a flown status
(`Success`, `Failure`, `Partial Failure`, `In Flight`) means `launched`; a
status containing "cancel" means `cancelled`; a status naming a delay means
`delayed`; a T-0 that has passed keeps the launch `today` until the Oslo date
rolls over, because a window that has only just opened has not slipped yet and
a date-only record has no moment to call late. A T-0 that passed on an earlier
Oslo day means `delayed`, and anything still ahead is `scheduled`. On the card
`today` is drawn in the theme's blue rather than the green used for a finished
launch, so a window that has only just opened reads as current.

The card shows one flat list ordered by date like a table, oldest at the top: the three most recent launches
(oldest first), then everything due within `UPCOMING_HORIZON_DAYS` (14), soonest first, so the furthest launch is last.
There is no header or divider: past rows name their outcome, upcoming rows
count down, and that difference is what separates the two blocks. The right-hand
column is left-aligned as a whole, so the `T-` prefixes and the outcome words
all start at one shared x.

## Card

`LaunchWatchCard.qml` is one card of the desktop-cards stack (see the repository README): it uses the shared
`CardFrame` (header, body, `source` bottom left, `updated` line bottom right) and runs
`python3 -m launch_watch --json --limit 3` every 30 seconds. The footer attributes the data to `thespacedevs.com`
(the Launch Library 2 operator) in place of blank space, so attribution costs no height. Placement, peek and theming belong to the stack, not to this
card.

### Row layout

One line per launch, three most recent first then upcoming within
14 days:

```
 🇷🇺  Thu 3 Dec      —  Soyuz 2.1b · 16 x Rassvet-3         launched
 🇺🇸  Fri 4 Dec  13:55  Falcon 9 · CHORUS                   launched
 🇺🇸  Sat 5 Dec  22:00  Falcon 9 · NROL-132                 launched
 🇺🇸  Mon 7 Dec  16:50  Falcon 9 · OneWeb 21                T-1d 02h
 🇨🇳  Thu 10 Dec     —  Long March 4B · Unknown Payload     T-3d 09h
 🇨🇳  Thu 10 Dec     —  Long March 12 · SatNet LEO Group T… T-3d 17h
 🇺🇸  Thu 10 Dec 15:01  Falcon 9 · NROL-53                  T-4d 00h
 🇺🇸  Sun 13 Dec 01:20  Falcon 9 · USSF-xxx ("TH-4")        T-6d 10h
 🇫🇷  Fri 18 Dec 01:36  Ariane 62 · Metop-SG B1             T-11d 11h
```

- **Flag** is the *operator's* country, not the pad's, so an Ariane launched
  from Kourou reads 🇫🇷 rather than 🇬🇫.
- **The vehicle identifies the operator**, so no company column: `Falcon 9`
  implies SpaceX, `Long March` implies CASC, `Ariane` implies Arianespace.
  "Block 5" is stripped for width.
- **Date and time are fixed-width columns** (`dateWidth`, `clockWidth`) rather
  than layout-sized, because a proportional font would otherwise make the
  columns wander between rows.
- **`—` instead of a clock** when T-0 is only known to the day.
- **No location**, and the right-hand column is left-aligned inside a 58px box
  so the `T-` prefix and the outcome words share one edge.
- **Upcoming rows count down, past rows name an outcome, and a launch that has
  only just passed keeps ticking up on its own day.** `T-`/`T+` values are
  re-derived from the cache every 30 seconds (`format_countdown`,
  `format_elapsed`), so they tick without spending a request. A date-only
  record (no clock time, e.g. today's Soyuz) shows `today` instead of inventing
  a `T+` value, and becomes `delayed` once the Oslo day is over or the feed
  confirms a delay.
- **`updated HH:MM`** reports when the snapshot was *fetched*, not when the row
  was drawn — the panel re-runs every 30 seconds but only refetches every two
  hours, so a render-time clock would claim fresher data than exists.

## Wiring

The stack is started and peeked by `desktop-cards` (see its README). The shell script at `~/.local/bin/launch-watch`
puts `~/src/desktop-cards/cards/launch-watch` on `PYTHONPATH` and runs `python3 -m launch_watch`.

## Tests

Standard library only, no new dependency, and the network is stubbed
throughout, so the suite runs offline and never spends a Launch Library
request:

```bash
./test.sh                      # from the desktop-cards root: every card's tests and qmllint
(cd cards/launch-watch && PYTHONPATH=. python3 -m unittest discover -s tests -v)   # just this card
```

It covers the countdown format and its width cap, outcome derivation, Oslo
day-rollover and coarse-precision handling, operator-vs-pad flags, the
recent-then-upcoming selection and its 14-day horizon, endpoint merging and
deduplication, cache round-tripping with the derived display keys, every
branch of `get_launches` (fresh cache, forced, offline, rate-limited,
network failure), and the rendered widths.
