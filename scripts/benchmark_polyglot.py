"""Reproducible multi-language benchmark suite for NEUROVERSE 2.1.

Generates a temporary synthetic polyglot repository (zero external SDKs required)
covering Python, JS, TS, Go, Rust, Java, C, C++, C#, PHP, Ruby, Kotlin, Swift,
Scala, Shell, and SQL, then measures cold vs warm incremental scan performance.
"""

from __future__ import annotations

import argparse
import json
import platform
import tempfile
import time
import tracemalloc
from pathlib import Path

from neuroverse.config import ScanConfig
from neuroverse.models.code import ImportResolution
from neuroverse.scanner.pipeline import scan_repository

TEMPLATES: dict[str, tuple[str, str]] = {
    "python": (
        ".py",
        "import os\nclass Svc{i}:\n    def run(self, x):\n        return x + {i}\n",
    ),
    "javascript": (
        ".js",
        "export class Svc{i} {{ run(x) {{ return x + {i}; }} }}\n",
    ),
    "typescript": (
        ".ts",
        "export class Svc{i} {{ run(x: number): number {{ return x + {i}; }} }}\n",
    ),
    "go": (
        ".go",
        "package svc\n"
        'import "fmt"\n'
        "type Svc{i} struct{{}}\n"
        "func (s *Svc{i}) Run() {{ fmt.Println({i}) }}\n",
    ),
    "rust": (
        ".rs",
        "use std::fmt;\npub struct Svc{i};\npub fn run_{i}() -> usize {{ {i} }}\n",
    ),
    "java": (
        ".java",
        "package demo;\n"
        "import java.util.List;\n"
        "public class Svc{i} {{ public int run() {{ return {i}; }} }}\n",
    ),
    "c": (".c", "#include <stdio.h>\nint run_{i}(int x) {{ return x + {i}; }}\n"),
    "cpp": (
        ".cpp",
        "#include <vector>\nclass Svc{i} {{ public: int run() {{ return {i}; }} }};\n",
    ),
    "csharp": (
        ".cs",
        "using System;\nnamespace Demo {{ public class Svc{i} {{ public int Run() => {i}; }} }}\n",
    ),
    "php": (".php", "<?php\nclass Svc{i} {{ public function run() {{ return {i}; }} }}\n"),
    "ruby": (".rb", "require 'json'\nclass Svc{i}\n  def run\n    {i}\n  end\nend\n"),
    "kotlin": (".kt", "package demo\nclass Svc{i} {{ fun run(): Int = {i} }}\n"),
    "swift": (
        ".swift",
        "import Foundation\nstruct Svc{i} {{ func run() -> Int {{ return {i} }} }}\n",
    ),
    "scala": (".scala", "package demo\nclass Svc{i} {{ def run(): Int = {i} }}\n"),
    "shell": (".sh", "#!/usr/bin/env bash\nrun_{i}() {{\n  echo {i}\n}}\n"),
    "sql": (".sql", "CREATE TABLE tbl_{i} (id INT PRIMARY KEY);\n"),
}

SCALE_PRESETS: dict[str, int] = {
    "small": 10,
    "medium": 30,
}


def run_benchmark(files_per_lang: int = 10) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="nv_poly_bench_") as tmp:
        root = Path(tmp) / "repo"
        cache_dir = Path(tmp) / "cache"
        root.mkdir()
        total_lines = 0
        total_files = 0
        for lang, (ext, tpl) in TEMPLATES.items():
            sub = root / lang
            sub.mkdir()
            for i in range(files_per_lang):
                content = tpl.format(i=i)
                (sub / f"mod_{i}{ext}").write_text(content, encoding="utf-8")
                total_lines += len(content.splitlines())
                total_files += 1

        cfg_cold = ScanConfig(incremental_cache=True, cache_dir=str(cache_dir))
        tracemalloc.start()
        t0 = time.perf_counter()
        res_cold = scan_repository(root, cfg_cold)
        cold_s = time.perf_counter() - t0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        t1 = time.perf_counter()
        res_warm = scan_repository(root, cfg_cold)
        warm_s = time.perf_counter() - t1

        declarations = sum(len(m.symbols) for m in res_cold.modules)
        all_imports = [imp for m in res_cold.modules for imp in m.imports]
        internal_imports = sum(
            1 for imp in all_imports if imp.resolution is ImportResolution.INTERNAL
        )
        stdlib_imports = sum(1 for imp in all_imports if imp.resolution is ImportResolution.STDLIB)
        external_imports = sum(
            1 for imp in all_imports if imp.resolution is ImportResolution.EXTERNAL
        )
        unresolved_imports = sum(
            1 for imp in all_imports if imp.resolution is ImportResolution.UNRESOLVED
        )
        ambiguous_imports = sum(
            1 for imp in all_imports if imp.resolution is ImportResolution.AMBIGUOUS
        )
        reconciled_total = (
            internal_imports
            + stdlib_imports
            + external_imports
            + unresolved_imports
            + ambiguous_imports
        )
        assert reconciled_total == len(all_imports), (
            f"Import count mismatch: {reconciled_total} != {len(all_imports)}"
        )

        return {
            "platform": platform.platform(),
            "python_version": platform.python_version(),
            "languages": len(TEMPLATES),
            "files_per_language": files_per_lang,
            "files_total": total_files,
            "lines_total": total_lines,
            "modules_extracted": len(res_cold.modules),
            "declarations_extracted": declarations,
            "imports_extracted": len(all_imports),
            "imports_internal": internal_imports,
            "imports_stdlib": stdlib_imports,
            "imports_external": external_imports,
            "imports_unresolved": unresolved_imports,
            "imports_ambiguous": ambiguous_imports,
            "imports_reconciled": reconciled_total == len(all_imports),
            "graph_nodes": res_cold.stats.graph_nodes,
            "graph_edges": res_cold.stats.graph_edges,
            "cold_seconds": round(cold_s, 4),
            "warm_seconds": round(warm_s, 4),
            "warm_speedup_x": round(cold_s / max(warm_s, 1e-6), 2),
            "cold_files_per_sec": round(total_files / max(cold_s, 1e-6), 1),
            "cold_lines_per_sec": round(total_lines / max(cold_s, 1e-6), 1),
            "peak_traced_mb": round(peak_bytes / (1024 * 1024), 2),
            "deterministic_modules": len(res_cold.modules) == len(res_warm.modules),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark NEUROVERSE polyglot scanning.")
    parser.add_argument(
        "--scale",
        choices=sorted(SCALE_PRESETS),
        default="small",
        help="Synthetic repository size preset (default: small = 10 files/language).",
    )
    args = parser.parse_args()
    print(json.dumps(run_benchmark(files_per_lang=SCALE_PRESETS[args.scale]), indent=2))


if __name__ == "__main__":
    main()
