"""Tests for the extensible LanguageAdapterRegistry and extended structural adapters."""

from __future__ import annotations

from pathlib import Path

from neuroverse.analyzers.languages import DEFAULT_LANGUAGE_REGISTRY
from neuroverse.models.code import SymbolKind
from neuroverse.scanner.pipeline import scan_repository


def test_language_registry_reports_honest_capabilities() -> None:
    caps = DEFAULT_LANGUAGE_REGISTRY.capability_map()
    assert caps["python"] == "full_ast"
    assert caps["javascript"] == "full_ast"
    assert caps["typescript"] == "full_ast"
    for lang in (
        "go",
        "rust",
        "java",
        "c",
        "cpp",
        "csharp",
        "php",
        "ruby",
        "kotlin",
        "swift",
        "scala",
        "shell",
        "sql",
    ):
        assert caps[lang] == "structural", f"Expected structural capability for {lang}"
    for manifest_lang in ("json", "yaml", "toml", "ini"):
        assert caps[manifest_lang] == "manifest_only"


def test_shell_and_sql_registry_do_not_advertise_unsupported_calls(tmp_path: Path) -> None:
    shell_spec = DEFAULT_LANGUAGE_REGISTRY.get("shell")
    sql_spec = DEFAULT_LANGUAGE_REGISTRY.get("sql")
    assert shell_spec is not None and shell_spec.supports_calls is False
    assert sql_spec is not None and sql_spec.supports_calls is False

    (tmp_path / "run.sh").write_text(
        "#!/usr/bin/env bash\nhelper() {\n  echo hi\n  other_cmd arg\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "schema.sql").write_text(
        "CREATE FUNCTION f() RETURNS INT AS $$ SELECT 1; $$;\n",
        encoding="utf-8",
    )
    result = scan_repository(tmp_path)
    for mod in result.modules:
        if mod.language in ("shell", "sql"):
            assert all(sym.calls == [] for sym in mod.symbols)


