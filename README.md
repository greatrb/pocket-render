# Pocket Render

Headless Blender in the cloud, driven from your phone. Drop a small job folder into `jobs/` — a `job.json` and a Blender Python script — push it, and GitHub Actions renders stills, a short animation and a GLB export for you. Nothing runs on the device and there is no server to keep alive; the results are committed back under `renders/` and published as a static gallery you open in a browser.

- **Free on a public repository.** Blender 4.5.18 renders with Cycles on GitHub's hosted Ubuntu runners. No GPU, no API keys, no hosting bill.
- **Three outputs from one job.** Stills up to 1280×720, a short H.264 MP4, and a GLB model.
- **Only changed jobs render.** Each job folder is hashed; an unchanged job is skipped and its previous output kept.
- **Sized for a phone.** The demo job — one still, a 2-second animation and a GLB — finishes in under 3 minutes on a free runner, Blender download included.

## Fork it and run your own

The whole pipeline lives in the repository, so a fork is a complete render farm of your own, with its own gallery.

1. **Fork** this repository on GitHub (on the repo page: **Fork → Create fork**).
2. In your fork, open **Settings → Actions → General → Workflow permissions** and pick **Read and write permissions**. The workflow commits its render outputs back to your repository, so it needs this.
3. Still in your fork, open **Settings → Pages** and set **Build and deployment → Source** to **GitHub Actions**.
4. Optional: delete the bundled `jobs/demo` and `renders/demo` folders to start with an empty gallery.
5. Add your own job folder (see [Make a render](#make-a-render) below) and push it. In FreeMilk, edit the files under `jobs/` and push from **Files → branch button → Push**; on a computer, `git add`, `git commit`, `git push`.
6. Watch **Actions → Render jobs** in your fork. When the run goes green, your gallery is at:

   `https://<your-github-username>.github.io/pocket-render/`

The push is what starts the render — nothing needs to be triggered by hand. Renders use the ordinary Actions minutes of a public repository, and public repositories do not run out of them.

This copy's gallery is at `https://greatrb.github.io/pocket-render/`.

## Make a render

A job is one folder under `jobs/`, named for the job — for example `jobs/coffee-cup/` — holding:

- `job.json` — what to render.
- `scene.py` — builds the scene with Blender's Python API, or
- `scene.blend` — an existing scene file instead of `scene.py`.
- Any textures or models the scene needs, inside the same folder.

Commit and push anything under `jobs/**`. The workflow checks every job, renders only the jobs whose files changed, commits the results, and redeploys the gallery.

### Example `job.json`

```json
{
  "title": "Pocket Render Demo",
  "description": "A floating cube, an orbit ring, and a plinth.",
  "scene": "scene.py",
  "stills": [1],
  "animation": { "start": 1, "end": 24, "fps": 12 },
  "export_glb": true,
  "revision": 1
}
```

That produces `stills/still-0001.png`, `animation.mp4` and `model.glb` under `renders/<job-id>/`.

| Field | Meaning |
| --- | --- |
| `title` (required) | 1–100 characters, shown in the gallery. |
| `description` (optional) | Up to 500 characters, shown in the gallery. |
| `scene` (required) | A `.py` or `.blend` file inside the job folder. |
| `stills` (optional) | Frame numbers, up to 8. Each becomes `stills/still-NNNN.png`. |
| `animation` (optional) | `start`, `end`, `fps`; defaults to frames 1–24 at 12 fps when the object is empty. At least two frames. |
| `export_glb` (optional, default `false`) | Exports visible scene objects to `model.glb`. |
| `revision` (optional) | Change this number or string to force a rerender. |
| `settings` (optional) | Override render sizes, sample counts and animation fps. |

At least one of `stills`, `animation` or `export_glb` must produce output. Unknown keys are rejected so a typo fails before Blender starts.

### Scene scripts

`scene.py` runs inside Blender with `__name__ == "__main__"`. Build objects in `bpy.context.scene` at the top level, or call a builder at the bottom:

```python
import bpy

if __name__ == "__main__":
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, 1))
```

The runner resets Blender to an empty factory scene before running the script, applies Cycles CPU render settings, and writes the requested outputs. Rendering needs a scene camera. For `.blend` files, pack the textures or keep them inside the job folder.

## Limits

Defaults and caps live in `engine/limits.json`.

| Item | Default | Cap |
| --- | --- | --- |
| Still | 960×540, 32 samples | 1280×720, 64 samples |
| Animation | 480×270, 24 samples, 12 fps | 640×360, 48 samples, 48 frames, 24 fps |
| Stills per job | — | 8 |
| GLB size | — | 20 MB |
| Triangle warning | — | 100,000 triangles |
| Output per job | — | 25 MB |
| Source job folder | — | 100 MB |
| Frame numbers | — | 1,000,000 |
| Workflow render timeout | — | 20 minutes |

Rendering is **Cycles on CPU** because GitHub-hosted runners have no GPU; EEVEE and GPU rendering are not supported. Animations are encoded as opaque H.264 MP4 with `faststart`; stills can keep a transparent background.

## How results are published

Each render produces `renders/<job-id>/manifest.json` plus the requested files. The manifest stores the input hash, Blender version, output list and GLB triangle count. The prepare step hashes the whole job folder and skips a job whose manifest and files already match.

Each workflow run:

1. Validates every job and runs the Python checks in `tests/`.
2. Renders changed jobs on separate runners, at most two at a time.
3. Merges their artifacts into `renders/<job-id>/` and commits once.
4. Removes renders for deleted jobs and builds `_site/`, then deploys it to GitHub Pages.

Deleting a `jobs/<id>/` folder removes its render from the gallery the next time the workflow runs (push a change under `jobs/` or run **Render jobs** manually). A separate **Checks** workflow runs the Python tests, a JavaScript syntax check and a gallery build on pushes and pull requests that touch code, tools, tests, gallery or jobs.

If any render fails, nothing from that run is committed or deployed. Fix the job, change its files (or bump `revision`), and push again. The gallery loads images lazily, video metadata on demand, and its vendored model-viewer only when **Load 3D preview** is tapped. Every gallery URL is relative, so the site works at any address.

## Project layout

- `jobs/` — job definitions and scene sources; `jobs/demo/` is the smoke test.
- `engine/` — job validation, limits, and the Blender-side runner.
- `tools/` — job selection, artifact merging, render pruning, gallery building, Blender install.
- `gallery/` — static gallery source and vendored model-viewer.
- `renders/` — committed render results and manifests.
- `tests/` — Python checks run before every render workflow.

## Troubleshooting

- **Publish fails with a permissions error:** set **Workflow permissions** to **Read and write permissions** (fork step 2), then rerun the workflow.
- **Pages deploy says Pages is not enabled:** set the Pages source to **GitHub Actions** (fork step 3), then rerun.
- **A job did not rerender:** its input hash still matches. Change a file or bump `revision`.
- **A job fails before Blender starts:** read the prepare log; validation usually names the bad key, limit or missing file.
- **Blender runs out of time or a file exceeds a limit:** reduce resolution, samples, frame count, geometry or texture size.
- **The GLB is empty or missing objects:** make sure the objects are visible and in the active scene; hidden objects are not exported.

## License

MIT — see [LICENSE](LICENSE).

Not included in this version: phone-side Blender, a web job launcher, automatic pushes, paid render services, a prompt-to-3D generator, or validation of pull requests before merge.
