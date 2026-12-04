# Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                      # unit + integration + CLI tests (examples/ are used as fixtures)
pytest --cov=neuroverse
ruff check . && ruff format src
mypy
python -m build             # sdist + wheel
```

VS Code: open the folder; `.vscode/` configures pytest and Ruff.

Conventions: type hints everywhere (mypy strict); models are frozen; no fake data outside tests; new facts need
evidence; new behaviour needs tests, including hostile-input cases. Tests build repositories in `tmp_path`
via `tests/helpers.py::make_repo`.

## M1 acceptance checklist
1. `neuroverse scan <repo>` yields JSON + graph.  2. Honours `.gitignore`, skips `node_modules`/venvs, stays in root.
3. Syntax errors/unreadable files don't crash the scan.  4. Every edge has evidence; all health unknown.
5. Target repository unchanged (tests compare a hash/mtime snapshot).  6. Tests, Ruff and MyPy clean.
