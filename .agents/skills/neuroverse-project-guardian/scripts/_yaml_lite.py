"""Minimal dependency-free YAML subset parser for Project Guardian schemas.

Supports UTF-8 files (BOM stripped on input) with:
- Blank lines and `#` full-line or simple trailing comments
- Top-level and nested `key: value` mappings (2+ space indentation)
- Block lists (`- value` or `- key: value`)
- Scalars: quoted strings, JSON inline arrays/objects, booleans, ints, floats, null

Raises ValueError loudly on unsupported constructs (anchors, tabs, duplicate
mapping keys, malformed key syntax, complex block scalars).
"""

from __future__ import annotations

import json
import re
from typing import Any

_UNSUPPORTED_PREFIXES = ("&", "*", "!", "|", ">")
_MAPPING_KEY_RE = re.compile(r'^(?:"((?:\\.|[^"\\])*)"|\'((?:\'\'|[^\'])*)\'|([^\s:#]+)):(?:\s+(.*)|$)')


def _strip_comment(line: str) -> str:
    """Strip unquoted `#` comments while preserving `#` inside quotes."""
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    return line.rstrip()


def _parse_scalar(raw: str) -> Any:
    value = raw.strip()
    if value == "":
        return None
    if value[0] in _UNSUPPORTED_PREFIXES:
        raise ValueError(f"Unsupported YAML construct starting with {value[0]!r}: {value}")
    if value[0] in ("[", "{"):
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid inline JSON/YAML collection {value!r}: {exc}") from exc
    if value.startswith('"'):
        if not value.endswith('"') or len(value) < 2:
            raise ValueError(f"Unterminated double-quoted string: {value!r}")
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid double-quoted string {value!r}: {exc}") from exc
    if value.startswith("'"):
        if not value.endswith("'") or len(value) < 2:
            raise ValueError(f"Unterminated single-quoted string: {value!r}")
        return value[1:-1].replace("''", "'")
    lower = value.lower()
    if lower in ("null", "~"):
        return None
    if lower == "true":
        return True
    if lower == "false":
        return False
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if re.fullmatch(r"-?\d+\.\d+", value):
        return float(value)
    return value


def _split_mapping_line(text: str) -> tuple[str, str] | None:
    match = _MAPPING_KEY_RE.match(text)
    if not match:
        return None
    dq_key, sq_key, bare_key, rest = match.groups()
    if dq_key is not None:
        key = json.loads(f'"{dq_key}"')
    elif sq_key is not None:
        key = sq_key.replace("''", "'")
    else:
        key = bare_key.strip()
    return key, (rest or "")


def _tokenize(text: str) -> list[tuple[int, int, str]]:
    tokens: list[tuple[int, int, str]] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        leading = raw_line[: len(raw_line) - len(raw_line.lstrip())]
        if "\t" in leading:
            raise ValueError(f"Line {lineno}: tabs are not allowed for indentation")
        cleaned = _strip_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((lineno, indent, cleaned.lstrip(" ")))
    return tokens


def _parse_block(tokens: list[tuple[int, int, str]], index: int, indent: int) -> tuple[Any, int]:
    if index >= len(tokens):
        return None, index
    _, cur_indent, cur_text = tokens[index]
    if cur_indent < indent:
        return None, index
    if cur_text.startswith("- ") or cur_text == "-":
        return _parse_list(tokens, index, cur_indent)
    return _parse_mapping(tokens, index, cur_indent)


def _parse_list(
    tokens: list[tuple[int, int, str]], index: int, indent: int
) -> tuple[list[Any], int]:
    items: list[Any] = []
    while index < len(tokens):
        lineno, cur_indent, cur_text = tokens[index]
        if cur_indent < indent:
            break
        if cur_indent > indent:
            raise ValueError(f"Line {lineno}: unexpected indentation in list near {cur_text!r}")
        if not (cur_text.startswith("- ") or cur_text == "-"):
            break
        rest = cur_text[1:].strip()
        index += 1
        if not rest:
            if index < len(tokens) and tokens[index][1] > indent:
                nested, index = _parse_block(tokens, index, tokens[index][1])
                items.append(nested)
            else:
                items.append(None)
            continue
        kv = _split_mapping_line(rest) if not rest.startswith(('"', "'", "[", "{")) else None
        if kv is not None:
            key, val = kv
            entry: dict[str, Any] = {}
            if val.strip():
                entry[key] = _parse_scalar(val)
            elif index < len(tokens) and tokens[index][1] > indent:
                nested, index = _parse_block(tokens, index, tokens[index][1])
                entry[key] = nested
            else:
                entry[key] = None
            if index < len(tokens) and tokens[index][1] > indent:
                extra, index = _parse_mapping(tokens, index, tokens[index][1])
                dup = set(entry) & set(extra)
                if dup:
                    raise ValueError(f"Line {lineno}: duplicate mapping key(s): {sorted(dup)}")
                entry.update(extra)
            items.append(entry)
            continue
        items.append(_parse_scalar(rest))
    return items, index


def _parse_mapping(
    tokens: list[tuple[int, int, str]], index: int, indent: int
) -> tuple[dict[str, Any], int]:
    mapping: dict[str, Any] = {}
    while index < len(tokens):
        lineno, cur_indent, cur_text = tokens[index]
        if cur_indent < indent:
            break
        if cur_indent > indent:
            raise ValueError(f"Line {lineno}: unexpected indentation in mapping near {cur_text!r}")
        if cur_text.startswith("- ") or cur_text == "-":
            break
        kv = _split_mapping_line(cur_text)
        if kv is None:
            raise ValueError(f"Line {lineno}: expected 'key: value' mapping entry, got {cur_text!r}")
        clean_key, val = kv
        if clean_key in mapping:
            raise ValueError(f"Line {lineno}: duplicate mapping key '{clean_key}'")
        index += 1
        if val.strip():
            mapping[clean_key] = _parse_scalar(val)
        elif index < len(tokens) and tokens[index][1] > indent:
            nested, index = _parse_block(tokens, index, tokens[index][1])
            mapping[clean_key] = nested
        else:
            mapping[clean_key] = None
    return mapping, index


def parse_yaml_lite(text: str) -> Any:
    """Parse a minimal YAML document (or JSON document) into Python objects."""
    stripped = text.lstrip("\ufeff").strip()
    if not stripped:
        return {}
    if stripped.startswith(("{", "[")):
        return json.loads(stripped)
    tokens = _tokenize(text.lstrip("\ufeff"))
    if not tokens:
        return {}
    data, next_index = _parse_block(tokens, 0, tokens[0][1])
    if next_index != len(tokens):
        lineno, _, cur_text = tokens[next_index]
        raise ValueError(f"Line {lineno}: trailing unparsed YAML content near {cur_text!r}")
    return data
