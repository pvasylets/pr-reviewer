"""Opt-in commands from the trusted branch, run against a disposable PR snapshot."""

import os
import re
import subprocess
import threading
import uuid
from tempfile import TemporaryFile

from pr_context import ReviewError

COMMAND_FILE = ".reviewer/commands.txt"
DEFAULT_IMAGE = "python:3.13-slim"
MAX_OUTPUT = 4000
READY = b"::review-command-started::\n"


def read_commands(context, base):
    if context.pr:
        source = context.pr.skill(COMMAND_FILE, base)
    else:
        context.load()
        if COMMAND_FILE not in context.index:
            raise ReviewError(
                f"Commit {COMMAND_FILE} at HEAD before running local commands."
            )
        source = context.git("show", f"{context.head}:{COMMAND_FILE}").decode()
    commands = [
        line.strip()
        for line in source.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not 1 <= len(commands) <= 8 or any(
        len(cmd) > 1024 or "\0" in cmd for cmd in commands
    ):
        raise ReviewError(
            f"Use 1–8 commands of up to 1024 characters in {COMMAND_FILE}."
        )
    return commands


def docker_args(name, image, command):
    # No host paths, inherited container variables, Docker socket or network.
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "-i",
        "--network=none",
        "--no-healthcheck",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--pids-limit=128",
        "--memory=1g",
        "--cpus=1",
        "--log-driver=none",
        "--tmpfs=/work:rw,exec,nosuid,nodev,size=512m,mode=1777",
        "--tmpfs=/tmp:rw,nosuid,nodev,size=128m,mode=1777",
        "--workdir=/work",
        "--env=HOME=/tmp",
        "--entrypoint=/bin/sh",
        image,
        "-c",
        'tar -xf - || exit 125\nprintf "::review-command-started::\\n"\nexec /bin/sh -c "$1" </dev/null',
        "review",
        command,
    ]


def execute(archive, image, command, timeout):
    name = "pr-review-" + uuid.uuid4().hex
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "PATH",
            "HOME",
            "DOCKER_HOST",
            "DOCKER_CERT_PATH",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CONFIG",
        )
    }
    archive.seek(0)
    try:
        process = subprocess.Popen(
            docker_args(name, image, command),
            stdin=archive,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
        )
    except OSError:
        raise ReviewError(
            "Command checks require Docker. Install it or disable run-commands."
        ) from None

    # Drain continuously without storing unbounded logs or Docker pull messages.
    output = bytearray()
    started = False

    def capture():
        nonlocal started
        with process.stdout as stream:
            for chunk in iter(lambda: stream.read(8192), b""):
                output.extend(chunk)
                if not started and READY in output:
                    started = True
                    del output[: output.index(READY) + len(READY)]
                del output[:-MAX_OUTPUT]

    reader = threading.Thread(target=capture, daemon=True)
    reader.start()
    try:
        code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        try:
            subprocess.run(
                ["docker", "rm", "-f", name],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            raise ReviewError(
                "Could not confirm Docker cleanup after timeout."
            ) from None
        code = None
    finally:
        reader.join()
    if not started:
        raise ReviewError(
            "Docker could not start the check. Verify the daemon, image, tar and timeout."
        )
    return {
        "command": command,
        "exit_code": code,
        "output_tail": output.decode("utf-8", "replace"),
    }


def run_commands(context, base, image, timeout):
    if not re.fullmatch(r"[a-z0-9][A-Za-z0-9._:/@-]{0,255}", image):
        raise ReviewError("Invalid command image.")
    commands = read_commands(context, base)
    context.load()
    with TemporaryFile() as archive:
        context.git("archive", "--format=tar", context.head, stdout=archive)
        if archive.tell() > 256 * 1024 * 1024:
            raise ReviewError("Command snapshot exceeds 256 MiB.")
        results = []
        for command in commands:
            remaining = context.budget.timeout(timeout)
            results.append(execute(archive, image, command, remaining))
            context.budget.timeout()
        return results
