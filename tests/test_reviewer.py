import base64
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request

import reviewer as r
from pr_engine import MAX_DIFF, MAX_SKILL, Patch

PATCH = Path("examples/refund.diff").read_text()
ANSWER = {"findings": [{"id": 1, "issue": "An exact refund would fail."}]}
EVENT = {
    "number": 17,
    "pull_request": {
        "head": {"sha": "abc", "repo": {"full_name": "a/b"}},
        "base": {"repo": {"full_name": "a/b"}},
    },
}


class ReviewTests(unittest.TestCase):
    def test_multi_file_and_hunks(self):
        diff = (
            PATCH
            + """@@ -20 +19,2 @@
 more
+++ value
diff --git a/x b/x
--- /dev/null
+++ b/x
@@ -0,0 +1 @@
+hello
"""
        )
        parsed = Patch(diff)
        annotated, lines = parsed.batches[0].text, parsed.locations
        self.assertIn("[1] +    if", annotated)
        self.assertEqual(
            lines,
            {
                1: r.Location("refunds.py", 2, "refunds.py"),
                2: r.Location("refunds.py", 20, "refunds.py"),
                3: r.Location("x", 1, "x"),
            },
        )

    def test_deleted_and_binary(self):
        for diff in (
            "",
            "diff --git a/a b/a\nBinary files differ",
            "--- a/a\n+++ /dev/null\n@@ -1 +0,0 @@\n-hello",
        ):
            self.assertFalse(Patch(diff).locations)

    def test_limits(self):
        for diff in ("bad", "a" * (MAX_DIFF + 1)):
            with self.assertRaises(r.ReviewError):
                Patch(diff, split=False)
        for skill in (" ", "x" * (MAX_SKILL + 1)):
            with self.assertRaises(r.ReviewError):
                r.prompt(skill, "diff")

    def test_invalid_finding_never_silently_passes(self):
        for key in (False, True, 0, 2, "1"):
            with self.assertRaises(r.ReviewError):
                r.report(
                    {1: ("x", 11)}, {"findings": [{"id": key, "issue": "oops"}]}, "abc"
                )

    def test_summary(self):
        lines = {i: r.Location("x", i, "x") for i in range(1, 10)}
        findings = [
            {"id": i, "issue": "@someone\n/close " + chr(96)}
            for i in [1, 1, 2, 3, 4, 5, 6]
        ]
        text = r.report(lines, {"findings": findings}, "abc").text
        self.assertNotIn("@someone", text)
        self.assertNotIn("\n/close", text)
        self.assertEqual(text.count("\n- "), 6)
        self.assertEqual(text.count("x:1"), 1)
        self.assertIn("No findings", r.report(lines, {"findings": []}, "abc").text)

    def test_bad_endpoint_and_redirect(self):
        with (
            patch.dict(
                os.environ, {"REVIEW_BASE_URL": "http://example.org"}, clear=True
            ),
            self.assertRaises(r.ReviewError),
        ):
            r.infer([])
        with self.assertRaises(r.ReviewError):
            r.SameOrigin().redirect_request(
                Request("https://a.org/"), None, 302, "", {}, "https://b.org/"
            )

    def test_offline_preview(self):
        out = subprocess.check_output(
            [
                sys.executable,
                "-I",
                "reviewer.py",
                "--preview",
                "--diff",
                "examples/refund.diff",
            ]
        )
        messages = json.loads(out)
        self.assertIn("remaining balance", messages[0]["content"])
        self.assertIn("[1] +", messages[1]["content"])

    def test_local_cli_with_http_model(self):
        calls = []

        class Model(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                calls.append(
                    (
                        self.path,
                        json.loads(
                            self.rfile.read(int(self.headers["Content-Length"]))
                        ),
                    )
                )
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {
                            "choices": [
                                {
                                    "message": {
                                        "content": json.dumps(
                                            ANSWER if len(calls) == 1 else {"keep": [0]}
                                        )
                                    }
                                }
                            ]
                        }
                    ).encode()
                )

        with HTTPServer(("127.0.0.1", 0), Model) as server:
            server.timeout = 8
            thread = threading.Thread(
                target=lambda: [server.handle_request() for _ in range(2)], daemon=True
            )
            thread.start()
            env = {
                "REVIEW_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
                "NO_PROXY": "*",
            }
            out = subprocess.check_output(
                [sys.executable, "-I", "reviewer.py", "--diff", "examples/refund.diff"],
                env=env,
                timeout=10,
            )
            thread.join(10)
        self.assertIn("refunds.py:2", out.decode())
        self.assertEqual(calls[0][1]["model"], "gpt-6.2-sol")
        self.assertEqual(calls[0][0], "/v1/chat/completions")
        self.assertEqual(calls[0][1]["response_format"], {"type": "json_object"})


