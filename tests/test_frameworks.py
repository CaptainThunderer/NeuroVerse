from helpers import make_repo, scan


def names(result):
    return {f.name for f in result.frameworks}


def test_flask_from_requirements_and_import_has_both_evidence_kinds(tmp_path):
    make_repo(
        tmp_path,
        {"requirements.txt": "flask>=3\n", "app.py": "from flask import Flask\n"},
    )
    (fw,) = scan(tmp_path).frameworks
    assert fw.name == "Flask" and fw.evidence_count == 2
    assert {e.kind.value for e in fw.evidence} == {"manifest", "ast"}
    assert all(e.path for e in fw.evidence)


def test_import_alone_is_enough_evidence(tmp_path):
    make_repo(tmp_path, {"api.py": "import fastapi\n"})
    assert names(scan(tmp_path)) == {"FastAPI"}


def test_filename_alone_is_never_evidence(tmp_path):
    make_repo(tmp_path, {"flask_notes.md": "", "django_app/views.py": "x = 1\n", "react.js": ""})
    assert scan(tmp_path).frameworks == []


def test_react_from_package_json(tmp_path):
    make_repo(
        tmp_path,
        {"package.json": '{"dependencies":{"react":"18","express":"4"},"devDependencies":{"jest":"29"}}'},
    )
    assert names(scan(tmp_path)) == {"React", "Express", "Jest"}


def test_framework_detection_requires_the_right_ecosystem(tmp_path):
    make_repo(tmp_path, {"package.json": '{"dependencies":{"flask":"1"}}'})
    assert scan(tmp_path).frameworks == []


def test_internal_module_named_like_a_framework_is_not_a_framework(tmp_path):
    make_repo(tmp_path, {"flask/__init__.py": "", "main.py": "import flask\n"})
    assert scan(tmp_path).frameworks == []


def test_evidence_list_is_capped_but_counted(tmp_path):
    files = {f"m{i}.py": "import flask\n" for i in range(15)}
    (fw,) = scan(make_repo(tmp_path, files)).frameworks
    assert len(fw.evidence) == 10 and fw.evidence_count == 15
