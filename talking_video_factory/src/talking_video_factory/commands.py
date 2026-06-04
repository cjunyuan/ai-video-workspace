from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from typing import Sequence


def format_cmd(cmd: Sequence[str]) -> str:
    """Return a shell-readable command preview without using a shell to run it."""
    parts = [str(part) for part in cmd]
    if os.name == "nt":
        return subprocess.list2cmdline(parts)
    return shlex.join(parts)


def conda_cmd() -> str:
    return shutil.which("conda") or shutil.which("conda.bat") or "conda"


def python_cmd(python: str, conda_env: str) -> list[str]:
    if python:
        return [python]
    return [conda_cmd(), "run", "--no-capture-output", "-n", conda_env, "python"]
