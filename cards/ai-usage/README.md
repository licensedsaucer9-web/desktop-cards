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
- The stored key lasts six hours. ai-usage renews it itself: see [Grok key renewal](#grok-key-renewal).
- The fallback is marked `stale` and keeps the age of its reading. It is the last live answer or the CLI's last
  billing fetch, whichever is newer, and can be days old. The reason is in the JSON (`api_fallback_reason` or
  `last_error`). The log and the meter file are internal formats too.
- The plan name comes from the log or the meter file; the live answer has none.
- The prepaid balance is read as cents (`49` is shown as `$0.49`).
- The on-demand figures are not shown: their unit is unverified. They are in the JSON `extra` as `*_raw`.

## Grok key renewal

When the key in `~/.grok/auth.json` has expired, or the billing endpoint answers 401, ai-usage renews it with the
OAuth `refresh_token` grant against `https://auth.x.ai/oauth2/token` (the CLI's public client, no secret) and asks
once more. Only `key`, `refresh_token` and `expires_at` change; everything else in the file is kept, mode 600.
`--offline` never renews. Any failure leaves the card on its fallback, with the reason in the JSON.

**Risk.** This uses the CLI's own, undocumented login. The refresh token rotates: each renewal ends the old one. If
the new one is lost (the process is killed during the request, the disk fails) or the CLI changes how it locks or
stores the login, the CLI is signed out and needs `grok login`.

- It takes the CLI's locks (`auth.json.lock`, and `auth.json.commit.lock` around the write), so the two do not renew
  at once, and it uses a key someone else renewed meanwhile.
- A refused renewal is not repeated until the refresh token changes; other failures wait 5 minutes (state in
  `~/.cache/ai-usage/grok-renew.json`, which holds a hash of the token, not the token).
- **Backup:** `~/.grok/auth.json.bak-ai-usage` is the file as it was before the last renewal. Its refresh token has
  normally been used up, so restoring it helps only if the renewal did not reach the server.
- **Rescue:** if the answer could not be written to `auth.json`, it is in `~/.grok/auth.json.rescue-ai-usage`
  (`access_token` is the `key`, plus `refresh_token`). Copy those into `auth.json`, or just run `grok login`.
- **Turn it off:** `touch ~/.config/ai-usage/grok-no-renew` (works for the card), or set `AI_USAGE_GROK_RENEW=0`.
  The key is then only read, and the card shows the fallback after it expires until Grok is used again.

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
