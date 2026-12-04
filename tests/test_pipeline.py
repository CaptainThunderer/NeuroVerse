import hashlib

import pytest

from helpers import make_repo, normalized, paths, scan, tree_state
from neuroverse import Neuron, ScanConfig, scan_repository
from neuroverse.analyzers import Analyzer, AnalyzerContext, AnalyzerResult
from neuroverse.analyzers.registry import AnalyzerRegistry, default_registry
from neuroverse.errors import ConfigurationError, InvalidRepositoryPathError
from neuroverse.models import FileRole, HealthStatus


def test_hashes_are_correct_sha256(tmp_path):
    make_repo(tmp_path, {"a.txt": "alpha", "b/c.bin": b"\x00\x01\x02"})
    by_path = {f.path: f for f in scan(tmp_path).files}
    assert by_path["a.txt"].sha256 == hashlib.sha256(b"alpha").hexdigest()
    assert by_path["b/c.bin"].sha256 == hashlib.sha256(b"\x00\x01\x02").hexdigest()
    assert by_path["a.txt"].size_bytes == 5


def test_sensitive_files_are_listed_but_never_hashed_or_read(tmp_path):
    make_repo(tmp_path, {".env": "TOKEN=abc123\n", "server.pem": "KEY", "app.py": ""})
    result = scan(tmp_path)
    by_path = {f.path: f for f in result.files}
    for name in (".env", "server.pem"):
        f = by_path[name]
        assert f.sensitive and f.sha256 is None and f.skipped_reason == "sensitive-file"
        assert f.role is FileRole.CONFIG
    assert "abc123" not in result.model_dump_json()
    assert by_path["app.py"].sha256 is not None


def test_oversized_files_are_listed_but_not_hashed(tmp_path):
    make_repo(tmp_path, {"big.txt": "x" * 100, "small.txt": "x"})
    result = scan(tmp_path, max_file_size_bytes=50)
    by_path = {f.path: f for f in result.files}
    assert by_path["big.txt"].sha256 is None and by_path["big.txt"].skipped_reason == "file-too-large"
    assert by_path["small.txt"].sha256 is not None


def test_scan_is_strictly_read_only(tmp_path):
    make_repo(
        tmp_path,
        {"a.py": "import os\n", "requirements.txt": "flask\n", ".gitignore": "*.log\n",
         "x.log": "", ".env": "S=1", "bad.py": "def (:\n", "d/e.md": "# e"},
    )  # fmt: skip
    before = tree_state(tmp_path)
    scan(tmp_path)
    assert tree_state(tmp_path) == before


def test_scan_is_deterministic(tmp_path):
    make_repo(tmp_path, {"b.py": "import a\n", "a.py": "", "requirements.txt": "x\n", "d/e.js": ""})
    assert normalized(scan(tmp_path)) == normalized(scan(tmp_path))


def test_language_statistics(tmp_path):
    make_repo(tmp_path, {"a.py": "xx", "b.py": "y", "c.js": "z", "README.md": "#"})
    stats = {s.language: (s.file_count, s.size_bytes) for s in scan(tmp_path).languages}
    assert stats == {"python": (2, 3), "javascript": (1, 1), "markdown": (1, 1)}


def test_m1_health_is_never_healthy(tmp_path):
    result = scan(make_repo(tmp_path, {"a.py": "x = 1\n"}))
    assert result.health.status is HealthStatus.UNKNOWN
    assert result.health_score is None
    assert all(n.health is HealthStatus.UNKNOWN for n in result.graph.nodes)


def test_stats_are_consistent_with_content(tmp_path):
    result = scan(make_repo(tmp_path, {"a.py": "import os\n", "bad.py": "(:", "m.md": "#"}))
    s = result.stats
    assert s.files_total == len(result.files) == 3
    assert s.python_modules == 2 and s.python_parse_failures == 1 and s.imports_total == 1
    assert s.graph_nodes == len(result.graph.nodes) and s.graph_edges == len(result.graph.edges)
    assert sum(s.files_by_role.values()) == 3


