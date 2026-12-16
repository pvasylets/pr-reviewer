import contextlib
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import reviewer as r
from pr_context import TOOLS, Context, ReviewError
from pr_engine import FEATURES, MAX_DIFF, Budget, Patch, features, prompt


def diff(path="src/pay.py", lines=1):
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -0,0 +31,{lines} @@\n" + "".join(f"+process({i})\n" for i in range(lines))
    )


def findings(*ids):
    return {"findings": [{"id": i, "issue": f"Wrong value at {i}"} for i in ids]}


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            opts = r.parse_options([])
        self.assertEqual(opts.features, FEATURES)
        self.assertEqual(opts.max_findings, 0)
        self.assertEqual(opts.max_diff_chars, 80_000)
        self.assertNotIn("five", prompt("rules", "patch")[0]["content"].lower())
        for name in TOOLS:
            self.assertIn(name, prompt("rules", "patch")[0]["content"])

    def test_env_and_cli(self):
        with patch.dict(
            os.environ,
            {
                "REVIEW_FEATURES": "split, verify",
                "REVIEW_MAX_DIFF_CHARS": "1000",
                "REVIEW_MAX_FINDINGS": "5",
            },
            clear=True,
        ):
            opts = r.parse_options(["--max-diff-chars", "0"])
            self.assertEqual(opts.features, {"split", "verify"})
            self.assertEqual(opts.max_findings, 5)
            self.assertEqual(opts.max_diff_chars, 0)
            self.assertFalse(r.parse_options(["--features", "none"]).features)
        with self.assertRaises(ReviewError):
            features("read_file,shell")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            r.parse_options(["--max-findings", "-2"])

    def test_exclude_individual_features(self):
        opts = r.parse_options(["--features", "all,-verify,-read_file"])
        self.assertEqual(opts.features, FEATURES - {"verify", "read_file"})
        with patch.object(r, "infer", return_value=findings(1)) as ask:
            report = r.analyze(diff(), "rules", opts)
        ask.assert_called_once()
        self.assertIn("Reviewed additions", report.text)
        self.assertNotIn("read_file", ask.call_args.args[0][0]["content"])
        for value in ("none,verify", "all,verify", "all,-unknown", "-verify", ""):
            with self.assertRaises(ReviewError):
                features(value)

    def test_no_context_or_second_pass(self):
        opts = r.parse_options(["--features", "none"])
        with (
            patch.object(r, "infer", return_value=findings(1)) as ask,
            patch.object(Context, "load") as load,
        ):
            result = r.analyze(diff(), "rules", opts)
            self.assertEqual(len(result.findings), 1)
            ask.assert_called_once()
            load.assert_not_called()
            self.assertNotIn("Reviewed additions", result.text)
            self.assertNotIn("read_file", ask.call_args.args[0][0]["content"])

    def test_disabled_tool_is_refused_before_lookup(self):
        opts = r.parse_options(["--features", "read_tests"])
        with (
            patch.object(
                r, "infer", return_value={"tool": "read_file", "path": "src/pay.py"}
            ),
            patch.object(Context, "lookup") as lookup,
            self.assertRaises(ReviewError),
        ):
            r.analyze(diff(), "rules", opts)
        lookup.assert_not_called()

    def test_step_limit(self):
        opts = r.parse_options(["--max-steps", "1"])
        with (
            patch.object(
                r, "infer", return_value={"tool": "get_diff", "path": "src/pay.py"}
            ) as ask,
            self.assertRaises(ReviewError),
        ):
            r.analyze(diff(), "rules", opts)
        self.assertEqual(ask.call_count, 2)

    def test_budget(self):
        budget = Budget(1000)
        cap = budget.reserve([{"role": "user", "content": "Hi"}])
        self.assertTrue(0 < cap < 1000)
        budget.charge({"usage": {"total_tokens": 999}})
        with self.assertRaises(ReviewError):
            budget.reserve([])
        with self.assertRaises(ReviewError):
            Budget(1000).charge({})
        with (
            patch("pr_engine.time.monotonic", side_effect=[1, 4]),
            self.assertRaises(ReviewError),
        ):
            Budget(max_seconds=2).timeout()

    def test_token_budget_shared_across_calls(self):
        opts = r.parse_options(["--max-tokens", "9000"])
        answer = {
            "choices": [{"message": {"content": json.dumps(findings(1))}}],
            "usage": {"total_tokens": 8950},
        }
        with (
            patch.dict(os.environ, {"REVIEW_BASE_URL": "http://localhost/v1"}),
            patch.object(r, "request", return_value=answer) as post,
            self.assertRaises(ReviewError),
        ):
            r.analyze(diff(), "rules", opts)
        post.assert_called_once()
        self.assertLess(post.call_args.kwargs["data"]["max_completion_tokens"], 9000)


