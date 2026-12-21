#!/bin/sh
# Runs use-family's doctor.sh with no *-use CLI installed, as an Intel and an Apple Silicon Mac
# (fake uname), and checks which CLIs it names and with what install hint.
#   sh tests/doctor.test.sh
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/home"
cat > "$TMP/bin/uname" <<'UNAME'
#!/bin/sh
case "$1" in -m) echo "$FAKE_ARCH" ;; *) echo Darwin ;; esac
UNAME
chmod +x "$TMP/bin/uname"
# Only the shell itself: no *-use CLI and no system tool that doctor.sh might find.
ln -s "$(command -v sh)" "$TMP/bin/sh"
# doctor.sh asks use.py for installed plugins, so python3 stays reachable.
printf '#!/bin/sh\nexec "%s" "$@"\n' "$(command -v python3)" > "$TMP/bin/python3"; chmod +x "$TMP/bin/python3"

run() {  # run <arch>: doctor.sh's stdout on a Mac with that arch
  FAKE_ARCH=$1 HOME="$TMP/home" PATH="$TMP/bin" sh "$ROOT/plugins/use-family/scripts/doctor.sh"
}
fail() { echo "FAIL: $1"; echo "$out"; exit 1; }

# Nothing picked: no use is pushed on the user, so the check stays silent.
out=$(run x86_64)
[ -z "$out" ] || fail "nothing installed, yet doctor.sh named CLIs to install"
out=$(run arm64)
[ -z "$out" ] || fail "Apple Silicon: nothing installed, yet doctor.sh named CLIs to install"

# image-use's plugin installed, its CLI missing: name the one command that installs it.
mkdir -p "$TMP/home/.claude/plugins"
echo '{"plugins":{"image-use@leeguooooo-plugins":[{"version":"1.0.0"}]}}' > "$TMP/home/.claude/plugins/installed_plugins.json"
out=$(run arm64)
echo "$out" | grep -q 'plugins are installed but their CLIs are missing: image-use$' || fail "plugin-installed image-use not singled out"
echo "$out" | grep -qF 'installer lines below' || fail "no fallback hint without use on PATH"
echo "$out" | grep -qF 'leeguooooo/image-use/main/install.sh | sh' || fail "no image-use installer line"
echo "$out" | grep -qF 'mail-use' && fail "named mail-use, which nobody installed"
echo "$out" | grep -qF 'install-clis.sh' && fail "still offers to install every CLI"
printf '#!/bin/sh\n' > "$TMP/bin/use"; chmod +x "$TMP/bin/use"
out=$(run arm64)
echo "$out" | grep -qF 'run: use install image-use' || fail "no use install command"

# A skill picked through install-use-family.sh (a checkout under ~/.agents/use-family) counts too.
mkdir -p "$TMP/home/.agents/use-family/ocs/.git" "$TMP/home/.agents/use-family/session-flow"
out=$(run x86_64)
echo "$out" | grep -q 'skills are installed but their CLIs are missing: ocs$' || fail "picked ocs skill not named"
echo "$out" | grep -qF 'leeguooooo/open-cross-session/main/install.sh | sh' || fail "ocs not mapped to its repo"
echo "$out" | grep -qF 'sflow' && fail "named sflow, which was not picked"

echo "ok doctor.sh"
