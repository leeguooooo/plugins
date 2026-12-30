"""Generate the host-neutral catalog for the MCP servers verified by this repo."""
import importlib.util
import json
import sys
from pathlib import Path

# Setup fields live in use.py, which also has to work without this repository.
_spec = importlib.util.spec_from_file_location(
    "use_manager", Path(__file__).resolve().parents[1] / "plugins/use-manager/scripts/use.py")
_use = importlib.util.module_from_spec(_spec)
sys.dont_write_bytecode = True
_spec.loader.exec_module(_use)
SETUP = _use.SETUP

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
    "reminders-use": (MAC, ["macOS 14", "Reminders permission"], "high"),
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
    # Windows x64 has its own experimental release tag, so this pinned one is macOS only.
    "wechat-use": (["darwin-arm64"], ["managed WeChat 4.1.9", "activation code"], "high"),
}
# Licenses that forbid commercial use.
NON_COMMERCIAL = {"wechat-use"}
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
                               skills=entry.get("skills") or ["./"], setup=SETUP.get(name, []),
                               requires=requires, risk=risk,
                               **({"commercial": False} if name in NON_COMMERCIAL else {})))
            continue
        command = "iphone-use-mcp" if name == "iphone-use" else name
        args = {"iphone-use": [], "mail-use": ["mcp", "serve"],
                "chatgpt-use": ["agent-mcp"]}.get(name, ["mcp"])
        result.append(dict(schema="./manifest.v1.json", name=name, version=entry["version"],
                           license=entry["license"], platforms=platforms,
                           install=dict(type="github-release", repo=repo, tag=tag, bin=command,
                                        checksumSuffix=".sha256"),
                           skills=entry.get("skills") or ["./skills/" + name],
                           mcp=dict(transport="stdio", command=command, args=args),
                           setup=SETUP.get(name, []), requires=requires, risk=risk))
    return {"version": 1, "plugins": result}


def check_showcase():
    """showcase.json is written by hand: every member once, every sentence in four languages."""
    data = json.loads(Path("showcase.json").read_text())
    names = [tool["name"] for tool in data["tools"]]
    if sorted(names) != sorted(_use.NAMES):
        raise SystemExit(f"showcase.json and the family differ: {sorted(set(names) ^ set(_use.NAMES))}")
    groups = {group["id"] for group in data["groups"]}
    for tool in data["tools"]:
        if tool["group"] not in groups or not tool["installs"]:
            raise SystemExit(f"showcase.json: {tool['name']} has an unknown group or installs nothing")
    said = [group["title"] for group in data["groups"]]
    for tool in data["tools"]:
        said += [tool["title"], tool["line"], *tool.get("sees", []), *tool.get("asks", [])]
        said += [tool["needs"]] if "needs" in tool else []
    for text in said:
        if set(text) != {"zh", "en", "ja", "es"} or not all(text.values()):
            raise SystemExit(f"showcase.json: missing a language in {text}")


if __name__ == "__main__":
    check_showcase()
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
