# desktop-cards

Small status cards for the Omarchy (Hyprland + Quickshell) desktop, all in **one** Quickshell surface at the bottom
right, below your windows. Hold SUPER+U to peek: the stack rises above the windows and turns opaque. Double-tap
SUPER+U to hide the stack, and again to show it: the second tap of that double-tap peeks, so the stack flashes up and stays up while you hold the key (it keeps running and refreshing while hidden; the state is not kept
across a restart).

| Card | Shows | Data |
| --- | --- | --- |
| `cards/theme` | current Omarchy theme name, creator, and time to the next rotation (SUPER+ALT+T cycles theme) | `python3 -m theme_card --json` |
| `cards/tuitype` | current book, progress, last speed, sync state | `tuitype status --json` (the [tuitype](https://github.com/licensedsaucer9-web/tuitype) repo; SUPER+SHIFT+U brings its typing window forward) |
| `cards/launch-watch` | upcoming rocket launches, Oslo time | `python3 -m launch_watch --json` (Launch Library 2, cached) |
| `cards/weather` | current conditions and a five-day strip, with options | `python3 -m weather --json` (yr.no / MET Norway by default, Open-Meteo alternative, no API key; cached per each service's terms, backing off after a failure; `SUPER + ALT + W` for options, where Automatic — opt-in — follows this connection's IP via ipwho.is) |
| `cards/ai-usage` | remaining plan quota per AI provider (Claude, Codex, Grok, AGY, Freebuff) | `python3 -m ai_usage --json` |

## One stack, no hardcoded spacing

`shell.qml` puts every card in a single `ColumnLayout` inside one layer-shell window. Each card is a `CardFrame`
whose height comes from its content, so the cards stack by what they contain: a card that grows pushes the others
up, a card that is hidden (`visible: false`) closes the gap, nothing can overlap and no offsets are tuned by hand.
The shared measurements (width, margins, gap, padding, fonts) and the palette (read from the Omarchy theme) live in
`common/Theme.qml`, so a card cannot drift from the others.

```
shell.qml            the stack: theme, tuitype, launch-watch, weather, ai-usage; IPC target "cards" (peek / unpeek / toggle / options)
common/              Theme.qml (palette + measurements), CardFrame.qml (frame, header, "source" bottom
                     left, "updated" line bottom right), JsonSource.qml (runs a command that prints JSON,
                     on a timer), qml_contract.py
cards/<name>/        <Name>Card.qml, the producer (Python package) if the card has one, tests/
test.sh              every card's tests the same way, then qmllint
```

## Adding a card

1. `cards/<name>/<Name>Card.qml`: a `CardFrame` with `title`, optional `hint`, `updated`, and a `JsonSource` for the
   data; content goes inside the frame.
2. A producer that prints JSON (`--json`), with unit tests in `cards/<name>/tests/`.
3. A `tests/test_contract.py` that runs `qml_contract.qml_reads(...)` against the producer's real output (copy one
   of the existing ones): the QML may only read fields the JSON has.
4. Add the card to `shell.qml` (`import "cards/<name>"` and one line in the `ColumnLayout`).

## Running

```
quickshell -d -n -p ~/src/desktop-cards/shell.qml           # start (autostart.lua does this at login)
qs -p ~/src/desktop-cards ipc call cards peek               # unpeek / toggle / hide / show likewise (SUPER+U is bound to peek/unpeek;
                                                            # a double-tap is two peeks within 350 ms)
qs -p ~/src/desktop-cards ipc call cards options            # weather options panel (SUPER+ALT+W); closeOptions closes it
qs -p ~/src/desktop-cards kill                              # stop (never pkill -f)
```

Hyprland wiring (`~/.config/hypr`): `autostart.lua` runs the `quickshell` line above; `bindings.lua` binds SUPER+U
(`o.bind_hold`) to the `peek` and `unpeek` calls, and SUPER+ALT+W (`o.bind`) to the weather card's `options` call.
The CLIs `~/.local/bin/ai-usage` and `launch-watch` put `cards/<name>` on `PYTHONPATH`.

### Not in this repository

Two pieces the theme card depends on live outside this repo and outside every git repo: they exist only on this
machine, so GitHub does not back them up and they are lost if the desktop is set up from scratch. Neither is
recreated by `~/.local/share/omarchy-dark-themes/ensure.sh`, which installs only `omarchy-theme-list` and
`theme-mode`.

- `~/.local/bin/omarchy-theme-rotate` does the rotation (a different theme, then a different wallpaper from it),
  run by the user units `omarchy-theme-rotate.timer` / `.service` with `OnActiveSec=2h`. It restarts the timer at
  the start of every run, which is what makes SUPER+ALT+T reset the countdown to a full two hours; without that
  line a manual cycle would leave the old deadline in place.
- `~/.config/hypr/bindings.lua` is not versioned either, so the desktop shortcuts it carries live only on this
  machine: `SUPER + U` (peek the stack), `SUPER + SHIFT + U` (tuitype), `SUPER + ALT + W` (weather options) and
  `SUPER + ALT + T` below. The file is otherwise a set of one-line `o.bind(...)` calls to copy back after a rebuild.
- `~/.config/hypr/bindings.lua` binds `SUPER + ALT + T` to
  `systemctl --user start --no-block omarchy-theme-rotate.service`. Because the shortcut starts the service, the
  script sees `INVOCATION_ID` set and cannot distinguish a keypress from a scheduled run — hence the unconditional
  reset above rather than a check on that variable.

The card itself degrades quietly when the timer is missing: `next_cycle` comes back empty and the `↻ next in …`
line is hidden.

## Tests

```
./test.sh
```

Per card: the producer's unit tests (network and the desktop are never touched) and a contract test that the card's
QML only reads fields its producer prints. Then `qmllint` over all QML (syntax and binding errors; the style checks
that flag every Quickshell type are off). The tuitype contract test needs the tuitype repo (`TUITYPE_REPO`, default
`~/src/tuitype`) and is skipped without it. The QML itself cannot be rendered in a test: check a change live with a
peek and a screenshot.

The layout is live-reloaded by Quickshell when a file changes, so avoid switching branches in the checkout the
desktop runs from; work in a `git worktree` instead.
