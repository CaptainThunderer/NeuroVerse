"""Bounded synthetic scalability benchmark for NEUROVERSE with per-case timeouts."""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

from neuroverse import Project, ScanConfig
from neuroverse.graph.serialization import dump_scan_result

DEFAULT_PLAN: tuple[tuple[int, int], ...] = (
    (100, 3),
    (1000, 3),
    (5000, 3),
    (10000, 1),
    (20000, 1),
)
CASE_TIMEOUT_SECONDS = 180


def _create_synthetic_repo(root: Path, file_count: int) -> None:
    modules_dir = root / "pkg"
    modules_dir.mkdir(parents=True, exist_ok=True)
    (modules_dir / "__init__.py").write_text("", encoding="utf-8")
    for i in range(max(0, file_count - 1)):
        imp = f"from pkg.mod_{i - 1} import fn_{i - 1}\n" if i > 0 and i % 4 != 0 else ""
        body = (
            f"{imp}def fn_{i}(x: int) -> int:\n"
            f"    if x > 0:\n"
            f"        return x + {i}\n"
            f"    return {i}\n"
        )
        (modules_dir / f"mod_{i}.py").write_text(body, encoding="utf-8")


def _measure_once(repo: Path, cache_dir: Path) -> dict[str, float]:
    stages: dict[str, float] = {}
    last = [time.perf_counter(), "init"]

    def cb(p: object) -> None:
        now = time.perf_counter()
        stage = getattr(p, "stage", "unknown")
        stages[str(last[1])] = stages.get(str(last[1]), 0.0) + (now - float(last[0]))
        last[0] = now
        last[1] = stage

    cfg = ScanConfig(incremental_cache=True, cache_dir=str(cache_dir))
    proj = Project(repo, cfg)

    tracemalloc.start()
    t0 = time.perf_counter()
    res = proj.scan(progress=cb)
    cold_s = time.perf_counter() - t0
    stages[str(last[1])] = stages.get(str(last[1]), 0.0) + (time.perf_counter() - float(last[0]))
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    t1 = time.perf_counter()
    proj.scan()
    inc_s = time.perf_counter() - t1

    t2 = time.perf_counter()
    proj.impact("pkg/mod_0.py")
    impact_ms = (time.perf_counter() - t2) * 1000.0

    t3 = time.perf_counter()
    _ = dump_scan_result(res)
    ser_ms = (time.perf_counter() - t3) * 1000.0

    return {
        "cold_s": cold_s,
        "inc_s": inc_s,
        "peak_mb": peak_bytes / (1024 * 1024),
        "parse_s": sum(v for k, v in stages.items() if k.startswith("analyze:")),
        "graph_s": stages.get("graph", 0.0),
        "static_s": stages.get("static-analysis", 0.0),
        "impact_ms": impact_ms,
        "ser_ms": ser_ms,
        "nodes": float(len(res.graph.nodes)),
        "edges": float(len(res.graph.edges)),
    }


def _run_case_worker(file_count: int, repeats: int) -> None:
    runs: list[dict[str, float]] = []
    for r in range(repeats):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            repo = tmp_root / f"repo_{file_count}_{r}"
            cache_dir = tmp_root / f"cache_{file_count}_{r}"
            _create_synthetic_repo(repo, file_count)
            runs.append(_measure_once(repo, cache_dir))
    med = {k: statistics.median(run[k] for run in runs) for k in runs[0]}
    print(json.dumps(med), flush=True)


def run_bounded_benchmark(timeout_seconds: int = CASE_TIMEOUT_SECONDS) -> None:
    print(
        "files | mode      | cold_s | inc_s | parse_s | graph_s | static_s | peak_mb | "
        "impact_ms | ser_ms | nodes | edges",
        flush=True,
    )
    print(
        "----- | --------- | ------ | ----- | ------- | ------- | -------- | ------- | "
        "--------- | ------ | ----- | -----",
        flush=True,
    )
    script_path = str(Path(__file__).resolve())
    for n, repeats in DEFAULT_PLAN:
        mode = f"median({repeats})" if repeats > 1 else "single(1)"
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                [sys.executable, script_path, "--worker-size", str(n), "--repeats", str(repeats)],
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=True,
            )
            med = json.loads(proc.stdout.strip().splitlines()[-1])
            print(
                f"{n:5d} | {mode:9s} | {med['cold_s']:6.3f} | {med['inc_s']:5.3f} | "
                f"{med['parse_s']:7.3f} | {med['graph_s']:7.3f} | {med['static_s']:8.3f} | "
                f"{med['peak_mb']:7.2f} | {med['impact_ms']:9.2f} | {med['ser_ms']:6.1f} | "
                f"{int(med['nodes']):5d} | {int(med['edges']):5d}",
                flush=True,
            )
        except subprocess.TimeoutExpired:
            elapsed = time.perf_counter() - t0
            print(
                f"{n:5d} | {mode:9s} | "
                f"TIMEOUT (exceeded {timeout_seconds}s, elapsed={elapsed:.1f}s)",
                flush=True,
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Bounded NEUROVERSE scalability benchmark.")
    parser.add_argument("--worker-size", type=int, default=None)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=CASE_TIMEOUT_SECONDS)
    args = parser.parse_args()
    if args.worker_size is not None:
        _run_case_worker(args.worker_size, max(1, args.repeats))
    else:
        run_bounded_benchmark(timeout_seconds=max(1, args.timeout))


if __name__ == "__main__":
    main()
