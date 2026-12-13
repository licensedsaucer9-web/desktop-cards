# ai-usage

Lightweight CLI/TUI monitor for remaining plan quotas and reset times across AI coding providers on Omarchy.

## Providers (zero-quota-burn)

- **Claude** (`claude`): reads OAuth token from `~/.claude/.credentials.json` (`CLAUDE_CONFIG_DIR`) and queries `api.anthropic.com/api/oauth/usage`.
- **Codex** (`codex`): reads `~/.codex/auth.json` (`CODEX_HOME`) and queries `chatgpt.com/backend-api/wham/usage`, with local fallback to `~/.codex/sessions/**/*.jsonl`.
- **Grok** (`grok`): local only. Reads what the Grok CLI itself last fetched: the `billing: fetched credits config` lines in `~/.grok/logs/unified.jsonl` (`GROK_HOME`) and `~/.fulcrum-grok-meter/latest.json` (written by the third-party fulcrum-grok-meter plugin from the same log); the newer one wins. See [Grok limitations](#grok-limitations).
- **Freebuff** (`freebuff`): reads the token from the keyring (service `freebuff-cli`; or `~/.config/manicode/credentials.json`) and calls `GET https://www.codebuff.com/api/v1/freebuff/session` (read-only; starts no session). Shows the daily freebucks bar, with the freebucks balance (and the wallet part, `(+ 5)`) next to the name.
- **AGY / Antigravity** (`agy`): runs `agy -p /usage --output-format json` (cached for 5 minutes by default; press `r` or pass `--force` to refresh immediately).

## Freshness

| Provider | Asked at most every | Figures are from |
| --- | --- | --- |
| Claude, Codex | 30 s | the answer to that request |
| Freebuff | 60 s | the answer to that request |
| AGY | 5 min | the answer to that `agy` run |
| Grok | 10 s (local read) | the CLI's last billing fetch, which can be days old |

- Cached figures older than 15 minutes say `as of <time>` (`as_of` in the JSON).
- A window whose reset has passed since the reading shows no percentage, only "reset since last reading" (`expired`).
- A failed fetch keeps the last good snapshot, marked `stale`, and is not retried for 5 minutes (`failures.json` next
  to the cache); `r` or `--force` retries at once.
- The card header's "updated" time is when the command last ran, not how old the figures are.

## Grok limitations

- The percentage is xAI's own figure for the weekly pool, in whole percent, as of the last time the CLI fetched it. It
  is not an estimate, but it is not live: the CLI fetches it only now and then while in use (23 lines in the log as of
  2026-12-13). Use of the same pool elsewhere shows up only at the next fetch. Running `/usage` in the Grok TUI shows
  the current figure.
- There is no supported way to ask for it from a script here. `grok usage --json` is documented, but on this setup it
  answers "can't show your plan's usage here yet" (it needs Grok's newer daemon route, and the docs we found give no
  switch for it). If that command starts working, it should replace the log reader.
- The log and the meter file are internal formats that may change with any CLI update.
- The prepaid balance is read as cents (`49` is shown as `$0.49`).
- The on-demand figures are not shown: their unit is unverified. They are in the JSON `extra` as `*_raw`.

## Usage

```bash
ai-usage                  # Live auto-refreshing TUI (q=quit, r=refresh, h=HUD toggle)
ai-usage --once           # Print once and exit
ai-usage --hud            # Compact borderless HUD layout
ai-usage --json           # Machine-readable JSON (for scripts, Waybar, Quickshell)
ai-usage --offline        # Local files & cache only
ai-usage --providers claude,grok
```

## Card

`AiUsageCard.qml` is the bottom card of the [desktop-cards](../../README.md) stack: shared `CardFrame`, runs
`python3 -m ai_usage --json` every minute. Placement, peek and theming belong to the stack.

## Tests

```bash
./test.sh                      # from the desktop-cards root: every card's tests and qmllint
(cd cards/ai-usage && PYTHONPATH=. python3 -m unittest discover -s tests -v)
```
