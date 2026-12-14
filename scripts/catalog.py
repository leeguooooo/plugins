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


def catalog():
    data = json.loads(Path(".claude-plugin/marketplace.json").read_text())
    plugins = {entry["name"]: entry for entry in data["plugins"]}
    result = []
    for name, (platforms, requires, risk) in HOSTS.items():
        entry = plugins[name]
        repo = "leeguooooo/" + name
        tag = "v" + entry["version"]
        if entry["source"].get("ref") != tag or entry["source"].get("url") != f"https://github.com/{repo}.git":
            raise ValueError(f"Unpinned or unexpected source for {name}")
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
    if "--check" in sys.argv:
        if output.read_text() != content:
            raise SystemExit("catalog.json differs from marketplace; run python3 scripts/catalog.py")
    else:
        output.write_text(content)
