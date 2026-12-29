#!/usr/bin/env python3
"""Build the static Pocket Render gallery and copy referenced renders."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine.spec import (  # noqa: E402
    JOB_ID_RE,
    OUTPUT_TYPES,
    SpecError,
    safe_relative_path,
)


class GalleryError(SpecError):
    """A committed render manifest cannot be published."""


def _url_for(job_id: str, rel: Path) -> str:
    return "renders/" + quote(f"{job_id}/{rel.as_posix()}", safe="/")


def _manifest_path(job_id: str, rel_value: Any, label: str) -> tuple[Path, Path]:
    rel = safe_relative_path(rel_value)
    if rel is None:
        raise GalleryError(f"Render {job_id} has an invalid {label}")
    return rel, Path(*rel.parts)


def collect_jobs(root: Path) -> tuple[list[dict[str, Any]], set[str]]:
    root = Path(root).resolve()
    renders_dir = root / "renders"
    jobs: list[dict[str, Any]] = []
    files: set[str] = set()

    if not renders_dir.is_dir():
        return jobs, files

    for job_dir in sorted(renders_dir.iterdir(), key=lambda path: path.name):
        if not job_dir.is_dir() or job_dir.name.startswith("."):
            continue
        manifest_path = job_dir / "manifest.json"
        if not manifest_path.is_file():
            continue
        job_id = job_dir.name
        if not JOB_ID_RE.fullmatch(job_id):
            raise GalleryError(f"Invalid render folder name: {job_id!r}")
        if not (root / "jobs" / job_id / "job.json").is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise GalleryError(f"Render {job_id} has an unreadable manifest: {exc}") from exc
        if not isinstance(manifest, dict):
            raise GalleryError(f"Render {job_id} manifest is not an object")
        if manifest.get("id") != job_id:
            raise GalleryError(f"Render {job_id} manifest has a mismatched id")
        if manifest.get("schema") != 1:
            raise GalleryError(
                f"Render {job_id} uses unsupported schema {manifest.get('schema')!r}"
            )

        outputs = manifest.get("outputs")
        if not isinstance(outputs, list) or not outputs:
            raise GalleryError(f"Render {job_id} has no outputs")

        base = job_dir.resolve()
        stills: list[dict[str, Any]] = []
        videos: list[dict[str, Any]] = []
        models: list[dict[str, Any]] = []

        def require_file(rel_value: Any, label: str) -> Path:
            rel, _ = _manifest_path(job_id, rel_value, label)
            source = (job_dir / rel).resolve()
            if not source.is_relative_to(base) or not source.is_file():
                raise GalleryError(
                    f"Render {job_id} is missing {rel.as_posix()}"
                )
            files.add(f"{job_id}/{rel.as_posix()}")
            return rel

        for output in outputs:
            if not isinstance(output, dict):
                raise GalleryError(f"Render {job_id} has a malformed output")
            output_type = output.get("type")
            if output_type not in OUTPUT_TYPES:
                raise GalleryError(
                    f"Render {job_id} has unknown output type {output_type!r}"
                )
            rel = require_file(output.get("path"), "output path")
            url = _url_for(job_id, rel)

            if output_type == "image":
                stills.append(
                    {
                        "url": url,
                        "width": output.get("width"),
                        "height": output.get("height"),
                        "frame": output.get("frame"),
                    }
                )
            elif output_type == "video":
                poster_rel = require_file(output.get("poster"), "video poster")
                videos.append(
                    {
                        "url": url,
                        "poster": _url_for(job_id, poster_rel),
                        "width": output.get("width"),
                        "height": output.get("height"),
                        "frameCount": output.get("frame_count"),
                        "fps": output.get("fps"),
                        "duration": output.get("duration"),
                    }
                )
            else:
                models.append(
                    {
                        "url": url,
                        "triangles": output.get("triangles"),
                        "bytes": output.get("bytes"),
                    }
                )

        title = manifest.get("title")
        if not isinstance(title, str) or not title.strip():
            title = job_id
        description = manifest.get("description")
        if not isinstance(description, str):
            description = ""
        rendered_at = manifest.get("rendered_at")
        if not isinstance(rendered_at, str):
            rendered_at = ""
        warnings = manifest.get("warnings")
        if not isinstance(warnings, list):
            warnings = []

        jobs.append(
            {
                "id": job_id,
                "title": title.strip(),
                "description": description.strip(),
                "rendered_at": rendered_at,
                "blender_version": manifest.get("blender_version"),
                "stills": stills,
                "videos": videos,
                "models": models,
                "warnings": [str(item) for item in warnings],
            }
        )

    jobs.sort(
        key=lambda job: (job.get("rendered_at", ""), job.get("title", "")),
        reverse=True,
    )
    return jobs, files


def build(root: Path, out_dir: Path) -> int:
    root = Path(root).resolve()
    gallery_source = root / "gallery"
    if not (gallery_source / "index.html").is_file():
        raise GalleryError("gallery/index.html is missing")

    jobs, files = collect_jobs(root)

    out_dir = Path(out_dir).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(
        gallery_source,
        out_dir,
        ignore=shutil.ignore_patterns(".DS_Store", "__pycache__"),
    )

    for rel_text in sorted(files):
        source = root / "renders" / rel_text
        destination = out_dir / "renders" / rel_text
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    data = {
        "generated_at": datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "jobs": jobs,
    }
    (out_dir / "gallery.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return len(jobs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--out", default="_site", help="output site folder")
    args = parser.parse_args()

    try:
        count = build(Path(args.root), Path(args.out))
    except GalleryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Built gallery with {count} render(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
