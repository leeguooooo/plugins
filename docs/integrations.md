# Connecting the use family to agent hosts

Each `*-use` is a CLI plus an agent skill (`SKILL.md`); some also serve MCP. A host needs the CLI on
`PATH`, or an MCP entry for tools that have one, and the skill where it looks for skills.

## Install on any host

```sh
curl -fsSL https://raw.githubusercontent.com/leeguooooo/plugins/main/install-use-family.sh | sh -s -- mail-use ocs   # the uses you want
use bootstrap   # link installed skills into each detected host
use doctor      # JSON: missing CLIs of installed uses, outdated CLIs, skills per host
```

`use doctor` exits 2 when a use you installed is missing its CLI; uses you did not install are listed as `available`, not missing. Neither command needs `~/.claude`.

`setup_required` lists what installed uses still need from you, such as a token, an account or a paired device, with the command that sets it up when there is one. It checks environment variables and whether the usual files exist; it never opens them, so an expired login does not show up here. It does not change the exit code.

| Variable | Effect |
|---|---|
| `USE_HOSTS` | `auto` (default) scans existing host folders; or a list such as `agents,grok`. Known hosts: `claude`, `codex`, `agents`, `grok`, `cursor` |
| `GROK_SKILLS_DIR` | Overrides the Grok skills folder |
| `USE_PLUGIN_ROOT` | Plugin root for the bundled scripts when the host has no `CLAUDE_PLUGIN_ROOT` |
| `USE_NO_AUTOUPDATE` | Stops `use`'s scheduled updates and use-family's session-start CLI sync. Member CLIs' own daily checks read it too, from the first release after 2026-12-25 of each member (chrome-use, chatgpt-use, discord-use and mail-use already do). Explicit `use upgrade` still runs |

Hosts that show the family to people can use `use catalog --json`, `use doctor --ready --json` and `use uninstall NAME --dry-run --json`; see [use-manager.md](use-manager.md). Members should treat the file `~/.config/use-family/no-autoupdate` as `USE_NO_AUTOUPDATE`.

## Hosts

- **Claude Code**: add the marketplace and install the plugins; see the [README](../README.md).
- **Codex**: see the Codex list in the [README](../README.md).
- **Grok CLI, Cursor**: `install-use-family.sh` and `use bootstrap` link skills into `~/.grok/skills` and `~/.cursor/skills`.
- **Grok Bot**: its agent runs in a cloud x86_64 Linux VM, so links on your computer do not reach it. Install inside that VM. macOS-only and device-bound tools will not work there.
- **Claude Desktop and other MCP hosts**: add a stdio entry for each tool that serves MCP.

## MCP servers

[The host catalog](../catalog.json) lists 19 family members, including the six stdio servers tested here. Each entry follows
[manifest.v1.json](../manifest.v1.json). Read the release tag, supported platforms and required
setup before installing. Store credentials in the host. No credential values belong in the catalog.
`setup` names what the user has to provide and, in `env` and `files`, how a host can tell it is done.
`commercial: false` marks a license that forbids commercial use.
The smoke tests exercise the handshake and tool discovery on Apple Silicon without invoking tools.
A `github-tag` entry points to pinned skill source and makes no promise about a standalone CLI or MCP endpoint. Individual manifests are in [manifests](../manifests). Set `AGENT_HOST` to one supported host or `USE_HOSTS` to a comma-separated list. Bootstrap links missing skills for Grok and Cursor. Codex and Claude keep their own plugin installers.

```json
{"mcpServers": {"discord-use": {"command": "discord-use", "args": ["mcp"], "env": {"DISCORD_TOKEN": "<token>"}}}}
```

| Plugin | Command | Setup | Platforms | Risk |
|---|---|---|---|---|
| chrome-use | `chrome-use mcp` | Chrome extension | macOS, Windows, Linux | high: drives a logged-in browser |
| mail-use | `mail-use mcp serve` | mailbox account | all | high: reads and sends mail |
| discord-use | `discord-use mcp` | `DISCORD_TOKEN` | all | high: posts and deletes |
| iphone-use | `iphone-use-mcp` | paired device | macOS + iPhone | high: drives a real phone |
| android-use | `android-use mcp` | Start `android-use serve` first or configure `--url` and `ANDROID_USE_TOKEN` | all | high: drives a real phone |
| chatgpt-use | `chatgpt-use agent-mcp` | ChatGPT login | all | medium: uses your account |

Other members are CLI-only today, so hosts without a shell cannot use them yet ([#59](https://github.com/leeguooooo/plugins/issues/59)).
Hosts with no hooks get no automatic memory-use recall ([#58](https://github.com/leeguooooo/plugins/issues/58)).

See [License and commercial use](../README.md#license-and-commercial-use) before shipping any of these in a product.