class ProviderTests(unittest.TestCase):
    def setUp(self):
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as f:
            json.dump(EVENT, f)
        self.addCleanup(os.unlink, f.name)
        self.github = {
            "GITHUB_EVENT_PATH": f.name,
            "GITHUB_REPOSITORY": "a/b",
            "GITHUB_TOKEN": "example",
        }
        self.bb = {
            "BITBUCKET_PR_ID": "17",
            "BITBUCKET_REPO_FULL_NAME": "a/b",
            "BITBUCKET_TOKEN": "example",
            "BITBUCKET_COMMIT": "abc",
        }
        self.gl = {
            "CI_MERGE_REQUEST_IID": "17",
            "CI_PROJECT_ID": "1",
            "CI_MERGE_REQUEST_SOURCE_PROJECT_ID": "1",
            "CI_MERGE_REQUEST_PROJECT_ID": "1",
            "CI_SERVER_HOST": "gitlab.com",
            "CI_COMMIT_SHA": "abc",
            "GITLAB_TOKEN": "example",
        }
        self.meta = {
            "head": {"sha": "abc"},
            "base": {"sha": "def"},
            "source": {"commit": {"hash": "abc"}},
            "destination": {"commit": {"hash": "def"}},
            "diff_refs": {"head_sha": "abc", "start_sha": "def", "base_sha": "base"},
        }

    def test_create_and_update(self):
        for env, platform, route, skill, comments in [
            (
                self.github,
                "github",
                "/repos/a/b/pulls/17",
                "/contents/.reviewer/SKILL.md?ref=def",
                "/issues/17/comments",
            ),
            (
                self.bb,
                "bitbucket",
                "/repositories/a/b/pullrequests/17",
                "/src/def/.reviewer/SKILL.md",
                "/pullrequests/17/comments",
            ),
            (
                self.gl,
                "gitlab",
                "/projects/1/merge_requests/17",
                "/repository/files/.reviewer%2FSKILL.md/raw?ref=def",
                "/merge_requests/17/notes",
            ),
        ]:
            with self.subTest(platform=platform):
                self.check_provider(env, platform, route, skill, comments)

    def check_provider(self, env, platform, route, skill, comments):
        with (
            patch.dict(os.environ, {**env, "REVIEW_API_KEY": "fake"}, clear=True),
        ):
            pr = r.PullRequest.from_ci()
            self.assertTrue(pr.url.endswith(route))
            writes = []

            def mock_api(
                url, headers, *, data=None, method=None, raw=False, timeout=100
            ):
                if method:
                    writes.append((url, method, data))
                    return {}
                if url.endswith("/user"):
                    return {"id": 5}
                if skill in url:
                    return {"content": "cnVsZXM="} if platform == "github" else "rules"
                if raw:
                    self.assertEqual(
                        url,
                        pr.url
                        + {
                            "github": "",
                            "bitbucket": "/diff",
                            "gitlab": "/raw_diffs",
                        }[platform],
                    )
                    return PATCH
                if url == pr.url:
                    return self.meta
                if url.endswith("/chat/completions"):
                    self.assertEqual(headers["Authorization"], "Bearer fake")
                    self.assertIn("rules", data["messages"][0]["content"])
                    return {
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        ANSWER
                                        if len(data["messages"]) == 2
                                        else {"keep": [0]}
                                    )
                                }
                            }
                        ]
                    }
                notes = [
                    dict(
                        id=42 + i,
                        author={"id": 5},
                        user={"login": "github-actions[bot]"},
                        **w[2],
                    )
                    for i, w in enumerate(writes)
                ]
                if platform == "bitbucket":
                    return {"values": notes}
                if "/discussions?" in url:
                    return [{"notes": [n]} for n in notes]
                if comments + "?" in url:
                    return notes[:1]
                self.assertIn("/pulls/17/comments?", url)
                return notes[1:]

            with (
                patch.object(r, "request", mock_api),
                patch.object(sys, "argv", ["reviewer"]),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                r.main()
                r.main()
            self.assertEqual(writes[0][1], "POST")
            self.assertTrue(writes[0][0].endswith(comments))
            self.assertIn("refunds.py:2", str(writes[0][2]))
            self.assertEqual(len(writes), 3)
            url, method, data = writes[1]
            self.assertEqual(method, "POST")
            self.assertIn("An exact refund would fail.", str(data))
            if platform == "github":
                self.assertTrue(url.endswith("/pulls/17/comments"))
                self.assertEqual(
                    (data["path"], data["line"], data["side"], data["commit_id"]),
                    ("refunds.py", 2, "RIGHT", "abc"),
                )
            elif platform == "bitbucket":
                self.assertTrue(url.endswith("/pullrequests/17/comments"))
                self.assertEqual(data["inline"], {"path": "refunds.py", "to": 2})
            else:
                self.assertTrue(url.endswith("/merge_requests/17/discussions"))
                self.assertEqual(
                    data["position"],
                    {
                        "position_type": "text",
                        "old_path": "refunds.py",
                        "new_path": "refunds.py",
                        "new_line": 2,
                        "base_sha": "base",
                        "head_sha": "abc",
                        "start_sha": "def",
                    },
                )
            self.assertEqual(writes[2][1], "PATCH" if platform == "github" else "PUT")
            self.assertTrue(writes[2][0].endswith("/42"))

    def test_renamed_file(self):
        lines = Patch(PATCH.replace("--- a/refunds.py", "--- a/original.py")).locations
        self.assertEqual(lines[1], r.Location("refunds.py", 2, "original.py"))

    def test_no_findings_only_updates_legacy_summary(self):
        with (
            patch.dict(os.environ, self.github, clear=True),
            patch.object(
                r,
                "request",
                return_value=[
                    {
                        "body": r.LEGACY_MARKER + "\nold",
                        "id": 9,
                        "user": {"login": "github-actions[bot]"},
                    }
                ],
            ) as read,
            patch.object(r.PullRequest, "write") as write,
        ):
            pr = r.PullRequest.from_ci()
            pr.publish(
                r.report(Patch(PATCH).locations, {"findings": []}, "abc"),
                r.Revision("abc", "def"),
            )
            read.assert_called_once()
            write.assert_called_once()
            self.assertTrue(write.call_args.args[0].endswith("/issues/comments/9"))

    def test_stale_review_withheld(self):
        with patch.dict(os.environ, self.bb, clear=True):
            pr = r.PullRequest.from_ci()
            with patch.object(r, "request", return_value=self.meta) as api:
                with self.assertRaises(r.ReviewError):
                    pr.write("url", {}, r.Revision("abc", "changed"), "POST")
                api.assert_called_once()
                pr.expected = "stale"
                with self.assertRaises(r.ReviewError):
                    pr.revision()

    def test_bitbucket_basic(self):
        with patch.dict(
            os.environ, {**self.bb, "BITBUCKET_EMAIL": "a@b.test"}, clear=True
        ):
            header = r.PullRequest.from_ci().headers["Authorization"]
            self.assertEqual(base64.b64decode(header.split()[1]), b"a@b.test:example")

    def test_reject_forks(self):
        event = json.loads(json.dumps(EVENT))
        event["pull_request"]["head"]["repo"]["full_name"] = "other/b"
        Path(self.github["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))
        for env in [
            self.github,
            {**self.gl, "CI_MERGE_REQUEST_SOURCE_PROJECT_ID": "2"},
        ]:
            with (
                patch.dict(os.environ, env, clear=True),
                self.assertRaises(r.ReviewError),
            ):
                r.PullRequest.from_ci()


if __name__ == "__main__":
    unittest.main()