def test_extended_polyglot_adapters_extract_real_symbols_and_imports(tmp_path: Path) -> None:
    fixtures: dict[str, str] = {
        "main.go": (
            "package main\n"
            "import (\n"
            '    "fmt"\n'
            '    "net/http"\n'
            ")\n"
            "// type FakeStruct struct {}\n"
            "type Server struct {\n    Addr string\n}\n"
            "func (s *Server) Start(port int) {\n    fmt.Println(port)\n}\n"
            'func main() {\n    http.ListenAndServe(":8080", nil)\n}\n'
        ),
        "lib.rs": (
            "use std::collections::HashMap;\n"
            "pub trait Store {}\n"
            "pub struct Cache {}\n"
            "impl Store for Cache {}\n"
            'pub fn main() {\n    println!("hi");\n}\n'
        ),
        "Program.cs": (
            "using System;\n"
            "namespace DemoApp {\n"
            "    public interface IService {}\n"
            "    public class Worker : IService {\n"
            "        public void Main(string[] args) {\n"
            "            Console.WriteLine(args);\n"
            "        }\n"
            "    }\n"
            "}\n"
        ),
        "app.rb": (
            "# require 'fake_commented'\n"
            "require 'json'\n"
            "require_relative 'helper'\n"
            "class Billing < BaseModel\n"
            "  def charge(amount)\n"
            "    process(amount)\n"
            "  end\n"
            "end\n"
        ),
        "helper.rb": "module Helper\n  def process(x)\n    x\n  end\nend\n",
        "App.kt": (
            "package com.demo\n"
            "import kotlin.collections.List\n"
            "class Service : BaseService() {\n"
            "    fun run(id: Int) {}\n"
            "}\n"
            "fun main() {}\n"
        ),
        "View.swift": (
            "import Foundation\n"
            "protocol Renderable {}\n"
            "struct Card: Renderable {\n"
            "    func draw(size: Int) {}\n"
            "}\n"
        ),
        "Main.scala": (
            "package demo\n"
            "import scala.util.Try\n"
            "trait Runner\n"
            "object Main extends Runner {\n"
            "  def main(args: Array[String]): Unit = {}\n"
            "}\n"
        ),
        "deploy.sh": (
            "#!/usr/bin/env bash\n# source fake.sh\nsource ./env.sh\nrun_step() {\n  echo ok\n}\n"
        ),
        "env.sh": "export APP=1\n",
        "schema.sql": (
            "-- CREATE TABLE fake_table (id INT);\n"
            "CREATE TABLE users (id INT PRIMARY KEY);\n"
            "CREATE TABLE orders (\n"
            "  id INT PRIMARY KEY,\n"
            "  user_id INT REFERENCES users(id)\n"
            ");\n"
        ),
    }

    for rel, content in fixtures.items():
        (tmp_path / rel).write_text(content, encoding="utf-8")

    result = scan_repository(tmp_path)
    mod_by_path = {m.path: m for m in result.modules}

    # Go
    go_mod = mod_by_path["main.go"]
    assert go_mod.is_entry_point is True
    assert any(s.name == "Server" and s.kind is SymbolKind.CLASS for s in go_mod.symbols)
    assert not any(s.name == "FakeStruct" for s in go_mod.symbols)
    assert any(s.name == "Start" and s.parent == "Server" for s in go_mod.symbols)
    assert len(go_mod.imports) == 2

    # Rust
    rs_mod = mod_by_path["lib.rs"]
    assert rs_mod.is_entry_point is True
    assert any(s.name == "Cache" and "Store" in s.bases for s in rs_mod.symbols)
    assert any(s.name == "Store" for s in rs_mod.symbols)

    # C#
    cs_mod = mod_by_path["Program.cs"]
    assert cs_mod.is_entry_point is True
    assert any(s.name == "Worker" and "IService" in s.bases for s in cs_mod.symbols)

    # Ruby (commented require ignored; relative resolved)
    rb_mod = mod_by_path["app.rb"]
    assert not any(i.module == "fake_commented" for i in rb_mod.imports)
    assert any(i.target_path == "helper.rb" for i in rb_mod.imports)
    assert any(s.name == "Billing" and "BaseModel" in s.bases for s in rb_mod.symbols)

    # Kotlin
    kt_mod = mod_by_path["App.kt"]
    assert kt_mod.is_entry_point is True
    assert any(s.name == "Service" and "BaseService" in s.bases for s in kt_mod.symbols)

    # Swift
    sw_mod = mod_by_path["View.swift"]
    assert any(s.name == "Card" and "Renderable" in s.bases for s in sw_mod.symbols)

    # Scala
    sc_mod = mod_by_path["Main.scala"]
    assert sc_mod.is_entry_point is True
    assert any(s.name == "Main" and "Runner" in s.bases for s in sc_mod.symbols)

    # Shell
    sh_mod = mod_by_path["deploy.sh"]
    assert not any("fake.sh" in i.module for i in sh_mod.imports)
    assert any(s.name == "run_step" for s in sh_mod.symbols)

    # SQL (commented table ignored; orders references users)
    sql_mod = mod_by_path["schema.sql"]
    assert not any(s.name == "fake_table" for s in sql_mod.symbols)
    assert any(s.name == "users" for s in sql_mod.symbols)
    assert any(s.name == "orders" for s in sql_mod.symbols)

    # LanguageStat capability reporting
    lang_caps = {ls.language: ls.analysis_capability for ls in result.languages}
    for lang in ("go", "rust", "csharp", "ruby", "kotlin", "swift", "scala", "shell", "sql"):
        assert lang_caps[lang] == "structural"


