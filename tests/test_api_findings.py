import json

from helpers import EXAMPLES, make_repo, scan
from neuroverse.models import FindingKind, HealthStatus, Severity

BACKEND = "from flask import Flask\napp = Flask(__name__)\n@app.get('/users')\ndef u(): ...\n@app.get('/unused')\ndef x(): ...\n"


def kinds(result):
    return sorted(f.kind.value for f in result.findings)


def test_clean_integration_has_only_info_findings_and_stays_unknown(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND, "web.js": "fetch('/users');\n"})
    result = scan(tmp_path)
    assert kinds(result) == ["unreferenced-route"]
    assert all(f.severity is Severity.INFO for f in result.findings)
    assert result.health.status is HealthStatus.UNKNOWN  # static match is not proof
    api = next(d for d in result.health.dimensions if d.name == "api_integrity")
    assert api.status is HealthStatus.UNKNOWN and "not proven" in api.explanation


def test_unmatched_call_is_a_warning_and_marks_the_file_node(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND, "web.js": "fetch('/missing');\n"})
    result = scan(tmp_path)
    finding = next(f for f in result.findings if f.kind is FindingKind.UNMATCHED_API_CALL)
    assert finding.severity is Severity.WARNING and finding.node_ids == ["file:web.js"]
    assert finding.evidence[0].path == "web.js" and finding.evidence[0].line == 1
    nodes = {n.id: n for n in result.graph.nodes}
    assert nodes["file:web.js"].health is HealthStatus.WARNING
    assert result.health.status is HealthStatus.WARNING


def test_unmatched_call_with_unresolved_base_is_info_and_low_confidence(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND, "web.js": "fetch(`${import.meta.env.X}/missing`);\n"})
    finding = next(f for f in scan(tmp_path).findings if f.kind is FindingKind.UNMATCHED_API_CALL)
    assert finding.severity is Severity.INFO and finding.confidence.value == "low"


def test_method_mismatch_finding_links_call_and_route(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND, "web.js": "fetch('/users', { method: 'DELETE' });\n"})
    finding = next(f for f in scan(tmp_path).findings if f.kind is FindingKind.METHOD_MISMATCH)
    assert finding.severity is Severity.WARNING
    assert {e.analyzer for e in finding.evidence} == {"js-api", "python-routes"}
    assert "file:web.js" in finding.node_ids and any(n.startswith("route:") for n in finding.node_ids)


def test_unreferenced_routes_are_only_reported_when_a_frontend_exists(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND})
    assert scan(tmp_path).findings == []


def test_external_calls_produce_no_findings(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND, "web.js": "fetch('https://example.com/x');\nfetch('/users');\n"})
    assert "unmatched-api-call" not in kinds(scan(tmp_path))


def test_dynamic_calls_produce_info_findings(tmp_path):
    make_repo(tmp_path, {"web.js": "fetch(url);\n"})
    (finding,) = scan(tmp_path).findings
    assert finding.kind is FindingKind.DYNAMIC_ENDPOINT and finding.severity is Severity.INFO


def test_finding_ids_are_stable_when_lines_move(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND, "web.js": "fetch('/missing');\n"})
    before = {f.id for f in scan(tmp_path).findings}
    (tmp_path / "web.js").write_text("\n\n// moved down\nfetch('/missing');\n")
    (tmp_path / "app.py").write_text("# comment\n" + BACKEND)
    assert {f.id for f in scan(tmp_path).findings} == before


def test_finding_ids_differ_for_different_subjects(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND, "web.js": "fetch('/a');\nfetch('/b');\n"})
    result = scan(tmp_path)
    ids = [f.id for f in result.findings if f.kind is FindingKind.UNMATCHED_API_CALL]
    assert len(ids) == 2 and len(set(ids)) == 2


def test_repeated_identical_calls_merge_into_one_finding_with_all_evidence(tmp_path):
    make_repo(tmp_path, {"app.py": BACKEND, "web.js": "fetch('/missing');\nfetch('/missing');\n"})
    (finding,) = [f for f in scan(tmp_path).findings if f.kind is FindingKind.UNMATCHED_API_CALL]
    assert sorted(e.line for e in finding.evidence) == [1, 2]


def test_every_finding_has_evidence_and_valid_nodes():
    result = scan(EXAMPLES / "api_fullstack")
    node_ids = {n.id for n in result.graph.nodes}
    assert result.findings
    for finding in result.findings:
        assert finding.evidence and all(e.path for e in finding.evidence)
        assert set(finding.node_ids) <= node_ids, finding.id


def test_no_node_is_ever_healthy():
    for example in ("api_fullstack", "flask_react_app", "problem_repo"):
        nodes = scan(EXAMPLES / example).graph.nodes
        assert HealthStatus.HEALTHY not in {n.health for n in nodes}


def test_findings_survive_json_roundtrip():
    from neuroverse.graph import dump_scan_result, load_scan_result

    result = scan(EXAMPLES / "api_fullstack")
    again = load_scan_result(dump_scan_result(result))
    assert [f.id for f in again.findings] == [f.id for f in result.findings]
    assert json.loads(dump_scan_result(result))["api"]["matches"]
