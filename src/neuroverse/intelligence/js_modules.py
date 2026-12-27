"""Static module, export, re-export, CommonJS, and literal dynamic-import graph for JS/TS/TSX.

Zero target code execution, zero host module imports, zero network access. All module paths
remain strictly contained within the repository-relative POSIX path set ``known_paths``.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from neuroverse.analyzers.tree_sitter_js import _node_text

MAX_REEXPORT_DEPTH = 12
MAX_MODULE_NODES = 2000

_RESOLVE_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")


def strip_quotes(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"', "`"):
        return s[1:-1]
    return s


def is_string_literal(node: Any) -> bool:
    if node is None:
        return False
    if node.type == "string":
        return True
    if node.type == "template_string":
        return not any(ch.type == "template_substitution" for ch in node.children)
    return False


def resolve_relative_module(from_path: str, spec: str, known_paths: set[str]) -> str | None:
    """Resolve a relative JS/TS module specifier strictly within ``known_paths``."""
    if not spec.startswith("."):
        return None
    base_dir = str(PurePosixPath(from_path).parent)
    joined = (
        posixpath.normpath(spec)
        if base_dir == "."
        else posixpath.normpath(posixpath.join(base_dir, spec))
    )
    if joined.startswith("..") or joined.startswith("/"):
        return None
    if joined in known_paths:
        return joined
    for ext in _RESOLVE_EXTS:
        cand = joined + ext
        if cand in known_paths:
            return cand
    for ext in _RESOLVE_EXTS:
        cand = posixpath.join(joined, f"index{ext}")
        if cand in known_paths:
            return cand
    return None


@dataclass(frozen=True, slots=True)
class ModuleExports:
    """Statically observed exports for a single JS/TS/TSX module."""

    path: str
    named: dict[str, str] = field(default_factory=dict)  # exported_name -> local_name
    default_local: str | None = None
    reexports: dict[str, tuple[str, str]] = field(
        default_factory=dict
    )  # exported_name -> (target_path, target_export_name_or_default)
    star_reexports: tuple[str, ...] = ()  # target_paths for `export * from ...`
    namespace_reexports: dict[str, str] = field(default_factory=dict)  # alias -> target_path
    cjs_module_export: str | None = None  # `module.exports = ident`
    cjs_named: dict[str, str] = field(default_factory=dict)  # exported -> local_name


@dataclass(frozen=True, slots=True)
class ResolvedExport:
    status: str  # "resolved" | "ambiguous" | "unresolved" | "unsupported"
    function_id: str | None = None
    candidates: tuple[str, ...] = ()
    chain: tuple[str, ...] = ()
    strategy: str = "direct"
    reason: str | None = None
    truncated: bool = False


def extract_module_exports(root: Any, rel_path: str, known_paths: set[str]) -> ModuleExports:
    """Extract ES module exports, re-exports, star/namespace re-exports, and CommonJS exports."""
    named: dict[str, str] = {}
    default_local: str | None = None
    reexports: dict[str, tuple[str, str]] = {}
    star_reexports: list[str] = []
    namespace_reexports: dict[str, str] = {}
    cjs_module_export: str | None = None
    cjs_named: dict[str, str] = {}

    for ch in root.children:
        if ch.type == "export_statement":
            is_default = any(tok.type == "default" for tok in ch.children)
            source_n = ch.child_by_field_name("source")
            target_path = (
                resolve_relative_module(rel_path, strip_quotes(_node_text(source_n)), known_paths)
                if source_n is not None
                else None
            )
            ns_export = next((c for c in ch.children if c.type == "namespace_export"), None)
            if ns_export is not None and target_path is not None:
                alias_id = next((c for c in ns_export.children if c.type == "identifier"), None)
                if alias_id is not None:
                    namespace_reexports[_node_text(alias_id)] = target_path
                continue
            has_star = any(tok.type == "*" for tok in ch.children)
            if has_star and target_path is not None:
                star_reexports.append(target_path)
                continue

            for sub in ch.children:
                if sub.type == "function_declaration":
                    name_n = sub.child_by_field_name("name")
                    if name_n is not None:
                        nm = _node_text(name_n)
                        named[nm] = nm
                        if is_default:
                            default_local = nm
                elif sub.type in ("lexical_declaration", "variable_declaration"):
                    for decl in sub.children:
                        if decl.type == "variable_declarator":
                            n_node = decl.child_by_field_name("name")
                            if n_node is not None and n_node.type == "identifier":
                                nm = _node_text(n_node)
                                named[nm] = nm
                                if is_default:
                                    default_local = nm
                elif sub.type == "identifier" and is_default:
                    default_local = _node_text(sub)
                elif sub.type == "export_clause":
                    for spec in sub.children:
                        if spec.type != "export_specifier":
                            continue
                        orig_n = spec.child_by_field_name("name")
                        alias_n = spec.child_by_field_name("alias")
                        if orig_n is None:
                            continue
                        orig_nm = _node_text(orig_n)
                        export_nm = _node_text(alias_n) if alias_n is not None else orig_nm
                        if source_n is not None:
                            if target_path is not None:
                                reexports[export_nm] = (target_path, orig_nm)
                        else:
                            named[export_nm] = orig_nm
        elif ch.type == "expression_statement":
            expr = ch.named_children[0] if ch.named_children else None
            if expr is None or expr.type != "assignment_expression":
                continue
            left = expr.child_by_field_name("left")
            right = expr.child_by_field_name("right")
            if left is None or right is None:
                continue
            left_txt = _node_text(left).strip()
            if left_txt == "module.exports":
                # Reassigning module.exports supersedes prior named exports
                cjs_named.clear()
                cjs_module_export = None
                if right.type == "identifier":
                    cjs_module_export = _node_text(right)
                elif right.type == "object":
                    for prop in right.named_children:
                        if prop.type == "shorthand_property_identifier":
                            nm = _node_text(prop)
                            cjs_named[nm] = nm
                        elif prop.type == "pair":
                            k_n = prop.child_by_field_name("key")
                            v_n = prop.child_by_field_name("value")
                            if k_n is not None and v_n is not None and v_n.type == "identifier":
                                cjs_named[_node_text(k_n)] = _node_text(v_n)
            elif left_txt.startswith("exports.") or left_txt.startswith("module.exports."):
                prop_name = left_txt.split(".", 2)[-1]
                if right.type == "identifier" and "." not in prop_name:
                    cjs_named[prop_name] = _node_text(right)

    return ModuleExports(
        path=rel_path,
        named=named,
        default_local=default_local,
        reexports=reexports,
        star_reexports=tuple(dict.fromkeys(star_reexports)),
        namespace_reexports=namespace_reexports,
        cjs_module_export=cjs_module_export,
        cjs_named=cjs_named,
    )


def resolve_export(
    mod_path: str,
    export_name: str,
    exports_by_path: dict[str, ModuleExports],
    local_funcs: dict[str, dict[str, str]],
    *,
    _visited: frozenset[tuple[str, str]] = frozenset(),
    _depth: int = 0,
    _chain: tuple[str, ...] = (),
) -> ResolvedExport:
    """Resolve an exported symbol (incl. multi-level barrels, star, default, CommonJS)."""
    key = (mod_path, export_name)
    cur_chain = _chain + (f"{mod_path}:{export_name}",)
    if key in _visited:
        return ResolvedExport(
            status="unresolved",
            chain=cur_chain,
            strategy="cycle",
            reason="Cyclic re-export chain detected.",
        )
    if _depth >= MAX_REEXPORT_DEPTH:
        return ResolvedExport(
            status="unresolved",
            chain=cur_chain,
            strategy="depth-limit",
            reason=f"Exceeded MAX_REEXPORT_DEPTH={MAX_REEXPORT_DEPTH}.",
            truncated=True,
        )
    exp = exports_by_path.get(mod_path)
    if exp is None:
        return ResolvedExport(
            status="unresolved",
            chain=cur_chain,
            strategy="missing-module",
            reason="Target module not found in repository.",
        )

    locals_here = local_funcs.get(mod_path, {})
    next_visited = _visited | {key}

    # 1. Default export
    if export_name == "default":
        if exp.default_local and exp.default_local in locals_here:
            return ResolvedExport(
                status="resolved",
                function_id=locals_here[exp.default_local],
                candidates=(locals_here[exp.default_local],),
                chain=cur_chain,
                strategy="direct-default" if _depth == 0 else "barrel-default",
            )
        if exp.cjs_module_export and exp.cjs_module_export in locals_here:
            return ResolvedExport(
                status="resolved",
                function_id=locals_here[exp.cjs_module_export],
                candidates=(locals_here[exp.cjs_module_export],),
                chain=cur_chain,
                strategy="cjs-module-exports",
            )
        if "default" in exp.reexports:
            tgt_p, tgt_name = exp.reexports["default"]
            return resolve_export(
                tgt_p,
                tgt_name,
                exports_by_path,
                local_funcs,
                _visited=next_visited,
                _depth=_depth + 1,
                _chain=cur_chain,
            )

    # 2. Direct named export
    if export_name in exp.named:
        local_nm = exp.named[export_name]
        if local_nm in locals_here:
            return ResolvedExport(
                status="resolved",
                function_id=locals_here[local_nm],
                candidates=(locals_here[local_nm],),
                chain=cur_chain,
                strategy="direct" if _depth == 0 else "barrel",
            )

    # 3. CommonJS named export
    if export_name in exp.cjs_named:
        local_nm = exp.cjs_named[export_name]
        if local_nm in locals_here:
            return ResolvedExport(
                status="resolved",
                function_id=locals_here[local_nm],
                candidates=(locals_here[local_nm],),
                chain=cur_chain,
                strategy="cjs-named",
            )

    # 4. Explicit named/aliased/default re-export
    if export_name in exp.reexports:
        tgt_p, tgt_name = exp.reexports[export_name]
        res = resolve_export(
            tgt_p,
            tgt_name,
            exports_by_path,
            local_funcs,
            _visited=next_visited,
            _depth=_depth + 1,
            _chain=cur_chain,
        )
        if res.status == "resolved":
            return ResolvedExport(
                status="resolved",
                function_id=res.function_id,
                candidates=res.candidates,
                chain=res.chain,
                strategy="barrel" if _depth == 0 else res.strategy,
                truncated=res.truncated,
            )
        return res

    # 5. Star re-exports (`export * from ...`) with strict ambiguity detection
    if exp.star_reexports:
        hits: list[ResolvedExport] = []
        any_truncated = False
        for tgt_p in exp.star_reexports:
            res = resolve_export(
                tgt_p,
                export_name,
                exports_by_path,
                local_funcs,
                _visited=next_visited,
                _depth=_depth + 1,
                _chain=cur_chain,
            )
            any_truncated = any_truncated or res.truncated
            if res.status in ("resolved", "ambiguous"):
                hits.append(res)
        unique_ids = sorted({c for h in hits for c in h.candidates if c})
        if len(unique_ids) == 1:
            return ResolvedExport(
                status="resolved",
                function_id=unique_ids[0],
                candidates=tuple(unique_ids),
                chain=hits[0].chain,
                strategy="star-reexport",
                truncated=any_truncated,
            )
        if len(unique_ids) > 1:
            return ResolvedExport(
                status="ambiguous",
                candidates=tuple(unique_ids),
                chain=cur_chain,
                strategy="star-reexport",
                reason=f"Multiple `export *` sources export '{export_name}': {unique_ids}",
                truncated=any_truncated,
            )
        if any_truncated:
            return ResolvedExport(
                status="unresolved",
                chain=cur_chain,
                strategy="depth-limit",
                truncated=True,
            )

    return ResolvedExport(
        status="unresolved",
        chain=cur_chain,
        strategy="not-exported",
        reason=f"Export '{export_name}' not found in {mod_path}.",
    )


def extract_import_bindings(
    root: Any,
    rel_path: str,
    known_paths: set[str],
    exports_by_path: dict[str, ModuleExports],
    local_funcs: dict[str, dict[str, str]],
) -> tuple[dict[str, ResolvedExport], dict[str, str]]:
    """Return ``(direct_bindings, namespace_bindings)`` for ES, CommonJS, and literal import()."""
    direct: dict[str, ResolvedExport] = {}
    namespaces: dict[str, str] = {}

    def _bind_require(decl_name: Any, call_node: Any) -> None:
        args_n = call_node.child_by_field_name("arguments")
        if args_n is None or not args_n.named_children:
            return
        first_arg = args_n.named_children[0]
        if not is_string_literal(first_arg):
            return
        target_path = resolve_relative_module(
            rel_path, strip_quotes(_node_text(first_arg)), known_paths
        )
        if target_path is None:
            return
        if decl_name.type == "identifier":
            local_alias = _node_text(decl_name)
            exp = exports_by_path.get(target_path)
            if exp and exp.cjs_module_export:
                res = resolve_export(target_path, "default", exports_by_path, local_funcs)
                if res.status in ("resolved", "ambiguous"):
                    direct[local_alias] = res
            namespaces[local_alias] = target_path
        elif decl_name.type == "object_pattern":
            exp_obj = exports_by_path.get(target_path)
            for prop in decl_name.named_children:
                if prop.type == "shorthand_property_identifier_pattern":
                    nm = _node_text(prop)
                    if exp_obj is not None and nm in exp_obj.namespace_reexports:
                        namespaces[nm] = exp_obj.namespace_reexports[nm]
                    else:
                        direct[nm] = resolve_export(target_path, nm, exports_by_path, local_funcs)
                elif prop.type == "pair_pattern":
                    k_n = prop.child_by_field_name("key")
                    v_n = prop.child_by_field_name("value")
                    if k_n is not None and v_n is not None and v_n.type == "identifier":
                        orig_nm = _node_text(k_n)
                        alias_nm = _node_text(v_n)
                        if exp_obj is not None and orig_nm in exp_obj.namespace_reexports:
                            namespaces[alias_nm] = exp_obj.namespace_reexports[orig_nm]
                        else:
                            direct[alias_nm] = resolve_export(
                                target_path, orig_nm, exports_by_path, local_funcs
                            )

    def _walk_for_bindings(node: Any) -> None:
        for ch in node.children:
            if ch.type == "import_statement":
                source_n = ch.child_by_field_name("source")
                if source_n is None:
                    continue
                spec = strip_quotes(_node_text(source_n))
                target_path = resolve_relative_module(rel_path, spec, known_paths)
                if target_path is None:
                    continue
                for sub in ch.children:
                    if sub.type != "import_clause":
                        continue
                    for item in sub.children:
                        if item.type == "identifier":
                            direct[_node_text(item)] = resolve_export(
                                target_path, "default", exports_by_path, local_funcs
                            )
                        elif item.type == "namespace_import":
                            ns_id = next((c for c in item.children if c.type == "identifier"), None)
                            if ns_id is not None:
                                namespaces[_node_text(ns_id)] = target_path
                        elif item.type == "named_imports":
                            for sp in item.children:
                                if sp.type != "import_specifier":
                                    continue
                                orig_n = sp.child_by_field_name("name")
                                alias_n = sp.child_by_field_name("alias")
                                if orig_n is None:
                                    continue
                                orig_nm = _node_text(orig_n)
                                local_nm = _node_text(alias_n) if alias_n is not None else orig_nm
                                exp_obj = exports_by_path.get(target_path)
                                if exp_obj is not None and orig_nm in exp_obj.namespace_reexports:
                                    namespaces[local_nm] = exp_obj.namespace_reexports[orig_nm]
                                else:
                                    direct[local_nm] = resolve_export(
                                        target_path, orig_nm, exports_by_path, local_funcs
                                    )
            elif ch.type in ("lexical_declaration", "variable_declaration"):
                for decl in ch.children:
                    if decl.type != "variable_declarator":
                        continue
                    n_node = decl.child_by_field_name("name")
                    v_node = decl.child_by_field_name("value")
                    if n_node is None or v_node is None:
                        continue
                    val = v_node
                    if val.type == "await_expression":
                        val = next((c for c in val.children if c.type != "await"), val)
                    if val.type == "call_expression":
                        fn_n = val.child_by_field_name("function")
                        if fn_n is None:
                            continue
                        fn_txt = _node_text(fn_n).strip()
                        if fn_txt == "require":
                            _bind_require(n_node, val)
                        elif fn_txt == "import" and n_node.type == "identifier":
                            args_n = val.child_by_field_name("arguments")
                            if args_n and args_n.named_children:
                                first_arg = args_n.named_children[0]
                                if is_string_literal(first_arg):
                                    tgt = resolve_relative_module(
                                        rel_path, strip_quotes(_node_text(first_arg)), known_paths
                                    )
                                    if tgt is not None:
                                        namespaces[_node_text(n_node)] = tgt
            elif ch.type in (
                "function_declaration",
                "export_statement",
                "statement_block",
                "method_definition",
                "arrow_function",
                "function_expression",
            ):
                _walk_for_bindings(ch)

    _walk_for_bindings(root)
    return direct, namespaces
