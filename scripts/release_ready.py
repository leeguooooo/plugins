"""Required assets for binary plugins whose tags start asynchronous builds."""

REQUIRED = {
    "leeguooooo/android-use": {
        f"android-use-{target}.tar.gz" for target in (
            "darwin-arm64", "darwin-x86_64", "linux-x86_64", "windows-x86_64")
    } | {"android-use-phone-arm64.apk"},
    "leeguooooo/mail-use": {
        f"mail-use-{target}.tar.gz" for target in (
            "darwin-arm64", "darwin-x64", "linux-arm64-gnu", "linux-x64-gnu")
    },
    "leeguooooo/discord-use": {
        f"discord-use-{target}.tar.gz" for target in (
            "aarch64-apple-darwin", "x86_64-apple-darwin",
            "aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu")
    },
    "leeguooooo/chrome-use": {
        f"chrome-use-{target}.tar.gz" for target in (
            "darwin-arm64", "darwin-x64", "linux-arm64", "linux-x64",
            "linux-musl-arm64", "linux-musl-x64", "win32-x64")
    } | {"chrome-use-darwin-arm64.dmg", "chrome-use-darwin-x64.dmg"},
    "leeguooooo/iphone-use": {
        "browser-use-bridge-macos-universal.tar.gz", "iphone-use-app.tar.gz",
        "iphone-use-mcp-macos-universal.tar.gz", "iphone-use-runner.tar.gz", "iPhoneUse.app.zip",
    },
    "leeguooooo/chatgpt-use": {
        f"chatgpt-use-{target}.tar.gz" for target in (
            "aarch64-apple-darwin", "x86_64-apple-darwin",
            "aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu")
    } | {"chatgpt-use-x86_64-pc-windows-msvc.zip"},
}


def ready(repo, tag, release):
    if (not release or release.get("tag_name") != tag or not release.get("published_at")
            or release.get("draft") or release.get("prerelease")):
        return False
    assets = {a["name"] for a in release.get("assets", [])
              if a.get("state") == "uploaded" and a.get("size", 0) > 0}
    def paired(name):
        return name in assets and name + ".sha256" in assets

    # Private Mac cross-builds use GNU, hosted Windows builds use MSVC.
    return all(paired(name) or (name.endswith("-windows-msvc.zip") and
                                paired(name.replace("-windows-msvc.zip", "-windows-gnu.zip")))
               for name in REQUIRED[repo])
