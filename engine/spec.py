"""Job validation, limits, hashing, and pending-job selection for Pocket Render."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
JOB_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
SCENE_SUFFIXES = {".py", ".blend"}
TOP_LEVEL_KEYS = {
    "title",
    "description",
    "scene",
    "stills",
    "animation",
    "export_glb",
    "revision",
    "settings",
}
SETTINGS_KEYS = {"still", "animation"}
STILL_SETTING_KEYS = {"width", "height", "samples"}
ANIMATION_SETTING_KEYS = {"width", "height", "samples", "fps"}
ANIMATION_KEYS = {"start", "end", "fps"}
OUTPUT_TYPES = {"image", "video", "model"}


class SpecError(ValueError):
    """A job or repository specification is invalid."""


def _require_dict(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SpecError(f"{label} must be a JSON object")
    return value


def _unknown_keys(mapping: dict[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise SpecError(f"{label} has unknown key(s): {', '.join(unknown)}")


def _int_value(value: Any, label: str, minimum: int, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SpecError(f"{label} must be an integer")
    if value < minimum:
        raise SpecError(f"{label} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise SpecError(f"{label} must be at most {maximum}")
    return value


def _dimension_pair(
    settings: dict[str, Any], caps: dict[str, Any], label: str
) -> tuple[int, int]:
    width = _int_value(settings.get("width"), f"{label}.width", 64, caps["width"])
    height = _int_value(settings.get("height"), f"{label}.height", 64, caps["height"])
    if width % 2 or height % 2:
        raise SpecError(f"{label} width and height must be even")
    return width, height


def load_limits(root: Path) -> dict[str, Any]:
    """Load and lightly validate engine/limits.json."""

    path = Path(root) / "engine" / "limits.json"
    try:
        limits = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SpecError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(limits, dict):
        raise SpecError("engine/limits.json must contain a JSON object")
    for section in ("defaults", "limits"):
        if not isinstance(limits.get(section), dict):
            raise SpecError(f"engine/limits.json is missing the {section!r} object")
    for section in ("defaults", "limits"):
        for kind in ("still", "animation"):
            if not isinstance(limits[section].get(kind), dict):
                raise SpecError(
                    f"engine/limits.json is missing {section}.{kind}"
                )
    for key in (
        "stills",
        "frame_max",
        "glb_bytes",
        "glb_triangles_warn",
        "output_bytes",
        "source_bytes",
    ):
        if key not in limits["limits"]:
            raise SpecError(f"engine/limits.json is missing limits.{key}")
    return limits


def _normalize_settings(raw: Any, limits: dict[str, Any]) -> dict[str, dict[str, int]]:
    if raw is None:
        raw = {}
    raw = _require_dict(raw, "settings")
    _unknown_keys(raw, SETTINGS_KEYS, "settings")

    defaults = limits["defaults"]
    caps = limits["limits"]

    still_raw = _require_dict(raw.get("still", {}), "settings.still")
    _unknown_keys(still_raw, STILL_SETTING_KEYS, "settings.still")
    still = {**defaults["still"], **still_raw}
    _dimension_pair(still, caps["still"], "settings.still")
    still["samples"] = _int_value(
        still.get("samples"), "settings.still.samples", 1, caps["still"]["samples"]
    )

    animation_raw = _require_dict(raw.get("animation", {}), "settings.animation")
    _unknown_keys(animation_raw, ANIMATION_SETTING_KEYS, "settings.animation")
    animation = {**defaults["animation"], **animation_raw}
    _dimension_pair(animation, caps["animation"], "settings.animation")
    animation["samples"] = _int_value(
        animation.get("samples"),
        "settings.animation.samples",
        1,
        caps["animation"]["samples"],
    )
    animation["fps"] = _int_value(
        animation.get("fps"),
        "settings.animation.fps",
        1,
        caps["animation"]["fps"],
    )
    return {"still": still, "animation": animation}


def _scan_job_files(job_dir: Path, limits: dict[str, Any]) -> list[Path]:
    """Return regular job files, rejecting symlinks and oversized job folders."""

    files: list[Path] = []
    total = 0
    max_bytes = limits["limits"]["source_bytes"]
    for dirpath, dirnames, filenames in os.walk(job_dir, followlinks=False):
        base = Path(dirpath)
        for name in dirnames:
            path = base / name
            if path.is_symlink():
                raise SpecError(
                    f"Job {job_dir.name} contains a symlink; use regular files only"
                )
        for name in filenames:
            path = base / name
            if path.is_symlink():
                raise SpecError(
                    f"Job {job_dir.name} contains a symlink; use regular files only"
                )
            if not path.is_file():
                continue
            total += path.stat().st_size
            if total > max_bytes:
                raise SpecError(
                    f"Job {job_dir.name} source exceeds {max_bytes} bytes"
                )
            files.append(path)
    files.sort(key=lambda path: path.relative_to(job_dir).as_posix())
    return files


def normalize_job(job_dir: Path, limits: dict[str, Any]) -> dict[str, Any]:
    """Validate jobs/<id>/job.json and return a normalized job description."""

    job_path = Path(job_dir)
    if job_path.is_symlink():
        raise SpecError(f"Job {job_path.name} must be a regular folder, not a symlink")
    job_id = job_path.name
    job_dir = job_path.resolve()
    if not job_dir.is_dir():
        raise SpecError(f"Job folder does not exist: {job_dir}")
    if not JOB_ID_RE.fullmatch(job_id):
        raise SpecError(
            f"Invalid job id {job_id!r}; use lowercase letters, digits and hyphens "
            "(1-48 characters)"
        )

    _scan_job_files(job_dir, limits)

    spec_path = job_dir / "job.json"
    if not spec_path.is_file():
        raise SpecError(f"jobs/{job_id} is missing job.json")
    try:
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SpecError(f"jobs/{job_id}/job.json is not valid JSON: {exc}") from exc
    raw = _require_dict(raw, f"jobs/{job_id}/job.json")
    _unknown_keys(raw, TOP_LEVEL_KEYS, "job.json")

    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        raise SpecError("job.json title must be a non-empty string")
    title = title.strip()
    if len(title) > 100:
        raise SpecError("job.json title must be at most 100 characters")

    description = raw.get("description", "")
    if not isinstance(description, str):
        raise SpecError("job.json description must be a string")
    description = description.strip()
    if len(description) > 500:
        raise SpecError("job.json description must be at most 500 characters")

    scene = raw.get("scene")
    if not isinstance(scene, str) or not scene.strip():
        raise SpecError("job.json scene must be a non-empty relative path")
    if "\\" in scene or "\x00" in scene:
        raise SpecError("job.json scene must use forward slashes")
    scene_rel = Path(scene)
    if scene_rel.is_absolute() or any(part in ("", ".", "..") for part in scene_rel.parts):
        raise SpecError("job.json scene must stay inside the job folder")
    raw_scene_path = job_dir / scene_rel
    if raw_scene_path.is_symlink():
        raise SpecError("job.json scene must be a regular file, not a symlink")
    scene_path = raw_scene_path.resolve()
    if not scene_path.is_relative_to(job_dir):
        raise SpecError("job.json scene must stay inside the job folder")
    if not scene_path.is_file():
        raise SpecError(f"Scene file not found: jobs/{job_id}/{scene_rel.as_posix()}")
    if scene_path.suffix.lower() not in SCENE_SUFFIXES:
        raise SpecError("job.json scene must be a .py or .blend file")

    frame_max = limits["limits"]["frame_max"]
    stills_raw = raw.get("stills", [])
    if not isinstance(stills_raw, list):
        raise SpecError("job.json stills must be an array of frame numbers")
    if len(stills_raw) > limits["limits"]["stills"]:
        raise SpecError(
            f"job.json stills may contain at most {limits['limits']['stills']} frames"
        )
    stills: list[int] = []
    for index, value in enumerate(stills_raw):
        frame = _int_value(value, f"stills[{index}]", 1, frame_max)
        if frame in stills:
            raise SpecError(f"job.json stills contains duplicate frame {frame}")
        stills.append(frame)
    stills.sort()

    settings = _normalize_settings(raw.get("settings"), limits)

    animation_raw = raw.get("animation")
    animation: dict[str, int] | None = None
    if animation_raw is not None:
        animation_obj = _require_dict(animation_raw, "animation")
        _unknown_keys(animation_obj, ANIMATION_KEYS, "animation")
        start = _int_value(animation_obj.get("start", 1), "animation.start", 1, frame_max)
        end = _int_value(animation_obj.get("end", 24), "animation.end", 1, frame_max)
        if end <= start:
            raise SpecError("animation.end must be greater than animation.start")
        frame_count = end - start + 1
        frame_cap = limits["limits"]["animation"]["frames"]
        if frame_count > frame_cap:
            raise SpecError(
                f"animation may contain at most {frame_cap} frames "
                f"(requested {frame_count})"
            )
        if "fps" in animation_obj:
            fps = _int_value(
                animation_obj["fps"],
                "animation.fps",
                1,
                limits["limits"]["animation"]["fps"],
            )
        else:
            fps = settings["animation"]["fps"]
        animation = {"start": start, "end": end, "fps": fps}

    export_glb = raw.get("export_glb", False)
    if not isinstance(export_glb, bool):
        raise SpecError("job.json export_glb must be true or false")

    if not stills and animation is None and not export_glb:
        raise SpecError(
            "job.json must request at least one output: stills, animation, or export_glb"
        )

    revision = raw.get("revision", 1)
    if isinstance(revision, bool) or not isinstance(revision, (int, str)):
        raise SpecError("job.json revision must be an integer or string")
    if isinstance(revision, int):
        if revision < 1:
            raise SpecError("job.json revision must be at least 1")
    else:
        revision = revision.strip()
        if not revision or len(revision) > 64:
            raise SpecError("job.json revision string must be 1-64 characters")

    return {
        "id": job_id,
        "title": title,
        "description": description,
        "scene": scene_rel.as_posix(),
        "stills": stills,
        "animation": animation,
        "export_glb": export_glb,
        "revision": revision,
        "settings": settings,
    }


def compute_input_hash(job_dir: Path) -> str:
    """Hash every regular file in a job folder, including relative paths."""

    job_path = Path(job_dir)
    if job_path.is_symlink():
        raise SpecError(f"Job {job_path.name} must be a regular folder, not a symlink")
    job_dir = job_path.resolve()
    if not job_dir.is_dir():
        raise SpecError(f"Job folder does not exist: {job_dir}")

    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(job_dir, followlinks=False):
        base = Path(dirpath)
        for name in list(dirnames) + filenames:
            path = base / name
            if path.is_symlink():
                raise SpecError(
                    f"Job {job_dir.name} contains a symlink; use regular files only"
                )
            if name in filenames and path.is_file():
                files.append(path)

    files.sort(key=lambda path: path.relative_to(job_dir).as_posix())
    digest = hashlib.sha256()
    digest.update(b"pocket-render-job-v1\0")
    for path in files:
        rel_bytes = path.relative_to(job_dir).as_posix().encode("utf-8")
        size = path.stat().st_size
        digest.update(len(rel_bytes).to_bytes(4, "big"))
        digest.update(rel_bytes)
        digest.update(size.to_bytes(8, "big"))
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
    return digest.hexdigest()


def safe_relative_path(value: Any) -> Path | None:
    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        return None
    path = Path(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        return None
    return path


def manifest_is_current(root: Path, job_id: str, input_hash: str) -> bool:
    """Return True when a committed render manifest matches the job and has files."""

    base = Path(root) / "renders" / job_id
    manifest_path = base / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    if not isinstance(manifest, dict):
        return False
    if manifest.get("schema") != SCHEMA_VERSION:
        return False
    if manifest.get("id") != job_id or manifest.get("input_hash") != input_hash:
        return False

    outputs = manifest.get("outputs")
    if not isinstance(outputs, list) or not outputs:
        return False

    base_resolved = base.resolve()
    for output in outputs:
        if not isinstance(output, dict):
            return False
        output_type = output.get("type")
        if output_type not in OUTPUT_TYPES:
            return False
        rel = safe_relative_path(output.get("path"))
        if rel is None:
            return False
        file_path = (base / rel).resolve()
        if not file_path.is_relative_to(base_resolved) or not file_path.is_file():
            return False
        if output_type == "video":
            poster_rel = safe_relative_path(output.get("poster"))
            if poster_rel is None:
                return False
            poster_path = (base / poster_rel).resolve()
            if (
                not poster_path.is_relative_to(base_resolved)
                or not poster_path.is_file()
            ):
                return False
    return True


def discover_jobs(root: Path, limits: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate and return every jobs/<id> folder in sorted id order."""

    jobs_dir = Path(root) / "jobs"
    if jobs_dir.is_symlink():
        raise SpecError("jobs/ must be a regular folder, not a symlink")
    if not jobs_dir.is_dir():
        return []
    jobs: list[dict[str, Any]] = []
    for child in sorted(jobs_dir.iterdir(), key=lambda path: path.name):
        if child.is_symlink():
            raise SpecError(
                f"jobs/{child.name} is a symlink; use a regular job folder"
            )
        if not child.is_dir() or child.name.startswith((".", "_")):
            continue
        if not (child / "job.json").is_file():
            raise SpecError(f"jobs/{child.name} is missing job.json")
        jobs.append(normalize_job(child, limits))
    return jobs


def find_pending_jobs(root: Path, limits: dict[str, Any]) -> list[dict[str, Any]]:
    """Return jobs whose input hash has no complete, matching render manifest."""

    root = Path(root).resolve()
    pending: list[dict[str, Any]] = []
    for job in discover_jobs(root, limits):
        digest = compute_input_hash(root / "jobs" / job["id"])
        if not manifest_is_current(root, job["id"], digest):
            pending.append(
                {
                    "id": job["id"],
                    "title": job["title"],
                    "input_hash": digest,
                }
            )
    return pending
