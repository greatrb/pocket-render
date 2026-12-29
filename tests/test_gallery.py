from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.build_gallery import GalleryError, build, collect_jobs
from tools.merge_renders import merge
from tools.prune_renders import prune

ROOT = Path(__file__).resolve().parents[1]


def make_manifest(input_hash: str = "a" * 64) -> dict:
    return {
        "schema": 1,
        "id": "demo",
        "title": "Demo job",
        "description": "A test render",
        "input_hash": input_hash,
        "blender_version": "4.5.18",
        "rendered_at": "2026-01-02T03:04:05Z",
        "outputs": [
            {
                "type": "image",
                "path": "stills/still-0001.png",
                "frame": 1,
                "width": 960,
                "height": 540,
                "bytes": 3,
            },
            {
                "type": "video",
                "path": "animation.mp4",
                "poster": "poster.png",
                "width": 480,
                "height": 270,
                "frame_count": 24,
                "fps": 12,
                "duration": 2.0,
                "bytes": 3,
            },
            {
                "type": "model",
                "path": "model.glb",
                "triangles": 1234,
                "bytes": 3,
            },
        ],
        "warnings": [],
    }


def write_job_marker(root: Path, job_id: str = "demo") -> None:
    job_dir = root / "jobs" / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "job.json").write_text("{}", encoding="utf-8")


def write_render(base: Path, manifest: dict) -> None:
    (base / "stills").mkdir(parents=True, exist_ok=True)
    (base / "stills" / "still-0001.png").write_bytes(b"png")
    (base / "poster.png").write_bytes(b"png")
    (base / "animation.mp4").write_bytes(b"mp4")
    (base / "model.glb").write_bytes(b"glb")
    (base / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class GalleryTests(unittest.TestCase):
    def test_collect_and_build_gallery(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_job_marker(root)
            write_render(root / "renders" / "demo", make_manifest())
            gallery = root / "gallery"
            gallery.mkdir()
            (gallery / "index.html").write_text("<html></html>", encoding="utf-8")

            jobs, files = collect_jobs(root)
            self.assertEqual(len(jobs), 1)
            job = jobs[0]
            self.assertEqual(job["id"], "demo")
            self.assertEqual(job["stills"][0]["url"], "renders/demo/stills/still-0001.png")
            self.assertEqual(job["videos"][0]["poster"], "renders/demo/poster.png")
            self.assertEqual(job["models"][0]["triangles"], 1234)
            self.assertIn("demo/model.glb", files)

            out = root / "_site"
            count = build(root, out)
            self.assertEqual(count, 1)
            self.assertTrue((out / "index.html").is_file())
            self.assertTrue((out / "renders" / "demo" / "model.glb").is_file())
            data = json.loads((out / "gallery.json").read_text(encoding="utf-8"))
            self.assertEqual(data["jobs"][0]["id"], "demo")

    def test_empty_gallery_builds(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            gallery = root / "gallery"
            gallery.mkdir()
            (gallery / "index.html").write_text("<html></html>", encoding="utf-8")
            out = root / "_site"
            self.assertEqual(build(root, out), 0)
            data = json.loads((out / "gallery.json").read_text(encoding="utf-8"))
            self.assertEqual(data["jobs"], [])

    def test_missing_output_fails_build(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_job_marker(root)
            write_render(root / "renders" / "demo", make_manifest())
            (root / "renders" / "demo" / "model.glb").unlink()
            with self.assertRaises(GalleryError):
                collect_jobs(root)

    def test_render_for_deleted_job_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest()
            manifest["id"] = "orphan"
            write_render(root / "renders" / "orphan", manifest)
            jobs, files = collect_jobs(root)
            self.assertEqual(jobs, [])
            self.assertEqual(files, set())

    def test_prune_removes_deleted_jobs_and_stale_temp_folders(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_job_marker(root)
            write_render(root / "renders" / "demo", make_manifest())
            orphan_manifest = make_manifest()
            orphan_manifest["id"] = "orphan"
            write_render(root / "renders" / "orphan", orphan_manifest)
            stale = root / "renders" / ".demo.old"
            stale.mkdir()

            self.assertEqual(prune(root), ["orphan"])
            self.assertTrue((root / "renders" / "demo" / "manifest.json").is_file())
            self.assertFalse((root / "renders" / "orphan").exists())
            self.assertFalse(stale.exists())

    def test_merge_replaces_old_render(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old = root / "renders" / "demo"
            old.mkdir(parents=True)
            (old / "old.txt").write_text("old", encoding="utf-8")

            artifact = root / "artifacts" / "render-demo"
            write_render(artifact, make_manifest())
            updated = merge(root, root / "artifacts")
            self.assertEqual(updated, ["demo"])
            self.assertFalse((old / "old.txt").exists())
            self.assertTrue((old / "model.glb").is_file())
            self.assertTrue((old / "manifest.json").is_file())

    def test_merge_ignores_stray_hidden_folders(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifact = root / "artifacts" / "render-demo"
            write_render(artifact, make_manifest())
            (root / "artifacts" / ".partial").mkdir()
            self.assertEqual(merge(root, root / "artifacts"), ["demo"])

    def test_merge_rejects_bad_artifact_name(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifact = root / "artifacts" / "render-other"
            write_render(artifact, make_manifest())
            with self.assertRaises(Exception):
                merge(root, root / "artifacts")


if __name__ == "__main__":
    unittest.main()
