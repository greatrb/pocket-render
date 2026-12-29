from __future__ import annotations

import py_compile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_FILES = [
    "engine/spec.py",
    "engine/run_job.py",
    "tools/select_jobs.py",
    "tools/merge_renders.py",
    "tools/build_gallery.py",
    "tools/prune_renders.py",
    "jobs/demo/scene.py",
]


class SyntaxTests(unittest.TestCase):
    def test_python_files_compile(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            for index, relative in enumerate(PYTHON_FILES):
                with self.subTest(file=relative):
                    py_compile.compile(
                        str(ROOT / relative),
                        cfile=str(Path(temp) / f"{index}.pyc"),
                        doraise=True,
                    )


if __name__ == "__main__":
    unittest.main()
