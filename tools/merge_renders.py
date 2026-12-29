#!/usr/bin/env python3
"""Replace renders/<id> folders with validated artifacts from a render run."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine.spec import (  # noqa: E402
    JOB_ID_RE,
    OUTPUT_TYPES,
    SCHEMA_VERSION,
    SpecError,
    safe_relative_path,
)


def _copy_referenced(
    artifact_dir: Path,
    target_dir: Path,
    manifest: dict[str, Any],
) -> None:
    outputs = manifest.get("outputs")
    if not isinstance(outputs, list) or not outputs:
        raise SpecError(f"Artifact {artifact_dir.name} has no outputs")

    artifact_root = artifact_dir.resolve()
    copied: set[Path] = set()

    def copy_file(value: Any, label: str) -> None:
        rel = safe_relative_path(value)
        if rel is None:
            raise SpecError(f"Artifact {artifact_dir.name} has invalid {label}")
        if rel in copied:
            return
        source = (artifact_dir / rel).resolve()
        if not source.is_relative_to(artifact_root) or not source.is_file():
            raise SpecError(
                f"Artifact {artifact_dir.name} is missing {rel.as_posix()}"
            )
        destination = target_dir / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        copied.add(rel)

    for output in outputs:
        if not isinstance(output, dict):
            raise SpecError(f"Artifact {artifact_dir.name} has a malformed output")
        output_type = output.get("type")
        if output_type not in OUTPUT_TYPES:
            raise SpecError(
                f"Artifact {artifact_dir.name} has unknown output type {output_type!r}"
            )
        copy_file(output.get("path"), "output path")
        if output_type == "video":
            copy_file(output.get("poster"), "video poster")


def merge(root: Path, artifacts_dir: Path) -> list[str]:
    root = Path(root).resolve()
    artifacts_dir = Path(artifacts_dir).resolve()
    if not artifacts_dir.is_dir():
        raise SpecError(f"Artifacts directory not found: {artifacts_dir}")

    artifact_dirs = sorted(
        path
        for path in artifacts_dir.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    )
    if not artifact_dirs:
        raise SpecError("No render artifacts were downloaded")

    renders_dir = root / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    updated: list[str] = []

    for artifact_dir in artifact_dirs:
        manifest_path = artifact_dir / "manifest.json"
        if not manifest_path.is_file():
            raise SpecError(f"Artifact {artifact_dir.name} is missing manifest.json")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise SpecError(
                f"Artifact {artifact_dir.name} has an unreadable manifest: {exc}"
            ) from exc
        if not isinstance(manifest, dict):
            raise SpecError(f"Artifact {artifact_dir.name} manifest is not an object")
        if manifest.get("schema") != SCHEMA_VERSION:
            raise SpecError(
                f"Artifact {artifact_dir.name} uses unsupported schema "
                f"{manifest.get('schema')!r}"
            )

        job_id = manifest.get("id")
        if not isinstance(job_id, str) or not JOB_ID_RE.fullmatch(job_id):
            raise SpecError(f"Artifact {artifact_dir.name} has an invalid job id")
        if artifact_dir.name != f"render-{job_id}":
            raise SpecError(
                f"Artifact folder {artifact_dir.name} does not match job {job_id}"
            )
        input_hash = manifest.get("input_hash")
        if not isinstance(input_hash, str) or len(input_hash) != 64:
            raise SpecError(f"Artifact {artifact_dir.name} has an invalid input hash")

        temporary = Path(
            tempfile.mkdtemp(prefix=f".{job_id}.", dir=renders_dir)
        )
        try:
            _copy_referenced(artifact_dir, temporary, manifest)
            shutil.copy2(manifest_path, temporary / "manifest.json")
            destination = renders_dir / job_id
            if destination.exists():
                shutil.rmtree(destination)
            temporary.rename(destination)
        except Exception:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
        updated.append(job_id)

    return sorted(set(updated))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument(
        "--artifacts", default="artifacts", help="downloaded artifacts folder"
    )
    args = parser.parse_args()

    try:
        updated = merge(Path(args.root), Path(args.artifacts))
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print("Merged render outputs: " + ", ".join(updated))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
