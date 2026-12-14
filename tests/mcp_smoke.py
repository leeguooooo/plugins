"""Verify pinned macOS MCP binaries without tool calls, personal HOME or credentials."""
import hashlib
import json
import threading
from pathlib import Path
import subprocess
import tarfile
import tempfile

SERVERS = {
    "chrome-use": ("chrome-use-darwin-arm64", "chrome-use", "mcp"),
    "android-use": ("android-use-darwin-arm64", "android-use", "--url", "http://127.0.0.1:1", "mcp"),
    "iphone-use": ("iphone-use-mcp-macos-universal", "iphone-use-mcp"),
    "mail-use": ("mail-use-darwin-arm64", "mail-use", "mcp", "serve"),
    "chatgpt-use": ("chatgpt-use-aarch64-apple-darwin", "chatgpt-use", "agent-mcp"),
    "discord-use": ("discord-use-aarch64-apple-darwin", "discord-use", "mcp"),
}


def check(repo, tag, asset, command, *args):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        name = asset + ".tar.gz"
        base = f"https://github.com/leeguooooo/{repo}/releases/download/{tag}/{name}"
        for suffix in ("", ".sha256"):
            subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--retry", "2",
                            "--max-time", "90", base + suffix, "-o", str(path / (name + suffix))], check=True)
        expected = (path / (name + ".sha256")).read_text().split()[0]
        if hashlib.sha256((path / name).read_bytes()).hexdigest() != expected:
            raise ValueError("archive checksum mismatch")
        binary = path / command
        with tarfile.open(path / name) as archive:
            member = min((m for m in archive if m.isfile() and Path(m.name).name == command),
                         key=lambda m: len(m.name))
            binary.write_bytes(archive.extractfile(member).read())
        binary.chmod(0o700)
        requests = [
            dict(id=1, method="initialize", params=dict(protocolVersion="2025-06-18",
                 capabilities={}, clientInfo=dict(name="offline-smoke", version="1"))),
            dict(method="notifications/initialized"),
            dict(id=2, method="tools/list", params={}),
        ]
        env = dict(HOME=tmp, TMPDIR=tmp, CI="1", PATH="/usr/bin:/bin",
                   USE_NO_AUTOUPDATE="1", USE_NO_UPDATE_CHECK="1")
        if repo == "discord-use":
            env["DISCORD_TOKEN"] = "offline-fixture"
        if repo == "android-use":
            env["ANDROID_USE_TOKEN"] = "offline-fixture"
        with subprocess.Popen([str(binary), *args], text=True, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, cwd=tmp, env=env) as proc:
            timeout = threading.Timer(25, proc.kill)
            timeout.start()
            replies = {}
            try:
                for request in requests:
                    print(json.dumps(dict(jsonrpc="2.0", **request)), file=proc.stdin, flush=True)
                    if "id" not in request:
                        continue
                    for line in proc.stdout:
                        reply = json.loads(line)
                        if reply.get("id") == request["id"]:
                            if "error" in reply:
                                raise RuntimeError(request["method"] + " rejected")
                            replies[request["id"]] = reply
                            break
                    else:
                        raise RuntimeError("no response to " + request["method"])
            finally:
                proc.stdin.close()
                proc.wait()
                timeout.cancel()
        if proc.returncode or not replies[1]["result"].get("protocolVersion"):
            raise RuntimeError(f"handshake or shutdown failed ({proc.returncode})")
        tools = replies[2]["result"]["tools"]
        if not tools or not all(t.get("name") and t.get("inputSchema") for t in tools):
            raise ValueError("invalid tools/list")
        print(repo, tag, len(tools), flush=True)


if __name__ == "__main__":
    plugins = json.loads(Path(".claude-plugin/marketplace.json").read_text())["plugins"]
    refs = {p["name"]: p["source"]["ref"] for p in plugins if p["name"] in SERVERS}
    catalog = {item["name"]: item for item in json.loads(Path("catalog.json").read_text())["plugins"] if "mcp" in item}
    if catalog.keys() != SERVERS.keys():
        raise SystemExit("MCP coverage drift")
    failed = []
    for repo, spec in SERVERS.items():
        try:
            mcp = catalog[repo]["mcp"]
            args = list(mcp["args"])
            if repo == "android-use":
                args = ["--url", "http://127.0.0.1:1"] + args
            if [mcp["command"], *args] != list(spec[1:]):
                raise ValueError("Unexpected MCP command")
            check(repo, refs[repo], *spec)
        except Exception as error:
            failed.append(repo)
            print(repo, error, flush=True)
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))
