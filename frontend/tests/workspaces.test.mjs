import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

const root = path.resolve(import.meta.dirname, "..");

test("vite config defines manualChunks for code splitting", () => {
  const cfg = fs.readFileSync(path.join(root, "vite.config.ts"), "utf8");
  assert.match(cfg, /manualChunks/);
  assert.match(cfg, /three-vendor/);
  assert.match(cfg, /react-vendor/);
});

test("theme tokens define both dark default and light override", () => {
  const css = fs.readFileSync(path.join(root, "src/index.css"), "utf8");
  assert.match(css, /:root\s*\{/);
  assert.match(css, /html\[data-theme="light"\]/);
  assert.match(css, /color-scheme:\s*light/);
});

test("IntelligenceDrawer wires all Milestone 6 & 7 tabs with stale-response guard", () => {
  const drawer = fs.readFileSync(
    path.join(root, "src/components/IntelligenceDrawer.tsx"),
    "utf8"
  );
  for (const tab of [
    '"dependencies"',
    '"diff_impact"',
    '"coverage"',
    '"api_specs"',
    '"dataflow"',
    '"taint"',
    '"traces"',
  ]) {
    assert.ok(drawer.includes(tab), `Missing tab ${tab}`);
  }
  assert.match(drawer, /m6ScanAtRef/);
});

test("DataFlowExplorer discloses both edge and function display caps", () => {
  const df = fs.readFileSync(path.join(root, "src/components/DataFlowExplorer.tsx"), "utf8");
  assert.match(df, /filteredEdges\.length > 80/);
  assert.match(df, /filteredFunctions\.length > 200/);
});

test("TaintExplorer enforces advisory-only sanitizer copy", () => {
  const te = fs.readFileSync(path.join(root, "src/components/TaintExplorer.tsx"), "utf8");
  assert.match(te, /Advisory-Only Sanitizer Policy/);
  assert.match(te, /Advisory \(not cleared\)/);
});

test("API client exposes all Milestone 6 & 7 endpoints", () => {
  const client = fs.readFileSync(path.join(root, "src/api/client.ts"), "utf8");
  for (const ep of [
    "/api/intelligence/dataflow",
    "/api/intelligence/taint",
    "/api/intelligence/interproc",
    "/api/intelligence/trace",
    "/api/intelligence/dependencies",
    "/api/intelligence/diff-impact",
    "/api/intelligence/coverage",
    "/api/intelligence/api-specs",
  ]) {
    assert.ok(client.includes(ep), `Missing API endpoint ${ep}`);
  }
});

test("DataFlowExplorer exposes M10 resolution chains, strategy, ambiguity, and reasons", () => {
  const df = fs.readFileSync(path.join(root, "src/components/DataFlowExplorer.tsx"), "utf8");
  assert.match(df, /Resolution Chains/);
  assert.match(df, /resolution_chain/);
  assert.match(df, /resolution_strategy/);
  assert.match(df, /Candidates:/);
  assert.match(df, /c\.reason/);
});
