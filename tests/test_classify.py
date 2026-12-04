import pytest

from neuroverse.models import FileRole
from neuroverse.scanner.classify import (
    classify_role,
    detect_language,
    is_manifest_name,
    is_sensitive,
    needs_head,
)


@pytest.mark.parametrize(
    "path,language,basis",
    [
        ("a.py", "python", "extension"),
        ("pkg/stub.pyi", "python", "extension"),
        ("A.PY", "python", "extension"),
        ("web/app.jsx", "javascript", "extension"),
        ("web/app.tsx", "typescript", "extension"),
        ("index.html", "html", "extension"),
        ("Dockerfile", "dockerfile", "filename"),
        ("Makefile", "makefile", "filename"),
        ("config.yaml", "yaml", "extension"),
        ("README.md", "markdown", "extension"),
        ("blob.xyz", None, None),
        ("LICENSE", None, None),
    ],
)
def test_language_by_name(path, language, basis):
    assert detect_language(path) == (language, basis)


@pytest.mark.parametrize(
    "head,language",
    [
        (b"#!/usr/bin/env python3\nprint(1)", "python"),
        (b"#!/usr/bin/python3.11\n", "python"),
        (b"#!/bin/bash\necho hi", "shell"),
        (b"#!/usr/bin/env node\n", "javascript"),
        (b"#!/usr/bin/env -S python3 -u\n", "python"),
        (b"#!/usr/bin/perl\n", None),
        (b"no shebang", None),
    ],
)
def test_shebang_detection_for_extensionless_files(head, language):
    assert detect_language("bin/tool", head)[0] == language


def test_shebang_ignored_when_file_has_an_extension():
    assert detect_language("notes.xyz", b"#!/bin/bash\n") == (None, None)
    assert not needs_head("notes.xyz")
    assert needs_head("bin/tool")


@pytest.mark.parametrize(
    "path,language,role",
    [
        ("src/app.py", "python", FileRole.SOURCE),
        ("tests/test_app.py", "python", FileRole.TEST),
        ("tests/helpers.py", "python", FileRole.TEST),
        ("app/test_models.py", "python", FileRole.TEST),
        ("app/models_test.py", "python", FileRole.TEST),
        ("conftest.py", "python", FileRole.TEST),
        ("web/App.test.tsx", "typescript", FileRole.TEST),
        ("web/App.tsx", "typescript", FileRole.SOURCE),
        ("pyproject.toml", "toml", FileRole.MANIFEST),
        ("requirements.txt", "text", FileRole.MANIFEST),
        ("requirements-dev.txt", "text", FileRole.MANIFEST),
        ("requirements/base.txt", "text", FileRole.MANIFEST),
        ("package.json", "json", FileRole.MANIFEST),
        ("package-lock.json", "json", FileRole.GENERATED),
        ("poetry.lock", None, FileRole.GENERATED),
        ("dist.min.js", "javascript", FileRole.GENERATED),
        ("tsconfig.json", "json", FileRole.CONFIG),
        ("settings.yaml", "yaml", FileRole.CONFIG),
        ("Dockerfile", "dockerfile", FileRole.CONFIG),
        (".gitignore", None, FileRole.CONFIG),
        ("README.md", "markdown", FileRole.DOCS),
        ("LICENSE", None, FileRole.DOCS),
        ("notes.txt", "text", FileRole.DOCS),
        ("data.csv", "csv", FileRole.DATA),
        ("logo.png", None, FileRole.ASSET),
        ("mystery.bin", None, FileRole.OTHER),
    ],
)
def test_roles(path, language, role):
    assert classify_role(path, language) is role


@pytest.mark.parametrize(
    "path,expected",
    [
        (".env", True), (".env.local", True), ("config/.env.production", True),
        ("server.pem", True), ("tls.key", True), ("id_rsa", True), (".npmrc", True),
        (".env.example", False), (".env.sample", False), ("keyboard.py", False),
        ("environment.py", False),
    ],
)  # fmt: skip
def test_sensitive_files(path, expected):
    assert is_sensitive(path) is expected


def test_manifest_names():
    assert is_manifest_name("a/b/package.json")
    assert is_manifest_name("requirements-test.txt")
    assert not is_manifest_name("notes.txt")
    assert not is_manifest_name("requirements.md")
