# Pocket Render

Headless Blender for a phone-sized workflow.

Pocket Render runs Blender on GitHub Actions, not on the iPhone. FreeMilk writes a job, you push it from FreeMilk, and the workflow renders stills, a short animation, and a GLB export. Finished files are committed under `renders/` and published as a small static gallery on GitHub Pages.

Blender has no iOS build, so the phone only authors job files and views the results.

## First-time setup

Do these two repository settings once before relying on the gallery:

1. **Settings → Actions → General → Workflow permissions**: select **Read and write permissions**.
2. **Settings → Pages → Build and deployment → Source**: select **GitHub Actions**.

The first workflow run may fail at the publish step until these settings exist. Enable them, open the **Actions** tab, and re-run the latest **Render jobs** workflow. A rerun with no pending jobs republishes the current gallery without rendering again.

The gallery is served at:

`https://vindeezies-ai-fromclaude.github.io/pocket-render/`

## Make a render

Ask FreeMilk to create or edit a folder under `jobs/`, for example `jobs/coffee-cup/`:

- `job.json` describes the outputs.
- `scene.py` builds the scene with Blender's Python API, or
- `scene.blend` supplies an existing scene instead of `scene.py`.
- Any textures or models belong inside that same job folder.

Commit and push from FreeMilk. A push that touches `jobs/**` starts **Render jobs**. The workflow checks all jobs, renders only jobs whose files changed, commits the results, and redeploys the gallery.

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

Fields:

- `title` (required): 1-100 characters.
- `description` (optional): up to 500 characters, shown in the gallery.
- `scene` (required): a `.py` or `.blend` file inside the job folder.
- `stills` (optional): frame numbers, up to 8. Each becomes `stills/still-NNNN.png`.
- `animation` (optional): `start`, `end`, and `fps`; defaults to frames 1-24 at 12 fps when the object is empty. At least two frames are required.
- `export_glb` (optional, default `false`): exports visible scene objects to `model.glb`.
- `revision` (optional): change this number or string to force a rerender.
- `settings` (optional): override render sizes, sample counts, and animation fps.

At least one of `stills`, `animation`, or `export_glb` must produce output. Unknown keys are rejected so typos fail early.

### Scene scripts

`scene.py` is executed inside Blender with `__name__ == "__main__"`. Create objects in `bpy.context.scene` at top level, or call a builder at the bottom:

```python
import bpy

if __name__ == "__main__":
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, 1))
```

The runner resets Blender to an empty factory scene before executing the script, applies Cycles CPU render settings, and writes the requested outputs. Rendering needs a scene camera. For `.blend` files, pack textures or keep them inside the job folder.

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
| Workflow render timeout | — | 20 minutes |

Rendering uses **Cycles on CPU** because GitHub-hosted runners do not provide a GPU. EEVEE and GPU rendering are not supported. Animations are encoded as opaque H.264 MP4 with `faststart`; stills can keep a transparent background.

## How results are published

Each render produces `renders/<job-id>/manifest.json` plus the requested files. A manifest stores the input hash, Blender version, output list, and GLB triangle count. The prepare step hashes the whole job folder and skips a job when its manifest and files already match.

The workflow:

1. Validates every job and runs the Python checks.
2. Renders changed jobs on separate runners, at most two at a time.
3. Merges their artifacts into `renders/<job-id>/` and commits once.
4. Builds `_site/` and deploys it to GitHub Pages.

If any render fails, nothing from that run is committed or deployed. Fix the job, change its files (or bump `revision`), and push again. The gallery loads images lazily, video metadata on demand, and its vendored model-viewer only when **Load 3D preview** is tapped.

## Project layout

- `jobs/` — job definitions and scene sources; `jobs/demo/` is the smoke test.
- `engine/` — job validation, limits, and the Blender-side runner.
- `tools/` — job selection, artifact merging, gallery building, Blender install.
- `gallery/` — static gallery source and vendored model-viewer.
- `renders/` — committed render results and manifests.
- `tests/` — Python checks run before every render workflow.

## Troubleshooting

- **Publish fails with a permissions error:** enable workflow read/write permissions, then rerun the workflow.
- **Pages deploy says Pages is not enabled:** set the Pages source to **GitHub Actions**, then rerun.
- **A job did not rerender:** its input hash still matches. Change a file or bump `revision`.
- **A job fails before Blender starts:** read the prepare log; validation usually names the bad key, limit, or missing file.
- **Blender runs out of time or a file exceeds a limit:** reduce resolution, samples, frame count, geometry, or texture size.
- **The GLB is empty or missing objects:** make sure objects are visible and inside the active scene; hidden objects are not exported.

Not included in this version: phone-side Blender, a web job launcher, automatic pushes, paid render services, or a prompt-to-3D generator.
