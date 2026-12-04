"""Sync built frontend/dist assets into src/neuroverse/_static for packaging."""

from __future__ import annotations

import shutil
from pathlib import Path


def sync_static() -> Path:
    root = Path(__file__).resolve().parents[1]
    dist_dir = root / "frontend" / "dist"
    target_dir = root / "src" / "neuroverse" / "_static"

    if not (dist_dir / "index.html").is_file():
        raise FileNotFoundError(
            f"Frontend build output missing at {dist_dir}. "
            "Run 'cd frontend && npm ci && npm run build' first."
        )

    if target_dir.exists():
        shutil.rmtree(target_dir)
    shutil.copytree(dist_dir, target_dir)
    return target_dir


if __name__ == "__main__":
    dest = sync_static()
    print(f"Synced frontend assets to {dest}")