class CoverageTests(unittest.TestCase):
    def test_oversized_patch_keeps_each_line_once(self):
        raw = diff(lines=7000)
        self.assertGreater(len(raw), MAX_DIFF)
        parsed = Patch(raw)
        self.assertGreater(len(parsed.batches), 1)
        self.assertEqual(len(parsed.locations), 7000)
        self.assertEqual(parsed.locations[7000].line, 7030)
        ids = [
            int(i)
            for batch in parsed.batches
            for i in re.findall(r"^\[(\d+)\] ", batch.text, re.MULTILINE)
        ]
        self.assertEqual(ids, list(range(1, 7001)))
        self.assertEqual(len(Patch(raw, limit=0, split=False).batches), 1)
        with self.assertRaises(ReviewError):
            Patch(raw, split=False)

    def test_global_limit_after_verification(self):
        raw = diff("first", 4) + diff("second", 4)
        args = r.parse_options(
            ["--max-diff-chars", str(len(diff("second", 4))), "--max-findings", "5"]
        )
        responses = [
            findings(1, 2, 3, 4),
            {"keep": [0, 1, 3]},
            findings(5, 6, 7, 8),
            {"keep": [0, 1, 2, 3]},
        ]
        with patch.object(r, "infer", side_effect=responses) as ask:
            report = r.analyze(raw, "rules", args)
        self.assertEqual(ask.call_count, 4)
        self.assertEqual(len(report.findings), 5)
        self.assertIn("Showing 5 of 7", report.text)
        self.assertIn("second:32", report.text)
        self.assertNotIn("first:33", report.text)
        with patch.object(r, "infer", side_effect=responses):
            args.max_findings = 0
            self.assertEqual(len(r.analyze(raw, "rules", args).findings), 7)

    def test_invalid_anchors_and_verification(self):
        args = r.parse_options(["--max-diff-chars", str(len(diff("abc")))])
        for replies in [[findings(2)], [findings(1), {"keep": [1]}]]:
            with (
                patch.object(r, "infer", side_effect=replies),
                self.assertRaises(ReviewError),
            ):
                r.analyze(diff("abc") + diff("def"), "rules", args)

    def test_coverage_and_no_model_for_deletions(self):
        raw = (
            "diff --git a/old b/old\n--- a/old\n+++ /dev/null\n@@ -1 +0,0 @@\n-hello\n"
        )
        with patch.object(r, "infer") as ask:
            report = r.analyze(raw, "rules", r.parse_options([]))
        ask.assert_not_called()
        self.assertIn("Skipped (no added text) (1): \x60old\x60", report.text)

    def test_incomplete_provider_diff_stops_before_model_call(self):
        pr = r.PullRequest("github", "root", "url", {}, "head")
        metadata = {
            "head": {"sha": "head"},
            "base": {"sha": "base"},
            "changed_files": 2,
        }
        with patch.object(r, "request", return_value=metadata):
            pr.revision()
        with (
            patch.object(r, "infer") as model,
            self.assertRaisesRegex(ReviewError, "1 of 2"),
        ):
            r.analyze(diff(), "rules", r.parse_options([]), pr, "head")
        model.assert_not_called()

    def test_large_skill(self):
        with self.assertRaises(ReviewError):
            prompt("abcdef", "diff", skill_limit=5)
        prompt("abcdef", "diff", skill_limit=0)


class ContextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for path, data in {
            "src/pay.py": "def apply_refund(): pass\n",
            "apps/cart.py": "apply_refund()\n",
            "apps/other.py": "apply_refund_slow()\n",
            "tests/test_pay.py": "assert apply_refund()\n",
            ".env": "apply_refund=private",
            "src/binary.dat": "apply_refund\0",
        }.items():
            f = self.root / path
            f.parent.mkdir(exist_ok=True)
            f.write_text(data)
        (self.root / "shortcut").symlink_to(self.root / ".env")
        for cmd in (
            ["init", "--quiet"],
            ["add", "."],
            [
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                "commit",
                "-qm",
                "fixture",
            ],
        ):
            subprocess.run(["git", *cmd], cwd=self.root, check=True)
        (self.root / "src/pay.py").write_text("uncommitted")
        self.ctx = Context(None, None, {"src/pay.py": diff()}, Budget())
        self.ctx.root = self.root
        self.addCleanup(self.ctx.close)

    def test_all_lookups_use_only_tracked_blobs(self):
        lookup = self.ctx.lookup
        paths = lookup({"tool": "list_files", "path": "src/"})
        self.assertIn("src/pay.py", paths)
        self.assertNotIn("cart.py", paths)
        self.assertIn(
            "def apply_refund", lookup({"tool": "read_file", "path": "src/pay.py"})
        )
        self.assertIn("process(0)", lookup({"tool": "get_diff", "path": "src/pay.py"}))
        self.assertIn(
            "other.py", lookup({"tool": "search_code", "query": "apply_refund"})
        )
        hits = lookup({"tool": "find_references", "query": "apply_refund"})
        self.assertIn("apps/cart.py", hits)
        self.assertNotIn("other.py", hits)
        self.assertNotIn(".env", hits)
        tests = lookup({"tool": "read_tests", "query": "apply_refund"})
        self.assertIn("test_pay.py", tests)
        self.assertNotIn("cart.py", tests)
        for bad in [
            "shortcut",
            ".env",
            "../outside",
            "/etc/passwd",
            "src/binary.dat",
            ".git/config",
        ]:
            self.assertNotIn("apply_refund", lookup({"tool": "read_file", "path": bad}))

    def test_ci_fetches_once_using_platform_token_only_for_fetch(self):
        head = "b" * 40
        cases = [
            (
                "github",
                "GITHUB_REPOSITORY",
                "github.com",
                {"Authorization": "Bearer example"},
            ),
            ("gitlab", "CI_PROJECT_PATH", "gitlab.com", {"PRIVATE-TOKEN": "example"}),
            (
                "bitbucket",
                "BITBUCKET_REPO_FULL_NAME",
                "bitbucket.org",
                {"Authorization": "Bearer example"},
            ),
        ]
        for platform, var, host, headers in cases:
            pr = r.PullRequest(platform, "", "", headers, head)
            ctx = Context(pr, head, {}, Budget())
            self.addCleanup(ctx.close)
            with (
                self.subTest(platform=platform),
                patch.dict(os.environ, {var: "team/project"}),
                patch.object(ctx, "git", return_value=b"") as git,
            ):
                ctx.lookup({"tool": "list_files"})
                ctx.lookup({"tool": "list_files"})
                init, fetch, tree = git.call_args_list
                self.assertIn("--bare", init.args)
                self.assertEqual(
                    fetch.args[-2:], (f"https://{host}/team/project.git", head)
                )
                self.assertIn("authorization", fetch.kwargs)
                self.assertFalse(init.kwargs or tree.kwargs)
                self.assertEqual(tree.args[-1], head)

    def test_request_followed_by_verification(self):
        responses = [
            {"tool": "find_references", "query": "apply_refund"},
            {"tool": "read_tests", "path": "tests/test_pay.py"},
            findings(1),
            {"keep": [0]},
        ]
        with (
            patch.object(r, "Context", return_value=self.ctx),
            patch.object(r, "infer", side_effect=responses) as ask,
        ):
            result = r.analyze(diff(), "rules", r.parse_options([]))
        self.assertEqual(ask.call_count, 4)
        self.assertIn("apps/cart.py", result.text)
        self.assertIn("tests/test_pay.py", result.text)
        self.assertIn("Context lookups: 2", result.text)
        self.assertIn("assert apply_refund", str(ask.call_args.args[0]))
