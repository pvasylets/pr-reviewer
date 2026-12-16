import os
import unittest
from unittest.mock import patch

import reviewer as r


class SharedSkills(unittest.TestCase):
    def test_repository_links(self):
        for url, endpoint in [
            (
                "github.com/team/rules/blob/main/my%20rules/SKILL.md?plain=1#L10",
                "api.github.com/repos/team/rules/contents/my%20rules/SKILL.md?ref=main",
            ),
            (
                "raw.githubusercontent.com/team/rules/refs/heads/main/SKILL.md",
                "api.github.com/repos/team/rules/contents/SKILL.md?ref=main",
            ),
            (
                "bitbucket.org/team/rules/src/123abc/payments/SKILL.md?at=main",
                "api.bitbucket.org/2.0/repositories/team/rules/src/123abc/payments/SKILL.md",
            ),
            (
                "gitlab.com/team/sub/rules/-/blob/review%2Fv2/payments/SKILL.md",
                "gitlab.com/api/v4/projects/team%2Fsub%2Frules/repository/files/payments%2FSKILL.md/raw?ref=review%2Fv2",
            ),
            (
                "gitlab.com/team/rules/-/raw/main/SKILL.md",
                "gitlab.com/api/v4/projects/team%2Frules/repository/files/SKILL.md/raw?ref=main",
            ),
        ]:
            with (
                self.subTest(url=url),
                patch.dict(
                    os.environ,
                    {"GITHUB_TOKEN": "ci", "REVIEW_API_KEY": "model"},
                    clear=True,
                ),
                patch.object(r, "request", return_value="rules") as get,
            ):
                self.assertEqual(r.load_skill("https://" + url), "rules")
                self.assertEqual(get.call_args.args[0], "https://" + endpoint)
                self.assertFalse(
                    {"Authorization", "PRIVATE-TOKEN"} & get.call_args.args[1].keys()
                )

    def test_private_skill_uses_dedicated_token(self):
        for url, name, value in [
            ("github.com/x/y/blob/main/SKILL.md", "Authorization", "Bearer demo"),
            ("bitbucket.org/x/y/src/main/SKILL.md", "Authorization", "Bearer demo"),
            ("gitlab.com/x/y/-/blob/main/SKILL.md", "PRIVATE-TOKEN", "demo"),
        ]:
            with (
                patch.dict(os.environ, {"SKILL_TOKEN": "demo"}, clear=True),
                patch.object(r, "request", return_value="test") as get,
            ):
                r.load_skill("https://" + url)
                self.assertEqual(get.call_args.args[1][name], value)

    def test_bitbucket_api_token(self):
        with (
            patch.dict(
                os.environ,
                {"SKILL_TOKEN": "demo", "SKILL_BITBUCKET_EMAIL": "a@b.test"},
                clear=True,
            ),
            patch.object(r, "request", return_value="test") as get,
        ):
            r.load_skill("https://bitbucket.org/x/y/src/main/SKILL.md")
            self.assertTrue(get.call_args.args[1]["Authorization"].startswith("Basic "))

    def test_unsupported_links_never_send_credentials(self):
        with patch.object(r, "request") as get:
            for url in [
                "http://github.com/x/y/blob/main/a",
                "https://github.com.example.org/x/y/blob/main/a",
                "https://gitlab.com/group/repo",
                "https://user@github.com/x/y/blob/main/a",
                "https://bitbucket.org/team/project/src/main/",
                "https://github.com/a/b/blob/main/%2e%2e/test",
            ]:
                with self.assertRaises(r.ReviewError):
                    r.load_skill(url)
            get.assert_not_called()

    def test_missing_private_file_fails_closed(self):
        for response in [r.ReviewError("HTTP 404"), "<!DOCTYPE html>Sign in"]:
            with (
                patch.object(r, "request", side_effect=[response]),
                self.assertRaises(r.ReviewError),
            ):
                r.load_skill("https://gitlab.com/a/b/-/blob/main/SKILL.md")
