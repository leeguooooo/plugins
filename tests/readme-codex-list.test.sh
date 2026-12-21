#!/bin/sh
# The README lists every use (so users can pick), and its Codex example only names real plugins.
#   sh tests/readme-codex-list.test.sh
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
market=$(jq -r '.plugins[].name' "$ROOT/.claude-plugin/marketplace.json" | sort)
members=$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import use; print("\n".join(sorted(use.NAMES)))' "$ROOT/plugins/use-manager/scripts")
listed=$(grep '^The uses: ' "$ROOT/README.md" | sed 's/^The uses: //; s/\.$//' | tr ' ' '\n' | sort) || { echo "FAIL: no 'The uses:' line in README.md"; exit 1; }
if [ "$members" != "$listed" ]; then
  echo "FAIL: README 'The uses:' line differs from the family members"
  echo "want:" $members; echo "got: " $listed
  exit 1
fi
line=$(grep '^for plugin in use-family ' "$ROOT/README.md") || { echo "FAIL: no Codex install loop in README.md"; exit 1; }
for name in $(echo "$line" | sed 's/^for plugin in //; s/; do$//'); do
  echo "$market" | grep -qx "$name" || { echo "FAIL: README Codex loop names $name, not in marketplace.json"; exit 1; }
done
deps=$(jq -r '.dependencies | join(" ")' "$ROOT/plugins/use-family/.claude-plugin/plugin.json")
[ "$deps" = use-manager ] || { echo "FAIL: use-family must not pull in uses the user did not pick (dependencies: $deps)"; exit 1; }
jq -e '[.plugins[].name] | index("curl-crypto-plugin") | not' "$ROOT/.claude-plugin/marketplace.json" >/dev/null \
  || { echo "FAIL: curl-crypto-plugin is back in marketplace.json"; exit 1; }
echo "ok README Codex list"
