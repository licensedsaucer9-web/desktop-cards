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

`outcome` is one of `launched`, `delayed`, `cancelled` or `scheduled`. Launch
Library has no outcome field, so it is derived: a flown status
(`Success`, `Failure`, `Partial Failure`, `In Flight`) means `launched`; a
T-0 in the past that never flew means `delayed`; a status containing "cancel"
means `cancelled`. Anything still ahead is `scheduled`.

The card shows one flat list: the three most recent launches, newest first,
then everything due within `UPCOMING_HORIZON_DAYS` (14) sorted soonest-first.
There is no header or divider: past rows name their outcome, upcoming rows
count down, and that difference is what separates the two blocks. The right-hand
column is left-aligned as a whole, so the `T-` prefixes and the outcome words
all start at one shared x.

## Underlay

`underlay/shell.qml` is a Quickshell `PanelWindow` on `WlrLayer.Bottom`, with
`ExclusionMode.Ignore` and no keyboard focus, mirroring the `ai-usage` underlay.
It is anchored to the bottom-right corner and stacks directly above the `ai-usage` card: it reads that
card's real top edge from `hyprctl layers` every 2 seconds, so it follows the card as it grows or shrinks
(fallback `bottomClearance`, 262px, when ai-usage is not running).

Peeking raises the layer to `Overlay` and darkens the card.

### Row layout

One line per launch, no header, three most recent first then upcoming within
14 days:

```
 🇺🇸  Sat 5 Dec  22:00  Falcon 9 · NROL-132                 launched
 🇺🇸  Fri 4 Dec  13:55  Falcon 9 · CHORUS                   launched
 🇷🇺  Thu 3 Dec      —  Soyuz 2.1b · 16 x Rassvet-3         launched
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
- **Upcoming rows count down, past rows name an outcome.** The `T-` values are
  re-derived from the cache every 30 seconds (`format_countdown`), so they tick
  without spending a request. `scheduled` is still the `outcome` value in
  `--json`, but it is never shown on the card.
- **`updated HH:MM`** reports when the snapshot was *fetched*, not when the row
  was drawn — the panel re-runs every 30 seconds but only refetches every two
  hours, so a render-time clock would claim fresher data than exists.

## Wiring

Autostart (`~/.config/hypr/autostart.lua`):

```lua
o.launch_on_start("quickshell -d -n -p /home/joakim/src/launch-watch/underlay/shell.qml")
```

Hold-binding (`~/.config/hypr/bindings.lua`). `SUPER+U` peeks both desktop
underlays together, so the two panels read as one stack. The calls are chained
with `;` rather than `&&` so a stopped instance cannot block the other one:

```lua
o.bind_hold(
  "SUPER + U",
  "Peek desktop underlays",
  "qs -p /home/joakim/src/ai-usage/underlay ipc call underlay peek; qs -p /home/joakim/src/launch-watch/underlay ipc call launchwatch peek",
  "Hide desktop underlays",
  "qs -p /home/joakim/src/ai-usage/underlay ipc call underlay unpeek; qs -p /home/joakim/src/launch-watch/underlay ipc call launchwatch unpeek"
)
```

The IPC target is `launchwatch` (the `ai-usage` underlay already owns `underlay`),
which also makes either panel independently addressable from a script or a
separate binding if you ever want one alone.

The shell script at `~/.local/bin/launch-watch` puts `~/src/launch-watch` on
`PYTHONPATH` and runs `python3 -m launch_watch`, the same way `ai-usage` does.

## Tests

Standard library only, no new dependency, and the network is stubbed
throughout, so the suite runs offline and never spends a Launch Library
request:

```bash
python3 -m unittest discover -s tests -v
```

It covers the countdown format and its width cap, outcome derivation, Oslo
day-rollover and coarse-precision handling, operator-vs-pad flags, the
recent-then-upcoming selection and its 14-day horizon, endpoint merging and
deduplication, cache round-tripping with the derived display keys, every
branch of `get_launches` (fresh cache, forced, offline, rate-limited,
network failure), and the rendered widths.
