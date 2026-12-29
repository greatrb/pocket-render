"""Blender-side runner for Pocket Render jobs.

Invoked by Blender:
  blender --background --factory-startup --python-exit-code 1 \
    --python engine/run_job.py -- jobs/<id> out/<id> [expected-input-hash]
"""

from __future__ import annotations

import argparse
import json
import runpy
import shutil
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import bpy  # type: ignore

ENGINE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = ENGINE_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from engine.spec import (  # noqa: E402
    SpecError,
    compute_input_hash,
    load_limits,
    normalize_job,
)


class JobRunError(RuntimeError):
    """A Blender job could not be completed."""


def utc_now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def configure_render(
    scene: Any,
    width: int,
    height: int,
    samples: int,
    *,
    opaque: bool = False,
) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = 1.0
    scene.render.pixel_aspect_y = 1.0
    scene.render.use_border = False
    scene.render.use_crop_to_border = False
    scene.render.use_file_extension = False
    scene.render.use_stamp = False

    if opaque:
        scene.render.film_transparent = False

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.color_mode = (
        "RGBA" if scene.render.film_transparent else "RGB"
    )


def require_camera(scene: Any) -> None:
    if scene.camera is None:
        raise JobRunError("Rendering requires a scene camera")


def load_scene(job_dir: Path, job: dict[str, Any]) -> Any:
    scene_path = (job_dir / job["scene"]).resolve()
    if scene_path.suffix.lower() == ".py":
        try:
            runpy.run_path(str(scene_path), run_name="__main__")
        except SystemExit as exc:
            raise JobRunError(
                "scene.py called sys.exit(); scene scripts must return normally"
            ) from exc
    else:
        bpy.ops.wm.open_mainfile(filepath=str(scene_path))
    scene = bpy.context.scene
    if scene is None:
        raise JobRunError("The scene source did not leave an active Blender scene")
    return scene


def render_still(
    scene: Any,
    frame: int,
    output_path: Path,
    settings: dict[str, int],
) -> None:
    configure_render(
        scene,
        settings["width"],
        settings["height"],
        settings["samples"],
        opaque=False,
    )
    scene.frame_set(frame)
    scene.render.filepath = str(output_path)
    bpy.ops.render.render(write_still=True)
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise JobRunError(f"Blender did not write {output_path.name}")


def render_animation(
    scene: Any,
    animation: dict[str, int],
    settings: dict[str, int],
    out_dir: Path,
) -> tuple[Path, Path]:
    start = animation["start"]
    end = animation["end"]
    fps = animation["fps"]
    frame_count = end - start + 1

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise JobRunError("ffmpeg is required to encode animation.mp4")

    frames_dir = Path(tempfile.mkdtemp(prefix="pocket-render-frames-"))
    try:
        configure_render(
            scene,
            settings["width"],
            settings["height"],
            settings["samples"],
            opaque=True,
        )
        scene.render.fps = fps
        scene.render.fps_base = 1.0

        first_frame: Path | None = None
        for frame in range(start, end + 1):
            frame_path = frames_dir / f"frame-{frame:04d}.png"
            scene.frame_set(frame)
            scene.render.filepath = str(frame_path)
            bpy.ops.render.render(write_still=True)
            if not frame_path.is_file() or frame_path.stat().st_size == 0:
                raise JobRunError(f"Blender did not write frame {frame}")
            if first_frame is None:
                first_frame = frame_path

        if first_frame is None:
            raise JobRunError("Animation requested no frames")

        poster_path = out_dir / "poster.png"
        shutil.copyfile(first_frame, poster_path)

        video_path = out_dir / "animation.mp4"
        command = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-framerate",
            str(fps),
            "-start_number",
            str(start),
            "-i",
            str(frames_dir / "frame-%04d.png"),
            "-frames:v",
            str(frame_count),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-an",
            str(video_path),
        ]
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise JobRunError(f"ffmpeg failed to encode animation.mp4: {detail}")
        if not video_path.is_file() or video_path.stat().st_size == 0:
            raise JobRunError("ffmpeg did not write animation.mp4")
        return video_path, poster_path
    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)


def count_triangles(scene: Any) -> int:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    total = 0
    for obj in scene.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        try:
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            if mesh is None:
                continue
            try:
                mesh.calc_loop_triangles()
                total += len(mesh.loop_triangles)
            finally:
                evaluated.to_mesh_clear()
        except Exception:
            continue
    return total


def export_glb(
    scene: Any,
    output_path: Path,
    limits: dict[str, Any],
    warnings: list[str],
) -> tuple[int, int]:
    try:
        if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
    except Exception:
        pass

    triangles = count_triangles(scene)
    warn_at = limits["limits"]["glb_triangles_warn"]
    if triangles > warn_at:
        warnings.append(
            f"GLB has {triangles:,} triangles, above the {warn_at:,} triangle "
            "warning threshold for smooth phone previews"
        )

    result = bpy.ops.export_scene.gltf(
        filepath=str(output_path),
        export_format="GLB",
        use_selection=False,
        use_visible=True,
        export_apply=True,
        export_animations=True,
    )
    if "FINISHED" not in result:
        raise JobRunError("Blender did not finish the GLB export")
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise JobRunError("Blender did not write model.glb")

    size = output_path.stat().st_size
    max_bytes = limits["limits"]["glb_bytes"]
    if size > max_bytes:
        output_path.unlink(missing_ok=True)
        raise JobRunError(
            f"model.glb is {size} bytes, above the {max_bytes} byte limit; "
            "reduce geometry or texture size"
        )
    return triangles, size


