#!/usr/bin/env python3
"""Install or verify copies of the canonical Project Guardian skill for agent-specific paths."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _io_safe import atomic_write_text  # noqa: E402

CANONICAL_SKILL_DIR = SCRIPT_DIR.parent
MANIFEST_NAME = ".guardian-adapter-manifest.json"

AGENT_TARGETS: dict[str, str] = {
    "canonical": ".agents/skills/neuroverse-project-guardian",
    "antigravity": ".agents/skills/neuroverse-project-guardian",
    "codex": ".agents/skills/neuroverse-project-guardian",
    "claude": ".claude/skills/neuroverse-project-guardian",
    "copilot": ".github/skills/neuroverse-project-guardian",
    "cursor": ".cursor/skills/neuroverse-project-guardian",
    "gemini": ".gemini/skills/neuroverse-project-guardian",
}

EXCLUDE_DIRS = {"tests", "evals", "__pycache__"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_link_or_junction(path: Path) -> bool:
    """Detect POSIX/Windows symlinks and Windows junctions/reparse points."""
    try:
        if path.is_symlink():
            return True
        if hasattr(path, "is_junction") and path.is_junction():
            return True
        st = os.lstat(path)
        file_attrs = getattr(st, "st_file_attributes", 0)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return bool(file_attrs & reparse_flag)
    except OSError:
        return False


def _has_link_in_subpath(root: Path, candidate: Path) -> bool:
    """Return True if candidate or any intermediate parent below root is a link/junction."""
    cur = candidate
    while cur != root and cur != cur.parent:
        if _is_link_or_junction(cur):
            return True
        cur = cur.parent
    return False


def collect_canonical_files(source_dir: Path) -> dict[str, str]:
    source_dir = source_dir.resolve()
    files: dict[str, str] = {}
    for path in sorted(source_dir.rglob("*")):
        rel = path.relative_to(source_dir)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if _is_link_or_junction(path):
            raise ValueError(f"Refusing symlink/reparse point in canonical source: {rel.as_posix()}")
        if not path.is_file():
            continue
        if path.name == MANIFEST_NAME or path.suffix in EXCLUDE_SUFFIXES:
            continue
        path.resolve().relative_to(source_dir)
        files[rel.as_posix()] = _sha256(path)
    return files


def resolve_target(repo: Path, agent: str | None, target_dir: str | None) -> Path:
    if target_dir:
        return Path(os.path.abspath(target_dir))
    if not agent or agent not in AGENT_TARGETS:
        raise ValueError(f"Specify --agent from {sorted(AGENT_TARGETS)} or --target-dir")
    return Path(os.path.abspath(repo / AGENT_TARGETS[agent]))


def _is_unsafe_target(source_dir: Path, dest_dir: Path) -> str | None:
    if _is_link_or_junction(dest_dir):
        return "Refusing to install into a symlink or junction target directory"
    if dest_dir == Path(dest_dir.anchor):
        return "Refusing to target filesystem root"
    if dest_dir == Path.home().resolve():
        return "Refusing to target user home directory"
    if dest_dir.exists() and not dest_dir.is_dir():
        return "Target path exists and is not a directory"
    try:
        dest_dir.relative_to(source_dir)
        if dest_dir != source_dir:
            return "Refusing to install adapter inside canonical source directory"
    except ValueError:
        pass
    return None


def verify_target(source_dir: Path, dest_dir: Path) -> dict[str, Any]:
    source_dir = source_dir.resolve()
    dest_dir = dest_dir.resolve()
    expected = collect_canonical_files(source_dir)
    if not dest_dir.is_dir():
        return {"target": str(dest_dir), "ok": False, "reason": "target directory does not exist"}
    missing: list[str] = []
    mismatched: list[str] = []
    for rel, expected_hash in expected.items():
        candidate = dest_dir / rel
        if not candidate.is_file():
            missing.append(rel)
        elif _sha256(candidate) != expected_hash:
            mismatched.append(rel)
    actual_rel = set()
    for path in sorted(dest_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(dest_dir)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if path.name == MANIFEST_NAME or path.suffix in EXCLUDE_SUFFIXES:
            continue
        actual_rel.add(rel.as_posix())
    extra = sorted(actual_rel - set(expected.keys()))
    manifest_present = (dest_dir / MANIFEST_NAME).is_file()
    return {
        "target": str(dest_dir),
        "file_count": len(expected),
        "manifest_present": manifest_present,
        "missing": missing,
        "mismatched": mismatched,
        "extra": extra,
        "ok": not missing and not mismatched and not extra,
    }


def _load_manifest_files(dest_dir: Path) -> set[str] | None:
    manifest_path = dest_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        return None
    return set(files.keys())


def install_adapter(
    source_dir: Path,
    dest_dir: Path,
    apply: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    raw_dest = Path(os.path.abspath(dest_dir))
    source_dir = source_dir.resolve()
    if _is_link_or_junction(raw_dest):
        return {
            "source": str(source_dir),
            "target": str(raw_dest),
            "action": "blocked",
            "ok": False,
            "note": "Refusing to install into a symlink or junction target directory",
        }
    dest_dir = raw_dest.resolve()
    if source_dir == dest_dir:
        return {
            "source": str(source_dir),
            "target": str(dest_dir),
            "action": "noop-canonical",
            "ok": True,
            "note": "Target is already the canonical skill directory; no copy needed.",
        }

    unsafe = _is_unsafe_target(source_dir, dest_dir)
    if unsafe:
        return {"source": str(source_dir), "target": str(dest_dir), "action": "blocked", "ok": False, "note": unsafe}

    try:
        files = collect_canonical_files(source_dir)
    except ValueError as exc:
        return {"source": str(source_dir), "target": str(dest_dir), "action": "blocked", "ok": False, "note": str(exc)}

    dest_non_empty = dest_dir.exists() and any(dest_dir.iterdir())
    if dest_non_empty:
        managed = _load_manifest_files(dest_dir)
        if managed is not None:
            ver = verify_target(source_dir, dest_dir)
            if ver["ok"] and not ver["extra"]:
                return {
                    "source": str(source_dir),
                    "target": str(dest_dir),
                    "action": "up-to-date",
                    "file_count": len(files),
                    "ok": True,
                    "note": "Installed adapter copy already matches canonical skill.",
                }
        if not force:
            return {
                "source": str(source_dir),
                "target": str(dest_dir),
                "action": "blocked",
                "ok": False,
                "note": "Destination is non-empty; pass --force only for a managed adapter copy.",
            }
        if managed is None:
            return {
                "source": str(source_dir),
                "target": str(dest_dir),
                "action": "blocked",
                "ok": False,
                "note": (
                    f"Destination contains unmanaged files (missing {MANIFEST_NAME}); "
                    "refusing to overwrite unrelated files."
                ),
            }

    if not apply:
        return {
            "source": str(source_dir),
            "target": str(dest_dir),
            "action": "dry-run",
            "file_count": len(files),
            "files": sorted(files.keys()),
            "ok": True,
        }

    if dest_non_empty and force:
        # Remove only files previously recorded by this installer, preserving unrelated files.
        managed = _load_manifest_files(dest_dir) or set()
        for rel in managed - set(files.keys()):
            if rel.startswith("/") or ".." in Path(rel).parts:
                continue
            raw_old = dest_dir / rel
            if _has_link_in_subpath(dest_dir, raw_old):
                continue
            old_path = raw_old.resolve()
            try:
                old_path.relative_to(dest_dir)
            except ValueError:
                continue
            if old_path.is_file():
                old_path.unlink()

    # Pre-check every destination path against symlinks/junctions before writing anything.
    for rel in files:
        dst = dest_dir / rel
        if _has_link_in_subpath(dest_dir, dst):
            return {
                "source": str(source_dir),
                "target": str(dest_dir),
                "action": "blocked",
                "ok": False,
                "note": f"Refusing to overwrite symlink/junction inside target: {rel}",
            }

    dest_dir.mkdir(parents=True, exist_ok=True)
    for rel in files:
        dst = dest_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.resolve().relative_to(dest_dir)
        shutil.copy2(source_dir / rel, dst)

    manifest = {
        "canonical_source": source_dir.as_posix(),
        "files": files,
    }
    (dest_dir / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {
        "source": str(source_dir),
        "target": str(dest_dir),
        "action": "installed",
        "file_count": len(files),
        "manifest": str(dest_dir / MANIFEST_NAME),
        "ok": True,
    }


def _print_text(result: dict[str, Any]) -> None:
    if "action" in result:
        print(f"Action: {result['action']}")
        print(f"Target: {result['target']}")
        if "file_count" in result:
            print(f"Files: {result['file_count']}")
        if result.get("note"):
            print(f"Note: {result['note']}")
        print(f"Status: {'OK' if result.get('ok') else 'BLOCKED'}")
    else:
        print(f"Target: {result.get('target')}")
        if result.get("reason"):
            print(f"Reason: {result['reason']}")
        else:
            print(
                f"Files: {result.get('file_count')} | "
                f"missing={len(result.get('missing', []))} | "
                f"mismatched={len(result.get('mismatched', []))} | "
                f"extra={len(result.get('extra', []))}"
            )
        print(f"Status: {'OK' if result.get('ok') else 'DRIFT'}")


def init_agents_md(source_dir: Path, repo: Path, apply: bool = False) -> dict[str, Any]:
    """Preview (default) or safely create AGENTS.md without overwriting existing content."""
    tpl = source_dir.resolve() / "assets" / "AGENTS.md.template"
    target = Path(os.path.abspath(repo / "AGENTS.md"))
    if not tpl.is_file():
        return {"ok": False, "action": "blocked", "target": str(target), "note": "AGENTS.md.template missing"}
    if _is_link_or_junction(target):
        return {"ok": False, "action": "blocked", "target": str(target), "note": "Refusing symlink/junction AGENTS.md"}
    if target.exists():
        return {
            "ok": False,
            "action": "blocked",
            "target": str(target),
            "note": "AGENTS.md already exists; refusing to overwrite user-maintained instructions.",
        }
    content = tpl.read_text(encoding="utf-8")
    if not apply:
        return {"ok": True, "action": "dry-run", "target": str(target), "size_bytes": len(content.encode("utf-8"))}
    atomic_write_text(target, content)
    return {"ok": True, "action": "created", "target": str(target), "size_bytes": len(content.encode("utf-8"))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Repository root for named agent target")
    parser.add_argument("--agent", choices=sorted(AGENT_TARGETS), default=None)
    parser.add_argument("--target-dir", default=None, help="Explicit destination skill directory")
    parser.add_argument("--source-dir", default=str(CANONICAL_SKILL_DIR))
    parser.add_argument("--apply", action="store_true", help="Actually copy/create files")
    parser.add_argument("--force", action="store_true", help="Update existing managed adapter copy")
    parser.add_argument("--verify", action="store_true", help="Verify copy matches canonical skill")
    parser.add_argument("--init-agents-md", action="store_true", help="Preview or create optional AGENTS.md bootstrap")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    source_dir = Path(args.source_dir).resolve()
    if args.init_agents_md:
        result = init_agents_md(source_dir, Path(args.repo), apply=args.apply)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            _print_text(result)
        return 0 if result.get("ok") else 1

    try:
        dest_dir = resolve_target(Path(args.repo), args.agent, args.target_dir)
    except ValueError as exc:
        err = {"ok": False, "error": str(exc)}
        print(json.dumps(err) if args.json else f"ERROR: {exc}")
        return 1

    result = (
        verify_target(source_dir, dest_dir)
        if args.verify
        else install_adapter(source_dir, dest_dir, apply=args.apply, force=args.force)
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_text(result)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
