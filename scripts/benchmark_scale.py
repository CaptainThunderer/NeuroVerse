"""Reproducible synthetic scalability benchmark for NEUROVERSE."""

from __future__ import annotations

import argparse
import tempfile
import time
import tracemalloc
from pathlib import Path

from neuroverse import Project, ScanConfig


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


def run_benchmark(sizes: list[int]) -> None:
    print("files | cold_s | inc_s | peak_mb | impact_ms | nodes | edges")
    print("----- | ------ | ----- | ------- | --------- | ----- | -----")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        for n in sizes:
            repo = tmp_root / f"repo_{n}"
            cache_dir = tmp_root / f"cache_{n}"
            _create_synthetic_repo(repo, n)

            cfg = ScanConfig(incremental_cache=True, cache_dir=str(cache_dir))
            proj = Project(repo, cfg)

            tracemalloc.start()
            t0 = time.perf_counter()
            res1 = proj.scan()
            cold_s = time.perf_counter() - t0
            _, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            t1 = time.perf_counter()
            proj.scan()
            inc_s = time.perf_counter() - t1

            t2 = time.perf_counter()
            proj.impact("pkg/mod_0.py")
            impact_ms = (time.perf_counter() - t2) * 1000.0

            print(
                f"{n:5d} | {cold_s:6.3f} | {inc_s:5.3f} | "
                f"{peak_bytes / (1024 * 1024):7.2f} | {impact_ms:9.2f} | "
                f"{len(res1.graph.nodes):5d} | {len(res1.graph.edges):5d}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark NEUROVERSE scan scalability.")
    parser.add_argument(
        "--sizes",
        type=int,
        nargs="+",
        default=[100, 1000, 5000, 10000, 20000],
        help="Synthetic repository file counts to benchmark.",
    )
    args = parser.parse_args()
    run_benchmark(args.sizes)


if __name__ == "__main__":
    main()
