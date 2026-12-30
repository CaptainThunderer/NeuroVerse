#!/usr/bin/env python3
"""Validate, query, list, and append records in .neuroverse/decisions.jsonl."""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _io_safe import atomic_write_text  # noqa: E402

VALID_STATUSES = {"accepted", "rejected", "deferred", "superseded"}
REQUIRED_FIELDS = ("id", "topic", "status", "rationale", "evidence", "date", "reconsider_when")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def _ledger_path(repo: Path, custom: str | None) -> Path:
    if custom:
        return Path(custom).resolve()
    return repo.resolve() / ".neuroverse" / "decisions.jsonl"


def _is_valid_date(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    if value == "unknown":
        return True
    try:
        datetime.date.fromisoformat(value)
        return True
    except ValueError:
        return False


def validate_record(rec: Any, lineno: int) -> list[str]:
    errors: list[str] = []
    if not isinstance(rec, dict):
        return [f"line {lineno}: entry must be a JSON object"]
    for field in REQUIRED_FIELDS:
        if field not in rec:
            errors.append(f"line {lineno}: missing required field '{field}'")

    rec_id = rec.get("id")
    if "id" in rec and (not isinstance(rec_id, str) or not ID_RE.fullmatch(rec_id)):
        errors.append(f"line {lineno}: invalid decision id {rec_id!r}")

    for text_field in ("topic", "rationale"):
        if text_field in rec and (not isinstance(rec[text_field], str) or not rec[text_field].strip()):
            errors.append(f"line {lineno}: '{text_field}' must be a non-empty string")

    if "status" in rec and rec["status"] not in VALID_STATUSES:
        errors.append(
            f"line {lineno}: invalid status {rec['status']!r} (expected {sorted(VALID_STATUSES)})"
        )

    if "date" in rec and not _is_valid_date(rec["date"]):
        errors.append(f"line {lineno}: 'date' must be ISO YYYY-MM-DD or 'unknown', got {rec['date']!r}")

    if "commit" in rec and rec["commit"] not in (None, "unknown"):
        if not isinstance(rec["commit"], str) or not HEX_SHA_RE.fullmatch(rec["commit"]):
            errors.append(f"line {lineno}: 'commit' must be a 7-40 char hex SHA or 'unknown'")

    for list_field in ("evidence", "reconsider_when"):
        if list_field in rec:
            val = rec[list_field]
            if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                errors.append(f"line {lineno}: '{list_field}' must be a list of non-empty strings")

    if "tags" in rec:
        tags = rec["tags"]
        if not isinstance(tags, list) or not all(isinstance(x, str) and x.strip() for x in tags):
            errors.append(f"line {lineno}: 'tags' must be a list of non-empty strings")

    if isinstance(rec_id, str):
        if rec.get("supersedes") == rec_id:
            errors.append(f"line {lineno}: decision '{rec_id}' cannot supersede itself")
        if rec.get("superseded_by") == rec_id:
            errors.append(f"line {lineno}: decision '{rec_id}' cannot be superseded_by itself")

    if rec.get("status") == "superseded" and (
        not isinstance(rec.get("superseded_by"), str) or not rec["superseded_by"].strip()
    ):
        errors.append(f"line {lineno}: status 'superseded' requires non-empty 'superseded_by'")
    elif rec.get("status") != "superseded" and rec.get("superseded_by"):
        errors.append(
            f"line {lineno}: 'superseded_by' is only valid when status is 'superseded' "
            f"(got {rec.get('status')!r})"
        )
    return errors


def _detect_cycles(graph: dict[str, list[str]], label: str) -> list[str]:
    """Detect directed cycles in supersession links."""
    errors: list[str] = []
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done

    def dfs(node: str, trail: list[str]) -> None:
        state[node] = 1
        for nxt in graph.get(node, []):
            if state.get(nxt, 0) == 1:
                cycle = " -> ".join([*trail, nxt])
                errors.append(f"cycle detected in '{label}' chain: {cycle}")
            elif state.get(nxt, 0) == 0 and nxt in graph:
                dfs(nxt, [*trail, nxt])
        state[node] = 2

    for start in sorted(graph):
        if state.get(start, 0) == 0:
            dfs(start, [start])
    return errors


def _build_superseded_map(records: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Map prior decision id -> newer decision id(s) declaring `supersedes`."""
    mapping: dict[str, list[str]] = {}
    for rec in records:
        prior = rec.get("supersedes")
        if isinstance(prior, str) and prior:
            mapping.setdefault(prior, []).append(str(rec["id"]))
        if rec.get("status") == "superseded" and isinstance(rec.get("superseded_by"), str):
            newer = rec["superseded_by"]
            cur = str(rec["id"])
            if newer not in mapping.get(cur, []):
                mapping.setdefault(cur, []).append(newer)
    return mapping


def load_ledger(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    if not path.is_file():
        return [], [f"ledger not found: {path}"]
    try:
        content = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return [], [f"unable to read ledger {path}: {exc}"]

    records: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_ids: dict[str, int] = {}
    for lineno, line in enumerate(content.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"line {lineno}: invalid JSON: {exc}")
            continue
        rec_errors = validate_record(rec, lineno)
        if rec_errors:
            errors.extend(rec_errors)
            continue
        rec_id = str(rec["id"])
        if rec_id in seen_ids:
            errors.append(
                f"line {lineno}: duplicate decision id '{rec_id}' (first seen on line {seen_ids[rec_id]})"
            )
            continue
        seen_ids[rec_id] = lineno
        records.append(rec)

    # Cross-record reference integrity and cycle checks (append-only chain validation).
    supersedes_graph: dict[str, list[str]] = {}
    superseded_by_graph: dict[str, list[str]] = {}
    for rec in records:
        rec_id = str(rec["id"])
        supersedes = rec.get("supersedes")
        if isinstance(supersedes, str) and supersedes:
            if supersedes not in seen_ids:
                errors.append(
                    f"decision '{rec_id}': 'supersedes' references unknown id '{supersedes}'"
                )
            else:
                supersedes_graph.setdefault(rec_id, []).append(supersedes)
        superseded_by = rec.get("superseded_by")
        if isinstance(superseded_by, str) and superseded_by:
            if superseded_by not in seen_ids:
                errors.append(
                    f"decision '{rec_id}': 'superseded_by' references unknown id '{superseded_by}'"
                )
            else:
                superseded_by_graph.setdefault(rec_id, []).append(superseded_by)

    errors.extend(_detect_cycles(supersedes_graph, "supersedes"))
    errors.extend(_detect_cycles(superseded_by_graph, "superseded_by"))

    return records, errors


def query_records(
    records: list[dict[str, Any]],
    term: str | None = None,
    status: str | None = None,
    tag: str | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    term_low = term.lower() if term else None
    tag_low = tag.lower() if tag else None
    for rec in records:
        if status and rec.get("status") != status:
            continue
        if tag_low:
            rec_tags = [str(t).lower() for t in rec.get("tags", [])]
            if tag_low not in rec_tags:
                continue
        if term_low:
            haystack = " ".join(
                [
                    str(rec.get("id", "")),
                    str(rec.get("topic", "")),
                    str(rec.get("rationale", "")),
                    " ".join(str(t) for t in rec.get("tags", [])),
                ]
            ).lower()
            if term_low not in haystack:
                continue
        results.append(rec)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("validate", "list"):
        p = sub.add_parser(name)
        p.add_argument("--repo", default=".")
        p.add_argument("--file", default=None, help="Override ledger file path")
        p.add_argument("--json", action="store_true")

    pq = sub.add_parser("query")
    pq.add_argument("--repo", default=".")
    pq.add_argument("--file", default=None)
    pq.add_argument("--term", default=None)
    pq.add_argument("--status", choices=sorted(VALID_STATUSES), default=None)
    pq.add_argument("--tag", default=None)
    pq.add_argument("--json", action="store_true")

    pa = sub.add_parser("add", help="Preview (default) or append (--apply) a decision record")
    pa.add_argument("--repo", default=".")
    pa.add_argument("--file", default=None)
    pa.add_argument("--id", required=True)
    pa.add_argument("--topic", required=True)
    pa.add_argument("--status", choices=sorted(VALID_STATUSES), required=True)
    pa.add_argument("--rationale", required=True)
    pa.add_argument("--evidence", action="append", default=[])
    pa.add_argument("--date", default="unknown")
    pa.add_argument("--commit", default=None)
    pa.add_argument("--reconsider-when", action="append", default=[])
    pa.add_argument("--supersedes", default=None)
    pa.add_argument("--superseded-by", default=None)
    pa.add_argument("--tag", action="append", default=[])
    pa.add_argument("--apply", action="store_true", help="Write the record to disk")

    args = parser.parse_args(argv)
    path = _ledger_path(Path(args.repo), args.file)

    if args.command == "validate":
        records, errors = load_ledger(path)
        payload = {"file": str(path), "count": len(records), "errors": errors, "ok": not errors}
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"Ledger: {path} ({len(records)} record(s))")
            for err in errors:
                print(f"ERROR: {err}")
            print(f"Status: {'OK' if not errors else 'ERRORS'}")
        return 0 if not errors else 1

    if args.command in ("list", "query"):
        records, errors = load_ledger(path)
        if errors and not records:
            print(json.dumps({"errors": errors}) if args.json else f"ERROR: {'; '.join(errors)}")
            return 1
        superseded_map = _build_superseded_map(records)
        matches = (
            records
            if args.command == "list"
            else query_records(records, term=args.term, status=args.status, tag=args.tag)
        )
        if args.json:
            print(
                json.dumps(
                    {"matches": matches, "superseded_map": superseded_map, "warnings": errors},
                    indent=2,
                )
            )
        else:
            if not matches:
                print("No matching decisions found.")
            for rec in matches:
                rid = str(rec["id"])
                sup = superseded_map.get(rid)
                marker = f" [superseded-by: {', '.join(sup)}]" if sup else ""
                print(f"[{rid}] ({rec['status']}) {rec['topic']}{marker}")
                print(f"  Rationale: {rec['rationale']}")
                print(f"  Reconsider when: {', '.join(rec['reconsider_when']) or 'unspecified'}")
        return 0 if not errors else 1

    if args.command == "add":
        record: dict[str, Any] = {
            "id": args.id,
            "topic": args.topic,
            "status": args.status,
            "rationale": args.rationale,
            "evidence": args.evidence,
            "date": args.date,
            "reconsider_when": args.reconsider_when,
        }
        if args.commit:
            record["commit"] = args.commit
        if args.supersedes:
            record["supersedes"] = args.supersedes
        if args.superseded_by:
            record["superseded_by"] = args.superseded_by
        if args.tag:
            record["tags"] = args.tag

        errs = validate_record(record, 1)
        existing_ids: set[str] = set()
        if path.is_file():
            existing, load_errs = load_ledger(path)
            errs.extend(load_errs)
            existing_ids = {str(r["id"]) for r in existing}
            if args.id in existing_ids:
                errs.append(f"duplicate decision id '{args.id}'")
        if args.supersedes and args.supersedes not in existing_ids:
            errs.append(f"'supersedes' references unknown id '{args.supersedes}'")
        if args.superseded_by and args.superseded_by not in existing_ids:
            errs.append(f"'superseded_by' references unknown id '{args.superseded_by}'")
        if errs:
            for err in errs:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1

        line = json.dumps(record, ensure_ascii=False)
        if not args.apply:
            print(f"DRY RUN (pass --apply to append to {path}):")
            print(line)
            return 0
        existing_text = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
        if existing_text and not existing_text.endswith("\n"):
            existing_text += "\n"
        atomic_write_text(path, existing_text + line + "\n")
        print(f"Appended {args.id} to {path}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
