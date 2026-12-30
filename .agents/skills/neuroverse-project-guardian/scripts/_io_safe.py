"""Shared stdlib helpers for atomic writes and bounded subprocess execution."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path


def atomic_write_text(target: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically write UTF-8 text to target using a same-directory temp file + os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".guardian-tmp-", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_cmd(
    args: list[str],
    cwd: Path,
    timeout: float = 15.0,
) -> subprocess.CompletedProcess[str]:
    """Run a subprocess safely with timeout and UTF-8 replacement decoding."""
    try:
        return subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(
            args=args,
            returncode=124,
            stdout="",
            stderr=f"Command timed out after {timeout}s",
        )
    except OSError as exc:
        return subprocess.CompletedProcess(
            args=args,
            returncode=127,
            stdout="",
            stderr=str(exc),
        )
