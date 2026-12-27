"""Quantitative accuracy evaluation harness for NEUROVERSE 2.2.0.

Measures ground-truth call attribution precision/recall across Python, JS, and all
11 call-extracting structural adapters, plus API match precision and prototype safety.
"""

from __future__ import annotations

from pathlib import Path

from neuroverse import Project
from neuroverse.models.routes import MatchStatus

CALL_FIXTURES: dict[str, tuple[str, dict[str, set[str]]]] = {
    "order.py": (
        "def process_order():\n"
        "    validate_order()\n"
        "    save_order()\n\n"
        "def validate_order():\n"
        "    check_inventory()\n",
        {
            "process_order": {"validate_order", "save_order"},
            "validate_order": {"check_inventory"},
        },
    ),
    "order.js": (
        "export function processOrder() {\n"
        "  validateOrder();\n"
        "  saveOrder();\n"
        "}\n"
        "export function validateOrder() {\n"
        "  checkInventory();\n"
        "}\n",
        {
            "processOrder": {"validateOrder", "saveOrder"},
            "validateOrder": {"checkInventory"},
        },
    ),
    "order.go": (
        "package order\n"
        "func ProcessOrder() {\n"
        "    validateOrder()\n"
        "    saveOrder()\n"
        "}\n"
        "func validateOrder() {\n"
        "    checkInventory()\n"
        "}\n",
        {
            "ProcessOrder": {"validateOrder", "saveOrder"},
            "validateOrder": {"checkInventory"},
        },
    ),
    "order.rs": (
        "pub fn process_order() {\n"
        "    validate_order();\n"
        "    save_order();\n"
        "}\n"
        "fn validate_order() {\n"
        "    check_inventory();\n"
        "}\n",
        {
            "process_order": {"validate_order", "save_order"},
            "validate_order": {"check_inventory"},
        },
    ),
    "Order.java": (
        "package order;\n"
        "public class Order {\n"
        "  public void processOrder() {\n"
        "    validateOrder();\n"
        "    saveOrder();\n"
        "  }\n"
        "  public void validateOrder() {\n"
        "    checkInventory();\n"
        "  }\n"
        "}\n",
        {
            "processOrder": {"validateOrder", "saveOrder"},
            "validateOrder": {"checkInventory"},
        },
    ),
    "order.c": (
        "int process_order(void) {\n"
        "    validate_order();\n"
        "    save_order();\n"
        "    return 0;\n"
        "}\n"
        "int validate_order(void) {\n"
        "    check_inventory();\n"
        "    return 1;\n"
        "}\n",
        {
            "process_order": {"validate_order", "save_order"},
            "validate_order": {"check_inventory"},
        },
    ),
    "order.cpp": (
        "class Order {\n"
        "public:\n"
        "  void processOrder() {\n"
        "    validateOrder();\n"
        "    saveOrder();\n"
        "  }\n"
        "  void validateOrder() {\n"
        "    checkInventory();\n"
        "  }\n"
        "};\n",
        {
            "processOrder": {"validateOrder", "saveOrder"},
            "validateOrder": {"checkInventory"},
        },
    ),
    "Order.cs": (
        "namespace Demo {\n"
        "  public class Order {\n"
        "    public void ProcessOrder() {\n"
        "      ValidateOrder();\n"
        "      SaveOrder();\n"
        "    }\n"
        "    public void ValidateOrder() {\n"
        "      CheckInventory();\n"
        "    }\n"
        "  }\n"
        "}\n",
        {
            "ProcessOrder": {"ValidateOrder", "SaveOrder"},
            "ValidateOrder": {"CheckInventory"},
        },
    ),
    "order.php": (
        "<?php\n"
        "class Order {\n"
        "  public function processOrder() {\n"
        "    validateOrder();\n"
        "    saveOrder();\n"
        "  }\n"
        "  public function validateOrder() {\n"
        "    checkInventory();\n"
        "  }\n"
        "}\n",
        {
            "processOrder": {"validateOrder", "saveOrder"},
            "validateOrder": {"checkInventory"},
        },
    ),
    "order.rb": (
        "class Order\n"
        "  def process_order\n"
        "    validate_order()\n"
        "    save_order()\n"
        "  end\n"
        "  def validate_order\n"
        "    check_inventory()\n"
        "  end\n"
        "end\n",
        {
            "process_order": {"validate_order", "save_order"},
            "validate_order": {"check_inventory"},
        },
    ),
    "Order.kt": (
        "package demo\n"
        "class Order {\n"
        "  fun processOrder() {\n"
        "    validateOrder()\n"
        "    saveOrder()\n"
        "  }\n"
        "  fun validateOrder() {\n"
        "    checkInventory()\n"
        "  }\n"
        "}\n",
        {
            "processOrder": {"validateOrder", "saveOrder"},
            "validateOrder": {"checkInventory"},
        },
    ),
    "Order.swift": (
        "struct Order {\n"
        "  func processOrder() {\n"
        "    validateOrder()\n"
        "    saveOrder()\n"
        "  }\n"
        "  func validateOrder() {\n"
        "    checkInventory()\n"
        "  }\n"
        "}\n",
        {
            "processOrder": {"validateOrder", "saveOrder"},
            "validateOrder": {"checkInventory"},
        },
    ),
    "Order.scala": (
        "package demo\n"
        "class Order {\n"
        "  def processOrder(): Unit = {\n"
        "    validateOrder()\n"
        "    saveOrder()\n"
        "  }\n"
        "  def validateOrder(): Unit = {\n"
        "    checkInventory()\n"
        "  }\n"
        "}\n",
        {
            "processOrder": {"validateOrder", "saveOrder"},
            "validateOrder": {"checkInventory"},
        },
    ),
}


