#!/usr/bin/env python3
"""Remove render folders for deleted jobs and stale hidden render folders."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine.spec import JOB_ID_RE, SpecError  # noqa: E402


def prune(root: Path) -> list[str]:
    root = Path(root).resolve()
    renders_dir = root / "renders"
    if renders_dir.is_symlink():
        raise SpecError("renders/ must be a regular folder, not a symlink")
    if not renders_dir.is_dir():
        return []

    pruned: list[str] = []
    for child in sorted(renders_dir.iterdir(), key=lambda path: path.name):
        if child.is_symlink():
            child.unlink()
            continue
        if not child.is_dir():
            continue
        if child.name.startswith("."):
            shutil.rmtree(child)
            continue
        if not JOB_ID_RE.fullmatch(child.name):
            continue
        if not (root / "jobs" / child.name / "job.json").is_file():
            shutil.rmtree(child)
            pruned.append(child.name)
    return sorted(pruned)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository root")
    args = parser.parse_args()

    try:
        pruned = prune(Path(args.root))
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if pruned:
        print("Pruned renders for deleted jobs: " + ", ".join(pruned))
    else:
        print("No stale renders to prune.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
