# leeguooooo/plugins

Install and manage developer tools for Claude Code, Codex and other [agent hosts](docs/integrations.md).

为 Claude Code、Codex 等宿主安装和管理开发工具。参见[接入说明](docs/integrations.md)和[许可与商用](#license-and-commercial-use)。

## Add this marketplace

```
/plugin marketplace add leeguooooo/plugins
```

---

## Plugins

### [wrangler-accounts](https://github.com/leeguooooo/wrangler-accounts)

Cloudflare Wrangler multi-account helper. AWS-style profiles with a guard hook that blocks raw `wrangler` calls when local profiles are configured.

**Claude Code:** `/plugin install wrangler-accounts@leeguooooo-plugins`

---

### [claude-statusbar](https://github.com/leeguooooo/claude-code-usage-bar)

Lightweight Claude Code statusLine monitor. 3 styles (classic / capsule / hairline) × 7 themes (graphite / twilight / linen / nord / dracula / sakura / mono) and a multi-track time-driven pet animation. `/statusbar` slash commands included.

**Claude Code:**
```
/plugin install claude-statusbar@leeguooooo-plugins
pip install claude-statusbar    # or: uv tool install claude-statusbar
cs --setup
```

The plugin only carries the slash commands; the actual statusLine renderer is the `cs` CLI from PyPI.

---

## The `*-use` family

Agent-native CLIs that let coding agents drive real, logged-in surfaces — a browser, a phone, WeChat, Discord, a password vault, a private notes repo, the clipboard history — and talk to each other (`ocs`, from [open-cross-session](https://github.com/leeguooooo/open-cross-session)) or work through one multi-step workflow together (`sflow`, from [session-flow](https://github.com/leeguooooo/session-flow)). Each plugin ships the agent skill; the CLI binary self-installs on first use (GitHub Release, no npm, no token).

## Upgrade the installed family

```sh
curl -fsSL https://raw.githubusercontent.com/leeguooooo/plugins/main/install-use.sh | sh
use update                # the use manager itself
use upgrade               # installed family tools
use install image-use     # a missing member CLI, on request
use auto enable           # optional: daily background upgrades, without an agent session
use auto status --json
use auto disable
```

Updates installed family CLIs, clean Git skills and Claude/Codex family plugins. Missing
tools are not bulk-installed; dirty skills, failures and pending App updates stay visible.
In Claude Code you rarely need the `curl` line: every `*-use` plugin depends on
[use-manager](plugins/use-manager), which installs `use` at session start from the copy it
ships (offline, never a downgrade, never enables scheduling; `USE_NO_MANAGER=1` skips it).
See [commands, Windows installation and scheduler behavior](docs/use-manager.md).

## Install the uses you want

Pick the uses you need; nothing else gets installed. Every use below is its own plugin:

```
/plugin marketplace add leeguooooo/plugins
/plugin install mail-use@leeguooooo-plugins
/plugin install ocs@leeguooooo-plugins
```

Optionally add `use-family`: the routing skill that tells the agent which use to reach for and how they combine. It no longer pulls in every use; when a task needs one you don't have, the agent names it and asks you first. Each use brings the `use` manager with it.

The CLIs install on first use, or in one go for the uses you name. It runs each one's own installer, skips the ones already installed and lists the one-time setup some of them need:

```sh
curl -fsSL https://raw.githubusercontent.com/leeguooooo/plugins/main/install-clis.sh | sh -s -- mail-use ocs
```

Without names it only lists what is not installed. `--all` installs every CLI this machine can run (iphone-use and switch-use need an iPhone or a homebrew Switch and are installed only by name).

The uses: chrome-use cookie-use mail-use message-use paste-use thermo-use wechat-use discord-use iphone-use android-use profile-use memory-use ocs sflow bitwarden-use chatgpt-use image-use motion-use switch-use.

**Codex and the ChatGPT desktop app.** Add the ones you want by name:

```sh
codex plugin marketplace add leeguooooo/plugins
for plugin in use-family mail-use ocs; do
  codex plugin add "$plugin@leeguooooo-plugins" || break
done
```

This installs the plugins (skills) only. The CLIs still install themselves on first use, or with `install-clis.sh` (above), and a few uses need a one-time setup of their own (for example `memory-use init`, adding a mailbox to `mail-use`).

The marketplace also shows up in the ChatGPT desktop app's Plugins Directory. `codex plugin marketplace upgrade leeguooooo-plugins` refreshes it.

**Any other agent that reads `~/.agents/skills`.** Use the installer with the uses you want. It clones each into `~/.agents/use-family` and links its skill into `~/.agents/skills`; run it again without names to update the ones you picked (`--all` installs every use).

**Grok CLI and Cursor.** The same installer also links the family into `~/.grok/skills` and `~/.cursor/skills` when those directories exist. Skills already there are left alone.

`use doctor --json` reports missing CLIs of the uses you installed (the rest are listed as `available`) and linked skills per host; `use bootstrap` links installed skills into every detected host. `USE_HOSTS=agents,grok` narrows either one.

**Grok Bot, OpenAI dots and Meta Muse.** All three run on their own cloud Linux computer, so nothing installed here reaches them by default. Grok Bot's Mac app is only a client: its agent ran on a cloud x86_64 VM with none of these skills or CLIs. A dot uses the family on this machine after you allow access in the ChatGPT desktop app: it starts Codex tasks here, and Codex reads `~/.agents/skills`. Muse has no documented way to reach a local machine or load these skills yet. Vault, profile and memory data should stay out of either cloud computer.

```sh
curl -fsSL https://raw.githubusercontent.com/leeguooooo/plugins/main/install-use-family.sh | sh -s -- mail-use ocs
```

Windows (PowerShell; skips the macOS-only uses):

```powershell
$env:USE_PICK = 'mail-use ocs'; irm https://raw.githubusercontent.com/leeguooooo/plugins/main/install-use-family.ps1 | iex
```

A skill that already exists as a real folder is left alone and reported. Some uses (wechat-use, iphone-use) have installers that keep their skill folder in step with the CLI they install; leave those. A copy from `npx skills add` can be deleted so the installer links an updatable checkout instead. A link you made yourself (to your own checkout) is kept. The installer doesn't install CLIs; it lists the missing ones of the uses you picked, with the `install-clis.sh` line for them. memory-use also needs `memory-use init --repo <owner>/<notes>` once (`--create` for a new private notes repo).

**Upgrading.** Every CLI in the family has `<name> upgrade` (updates the CLI and its skill, `--check` to only look) and prints one line on stderr when a newer release exists, at most once a day; see [docs/upgrade.md](docs/upgrade.md). To upgrade everything at once:

```sh
curl -fsSL https://raw.githubusercontent.com/leeguooooo/plugins/main/upgrade-use-family.sh | sh
```

Claude Code plugins alone: `claude plugin update <name>@leeguooooo-plugins`, then `/reload-plugins`.

ChatGPT on the web and mobile can't use these: the uses drive your own browser, mailbox and chat apps, and ChatGPT only installs plugins from OpenAI's directory.

<!-- use-family:start — this section is generated from .claude-plugin/marketplace.json by .github/workflows/auto-sync-versions.yml; edit descriptions there, not here -->

### [use-manager](https://github.com/leeguooooo/plugins/tree/main/plugins/use-manager)

The `use` command: `use update` updates the manager itself; `use upgrade` upgrades installed family CLIs, skills and plugins (like brew/apt). Every *-use plugin depends on it. `use install <name>` installs a missing CLI on request; scheduling only with `use auto enable`.

**Claude Code:** `/plugin install use-manager@leeguooooo-plugins`

---

### [chrome-use](https://github.com/leeguooooo/chrome-use)

Browser automation CLI for AI agents — drive a real, logged-in Chrome with snapshot/@ref structured reads, stealth, and multi-agent tab isolation. The skill teaches agents the CLI; an MCP server mode (chrome-use mcp) covers no-shell hosts.

**Claude Code:** `/plugin install chrome-use@leeguooooo-plugins`

---

### [cookie-use](https://github.com/leeguooooo/cookie-use)

Agent-friendly multi-account session manager — capture, store, list, switch, and apply logged-in sessions for any website, across browsers and profiles. Encrypted local vault, built on chrome-use.

**Claude Code:** `/plugin install cookie-use@leeguooooo-plugins`

---

### [iphone-use](https://github.com/leeguooooo/iphone-use)

Agents operate a real iPhone over USB or Wi-Fi using an XCTest Runner. Native UI elements, batched actions, saved Flows, HTTP API and MCP.

**Claude Code:** `/plugin install iphone-use@leeguooooo-plugins`

---

### [android-use](https://github.com/leeguooooo/android-use)

Agent control of real Android devices: native Unicode input, screen reads, semantic waits and batch actions through CLI and MCP.

**Claude Code:** `/plugin install android-use@leeguooooo-plugins`

---

### [image-use](https://github.com/leeguooooo/image-use)

Use your ChatGPT subscription to generate images from the command line — no OPENAI_API_KEY, no gateway, no daemon. Zero-dep Python CLI + AI-agent skill.

**Claude Code:** `/plugin install image-use@leeguooooo-plugins`

---

### [motion-use](https://github.com/leeguooooo/motion-use)

Directed local films for AI agents: authored shot plans, exact-time animation, Chinese/English and landscape/portrait outputs, default narration, audio timing and delivered-MP4 verification. HyperFrames CLI + agent skill; scene templates remain optional.

**Claude Code:** `/plugin install motion-use@leeguooooo-plugins`

---

### [mail-use](https://github.com/leeguooooo/mail-use)

Email for AI agents — read, search, send and triage Gmail / QQ / 163 / any IMAP from the CLI or MCP. Part of the *-use family.

**Claude Code:** `/plugin install mail-use@leeguooooo-plugins`

---

### [message-use](https://github.com/leeguooooo/message-use)

iMessage & SMS for AI agents through macOS Messages — read, search, watch and send texts, and pull verification codes (短信验证码) out of incoming messages with `message-use code --wait`. Read-only database access; sending previews until confirmed.

**Claude Code:** `/plugin install message-use@leeguooooo-plugins`

---

### [paste-use](https://github.com/leeguooooo/paste-use)

Pastyx clipboard history for AI agents — list, search and read what you copied (text, links, code, images with recognised text, files), re-copy an old clip, or put text on the clipboard. Reads the app's local database read-only (no sign-in, works offline); secret-looking values are masked by default. macOS and Windows.

**Claude Code:** `/plugin install paste-use@leeguooooo-plugins`

---

### [switch-use](https://github.com/leeguooooo/switch-use)

Let AI agents drive a real Nintendo Switch (Atmosphère + sys-botbase) over the LAN — computer-use for the Switch: on-screen text with touch points (macOS Vision OCR), tap a label, wait for a screen, settled-screen observation, buttons, sticks, touch, typing, screenshots. 让 AI 操作任天堂 Switch。Single Rust binary, no daemon.

**Claude Code:** `/plugin install switch-use@leeguooooo-plugins`

---

### [thermo-use](https://github.com/leeguooooo/thermo-use)

How this Mac is doing, and fixing it, for AI agents — performance, temperatures, fans, battery, disk cleanup and agent diagnostics through the Thermo CLI. Undo cleanups, cleanup whitelist, keep a closed laptop awake, app uninstall/leftovers, startup items and Homebrew app updates. Also manages browser-tab overload: preview and create native Chrome groups, opt in to continuous organization, save and close reviewed background tabs, restore saved batches and undo grouping. Protected and agent tabs stay untouched. macOS.

**Claude Code:** `/plugin install thermo-use@leeguooooo-plugins`

---

### [wechat-use](https://github.com/leeguooooo/wechat-use)

WeChat CLI and MCP for macOS Apple Silicon and experimental Windows x64. Windows includes a standalone runtime without system Python; macOS also supports HTTP Bridge and Wechaty.

**Claude Code:** `/plugin install wechat-use@leeguooooo-plugins`

---

### [profile-use](https://github.com/leeguooooo/profile-use)

Safely fill registration, signup, checkout, banking, KYC, and onboarding forms from a private local personal profile — privacy-first, consent before submission.

**Claude Code:** `/plugin install profile-use@leeguooooo-plugins`

---

### [memory-use](https://github.com/leeguooooo/memory-use)

Portable long-term memory for AI coding agents — Markdown notes in a private git repo you own. Recall before work, write back after, background autosync, secret-scan hook, one-line new-computer setup.

**Claude Code:** `/plugin install memory-use@leeguooooo-plugins`

---

### [ocs](https://github.com/leeguooooo/open-cross-session)

open-cross-session — AI coding agents talking to each other: Claude Code, Codex and Pi sessions on this machine, and on paired machines on the same LAN over a mutually authenticated, encrypted link. Message, wake, delegate, get notified when a peer goes idle. One static binary, no server.

**Claude Code:** `/plugin install ocs@leeguooooo-plugins`

---

### [sflow](https://github.com/leeguooooo/session-flow)

Session Flow — run one JSON workflow across separate Claude Code, Codex, Pi and Antigravity (agy) sessions: each step in its own native TUI, a dependency graph with parallel steps, results passed and hash-checked over OCS, never auto-committed or resent. Trust and approval prompts are asked in your conversation and answered with your choice. macOS/Linux; needs tmux and ocs.

**Claude Code:** `/plugin install sflow@leeguooooo-plugins`

---

### [bitwarden-use](https://github.com/leeguooooo/bitwarden-use)

Bitwarden/Vaultwarden CLI with an ssh-agent-style background agent and FIDO2 passkey extraction — headless passkey logins, vault lookups, and a built-in SSH agent.

**Claude Code:** `/plugin install bitwarden-use@leeguooooo-plugins`

---

### [discord-use](https://github.com/leeguooooo/discord-use)

Fast REST-only Discord CLI + MCP server in one ~6 MB Rust binary. Drop-in replacement for mcp-discord — no gateway, no Node.js, sub-second start.

**Claude Code:** `/plugin install discord-use@leeguooooo-plugins`

---

### [chatgpt-use](https://github.com/leeguooooo/chatgpt-use)

Turn a ChatGPT web subscription into a coding-agent backend — no API key, no Codex billing. Ask/plan/review/delegate via the logged-in web conversation; built on chrome-use.

**Claude Code:** `/plugin install chatgpt-use@leeguooooo-plugins`

---

<!-- use-family:end -->

## Connect other agent hosts

Grok, Cursor, Claude Desktop and other MCP hosts: see [docs/integrations.md](docs/integrations.md).

## License and commercial use

This repository is [MIT](LICENSE). Each plugin keeps its own license, listed in the `license` field of [marketplace.json](.claude-plugin/marketplace.json). Check it before shipping a plugin in a product.

- **MIT, Apache-2.0, or `MIT OR Apache-2.0`**: most members.
- **iphone-use, android-use**: PolyForm Shield 1.0.0. Source-available, not OSI-approved; it restricts competing uses. See [iphone-use's LICENSING.md](https://github.com/leeguooooo/iphone-use/blob/main/LICENSING.md).
- **wechat-use**: its own non-commercial learning license, so commercial use is not permitted.
- **thermo-use**: MIT covers the skill only; the app binary is closed source.

## Retired

**curl-crypto-plugin** is no longer offered here: it needs a private runtime that the plugin doesn't ship, so a fresh install can't run. The source stays at [leeguooooo/curl-crypto-plugin](https://github.com/leeguooooo/curl-crypto-plugin). To remove an existing install: `/plugin uninstall curl-crypto-plugin@leeguooooo-plugins`.

## More plugins coming

New plugins will be added here as they are released. Star the repo to follow updates.
