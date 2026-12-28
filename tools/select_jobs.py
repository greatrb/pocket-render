#!/usr/bin/env python3
"""Select jobs that need rendering and emit a GitHub Actions matrix."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine.spec import SpecError, find_pending_jobs, load_limits  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository root")
    args = parser.parse_args()

    try:
        root = Path(args.root).resolve()
        limits = load_limits(root)
        pending = find_pending_jobs(root, limits)
        if len(pending) > 256:
            raise SpecError(
                "More than 256 jobs are pending; commit them in smaller batches"
            )

        matrix = {
            "include": [
                {"id": job["id"], "input_hash": job["input_hash"]}
                for job in pending
            ]
        }
        has_jobs = "true" if pending else "false"
        matrix_json = json.dumps(matrix, separators=(",", ":"))

        github_output = os.environ.get("GITHUB_OUTPUT")
        if github_output:
            with Path(github_output).open("a", encoding="utf-8") as handle:
                handle.write(f"has_jobs={has_jobs}\n")
                handle.write(f"matrix={matrix_json}\n")
        else:
            print(f"has_jobs={has_jobs}")
            print(f"matrix={matrix_json}")

        if pending:
            titles = ", ".join(job["id"] for job in pending)
            print(f"{len(pending)} pending job(s): {titles}")
        else:
            print("No pending jobs; current gallery will be republished.")
        return 0
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
