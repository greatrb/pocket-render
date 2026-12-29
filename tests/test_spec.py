from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from engine.spec import (
    SpecError,
    compute_input_hash,
    find_pending_jobs,
    load_limits,
    manifest_is_current,
    normalize_job,
    safe_relative_path,
)

ROOT = Path(__file__).resolve().parents[1]
LIMITS = load_limits(ROOT)


def write_job(root: Path, payload: dict, scene_text: str = "value = 1\n") -> Path:
    job_dir = root / "jobs" / "demo"
    job_dir.mkdir(parents=True, exist_ok=True)
    base = {
        "title": "Demo job",
        "scene": "scene.py",
        "stills": [1],
        "export_glb": True,
    }
    base.update(payload)
    (job_dir / "job.json").write_text(json.dumps(base), encoding="utf-8")
    (job_dir / "scene.py").write_text(scene_text, encoding="utf-8")
    return job_dir


def write_current_manifest(root: Path, job_id: str, input_hash: str) -> None:
    render_dir = root / "renders" / job_id
    still = render_dir / "stills" / "still-0001.png"
    still.parent.mkdir(parents=True, exist_ok=True)
    still.write_bytes(b"png")
    manifest = {
        "schema": 1,
        "id": job_id,
        "title": "Demo job",
        "input_hash": input_hash,
        "outputs": [
            {
                "type": "image",
                "path": "stills/still-0001.png",
                "frame": 1,
                "width": 960,
                "height": 540,
                "bytes": 3,
            }
        ],
    }
    (render_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class SpecTests(unittest.TestCase):
    def test_normalizes_defaults_and_animation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            job_dir = write_job(
                root,
                {
                    "animation": {},
                    "settings": {"still": {"samples": 12}},
                },
            )
            job = normalize_job(job_dir, LIMITS)
            self.assertEqual(job["id"], "demo")
            self.assertEqual(job["stills"], [1])
            self.assertEqual(
                job["animation"], {"start": 1, "end": 24, "fps": 12}
            )
            self.assertEqual(job["settings"]["still"]["samples"], 12)
            self.assertEqual(job["settings"]["still"]["width"], 960)
            self.assertEqual(job["settings"]["animation"]["width"], 480)
            self.assertEqual(job["settings"]["animation"]["fps"], 12)
            self.assertTrue(job["export_glb"])

    def test_rejects_invalid_jobs(self) -> None:
        cases = [
            ("unknown key", {"mystery": True}),
            ("no outputs", {"stills": [], "export_glb": False}),
            ("too many animation frames", {"animation": {"start": 1, "end": 49}}),
            ("one frame animation", {"animation": {"start": 4, "end": 4}}),
            ("odd resolution", {"settings": {"still": {"width": 961}}}),
            ("too many samples", {"settings": {"still": {"samples": 65}}}),
            ("duplicate stills", {"stills": [1, 1]}),
            ("still frame too large", {"stills": [1000001]}),
            ("animation end too large", {"animation": {"start": 1000000, "end": 1000001}}),
            ("bad scene suffix", {"scene": "scene.txt"}),
            ("missing title", {"title": ""}),
        ]
        for label, payload in cases:
            with self.subTest(label=label):
                with tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    job_dir = write_job(root, payload)
                    if label == "bad scene suffix":
                        (job_dir / "scene.txt").write_text("x", encoding="utf-8")
                    with self.assertRaises(SpecError):
                        normalize_job(job_dir, LIMITS)

    def test_hash_and_pending_selection(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            job_dir = write_job(root, {})
            job = normalize_job(job_dir, LIMITS)
            digest = compute_input_hash(job_dir)
            self.assertEqual(len(digest), 64)
            self.assertTrue(find_pending_jobs(root, LIMITS))

            write_current_manifest(root, job["id"], digest)
            self.assertTrue(manifest_is_current(root, job["id"], digest))
            self.assertEqual(find_pending_jobs(root, LIMITS), [])

            (job_dir / "scene.py").write_text("value = 2\n", encoding="utf-8")
            new_digest = compute_input_hash(job_dir)
            self.assertNotEqual(digest, new_digest)
            pending = find_pending_jobs(root, LIMITS)
            self.assertEqual([item["id"] for item in pending], ["demo"])
            self.assertEqual(pending[0]["input_hash"], new_digest)

    def test_manifest_requires_existing_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            job_dir = write_job(root, {})
            digest = compute_input_hash(job_dir)
            write_current_manifest(root, "demo", digest)
            self.assertTrue(manifest_is_current(root, "demo", digest))
            (root / "renders" / "demo" / "stills" / "still-0001.png").unlink()
            self.assertFalse(manifest_is_current(root, "demo", digest))

    def test_safe_relative_paths(self) -> None:
        self.assertEqual(safe_relative_path("stills/a.png"), Path("stills/a.png"))
        self.assertIsNone(safe_relative_path("../secret"))
        self.assertIsNone(safe_relative_path("/etc/passwd"))
        self.assertIsNone(safe_relative_path("a\\b"))
        self.assertIsNone(safe_relative_path(""))

    def test_rejects_symlinked_job_folder(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            job_dir = write_job(root, {})
            link = root / "jobs" / "linked"
            try:
                link.symlink_to(job_dir, target_is_directory=True)
            except OSError:
                self.skipTest("symlinks are not available in this environment")
            with self.assertRaises(SpecError):
                normalize_job(link, LIMITS)
            with self.assertRaises(SpecError):
                find_pending_jobs(root, LIMITS)


if __name__ == "__main__":
    unittest.main()
