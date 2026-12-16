"""Run explicitly with a Linux Docker daemon. Uses a synthetic project and no model."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pr_commands import DEFAULT_IMAGE, run_commands
from pr_context import Context
from pr_engine import Budget


class DockerSmokeTest(unittest.TestCase):
    def test_application_exit_status_and_isolation(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            (directory / ".reviewer").mkdir()
            (directory / ".reviewer/commands.txt").write_text(
                "python smoke.py\ntest ! -e from-first-run && exit 7\nsleep 60\n"
            )
            (directory / "smoke.py").write_text(
                """import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.request import urlopen

assert os.geteuid() != 0
assert 'REVIEW_API_KEY' not in os.environ
assert not Path('/var/run/docker.sock').exists()
assert not Path('.git').exists()
assert set(os.listdir('/sys/class/net')) == {'lo'}
Path('from-first-run').touch()
class App(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'project is healthy')

with HTTPServer(('127.0.0.1', 0), App) as server:
    threading.Thread(target=server.handle_request, daemon=True).start()
    print(urlopen(f'http://127.0.0.1:{server.server_port}/health', timeout=3).read().decode())
"""
            )
            for args in (
                ["init", "-q"],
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
                subprocess.run(["git", *args], cwd=root, check=True)
            ctx = Context(None, None, {}, Budget())
            ctx.root = directory
            with patch.dict(os.environ, {"REVIEW_API_KEY": "example"}):
                # Pre-pull separately so the timeout below tests the command itself.
                subprocess.run(["docker", "pull", DEFAULT_IMAGE], check=True)
                results = run_commands(ctx, None, DEFAULT_IMAGE, 8)
            self.assertEqual([r["exit_code"] for r in results], [0, 7, None], results)
            self.assertIn("project is healthy", results[0]["output_tail"])
