# Update use itself and upgrade the installed use family

Install the self-contained Python 3.9+ manager from a checksum-verified GitHub Release:

```sh
curl -fsSL https://raw.githubusercontent.com/leeguooooo/plugins/main/install-use.sh | sh
use update               # update only the use manager
use update --check       # check only the manager release
use upgrade              # upgrade installed family tools
use upgrade --check
use install image-use     # install a missing member CLI (ask the user first)
use install chatgpt-use@0.1.1 --json
use doctor chatgpt-use --json
use report                # last result; does not run another upgrade
use report --verbose      # all channels, failures and preserved paths
use status --json
```

The commands follow brew/apt: `update` refreshes the manager, `upgrade` upgrades what it manages.
(0.17 to 0.23 had them the other way round; see below.)

`use upgrade` upgrades only installed family CLIs, clean Git skill checkouts and installed
Claude/Codex family plugins. It also upgrades `shikigami` and `lark-use` (formerly `lark-cli-ext`, both names work) when they are installed:
CLI-only tools that follow the same `upgrade` convention but are not family members, so
`use doctor`, `use install` and the installers never list or install them. `use update` separately updates the manager itself. `use upgrade` does not bulk-install
missing family members. Each CLI keeps ownership of its installer, app and skill refresh.
`use upgrade motion-use chrome-use` selects a subset. Unknown names are refused.
Plain `use update` never inventories or upgrades family CLIs, skills or plugins; it ends with a
hint to run `use upgrade`. `use update NAME…` was the family command in 0.17 to 0.23, so it still
runs `use upgrade NAME…` and says so on stderr. Self-update results are kept in `last-manager-report.json` (`use report --manager`); `use report`
continues to show the last family upgrade.

New scheduled jobs run `use upgrade --automatic`. Jobs written by 0.17 to 0.23 run
`use update --automatic`; with `--automatic` both verbs mean the family upgrade,
including the existing consent, interval and opt-out checks. Refreshing an already enabled
macOS schedule rewrites its file without restarting the loaded job. Scheduling stays opt-in.

`use install image-use` installs a missing member's CLI on request: it runs that member's own
`install.sh` (the line doctor.sh prints) and reads the CLI back from PATH; an installed CLI is left
alone. When a member's plugin is installed but its CLI is missing, the use-family session-start check
names this command; the agent still asks the user before running it, since an installer writes to
their machine. `use install profile-use` installs its skill, since it has no command. With `--agents` it also adds the member's plugin to Claude Code and Codex when they are on this
computer and do not have the skill yet; each result is listed under `agents`. POSIX only; on Windows run the member's `install.ps1`. While another process holds
the install or upgrade lock, `use` exits 75 and the session-start hooks stay silent.

The default terminal output shows one live progress line, then a summary grouped by tool.
Current versions stay out of the summary; a skill checkout whose pull moved `HEAD` is listed
with its old and new commit. Problems are grouped per tool, one line per channel, each followed
by a `→` command that reproduces or inspects it (`<tool> upgrade`, `<tool> --help`,
`git -C <path> status`); owner output itself is never echoed. Skill copies that differ from
every known release are grouped separately from failed upgrades.
In a terminal the summary is coloured: green `✓` for updates, red `✗` for failures, yellow `!` for
items that need attention, with tool names in one aligned column. Piped output, `NO_COLOR` and
`TERM=dumb` print plain text; `FORCE_COLOR` turns colour on without a terminal. `--verbose` shows every
channel and path; `--json` retains the structured report without terminal progress output.
Git history divergence is reported with its cause; the manager never resets local commits.

### How `use` gets installed

- **Claude Code:** every `*-use` marketplace entry (and `use-family`) depends on the
  `use-manager` plugin, so installing any one of them installs it too. Its `startup`
  SessionStart hook runs `use.py install --local` from the plugin's own copy: no network,
  idempotent, never a downgrade (a newer installed manager is kept), never enables scheduling,
  and it never fails session start. `USE_NO_MANAGER=1` skips it. Users who installed a plugin
  before the dependency existed get it with the next marketplace auto-update, or with
  `claude plugin update <plugin>@leeguooooo-plugins` and `/reload-plugins`.
- **Codex / plain `install.sh`:** `install-use.sh` above. Product installers call it too.
- `plugins/use-manager/scripts/use.py` is canonical. `plugins/use-family/scripts/use.py` is a
  byte-identical copy kept for older raw URLs; tests and the release workflow refuse a drift.

### Copied skills

A copied skill (for example `~/.claude/skills/message-use`) counts as current when every file
in it is byte-identical to the same path in the installed owner plugin, even when that plugin
is a whole repository. A copy carrying an owner installer's `.<name>-release` marker whose
`skill_sha256` still matches its `SKILL.md` is installer-owned and left to that installer.
Anything else differing is preserved and reported.

### English and Chinese

```sh
use --lang en upgrade
use upgrade --lang zh
use --lang en report --verbose
USE_LANG=zh use report
```

