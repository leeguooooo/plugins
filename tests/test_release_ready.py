import unittest
from scripts.release_ready import REQUIRED, ready


class ReleaseGate(unittest.TestCase):
    def test_publish_and_assets(self):
        for repo, names in REQUIRED.items():
            assets = [dict(name=name + suffix, state="uploaded", size=100)
                      for name in names for suffix in ("", ".sha256")]
            release = dict(tag_name="v1", published_at="today", assets=assets)
            self.assertTrue(ready(repo, "v1", release))
            if repo.endswith("/chatgpt-use"):
                for asset in assets:
                    asset["name"] = asset["name"].replace("windows-msvc", "windows-gnu")
                self.assertTrue(ready(repo, "v1", release))
            for change in (dict(draft=True), dict(prerelease=True), dict(tag_name="v2"),
                           dict(published_at=None), dict(assets=assets[:-1])):
                self.assertFalse(ready(repo, "v1", dict(release, **change)))
            assets[0]["size"] = 0
            self.assertFalse(ready(repo, "v1", release))
            self.assertFalse(ready(repo, "v1", None))
