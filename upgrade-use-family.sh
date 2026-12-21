#!/bin/sh
# Compatibility entry point. use upgrade upgrades the installed tools (like brew/apt).
set -eu
PATH="$HOME/.local/bin:$PATH"
family_update() {
  # The tools command takes names. It is upgrade now and before 0.17; 0.17-0.23 used update,
  # and their upgrade (use itself) hides names in its help.
  if "$1" upgrade --help 2>/dev/null | grep -q names || ! "$1" update --help >/dev/null 2>&1; then
    manager=$1; shift; exec "$manager" upgrade "$@"
  else
    manager=$1; shift; exec "$manager" update "$@"
  fi
}
if command -v use >/dev/null 2>&1; then family_update use "$@"; fi
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -f "$0" ] && [ -f "$root/install-use.sh" ]; then
  sh "$root/install-use.sh"
else
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  curl -fsSL https://raw.githubusercontent.com/leeguooooo/plugins/main/install-use.sh -o "$tmp/install-use.sh"
  sh "$tmp/install-use.sh"
fi
family_update "$HOME/.local/bin/use" "$@"
