# ai-usage

Lightweight CLI/TUI monitor for remaining plan quotas and reset times across AI coding providers on Omarchy.

## Providers (zero-quota-burn)

- **Claude** (`claude`): reads OAuth token from `~/.claude/.credentials.json` (`CLAUDE_CONFIG_DIR`) and queries `api.anthropic.com/api/oauth/usage`.
- **Codex** (`codex`): reads `~/.codex/auth.json` (`CODEX_HOME`) and queries `chatgpt.com/backend-api/wham/usage`, with local fallback to `~/.codex/sessions/**/*.jsonl`.
- **Grok** (`grok`): 100% local reader using `~/.fulcrum-grok-meter/latest.json` and `~/.grok/logs/unified.jsonl` (`GROK_HOME`).
- **Freebuff** (`freebuff`): reads the token from the keyring (service `freebuff-cli`; or `~/.config/manicode/credentials.json`) and calls `GET https://www.codebuff.com/api/v1/freebuff/session` (read-only; starts no session). Shows the daily freebucks bar, with the freebucks balance (and the wallet part, `(+ 5)`) next to the name.
- **AGY / Antigravity** (`agy`): runs `agy -p /usage --output-format json` (cached for 5 minutes by default; press `r` or pass `--force` to refresh immediately).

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
