import json

import pytest

from helpers import EXAMPLES, make_repo, scan
from neuroverse import SCHEMA_VERSION
from neuroverse.errors import SchemaVersionError, SerializationError
from neuroverse.graph import (
    build_graph_document,
    dump_graph_document,
    dump_scan_result,
    load_document,
    load_graph_document,
    load_scan_result,
    write_text_atomic,
)
from neuroverse.graph.serialization import check_schema_version
from neuroverse.models import GraphDocument, ScanResult


def result():
    return scan(EXAMPLES / "flask_react_app")


def test_scan_result_roundtrips_exactly():
    original = result()
    again = load_scan_result(dump_scan_result(original))
    assert isinstance(again, ScanResult)
    assert again.model_dump(mode="json") == original.model_dump(mode="json")


def test_json_contains_versioning_and_generator():
    data = json.loads(dump_scan_result(result()))
    assert data["schema_version"] == SCHEMA_VERSION
    assert data["generator"]["name"] == "neuroverse"
    assert data["health"]["status"] == "unknown" and data["health"]["score"] is None
    assert data["scanned_at"].endswith("Z") or "+00:00" in data["scanned_at"]


def test_graph_document_roundtrip_and_contents():
    r = result()
    doc = build_graph_document(r)
    again = load_graph_document(dump_graph_document(doc))
    assert isinstance(again, GraphDocument)
    assert again.graph == r.graph
    assert again.repository_name == "flask_react_app"
    assert "files" not in json.loads(dump_graph_document(doc))


def test_load_document_autodetects_type(tmp_path):
    r = result()
    (tmp_path / "scan.json").write_text(dump_scan_result(r))
    (tmp_path / "graph.json").write_text(dump_graph_document(build_graph_document(r)))
    assert isinstance(load_document(tmp_path / "scan.json"), ScanResult)
    assert isinstance(load_document(tmp_path / "graph.json"), GraphDocument)


@pytest.mark.parametrize(
    "version,ok",
    [("1.0", True), (SCHEMA_VERSION, True), ("0.9", False), ("2.0", False), ("1.99", False),
     ("1", False), ("abc", False)],
)  # fmt: skip
def test_schema_version_policy(version, ok):
    if ok:
        check_schema_version(version)
    else:
        with pytest.raises(SchemaVersionError):
            check_schema_version(version)


def test_loading_rejects_bad_documents():
    good = json.loads(dump_scan_result(result()))
    with pytest.raises(SerializationError, match="Invalid JSON"):
        load_scan_result("{not json")
    with pytest.raises(SerializationError, match="object"):
        load_scan_result("[]")
    with pytest.raises(SerializationError, match="schema_version"):
        load_scan_result("{}")
    with pytest.raises(SchemaVersionError):
        load_scan_result(json.dumps({**good, "schema_version": "9.0"}))
    broken = {**good, "files": [{"path": "x"}]}
    with pytest.raises(SerializationError, match="validation"):
        load_scan_result(json.dumps(broken))


def test_edge_without_evidence_is_rejected_on_load():
    data = json.loads(dump_graph_document(build_graph_document(result())))
    data["graph"]["edges"][0]["evidence"] = []
    with pytest.raises(SerializationError):
        load_graph_document(json.dumps(data))


def test_write_text_atomic_creates_parents_and_leaves_no_temp(tmp_path):
    target = tmp_path / "deep" / "dir" / "out.json"
    write_text_atomic(target, "hello\n")
    assert target.read_text() == "hello\n"
    assert [p.name for p in target.parent.iterdir()] == ["out.json"]


def test_write_text_atomic_reports_failure(tmp_path):
    (tmp_path / "blocker").write_text("a file, not a directory")
    with pytest.raises(SerializationError):
        write_text_atomic(tmp_path / "blocker" / "out.json", "x")


def test_non_ascii_paths_roundtrip(tmp_path):
    make_repo(tmp_path, {"módulo/données.py": "import os\n", "日本語.md": "x"})
    r = scan(tmp_path)
    assert {f.path for f in r.files} == {"módulo/données.py", "日本語.md"}
    assert load_scan_result(dump_scan_result(r)).files == r.files


def test_schema_1_0_documents_still_load():
    """A document written by M1 (schema 1.0) has no `api`/`findings`; it must still validate."""
    data = json.loads(dump_scan_result(result()))
    for key in ("api", "findings"):
        data.pop(key)
    for key in ("routes", "api_calls", "api_matches", "findings"):
        data["stats"].pop(key)
    data["schema_version"] = "1.0"
    old = load_scan_result(json.dumps(data))
    assert old.api.routes == [] and old.findings == [] and old.schema_version == "1.0"


def test_scan_result_contains_api_section_and_findings():
    data = json.loads(dump_scan_result(scan(EXAMPLES / "api_fullstack")))
    assert data["schema_version"] == SCHEMA_VERSION == "1.1"
    assert data["api"]["routes"] and data["api"]["calls"] and data["findings"]