def test_git_info_is_read_without_running_git(tmp_path):
    sha = "a" * 40
    make_repo(tmp_path, {".git/HEAD": "ref: refs/heads/main\n", f".git/refs/heads/main": sha + "\n", "a.py": ""})
    git = scan(tmp_path).repository.git
    assert (git.branch, git.commit, git.detached) == ("main", sha, False)


def test_git_detached_head_and_packed_refs(tmp_path):
    sha = "b" * 40
    make_repo(tmp_path / "d", {".git/HEAD": sha + "\n"})
    git = scan(tmp_path / "d").repository.git
    assert git.detached and git.commit == sha and git.branch is None
    make_repo(tmp_path / "p", {".git/HEAD": "ref: refs/heads/dev\n", ".git/packed-refs": f"# pack\n{sha} refs/heads/dev\n"})
    assert scan(tmp_path / "p").repository.git.commit == sha


@pytest.mark.parametrize("head", ["ref: ../../etc/passwd", "ref: refs/heads/../../x", "garbage", ""])
def test_malicious_git_head_is_ignored(tmp_path, head):
    make_repo(tmp_path, {".git/HEAD": head})
    git = scan(tmp_path).repository.git
    assert git is None or git.commit is None


def test_no_git_directory_gives_no_git_info(tmp_path):
    assert scan(make_repo(tmp_path, {"a.py": ""})).repository.git is None


def test_progress_callback_receives_stages(tmp_path):
    make_repo(tmp_path, {"a.py": ""})
    stages = []
    scan_repository(tmp_path, progress=lambda p: stages.append(p.stage))
    assert stages[0] == "walk" and "graph" in stages
    assert "analyze:python-imports" in stages and "analyze:manifests" in stages


def test_disabled_analyzer_is_skipped(tmp_path):
    make_repo(tmp_path, {"a.py": "import os\n", "requirements.txt": "flask\n"})
    result = scan(tmp_path, disabled_analyzers=["python-imports"])
    assert result.modules == [] and len(result.dependencies) == 1
    assert {n.kind.value for n in result.graph.nodes} >= {"file", "dependency"}


def test_unknown_analyzer_name_is_a_configuration_error(tmp_path):
    with pytest.raises(ConfigurationError, match="Unknown analyzer"):
        scan(tmp_path, disabled_analyzers=["nope"])


class _Exploding(Analyzer):
    name = "exploding"

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        raise RuntimeError("boom with /secret/path")


class _Counting(Analyzer):
    name = "counting"

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        return AnalyzerResult()


def test_failing_analyzer_does_not_abort_the_scan(tmp_path):
    make_repo(tmp_path, {"a.py": "import os\n"})
    registry = default_registry()
    registry.register(_Exploding())
    result = scan_repository(tmp_path, registry=registry)
    assert [m.path for m in result.modules] == ["a.py"]
    failed = [w for w in result.warnings if w.code == "analyzer-failed"]
    assert len(failed) == 1 and "exploding" in failed[0].message
    assert "/secret/path" not in failed[0].message


def test_registry_rejects_duplicate_names():
    registry = AnalyzerRegistry([_Counting()])
    with pytest.raises(ConfigurationError):
        registry.register(_Counting())


def test_invalid_roots_raise(tmp_path):
    with pytest.raises(InvalidRepositoryPathError):
        scan_repository(tmp_path / "missing")


def test_neuron_facade(tmp_path):
    make_repo(tmp_path, {"a.py": "x = 1\n"})
    project = Neuron(tmp_path, ScanConfig(extra_excludes=["*.md"]))
    result = project.scan()
    assert paths(result) == ["a.py"] and result.health_score is None
    with pytest.raises(InvalidRepositoryPathError):
        Neuron(tmp_path / "missing")
