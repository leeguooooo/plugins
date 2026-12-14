"""Generate the host-neutral catalog for the MCP servers verified by this repo."""
import json
import sys
from pathlib import Path

MAC = ["darwin-arm64", "darwin-x64"]
UNIX = MAC + ["linux-x64", "linux-arm64"]
HOSTS = {
    "android-use": (MAC + ["linux-x64", "win32-x64"], ["adb", "android-use serve"], "high"),
    "chrome-use": (UNIX + ["win32-x64"], ["chrome-extension"], "high"),
    "chatgpt-use": (UNIX + ["win32-x64"], ["chrome-use", "ChatGPT login"], "medium"),
    "discord-use": (UNIX, [], "high"),
    "iphone-use": (MAC, ["paired iPhone", "iPhoneUse.app"], "high"),
    "mail-use": (UNIX, ["configured mailbox"], "high"),
}


# Sources without a verified stdio handshake carry no MCP configuration.
# Use the pinned source for skills, including projects with app-only installers.
OTHER = {
    "cookie-use": (MAC, ["local browser"], "high"),
    "message-use": (MAC, ["macOS Messages"], "high"),
    "paste-use": (MAC + ["win32-x64"], ["clipboard"], "high"),
    "switch-use": (["darwin-arm64", "linux-x64", "linux-arm64"], ["paired Switch"], "high"),
    "thermo-use": (MAC, ["Thermo.app"], "high"),
    "profile-use": (MAC, [], "high"),
    "image-use": (UNIX + ["win32-x64"], ["image provider"], "medium"),
    "motion-use": (UNIX, ["Node.js"], "medium"),
    "memory-use": (UNIX + ["win32-x64"], ["Python 3"], "high"),
    "ocs": (["darwin-arm64"], [], "high"),
    "sflow": (UNIX, [], "high"),
    "bitwarden-use": (["darwin-arm64"], ["Bitwarden CLI"], "high"),
}
REPOS = {"ocs": "open-cross-session", "sflow": "session-flow"}


def catalog():
    data = json.loads(Path(".claude-plugin/marketplace.json").read_text())
    plugins = {entry["name"]: entry for entry in data["plugins"]}
    result = []
    for name, (platforms, requires, risk) in {**HOSTS, **OTHER}.items():
        entry = plugins[name]
        repo = "leeguooooo/" + REPOS.get(name, name)
        tag = "v" + entry["version"]
        if entry["source"].get("ref") != tag or entry["source"].get("url") != f"https://github.com/{repo}.git":
            raise ValueError(f"Unpinned or unexpected source for {name}")
        if name in OTHER:
            result.append(dict(schema="./manifest.v1.json", name=name, version=entry["version"],
                               license=entry["license"], platforms=platforms,
                               install=dict(type="github-tag", repo=repo, tag=tag),
                               skills=entry.get("skills") or ["./"], setup=[], requires=requires, risk=risk))
            continue
        setup = []
        if name == "discord-use":
            setup.append(dict(key="DISCORD_TOKEN", type="secret", label="Discord bot token", required=True))
        if name == "android-use":
            setup.append(dict(key="ANDROID_USE_TOKEN", type="secret", label="External daemon token", required=False))
        command = "iphone-use-mcp" if name == "iphone-use" else name
        args = {"iphone-use": [], "mail-use": ["mcp", "serve"],
                "chatgpt-use": ["agent-mcp"]}.get(name, ["mcp"])
        result.append(dict(schema="./manifest.v1.json", name=name, version=entry["version"],
                           license=entry["license"], platforms=platforms,
                           install=dict(type="github-release", repo=repo, tag=tag, bin=command,
                                        checksumSuffix=".sha256"),
                           skills=entry.get("skills") or ["./skills/" + name],
                           mcp=dict(transport="stdio", command=command, args=args),
                           setup=setup, requires=requires, risk=risk))
    return {"version": 1, "plugins": result}


if __name__ == "__main__":
    output = Path("catalog.json")
    content = json.dumps(catalog(), indent=2, ensure_ascii=False) + "\n"
    if "--validate" in sys.argv:
        from jsonschema import Draft202012Validator
        schema = json.loads(Path("manifest.v1.json").read_text())
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        for plugin in json.loads(content)["plugins"]:
            validator.validate(plugin)
    for item in json.loads(content)["plugins"]:
        path = Path("manifests") / item["name"] / "use.manifest.json"
        doc = json.dumps(dict(item, schema="../../manifest.v1.json"), ensure_ascii=False, indent=2) + "\n"
        if "--validate" in sys.argv:
            validator.validate(json.loads(doc))
        if "--check" in sys.argv:
            if path.read_text() != doc:
                raise SystemExit(f"{path} is out of date")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(doc)
    if "--check" in sys.argv:
        if output.read_text() != content:
            raise SystemExit("catalog.json differs from marketplace; run python3 scripts/catalog.py")
    else:
        output.write_text(content)
