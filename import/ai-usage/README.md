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

## Omarchy Quarter-Screen Semi-Transparent Underlay (Stretch Goal)

Launch a borderless `foot` terminal in `--hud` mode:

```bash
foot --app-id=ai-usage-hud -o main.pad="12x12" -e ai-usage --hud --interval 60
```

Add these Hyprland window rules to `~/.config/hypr/windowrules.conf` (or `hyprland.conf`) to pin it to the bottom-right quarter as a semi-transparent underlay:

```ini
windowrulev2 = float, class:^(ai-usage-hud)$
windowrulev2 = size 26% 28%, class:^(ai-usage-hud)$
windowrulev2 = move 73% 70%, class:^(ai-usage-hud)$
windowrulev2 = opacity 0.78 0.78, class:^(ai-usage-hud)$
windowrulev2 = noborder, class:^(ai-usage-hud)$
windowrulev2 = noshadow, class:^(ai-usage-hud)$
windowrulev2 = nofocus, class:^(ai-usage-hud)$
windowrulev2 = pin, class:^(ai-usage-hud)$
```