def test_structural_adapters_ignore_raw_strings_lifetimes_and_merge_rust_impls(
    tmp_path: Path,
) -> None:
    fixtures: dict[str, str] = {
        "raw.go": (
            "package main\n"
            "const doc = `\n"
            "type FakeRaw struct {}\n"
            "func FakeFunc() {}\n"
            "`\n"
            "type RealServer struct{}\n"
            "func RealHandler() {}\n"
        ),
        "lifetimes.rs": (
            "pub trait Store {}\n"
            "pub trait Cacheable {}\n"
            "pub struct Cache<'a> {\n"
            "    name: &'a str,\n"
            "}\n"
            "impl<'a> Store for Cache<'a> {}\n"
            "impl Store for Cache {}\n"
            "impl Cacheable for Cache {}\n"
            "pub fn pick<'a>(a: &'a str, b: &'a str) -> &'a str { a }\n"
            "pub fn after_lifetime() {}\n"
        ),
        "Strings.kt": (
            "package demo\n"
            'val tpl = """\n'
            "class FakeKotlinClass {}\n"
            "fun fakeKotlinFun() {}\n"
            '"""\n'
            "class RealKotlin {\n"
            "    fun realRun() {}\n"
            "}\n"
        ),
        "Strings.swift": (
            "import Foundation\n"
            'let tpl = """\n'
            "struct FakeSwift {}\n"
            "func fakeSwiftFunc() {}\n"
            '"""\n'
            "struct RealSwift {\n"
            "    func draw() {}\n"
            "}\n"
        ),
        "Strings.scala": (
            "package demo\n"
            'val tpl = """\n'
            "class FakeScala {}\n"
            "def fakeScalaDef(): Unit = ()\n"
            '"""\n'
            "class RealScala {\n"
            "  def execute(): Unit = ()\n"
            "}\n"
        ),
        "funcs.sh": (
            "#!/usr/bin/env bash\n"
            "function deploy_app {\n"
            "  echo deploying\n"
            "}\n"
            "function cleanup_app() {\n"
            "  echo cleaning\n"
            "}\n"
            "verify_app() {\n"
            "  echo verifying\n"
            "}\n"
        ),
    }

    for rel, content in fixtures.items():
        (tmp_path / rel).write_text(content, encoding="utf-8")

    result = scan_repository(tmp_path)
    mod_by_path = {m.path: m for m in result.modules}

    # Go raw backtick string must not emit fake declarations
    go_names = {s.name for s in mod_by_path["raw.go"].symbols}
    assert "RealServer" in go_names
    assert "RealHandler" in go_names
    assert "FakeRaw" not in go_names
    assert "FakeFunc" not in go_names

    # Rust lifetime tokens must not swallow the rest of the file,
    # and impl Trait for Cache must merge bases into a single SymbolInfo.
    rs_syms = mod_by_path["lifetimes.rs"].symbols
    rs_names = {s.name for s in rs_syms}
    assert "pick" in rs_names
    assert "after_lifetime" in rs_names
    cache_syms = [s for s in rs_syms if s.name == "Cache"]
    assert len(cache_syms) == 1
    assert set(cache_syms[0].bases) == {"Store", "Cacheable"}

    # Kotlin/Swift/Scala triple-quoted strings must not emit fake declarations
    kt_names = {s.name for s in mod_by_path["Strings.kt"].symbols}
    assert "RealKotlin" in kt_names and "realRun" in kt_names
    assert "FakeKotlinClass" not in kt_names and "fakeKotlinFun" not in kt_names

    sw_names = {s.name for s in mod_by_path["Strings.swift"].symbols}
    assert "RealSwift" in sw_names and "draw" in sw_names
    assert "FakeSwift" not in sw_names and "fakeSwiftFunc" not in sw_names

    sc_names = {s.name for s in mod_by_path["Strings.scala"].symbols}
    assert "RealScala" in sc_names and "execute" in sc_names
    assert "FakeScala" not in sc_names and "fakeScalaDef" not in sc_names

    # Shell supports all three function forms
    sh_names = {s.name for s in mod_by_path["funcs.sh"].symbols}
    assert {"deploy_app", "cleanup_app", "verify_app"}.issubset(sh_names)

    # Unsupported complexity metrics remain None (not fabricated zeros)
    for mod in result.modules:
        for sym in mod.symbols:
            assert sym.cyclomatic_complexity is None
            assert sym.nesting_depth is None


def test_malformed_structural_files_do_not_crash_scan(tmp_path: Path) -> None:
    malformed = {
        "broken.go": "package main\nfunc broken( { /* unclosed\nconst s = `unterminated",
        "broken.rs": "pub struct Broken<'a {\n    x: &'a str\n/* unclosed",
        "broken.cs": "namespace Broken { public class X : {{{",
        "broken.rb": "class Unclosed\n  def oops(a, b\n    'unterminated",
        "broken.kt": 'package x\nclass A {\n  val s = """unterminated',
        "broken.swift": "struct A { func b( { //",
        "broken.scala": "object A { def b(x: Int",
        "broken.sh": "function bad {\n  echo 'unterminated",
        "broken.sql": "CREATE TABLE incomplete (\n  id INT -- comment",
    }
    for rel, content in malformed.items():
        (tmp_path / rel).write_text(content, encoding="utf-8")

    result = scan_repository(tmp_path)
    assert len(result.modules) == len(malformed)
    assert result.stats.python_parse_failures == 0
