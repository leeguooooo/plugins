import unittest
from unittest.mock import patch
from scripts.marketplace_candidate import ready, released_skill


class CandidateTests(unittest.TestCase):
    def test_skill_locations(self):
        for path in ["SKILL.md", "skills/example/SKILL.md"]:
            self.assertTrue(released_skill({"tree": [dict(type="blob", mode="100644", path=path)]}))
        for path in ["README.md", "docs/SKILL.md", "skills/a/examples/SKILL.md"]:
            self.assertFalse(released_skill({"tree": [dict(type="blob", mode="100644", path=path)]}))

    @patch("scripts.marketplace_candidate.api")
    def test_waits_for_release_and_checks_the_tag(self, api):
        api.return_value = []
        self.assertFalse(ready("example-use"))
        api.side_effect = [
            [dict(draft=False, prerelease=True, tag_name="v2-rc"),
             dict(draft=False, prerelease=False, tag_name="v1")],
            {"tree": [dict(type="blob", mode="100644", path="SKILL.md")]},
        ]
        self.assertTrue(ready("example-use"))
        api.assert_called_with("repos/leeguooooo/example-use/git/trees/v1?recursive=1")
