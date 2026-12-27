"""Offline standard-library package lookup tables for structural language adapters.

No network access or installed language toolchains are required. Entries represent
well-known standard-library roots and are used conservatively to distinguish stdlib
imports from third-party external packages.
"""

from __future__ import annotations

GO_STDLIB: frozenset[str] = frozenset(
    {
        "archive",
        "bufio",
        "bytes",
        "cmp",
        "compress",
        "container",
        "context",
        "crypto",
        "database",
        "debug",
        "embed",
        "encoding",
        "errors",
        "expvar",
        "flag",
        "fmt",
        "go",
        "hash",
        "html",
        "image",
        "index",
        "io",
        "iter",
        "log",
        "maps",
        "math",
        "mime",
        "net",
        "os",
        "path",
        "plugin",
        "reflect",
        "regexp",
        "runtime",
        "slices",
        "sort",
        "strconv",
        "strings",
        "sync",
        "syscall",
        "testing",
        "text",
        "time",
        "unicode",
        "unsafe",
    }
)

RUST_STDLIB: frozenset[str] = frozenset({"std", "core", "alloc", "proc_macro", "test"})

CSHARP_STDLIB: frozenset[str] = frozenset({"System", "Microsoft"})

RUBY_STDLIB: frozenset[str] = frozenset(
    {
        "base64",
        "benchmark",
        "cgi",
        "csv",
        "date",
        "digest",
        "erb",
        "fileutils",
        "forwardable",
        "io",
        "json",
        "logger",
        "monitor",
        "net",
        "open-uri",
        "open3",
        "optparse",
        "pathname",
        "pp",
        "psych",
        "securerandom",
        "set",
        "shellwords",
        "singleton",
        "socket",
        "stringio",
        "tempfile",
        "thread",
        "time",
        "timeout",
        "tmpdir",
        "uri",
        "yaml",
        "zlib",
    }
)

KOTLIN_STDLIB: frozenset[str] = frozenset({"kotlin", "java", "javax"})

SWIFT_STDLIB: frozenset[str] = frozenset(
    {
        "Swift",
        "Foundation",
        "Darwin",
        "Glibc",
        "Dispatch",
        "os",
        "Combine",
        "SwiftUI",
        "UIKit",
        "AppKit",
        "CoreData",
        "CoreGraphics",
    }
)

SCALA_STDLIB: frozenset[str] = frozenset({"scala", "java", "javax"})

NODE_BUILTINS: frozenset[str] = frozenset(
    {
        "assert",
        "buffer",
        "child_process",
        "cluster",
        "crypto",
        "dgram",
        "dns",
        "events",
        "fs",
        "http",
        "http2",
        "https",
        "net",
        "os",
        "path",
        "perf_hooks",
        "process",
        "querystring",
        "readline",
        "stream",
        "string_decoder",
        "timers",
        "tls",
        "tty",
        "url",
        "util",
        "v8",
        "vm",
        "worker_threads",
        "zlib",
    }
)

_STDLIB_BY_LANG: dict[str, tuple[str, frozenset[str]]] = {
    "go": ("/", GO_STDLIB),
    "rust": ("::", RUST_STDLIB),
    "csharp": (".", CSHARP_STDLIB),
    "ruby": ("/", RUBY_STDLIB),
    "kotlin": (".", KOTLIN_STDLIB),
    "swift": (".", SWIFT_STDLIB),
    "scala": (".", SCALA_STDLIB),
}


def is_stdlib_import(language: str, raw_target: str) -> bool:
    """Return ``True`` if ``raw_target`` matches a known stdlib root for ``language``."""
    entry = _STDLIB_BY_LANG.get(language)
    if entry is None:
        return False
    sep, roots = entry
    top = raw_target.split(sep, 1)[0]
    return top in roots
