"""Only propose a plugin once its latest public release includes a skill."""
import json
import re
import subprocess
import sys
from urllib.parse import quote


def released_skill(tree):
    return any(
        entry["type"] == "blob"
        and entry["mode"] in ("100644", "100755")
        and re.fullmatch(r"(?:skills/[^/]+/)?SKILL\.md", entry["path"])
        for entry in tree["tree"]
    )


def api(endpoint):
    return json.loads(subprocess.check_output(["gh", "api", endpoint]))


def ready(repo):
    base = f"repos/leeguooooo/{repo}"
    releases = api(f"{base}/releases?per_page=100")
    release = next((r for r in releases if not r["draft"] and not r["prerelease"]), None)
    if not release:
        return False
    tag = quote(release["tag_name"], safe="")
    return released_skill(api(f"{base}/git/trees/{tag}?recursive=1"))


if __name__ == "__main__":
    print("ready" if ready(sys.argv[1]) else "pending")