def total_output_bytes(out_dir: Path) -> int:
    return sum(
        path.stat().st_size for path in out_dir.rglob("*") if path.is_file()
    )


def write_manifest(out_dir: Path, manifest: dict[str, Any]) -> None:
    target = out_dir / "manifest.json"
    temporary = out_dir / "manifest.json.tmp"
    temporary.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(target)


def run(job_arg: str, out_arg: str, expected_hash: str | None) -> None:
    limits = load_limits(PROJECT_ROOT)
    jobs_root = (PROJECT_ROOT / "jobs").resolve()
    workdir = Path.cwd().resolve()

    job_dir = Path(job_arg)
    if not job_dir.is_absolute():
        job_dir = workdir / job_dir
    job_dir = job_dir.resolve()
    if not job_dir.is_relative_to(jobs_root) or job_dir == jobs_root:
        raise SpecError("job_dir must be a folder inside jobs/")

    out_dir = Path(out_arg)
    if not out_dir.is_absolute():
        out_dir = workdir / out_dir
    out_dir = out_dir.resolve()
    out_root = (workdir / "out").resolve()
    if not out_dir.is_relative_to(out_root) or out_dir == out_root:
        raise SpecError("out_dir must be a folder inside the workspace out/ directory")

    job = normalize_job(job_dir, limits)
    input_hash = compute_input_hash(job_dir)
    if expected_hash and input_hash != expected_hash:
        raise SpecError(
            "Job inputs changed after selection; push again to render the new version"
        )

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = load_scene(job_dir, job)

        outputs: list[dict[str, Any]] = []
        warnings: list[str] = []
        still_settings = job["settings"]["still"]
        animation_settings = job["settings"]["animation"]

        if job["stills"] or job["animation"] is not None:
            require_camera(scene)

        if job["stills"]:
            stills_dir = out_dir / "stills"
            stills_dir.mkdir(parents=True, exist_ok=True)
            for frame in job["stills"]:
                name = f"still-{frame:04d}.png"
                still_path = stills_dir / name
                render_still(scene, frame, still_path, still_settings)
                outputs.append(
                    {
                        "type": "image",
                        "path": f"stills/{name}",
                        "frame": frame,
                        "width": still_settings["width"],
                        "height": still_settings["height"],
                        "bytes": still_path.stat().st_size,
                    }
                )

        if job["animation"] is not None:
            animation = job["animation"]
            video_path, poster_path = render_animation(
                scene, animation, animation_settings, out_dir
            )
            frame_count = animation["end"] - animation["start"] + 1
            outputs.append(
                {
                    "type": "video",
                    "path": video_path.name,
                    "poster": poster_path.name,
                    "frame_start": animation["start"],
                    "frame_end": animation["end"],
                    "frame_count": frame_count,
                    "fps": animation["fps"],
                    "duration": round(frame_count / animation["fps"], 3),
                    "width": animation_settings["width"],
                    "height": animation_settings["height"],
                    "bytes": video_path.stat().st_size,
                }
            )

        if job["export_glb"]:
            model_path = out_dir / "model.glb"
            triangles, model_bytes = export_glb(scene, model_path, limits, warnings)
            outputs.append(
                {
                    "type": "model",
                    "path": model_path.name,
                    "triangles": triangles,
                    "bytes": model_bytes,
                }
            )

        output_bytes = total_output_bytes(out_dir)
        max_output = limits["limits"]["output_bytes"]
        if output_bytes > max_output:
            raise JobRunError(
                f"Job output is {output_bytes} bytes, above the {max_output} byte "
                "limit; lower resolution, frame count, or model size"
            )

        manifest = {
            "schema": 1,
            "id": job["id"],
            "title": job["title"],
            "description": job["description"],
            "input_hash": input_hash,
            "revision": job["revision"],
            "scene": job["scene"],
            "blender_version": bpy.app.version_string,
            "rendered_at": utc_now(),
            "outputs": outputs,
            "warnings": warnings,
        }
        write_manifest(out_dir, manifest)
        print(
            f"Pocket Render: {job['id']} finished with {len(outputs)} output(s), "
            f"{output_bytes} bytes"
        )
    except Exception:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one Pocket Render Blender job")
    parser.add_argument("job_dir")
    parser.add_argument("out_dir")
    parser.add_argument("expected_hash", nargs="?")
    args = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    )

    try:
        run(args.job_dir, args.out_dir, args.expected_hash)
    except SystemExit:
        raise
    except Exception as exc:
        traceback.print_exc()
        print(f"Pocket Render error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
