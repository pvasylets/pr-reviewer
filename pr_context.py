"""Read-only lookups in a pinned Git tree. No checkout or model-supplied commands."""

import base64
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote


class ReviewError(Exception):
    pass


TOOLS = {
    "list_files": 'List tracked paths. Optional "path" directory prefix.',
    "read_file": 'Read a source file by exact "path".',
    "search_code": 'Search for literal "query" across the project. Optional "path" prefix.',
    "find_references": 'Look for whole-word uses of the identifier "query" across packages.',
    "read_tests": 'Inspect tests. Supply an exact test "path" or search test files for "query".',
    "get_diff": 'Read the patch for another changed "path". Its IDs are context only.',
}
BLOCK = 12_000
MAX_FILE = 1_000_000


def repository_url(pr):
    """Use only the CI platform's own HTTPS Git endpoint and credential."""
    if pr.platform == "gitlab":
        host, name = "gitlab.com", os.environ.get("CI_PROJECT_PATH", "")
        user, token = "oauth2", pr.headers["PRIVATE-TOKEN"]
    elif pr.platform == "bitbucket":
        host, name = "bitbucket.org", os.environ.get("BITBUCKET_REPO_FULL_NAME", "")
        auth = pr.headers["Authorization"]
        if auth.startswith("Basic "):
            user, token = (
                "x-bitbucket-api-token-auth",
                base64.b64decode(auth[6:]).decode().split(":", 1)[1],
            )
        else:
            user, token = "x-token-auth", auth.removeprefix("Bearer ")
    else:
        host, name = "github.com", os.environ.get("GITHUB_REPOSITORY", "")
        user, token = (
            "x-access-token",
            pr.headers["Authorization"].removeprefix("Bearer "),
        )
    if len(name.split("/")) < 2 or any(p in ("", ".", "..") for p in name.split("/")):
        raise ReviewError("Missing or invalid CI repository name.")
    auth = base64.b64encode(f"{user}:{token}".encode()).decode()
    return f"https://{host}/{quote(name)}.git", "Authorization: Basic " + auth


def allowed(path):
    parts = path.lower().split("/")
    if any(
        p in ("", ".", "..", ".git", ".ssh", ".aws", ".gnupg", "node_modules", "vendor")
        or p.startswith(".env")
        for p in parts
    ):
        return False
    if "\\" in path or not path.isprintable():
        return False
    return not (
        parts[-1]
        in (".npmrc", ".netrc", ".pypirc", "id_rsa", "id_ed25519", "credentials")
        or parts[-1].endswith((".key", ".pem", ".p12", ".pfx", ".jks"))
    )


def is_test(path):
    return bool(
        re.search(r"(?i:(^|[./_-])(__tests__|tests?|specs?)([./_-]|$))|Tests?\.", path)
    )


