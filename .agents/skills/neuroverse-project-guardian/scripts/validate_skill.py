#!/usr/bin/env python3
"""Validate a skill package against the Agent Skills open specification (agentskills.io)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _yaml_lite import parse_yaml_lite  # noqa: E402

ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
FENCE_RE = re.compile(r"```.*?```", re.DOTALL)


def _split_frontmatter(text: str) -> tuple[str | None, str]:
    normalized = text.replace("\r\n", "\n")
    if not normalized.startswith("---\n"):
        return None, normalized
    end = normalized.find("\n---\n", 4)
    if end == -1:
        return None, normalized
    return normalized[4:end], normalized[end + 5 :]


def validate_skill_dir(skill_dir: Path) -> dict[str, Any]:
    skill_dir = skill_dir.resolve()
    errors: list[str] = []
    warnings: list[str] = []

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return {
            "skill_dir": str(skill_dir),
            "errors": ["Missing required SKILL.md"],
            "warnings": [],
            "ok": False,
        }
    try:
        skill_md.resolve().relative_to(skill_dir)
    except ValueError:
        return {
            "skill_dir": str(skill_dir),
            "errors": ["SKILL.md escapes skill directory via symlink"],
            "warnings": [],
            "ok": False,
        }

    raw_bytes = skill_md.read_bytes()
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        warnings.append("SKILL.md contains a UTF-8 BOM (prefer UTF-8 without BOM)")
    raw = raw_bytes.decode("utf-8-sig")

    fm_text, body = _split_frontmatter(raw)
    if fm_text is None:
        errors.append("SKILL.md must begin with valid '---' YAML frontmatter delimiters")
        return {"skill_dir": str(skill_dir), "errors": errors, "warnings": warnings, "ok": False}

    try:
        fm = parse_yaml_lite(fm_text)
    except ValueError as exc:
        errors.append(f"Invalid YAML frontmatter: {exc}")
        return {"skill_dir": str(skill_dir), "errors": errors, "warnings": warnings, "ok": False}

    if not isinstance(fm, dict):
        errors.append("Frontmatter must be a mapping")
        return {"skill_dir": str(skill_dir), "errors": errors, "warnings": warnings, "ok": False}

    unknown_keys = sorted(set(fm.keys()) - ALLOWED_FRONTMATTER_KEYS)
    if unknown_keys:
        errors.append(f"Non-standard frontmatter keys: {', '.join(unknown_keys)}")

    name = fm.get("name")
    if not isinstance(name, str) or not name:
        errors.append("Frontmatter 'name' is required and must be a non-empty string")
    else:
        if len(name) > 64:
            errors.append(f"Frontmatter 'name' exceeds 64 chars ({len(name)})")
        if not NAME_RE.fullmatch(name):
            errors.append(
                f"Frontmatter 'name' must be lowercase alphanumeric + single hyphens: {name!r}"
            )
        if name != skill_dir.name:
            errors.append(
                f"Frontmatter 'name' ({name!r}) must match directory name ({skill_dir.name!r})"
            )

    desc = fm.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append("Frontmatter 'description' is required and must be non-empty")
    elif len(desc) > 1024:
        errors.append(f"Frontmatter 'description' exceeds 1024 chars ({len(desc)})")

    compat = fm.get("compatibility")
    if compat is not None and (not isinstance(compat, str) or len(compat) > 500):
        errors.append("Frontmatter 'compatibility' must be a string <= 500 chars")

    metadata = fm.get("metadata")
    if metadata is not None:
        if not isinstance(metadata, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in metadata.items()
        ):
            errors.append("Frontmatter 'metadata' must be a string-to-string mapping")

    body_lines = body.splitlines()
    if len(body_lines) > 500:
        warnings.append(
            f"SKILL.md body is {len(body_lines)} lines (recommended < 500 for progressive disclosure)"
        )

    # Validate relative Markdown links in SKILL.md and references/*.md (skipping fenced code).
    md_files = [skill_md]
    refs_dir = skill_dir / "references"
    if refs_dir.is_dir():
        md_files.extend(sorted(refs_dir.glob("*.md")))

    for md_file in md_files:
        text = FENCE_RE.sub("", md_file.read_text(encoding="utf-8-sig"))
        for match in LINK_RE.finditer(text):
            target = match.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_path = target.split("#", 1)[0]
            if not target_path:
                continue
            resolved = (md_file.parent / target_path).resolve()
            try:
                resolved.relative_to(skill_dir)
            except ValueError:
                errors.append(
                    f"{md_file.relative_to(skill_dir)}: link escapes skill directory: {target}"
                )
                continue
            if not resolved.exists():
                errors.append(f"{md_file.relative_to(skill_dir)}: broken relative link: {target}")

    # Validate bundled YAML templates and JSONL example assets.
    assets_checked = 0
    assets_dir = skill_dir / "assets"
    if assets_dir.is_dir():
        for tpl in sorted(assets_dir.glob("*.yaml.template")):
            assets_checked += 1
            try:
                parsed = parse_yaml_lite(tpl.read_text(encoding="utf-8-sig"))
                if not isinstance(parsed, dict):
                    errors.append(f"assets/{tpl.name}: template root must be a mapping")
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                errors.append(f"assets/{tpl.name}: invalid YAML template: {exc}")
        for ex in sorted(assets_dir.glob("*.jsonl.example")):
            assets_checked += 1
            for lineno, line in enumerate(ex.read_text(encoding="utf-8-sig").splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    if not isinstance(obj, dict):
                        errors.append(f"assets/{ex.name}:{lineno}: entry must be a JSON object")
                except json.JSONDecodeError as exc:
                    errors.append(f"assets/{ex.name}:{lineno}: invalid JSON: {exc}")

    return {
        "skill_dir": str(skill_dir),
        "name": name,
        "body_lines": len(body_lines),
        "markdown_files_checked": len(md_files),
        "assets_checked": assets_checked,
        "warnings": warnings,
        "errors": errors,
        "ok": len(errors) == 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skill-dir",
        default=str(SCRIPT_DIR.parent),
        help="Path to skill directory (default: parent of scripts/)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    result = validate_skill_dir(Path(args.skill_dir))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Skill: {result['skill_dir']}")
        print(f"Name: {result.get('name')} | Body lines: {result.get('body_lines')}")
        print(
            f"Markdown files checked: {result.get('markdown_files_checked')} | "
            f"Assets checked: {result.get('assets_checked')}"
        )
        for warn in result["warnings"]:
            print(f"WARN: {warn}")
        for err in result["errors"]:
            print(f"ERROR: {err}")
        print(f"Status: {'OK' if result['ok'] else 'ERRORS'}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