def test_call_attribution_precision_and_recall(tmp_path: Path) -> None:
    for rel, (content, _) in CALL_FIXTURES.items():
        (tmp_path / rel).write_text(content, encoding="utf-8")

    result = Project(tmp_path).scan()
    mod_by_path = {m.path: m for m in result.modules}

    tp = 0
    fp = 0
    fn = 0
    for rel, (_, expected_map) in CALL_FIXTURES.items():
        mod = mod_by_path[rel]
        syms = {s.name: set(s.calls) for s in mod.symbols}
        for fn_name, expected_calls in expected_map.items():
            assert fn_name in syms, f"Missing symbol {fn_name} in {rel}"
            actual = syms[fn_name]
            tp += len(actual & expected_calls)
            fp += len(actual - expected_calls)
            fn += len(expected_calls - actual)
            assert actual == expected_calls, (
                f"{rel}:{fn_name} expected {sorted(expected_calls)}, got {sorted(actual)}"
            )

    precision = tp / (tp + fp)
    recall = tp / (tp + fn)
    assert precision == 1.0
    assert recall == 1.0
    assert fp == 0
    assert fn == 0


def test_expression_bodies_and_abstract_declarations(tmp_path: Path) -> None:
    (tmp_path / "Expr.cs").write_text(
        "namespace D {\n"
        "  public class Svc {\n"
        "    public int Compute(int x) => Helper(x);\n"
        "    public int Helper(int x) => x;\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    (tmp_path / "Expr.kt").write_text(
        "package d\nfun a() = helper()\nfun helper() = other()\n",
        encoding="utf-8",
    )
    (tmp_path / "Expr.scala").write_text(
        "package d\nclass S {\n  def a(): Int = helper()\n  def helper(): Int = 1\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "Unclosed.go").write_text(
        "package p\nfunc broken() {\n    neverLeak()\n",
        encoding="utf-8",
    )
    res = Project(tmp_path).scan()
    by_path = {m.path: m for m in res.modules}

    cs = {s.name: set(s.calls) for s in by_path["Expr.cs"].symbols}
    assert cs["Compute"] == {"Helper"}
    assert cs["Helper"] == set()

    kt = {s.name: set(s.calls) for s in by_path["Expr.kt"].symbols}
    assert kt["a"] == {"helper"}
    assert kt["helper"] == {"other"}

    sc = {s.name: set(s.calls) for s in by_path["Expr.scala"].symbols}
    assert sc["a"] == {"helper"}
    assert sc["helper"] == set()

    go = {s.name: set(s.calls) for s in by_path["Unclosed.go"].symbols}
    assert go["broken"] == set()


def test_api_match_precision_ground_truth(tmp_path: Path) -> None:
    (tmp_path / "api.py").write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        '@app.get("/api/orders")\n'
        "def list_orders():\n"
        "    return []\n",
        encoding="utf-8",
    )
    (tmp_path / "client.ts").write_text(
        'export const a = () => fetch("/api/orders");\n'
        'export const b = () => fetch("/api/orders", { method: "DELETE" });\n'
        'export const c = () => fetch("/api/missing");\n',
        encoding="utf-8",
    )
    res = Project(tmp_path).scan()
    statuses = [m.status for m in res.api.matches]
    assert statuses.count(MatchStatus.CONFIRMED) == 1
    assert statuses.count(MatchStatus.METHOD_MISMATCH) == 1