`--lang en|zh|auto` works before or after the command. It overrides `USE_LANG`, then
the terminal locale is used. Chinese locales select Chinese; other locales fall back
to English. C/POSIX locales select English in auto mode. Help, progress, summaries and
manager-owned errors use the same language. JSON keys, status codes and stored reasons
remain stable English data, independent of the display language. Third-party tool logs
retain their original language.

### Version checks and rate limits

The manager installs a CLI only after a newer target version is confirmed. Current CLIs
are not reinstalled; Git skills and plugins are still refreshed through their own channels.
If a version check fails, the existing CLI is retained and the installer is not run.

Existing `GH_TOKEN` / `GITHUB_TOKEN` values are honored. Otherwise the manager can reuse
the current `gh` login for github.com: its token stays in memory and is passed only to
upgrade subprocesses, never written to configuration or reports. Known token values are
redacted from captured output and logs. No login is created or changed.

A confirmed GitHub API limit defers the remaining CLI checks instead of repeating owner
requests. Anonymous limits are cached until their reported reset time; authenticated checks
do not reuse that anonymous cache. HTTP 403 alone is reported as access denied, not proof of
a rate limit. Deferred checks and retained skill copies are shown separately from failures.

On Windows, install Python 3.9+ first, then run in PowerShell:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/leeguooooo/plugins/main/install-use.ps1)))
use upgrade
```

The installer creates `~/.local/bin/use` (`use.cmd` with CRLF on Windows). Add that directory
to PATH if it is not already there. Installing the manager does not enable a scheduler.
The trusted use-family plugin and Git skill installer can install this small manager locally;
unknown executables are preserved, and an older plugin bootstrap never downgrades it.

## Removing a tool

```sh
use uninstall mail-use --dry-run          # what would go, what stays, what is left for you
use uninstall mail-use                    # shows the same list, then asks
use uninstall mail-use --yes --json       # for hosts that asked the user themselves
```

It removes the command, skill links, Claude and Codex plugins, background service and program files of
one member. It never removes what the user made or signed in with: mail accounts, vault login, profile,
notes repository, WeChat data and settings stay, and `keep` says where they are. Saved iphone-use flows
are copied to the state folder first, because its own uninstaller clears `~/.iphone-use`. The files of removed
background services go to `removed/<name>` in the state folder instead of being deleted.

Left alone and listed under `manual`: copied skills that differ from what the tool published, checkouts with local changes or unpushed
commits, copies installed another way, files that need administrator rights, and the user's own background jobs
that call the tool. The Chrome extension and the helper app on an iPhone can only be removed there.
If iphone-use refuses to stop, nothing else is removed. macOS and Linux only for now.

`--json` returns `ok`, `dryRun`, `installed`, `items` (`kind`, `path` or `id`, `status` of
`planned`, `removed`, `failed` or `kept`), `keep` and `manual`. Exit 75 means another install or upgrade is running.

## Can it be used now?

```sh
use doctor --ready --json chrome-use iphone-use
```

adds `readiness`: for each member `installed`, `version`, `ready` and, when something is missing, `step`
(`install`, `extension`, `open-chrome`, `pair-phone`, `connect-phone`, `allow-phone`, `account`, `unlock`,
`activate`, `notes`, `profile`, `setup`) and the `command` that does it. `ready: null` means the tool could not be asked.
It runs the members' own read-only checks. For mail-use, discord-use, memory-use, profile-use and wechat-use it
only sees that the setup exists, so an expired login does not show up.

## The list for hosts that show it

`use catalog --json` returns the members in the order to show them, with a title and one line in Chinese, English,
Japanese and Spanish, icon, colours, what each can see, what it installs, what it needs first, and whether
this computer can run it. The words live in [showcase.json](../showcase.json). `use catalog chrome-use --json` adds `page`,
the longer page (comparison, clip, things to try) from `use-page.json` in that tool's own repository; it is empty until the
tool publishes one. Answers are kept for six hours, and the last copy is used when the network is away.

## Daily automatic upgrades

```sh
use auto enable           # consent to daily upgrades on this machine
use auto status --json    # enabled state, registration, busy state and last report
use auto disable
```

`--hours 24` is the default; `use auto enable --hours 48` changes it. A per-user launchd agent
(macOS), systemd user timer (Linux), or Task Scheduler task (Windows) wakes hourly, and the
manager attempts upgrades at most once per configured interval. No agent session needs to
be open. macOS runs once when first registered; Linux/Windows use their next trigger. A
registered timer does not prove that upgrades succeeded: inspect the last report.

Members also check for their own new version once a day. `use auto disable --members` writes
`~/.config/use-family/no-autoupdate` (under `XDG_CONFIG_HOME` when set), the durable form of `USE_NO_AUTOUPDATE` for
every member; `use auto enable --members` removes it. It does not touch the schedule above. A member honours the file
once its own release reads it; until then set the variable where the member runs.

Automatic upgrades are opt-in. `CI`, `USE_NO_AUTOUPDATE`, `USE_NO_AUTO_UPGRADE` and per-member variables such as
`MAIL_USE_NO_AUTO_UPGRADE` suppress automatic actions when present in the worker's environment.
Use `use auto disable` for a durable off switch. Disabling stops future upgrades; it does not
kill a tool already being updated. No other agent session, shared daemon or remote host is
stopped or upgraded by the manager. Interactive authentication/trust requirements remain
attention items; the worker never accepts a newly displayed marketplace command with `-y`.

## What is checked

- **CLIs:** the owner's `upgrade --check`, then `upgrade`, then a version readback. A zero exit
  code that leaves a known required version uninstalled is a failure. Unknown target versions
  remain unverified; newer development versions are retained. The report lists the active
  path and distinct shadowed executables under `duplicates`. Duplicate detection never
  runs or removes the shadowed programs.
- **Skills:** only clean Git checkouts are pulled with `--ff-only`. Dirty or modified copies
  are preserved and reported for attention. An unmodified copy that matches a known installed
  plugin snapshot can be refreshed with a retained backup; its baseline is then tracked by the
  manager. A copy that no snapshot knows is compared with what the owner's repository
  published for the version before and after the upgrade, and for today's. Copies that match
  none of these remain manual; `--replace-copies` replaces them as well, with a backup under
  the manager's state directory. Installer-owned skills
  stay with their CLI. Check mode compares copies against installed sources without
  rewriting files, backups or baseline records.
- **Claude:** only installed family plugin IDs and scopes are updated. Marketplace refreshes
  are limited to the markets those plugins use. Plugin failures propagate; missing bundle
  dependencies are not installed behind the user's back.
- **Codex:** uses its native `plugin list --json` and targeted `plugin marketplace upgrade`.
  Installed versions, installed set and enabled state are read back. If a marketplace refresh
  would include a plugin outside the requested family/subset, it is preserved and reported
  for attention. When all selected plugins already match the local family catalog,
  a subset request can report that local match without refreshing the market.
  Cache names narrow native inventory queries to relevant markets. The native list
  determines what is installed. Without cache hints the global query remains available.
  Local/admin-owned markets remain owned by their host. See the
  [official marketplace refresh documentation](https://developers.openai.com/plugins/build/plugins).
- **Thermo:** uses the public thermo-use installer, which installs the signed App if missing
  and links its CLI. An existing App updates through Thermo's own update mechanism. The
  manager reads the official appcast and installed App version; a submitted update request
  or relink alone is not reported as a completed App upgrade. It never installs/restarts the
  privileged fan helper. Pending UI/app updates remain visible.

One ordinary failure does not stop the remaining members. A process lock prevents two
manager runs from upgrading concurrently; the OS releases it after a crash, without PID
killing or stale-lock deletion. Each child command is bounded, and automatic attempts are
throttled even after failure. Use a manual `use upgrade` after resolving an attention item.

`--check` checks CLI update availability and inventories the other installed channels; it
never runs their upgrade operations. It does not claim to have fetched fresh plugin/skill
catalogues. `--json` provides per-channel results and status `counts`.
`partial` indicates unresolved items alongside completed, current, available or updated items.
Exit 0 means all attempted items were
verified/current/completed; exit 2 means failed, manual, pending or unverified items remain.
New plugin code takes effect in a new host session; the manager does not restart your chat.

State: `~/.local/state/use-family/` (`config.json`, `last-attempt.json`, `last-report.json`,
private `upgrade.log`). `USE_MANAGER_STATE`, `USE_MANAGER_HOME`, `USE_MANAGER_BIN` and the
existing `USE_FAMILY_DIR` support isolated installations/tests. Log output may contain the
owner tools' diagnostics and stays private instead of being copied into status JSON.

The older `upgrade-use-family.sh` command delegates to this manager. The existing CLI/plugin
upgrade convention remains in [upgrade.md](upgrade.md).

## Reproducible CLI installation

On macOS and Linux, `use install name@X.Y.Z` fetches the exact GitHub Release for chrome-use, android-use, chatgpt-use, mail-use, discord-use, message-use, paste-use, switch-use, ocs or sflow. It requires the matching SHA-256 sidecar, verifies the binary version and installs only the standalone CLI into `USE_MANAGER_BIN` (default `~/.local/bin`). The platform must have a published archive. Existing installations with a different version are left untouched. Use the project installer for companion apps, extensions or skills.

This selects the initial version. To keep it, set `USE_NO_AUTOUPDATE=1` for the scheduler and `USE_NO_UPDATE_CHECK=1` for member CLIs. Explicit updates still run.

### Persistent CLI version pins

For supported standalone tools, `use install ocs@0.9.29` records a pin after checking the release archive SHA-256 and binary version on a fresh install. Check `use status --json` for pins. Family updates and the startup sync hook skip pinned names. Existing matching installations can be pinned for updates but are never adopted for replacement.

`use rollback ocs@X.Y.Z` installs a specified checked release over a manager-installed pin only if the original file still matches its recorded digest. `use unpin ocs` clears the record without changing the executable. A pin applies to this manager and its hook. Separate installers and direct CLI self-updates remain independent.