class Context:
    def __init__(self, pr, head, patches, budget):
        self.pr, self.head, self.patches, self.budget = pr, head, patches, budget
        self.temp = None
        self.root = Path.cwd()
        self.index = None
        self.used = set()
        self.lookups = 0

    def close(self):
        if self.temp:
            self.temp.cleanup()

    def git(self, *args, authorization=None, grep=False, stdout=subprocess.PIPE):
        env = {
            "PATH": os.environ["PATH"],
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "https",
            "GIT_NO_REPLACE_OBJECTS": "1",
        }
        if authorization:
            env.update(
                GIT_CONFIG_COUNT="1",
                GIT_CONFIG_KEY_0="http.extraHeader",
                GIT_CONFIG_VALUE_0=authorization,
            )
        try:
            result = subprocess.run(
                [
                    "git",
                    "--no-pager",
                    "-c",
                    "http.followRedirects=false",
                    "-c",
                    "core.hooksPath=" + os.devnull,
                    *args,
                ],
                check=False,
                cwd=self.root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=subprocess.DEVNULL,
                timeout=self.budget.timeout(),
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ReviewError(
                "Repository lookup failed. Check Git availability and time budget."
            ) from None
        if result.returncode and not (grep and result.returncode == 1):
            raise ReviewError(
                "Cannot read the pinned Git commit. Verify Git read access or disable repository tools."
            )
        return result.stdout

    def load(self):
        if self.index is not None:
            return
        if self.pr:
            if not re.fullmatch(r"[a-fA-F0-9]{40,64}", self.head):
                raise ReviewError("Invalid head SHA.")
            url, authorization = repository_url(self.pr)
            self.temp = TemporaryDirectory()
            self.root = Path(self.temp.name)
            self.git("init", "--bare", "--template=")
            self.git(
                "fetch",
                "--depth=1",
                "--no-tags",
                "--no-recurse-submodules",
                url,
                self.head,
                authorization=authorization,
            )
        else:
            self.root = Path(
                os.fsdecode(self.git("rev-parse", "--show-toplevel")).rstrip("\n")
            )
            self.head = self.git("rev-parse", "--verify", "HEAD").decode().strip()
        self.index = {}
        for entry in self.git("ls-tree", "-rzl", "--full-tree", self.head).split(b"\0"):
            if not entry:
                continue
            meta, raw = entry.split(b"\t", 1)
            mode, _, oid, size = meta.split()
            path = raw.decode("utf-8", "surrogateescape")
            if (
                mode in (b"100644", b"100755")
                and allowed(path)
                and int(size) <= MAX_FILE
            ):
                self.index[path] = oid.decode()

    def search(self, tool, query, prefix):
        if not query.strip() or len(query) > 200 or not query.isprintable():
            return "Provide a short single-line query."
        flags = ["-w"] if tool == "find_references" else []
        hits = []
        # Pass each path as a literal. Restrict the search before reading file contents.
        paths = [
            p
            for p in self.index
            if p.startswith(prefix) and (tool != "read_tests" or is_test(p))
        ]
        for start in range(0, len(paths), 128):
            specs = [":(literal)" + p for p in paths[start : start + 128]]
            raw = self.git(
                "grep",
                "-I",
                "-n",
                "-z",
                "-m",
                "3",
                "--no-textconv",
                "-F",
                *flags,
                "-e",
                query,
                self.head,
                "--",
                *specs,
                grep=True,
            )
            for record in raw.split(b"\n"):
                if not record:
                    continue
                src, num, line = record.decode("utf-8", "replace").split("\0", 2)
                path = src.split(":", 1)[1]
                self.used.add(path)
                hits.append(f"{path}:{num}: {line[:350]}")
                if len(hits) >= 30:
                    return "\n".join(hits) + "\n[Result limit reached]"
        return "\n".join(hits) or "No matches in eligible files."

    def lookup(self, call):
        tool = call["tool"]
        path = call.get("path", "")
        query = call.get("query", "")
        offset = call.get("offset", 0)
        if (
            not isinstance(path, str)
            or not isinstance(query, str)
            or type(offset) is not int
            or offset < 0
        ):
            raise ReviewError("Invalid context request.")
        self.lookups += 1
        if tool == "get_diff":
            content = self.patches.get(path)
            if content is None:
                return "Changed paths: " + ", ".join(self.patches)[:BLOCK]
        else:
            self.load()
            if tool == "list_files":
                content = "\n".join(p for p in self.index if p.startswith(path))
            elif tool in ("search_code", "find_references") or (
                tool == "read_tests" and query
            ):
                return self.search(tool, query, path)
            elif tool in ("read_file", "read_tests"):
                if path not in self.index or (
                    tool == "read_tests" and not is_test(path)
                ):
                    return "Unavailable path."
                raw = self.git("cat-file", "blob", self.index[path])
                if b"\0" in raw:
                    return "Binary file skipped."
                content = raw.decode("utf-8", "replace")
                self.used.add(path)
            else:
                raise ReviewError("Unknown context tool.")
        end = offset + BLOCK
        return content[offset:end] + (
            f"\n[Continue with offset {end}]" if end < len(content) else ""
        )
