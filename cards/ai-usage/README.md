# ai-usage

Lightweight CLI/TUI monitor for remaining plan quotas and reset times across AI coding providers on Omarchy.

## Providers (zero-quota-burn)

- **Claude** (`claude`): reads OAuth token from `~/.claude/.credentials.json` (`CLAUDE_CONFIG_DIR`) and queries `api.anthropic.com/api/oauth/usage`.
- **Codex** (`codex`): reads `~/.codex/auth.json` (`CODEX_HOME`) and queries `chatgpt.com/backend-api/wham/usage`, with local fallback to `~/.codex/sessions/**/*.jsonl`.
- **Grok** (`grok`): reads the CLI's key from `~/.grok/auth.json` (`GROK_HOME`) and calls `GET https://cli-chat-proxy.grok.com/v1/billing?format=credits`, the billing endpoint Grok Build itself calls for `/usage`. Falls back to what the CLI last fetched: the `billing: fetched credits config` lines in `~/.grok/logs/unified.jsonl` and `~/.fulcrum-grok-meter/latest.json` (written by the third-party fulcrum-grok-meter plugin from the same log); the newer one wins. See [Grok limitations](#grok-limitations).
- **Freebuff** (`freebuff`): reads the token from the keyring (service `freebuff-cli`; or `~/.config/manicode/credentials.json`) and calls `GET https://www.codebuff.com/api/v1/freebuff/session` (read-only; starts no session). Shows the daily freebucks bar, with the freebucks balance (and the wallet part, `(+ 5)`) next to the name.
- **AGY / Antigravity** (`agy`): runs `agy -p /usage --output-format json` (cached for 5 minutes by default; press `r` or pass `--force` to refresh immediately).

## Freshness

| Provider | Asked at most every | Figures are from |
| --- | --- | --- |
| Claude, Codex | 30 s | the answer to that request |
| Freebuff | 60 s | the answer to that request |
| AGY | 5 min | the answer to that `agy` run |
| Grok | 60 s | the answer to that request; if it fails, an older reading marked `stale` |

- Cached figures older than 15 minutes say `as of <time>` (`as_of` in the JSON).
- A window whose reset has passed since the reading shows no percentage, only "reset since last reading" (`expired`).
- A failed fetch keeps the last good snapshot, marked `stale`, and is not retried for 5 minutes (`failures.json` next
  to the cache); `r` or `--force` retries at once.
- The card header's "updated" time is when the command last ran, not how old the figures are.

## Grok limitations

- The percentage is xAI's own figure for the weekly pool (the X subscription pool Grok Build draws on).
- The endpoint is the CLI's own and undocumented; it may change with any CLI update.
- The stored key expires (`expires_at` in `auth.json`, six hours after it was issued as seen on 2026-12-13). Only the CLI renews it: ai-usage never refreshes or writes
  it, so after expiry (HTTP 401) the card shows the fallback until Grok is used again.
- The fallback is marked `stale` and keeps the age of its reading. It is the last live answer or the CLI's last
  billing fetch, whichever is newer, and can be days old. The reason is in the JSON (`api_fallback_reason` or
  `last_error`). The log and the meter file are internal formats too.
- The plan name comes from the log or the meter file; the live answer has none.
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
