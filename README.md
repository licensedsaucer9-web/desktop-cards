# desktop-cards

Small status cards for the Omarchy (Hyprland + Quickshell) desktop, in columns at the bottom right, below your
windows. Hold SUPER+U to peek: the cards rise above the windows and turn opaque. Double-tap SUPER+U to hide them,
and again to show them: the second tap of that double-tap peeks, so they flash up and stay up while you hold the key
(they keep running and refreshing while hidden; the state is not kept across a restart).

| Card | Shows | Data |
| --- | --- | --- |
| `cards/theme` | current Omarchy theme name, creator, and time to the next rotation (SUPER+ALT+T cycles theme) | `python3 -m theme_card --json` |
| `cards/tuitype` | current book, progress, last speed, sync state | `tuitype status --json` (the [tuitype](https://github.com/licensedsaucer9-web/tuitype) repo; SUPER+SHIFT+U brings its typing window forward) |
| `cards/launch-watch` | upcoming rocket launches, Oslo time | `python3 -m launch_watch --json` (Launch Library 2, cached) |
| `cards/weather` | current conditions and a five-day strip, with options | `python3 -m weather --json` (yr.no / MET Norway by default, Open-Meteo alternative, no API key; cached per each service's terms, backing off after a failure; `SUPER + ALT + W` for options, where Automatic — opt-in — follows this connection's IP via ipwho.is) |
| `cards/system-health` | GPU temperature, fan, power and VRAM, CPU and NVMe temperature, RAM and swap; yellow or red above a threshold | `python3 -m system_health --json` (`nvidia-smi`, sysfs and `/proc`, every 10 seconds) |
| `cards/ai-usage` | remaining plan quota per AI provider (Claude, Codex, Grok, AGY, Freebuff) | `python3 -m ai_usage --json` |
| `cards/repos` (second column) | how many GitHub repositories are synced, working and stale; `SUPER + ALT + R` for the full table | `python3 -m repos --json` (`gh api graphql`, cached 15 minutes, plus a read-only look at `~/src`) |

## Columns, no hardcoded spacing

`shell.qml` has one layer-shell window, as tall as the screen minus the bar and the margins, holding one
`CardColumns`. Each card is a `CardFrame` whose height comes from its content, so the cards stack by what they
contain: a card that grows pushes the others up, a card that is hidden (`visible: false`) closes the gap, nothing can
overlap and no offsets are tuned by hand.

Cards are listed per preferred column: theme, tuitype, launch-watch, weather, system-health and ai-usage on the right,
ai-activity and repos to their left, both bottom-aligned. When a column's cards do not fit the height, the topmost ones move to
the top of the next column to the left, and more columns are added if needed. A card moves back when there is room
again. The shared measurements (width, margins, gap, padding, fonts) and the palette (read from the Omarchy theme)
live in `common/Theme.qml`, so a card cannot drift from the others.

```
shell.qml            the window and the card order per column; IPC target "cards"
common/              layout/CardColumns.qml (placement and overflow, tests/), Theme.qml (palette +
                     measurements), CardFrame.qml (frame, header, "source" bottom left, "updated" line bottom
                     right), JsonSource.qml (runs a command that prints JSON, on a timer), qml_contract.py
cards/<name>/        <Name>Card.qml, the producer (Python package) if the card has one, tests/
test.sh              every card's tests the same way, then qmllint and the column layout tests
```

## Adding a card

1. `cards/<name>/<Name>Card.qml`: a `CardFrame` with `title`, optional `hint`, `updated`, and a `JsonSource` for the
   data; content goes inside the frame.
2. A producer that prints JSON (`--json`), with unit tests in `cards/<name>/tests/`.
3. A `tests/test_contract.py` that runs `qml_contract.qml_reads(...)` against the producer's real output (copy one
   of the existing ones): the QML may only read fields the JSON has.
4. Add the card to `shell.qml` (`import "cards/<name>"` and one line in `CardColumns`, plus its id in one of the
   `groups` lists).

## Requirements

Everything comes from the host: the Python packages have no third-party dependencies and there is no lockfile. The
versions below are the ones tested on 2026-12-13. They are the supported set, not enforced minimums: nothing checks
them at run time, so after upgrading one, run `./test.sh` and check the cards with a peek.

| Requirement | Tested version | Needed for |
| --- | --- | --- |
| Quickshell (`quickshell`, also installed as `qs`) | 0.3.2 (package `quickshell 0.3.2.r7.g2b4501a-15`, from Omarchy) | running the cards and the IPC calls |
| Qt 6, with QtQuick and QtQuick.Layouts (`qt6-base`, `qt6-declarative`, `qt6-wayland`) | 6.12.1 | the QML; `qmllint` in `./test.sh` (skipped if missing) |
| Hyprland | 0.57.2 | the desktop the layer-shell windows and key bindings are set up for |
| Python | 3.14.10 (`pyproject.toml` requires 3.11 or newer) | every card's producer |
| `git` | 2.56.1 | repos and theme cards |
| `gh` (package `github-cli`), logged in | 2.106.0 | repos card |
| `tuitype` checkout at `~/src/tuitype` (or `TUITYPE_REPO`) | 0.1.0, commit `de21ef5` | tuitype card and its contract test; run from source with `python3 -m tuitype`, so no `tuitype` command on `PATH` is needed |
| `agy` (Antigravity CLI), logged in | 1.5.30 | the AGY row of the AI usage card; found on `PATH`, in mise's `antigravity-cli` install or in `~/.local/bin` |
| `nvidia-smi` (package `nvidia-utils`) | 620.85.02 | the GPU rows of the system health card, hidden without it |
| `secret-tool` (package `libsecret`) | 0.21.8.2 | the Freebuff row, only when its token is kept in the desktop keyring |

The Claude, Codex and Grok rows need no command from those tools at run time: they read the login and session files
the CLIs leave behind.

## Running

```
quickshell -d -n -p ~/src/desktop-cards/shell.qml           # start (autostart.lua does this at login)
qs -p ~/src/desktop-cards ipc call cards peek               # unpeek / toggle / hide / show likewise (SUPER+U is bound to peek/unpeek;
                                                            # a double-tap is two peeks within 350 ms)
qs -p ~/src/desktop-cards ipc call cards options            # weather options panel (SUPER+ALT+W); closeOptions closes it
qs -p ~/src/desktop-cards ipc call cards repos              # repo table (SUPER+ALT+R); closeRepos closes it
qs -p ~/src/desktop-cards kill                              # stop (never pkill -f)
```

Hyprland wiring (`~/.config/hypr`): `autostart.lua` runs the `quickshell` line above; `bindings.lua` binds SUPER+U
(`o.bind_hold`) to the `peek` and `unpeek` calls, and SUPER+ALT+W (`o.bind`) to the weather card's `options` call. The repo table needs this line in `bindings.lua`:

```lua
o.bind("SUPER + ALT + R", "Repo status", "qs -p /home/joakim/src/desktop-cards ipc call cards repos")
```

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
  machine: `SUPER + U` (peek the stack), `SUPER + SHIFT + U` (tuitype), `SUPER + ALT + W` (weather options),
  `SUPER + ALT + R` (repo table), `SUPER + D` (the AI activity dashboard in a terminal, from the ai-activity-dashboard
  repo) and `SUPER + ALT + T` below. The file is otherwise a set of one-line `o.bind(...)` calls to copy back after a rebuild.
- `~/.config/hypr/bindings.lua` binds `SUPER + ALT + T` to
  `systemctl --user start --no-block omarchy-theme-rotate.service`. Because the shortcut starts the service, the
  script sees `INVOCATION_ID` set and cannot distinguish a keypress from a scheduled run — hence the unconditional
  reset above rather than a check on that variable.

The card itself degrades quietly when the timer is missing: `next_cycle` comes back empty and the `↻ next in …`
line is hidden.

## Repos card

The card shows three counts. `SUPER + ALT + R` (or the IPC call above) opens a table of every repository the account
owns: name, visibility, last event (the later of GitHub's last push and the newest local commit), status and notes,
latest event first. It scrolls with the wheel or the arrow and page keys; Escape or the same binding closes it.

Status, first match wins (a working row still lists what would have made it stale):

| Status | When |
| --- | --- |
| working (blue) | a `claude`, `codex` or `grok` process has its working directory, or an argument that is a path, inside one of the repository's checkouts or worktrees (an idle session counts; a prompt that only mentions the repository does not); or there are uncommitted changes touched in the last 2 hours |
| stale (orange) | older uncommitted changes; local default branch ahead of, behind or diverged from GitHub's; any branch besides the default one, local or on GitHub, archived repositories included; open pull requests or issues (closed ones do not count) |
| synced (green) | none of the above, with or without a local checkout |

Local checkouts are the repositories directly under `~/src` and `~/src/scratch`, plus any repository whose git
directory sits separately under `~/.local/share` (a `*.git` directory there with `core.worktree` set — the shape
used when the worktree itself holds other repositories). Set `REPOS_CARD_EXTRA_GIT_DIRS` (colon-separated paths)
to name those git directories explicitly instead of discovering them. Checkouts are matched to GitHub by their
`origin` URL, so folder names do not matter. Linked
worktrees belong to their repository. Deployment clones elsewhere (such as under `~/.local`) are not looked at. An
agent sitting in `~/src` itself counts for the workspace repository.

**Freshness.** The card runs the producer every minute. The local half is read each time and is read-only: no fetch,
and `git --no-optional-locks`, so it never gets in the way of a commit. So "behind" is judged against what GitHub
last answered. The GitHub half is one `gh api graphql` query (needs a logged-in `gh`), kept for 15 minutes in
`~/.cache/repos-card/cache.json`. After a failure nothing is retried for 15 minutes; the last good answer is shown
meanwhile with its age ("GitHub figures 2 h old"), or the error if there is none yet. Opening the table re-runs the
producer but does not get round the 15 minutes.

## System health card

Refreshed every 10 seconds. RAM in use is the total minus what the kernel calls available, so file caches do not count
as used. The CPU figure is the processor package, the NVMe one the hottest drive, and swap covers every swap device
(zram included). A graphics card that does not report its fan just shows no fan figure; processor and case fans are
not shown.

A reading above `warn` turns yellow, above `critical` red. To change that, put only the values that differ from these
defaults in `~/.config/desktop-cards/system-health.json`; `null` switches a step off. The next refresh picks it up, and
the card names any entry it had to ignore.

```json
{
  "gpu_temp":  { "warn": 80, "critical": 90 },
  "gpu_power": { "warn": 95, "critical": null },
  "vram":      { "warn": 90, "critical": 97 },
  "cpu_temp":  { "warn": 85, "critical": 95 },
  "nvme_temp": { "warn": 70, "critical": 80 },
  "ram":       { "warn": 85, "critical": 95 },
  "swap":      { "warn": 50, "critical": 80 }
}
```

Temperatures are in °C, the rest in percent (`gpu_power` of the card's power limit).

"⚠ not responding" on the GPU row means `nvidia-smi` hung for 3 seconds or could not reach the card, as when it has
dropped off the PCIe bus. A hung `nvidia-smi` may be impossible to kill, so no new one is started until it is gone.
"driver mismatch" means the driver was updated since the last restart.

## Tests

```
./test.sh
```

Per card: the producer's unit tests (network and the desktop are never touched) and a contract test that the card's
QML only reads fields its producer prints. Then `qmllint` over all QML (syntax and binding errors; the style checks
that flag every Quickshell type are off), then the column layout tests in `common/layout/tests` (`qmltestrunner`).
The tuitype contract test needs the tuitype repo (`TUITYPE_REPO`, default `~/src/tuitype`) and is skipped without it. The QML itself cannot be rendered in a test: check a change live with a
peek and a screenshot.

The layout is live-reloaded by Quickshell when a file changes, so avoid switching branches in the checkout the
desktop runs from; work in a `git worktree` instead.
