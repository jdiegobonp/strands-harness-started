"""main.py: the argument parser itself, run out-of-process so it exercises the
real script the way a user invokes it, without needing a model or AWS.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_main(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "main.py", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_help_exits_zero_and_documents_the_flags() -> None:
    result = _run_main("--help")
    assert result.returncode == 0
    for flag in ("--live", "--yes", "--bucket", "--verbose", "--trace"):
        assert flag in result.stdout


def test_unknown_flag_exits_nonzero() -> None:
    result = _run_main("--not-a-real-flag")
    assert result.returncode != 0
