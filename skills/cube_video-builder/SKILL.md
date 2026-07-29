---
name: cube_video-builder
description: >-
  Video-to-cube component of the WowCube pipeline, invoked by cube_orchestrator
  (Video mode) — not a standalone user entry point. Use when the user asks to
  slice/cut a video into frames for the cube ("нарезать видео", "нарежь видео на
  кадры", "video to frames", "сделай видео для куба") and/or rebuild the
  app_video application from a video. Slices the video into the exact reference
  frame layout (frames_quad_20fps_121_<name>/), rebuilds the app_video assets
  preserving the structure and naming the build depends on, patches the frame
  count in the source, and runs the full build pipeline to a verified .oct.
---

# WowCube Video Builder

Turns a video file into a flashed-ready **`app_video`** package. The whole asset
contract is FIXED — it reproduces the reference folder
`frames_quad_20fps_121_IMG_5198/` exactly. **The only variable is the number of
frames** (video length); everything else (fps, sizes, folder names, file names)
is hard-coded because the app's source, the packer, and the `BMP_*` enum all
depend on it.

## The fixed contract (never change these)

| Property | Value |
|----------|-------|
| FPS | 20 |
| Canvas before quartering | 242×242 (scale-to-cover + center crop) |
| Quadrant frame size | 121×121 px |
| Frames folder | `frames_quad_20fps_121_<VIDEO_STEM>/` |
| Quadrant subfolders | `top_left/`, `top_right/`, `bottom_left/`, `bottom_right/` |
| Sliced frame names | `frame_0001.jpg` … `frame_NNNN.jpg` (4-digit, 1-based, JPEG) |
| Exported names | `art/exported/frame_{tl,tr,bl,br}_NNN.png` (3-digit, 1-based) + reserved `0.png` |
| Max frames | 999 (3-digit exported naming); the slicer trims longer videos |
| Target app | always the existing `app_video/` (new video replaces the old one) |

Each quadrant of the video plays on one of the four displays of every cube
plane: the app adds 4 looped animation sprites per plane at (±120, ±120), with
ranges `BMP_frame_<q>_001 … BMP_frame_<q>_<LAST>`. `<LAST>` is baked into
`app_video/src/app_video_demo.h`, which is why the pipeline must patch it for
every new video.

## When to Use

- `cube_orchestrator` routed here in **Video mode**: the user asked to slice a
  video into frames and/or assemble the video app
- Re-slicing with a different video, or re-running the asset/build steps after
  a partial run

## When NOT to Use

- Game design/implementation requests — that is the normal Build/Mod pipeline
- The user only wants generic video processing unrelated to `app_video`

## Prerequisites

- `ffmpeg` on PATH (Windows: `winget install Gyan.FFmpeg`)
- Python with `Pillow`, `numpy` (packer deps)
- The standard workspace layout: `app_video/`, `octavios/`,
  `OCT_wowcube-agent-skills/` as siblings
- For the final `.oct`: MSVC simulator toolchain + ARM device toolchain
  (`check_env.ps1` / `check_env.sh` from `wowcube-boilerplate`)

## Pipeline

Everything up to the builds is one deterministic script — **always run it
rather than slicing by hand**, so structure and naming can't drift:

```bash
python OCT_wowcube-agent-skills/scripts/video_to_app.py <video.mp4> \
    [--workspace <root>] [--slice-only] [--skip-pack] [--frames-dir <dir>]
```

What it does, in order:

1. **Slice** — ffmpeg at 20 fps, scale-to-cover 242×242, center crop, then
   quarter each frame into four 121×121 JPEGs →
   `frames_quad_20fps_121_<stem>/{top_left,top_right,bottom_left,bottom_right}/frame_NNNN.jpg`.
   Videos longer than 999 frames (~50 s) are trimmed with a warning.
2. **Convert** — wipes and rebuilds `app_video/art/exported/`:
   `top_left/frame_0001.jpg` → `frame_tl_001.png` (RGB, 121×121), etc., plus the
   reserved `0.png` copied from `art/0.png` (never generated from video).
3. **Patch source** — rewrites the four animation ranges in
   `app_video/src/app_video_demo.h` (`BMP_frame_xx_001, BMP_frame_xx_<LAST>`).
   Fails loudly if it doesn't find exactly 4 ranges.
4. **Pack** — runs the canonical `scripts/pack.py` (`--build-palette
   --build-ids --emit-raw`) → `art/packed/*.png` + `*.raw` + `pal.png` and
   `src/app_video_demo_ids.h`. Verifies the ids header actually contains
   `BMP_frame_<q>_<LAST>` for all four quadrants.

   > Do NOT use `scripts/pack_patched.py` — the copy in this repo is truncated
   > (no `__main__` guard) and exits silently doing nothing. `pack.py` is the
   > packer for this pipeline. Likewise the legacy `art/!pack.bat`
   > (`psd.exe`/`utils.exe`) is not part of this flow.

`--slice-only` stops after step 1 (e.g. the user just wants the frames).
`--frames-dir` skips slicing and ingests an existing `frames_quad_*` folder.

### ⏸ Checkpoint: assets ready (MANDATORY)

After the script finishes, STOP and report to the user: frames per quadrant,
the frames folder path, the patched `<LAST>` value, packed counts. Wait for
explicit approval before building — same discipline as every other
stage-boundary checkpoint in this pipeline.

### Step 5 — Rebuild the simulator (MANDATORY, run it YOURSELF — never skip)

The sim binary **embeds the ids/frame count of the video it was built for**. After
ANY re-slice the existing `bin/app_video.exe` is stale and will crash or silently
fail at launch (it looks for the old video's `BMP_frame_*` range in `art/packed/`).
This is the #1 "симулятор не запускается" cause.

Therefore the rebuild is NOT optional and NOT the user's job: immediately after
the assets checkpoint is approved, the agent runs the rebuild itself as part of
the pipeline — before telling the user anything is ready to launch:

```powershell
# Windows (from app_video/)
..\octavios\apps\build_sim.cmd
```
```bash
# Linux
cmake -S <workspace>/octavios -B app_video/build-sim -DAPP_DIR=app_video
cmake --build app_video/build-sim
```

If the agent's environment cannot run the toolchain (e.g. Linux sandbox without
MSVC), it must say so explicitly and hand the user the exact commands above as a
REQUIRED step — never present the old binary as launchable.

Launching the rebuilt sim for a visual check is optional (the video should play
on all six planes). Remember: a sim launch rewrites `app_video.oct` as
**asset-only**, so all sim testing happens BEFORE the device build.

### Step 6 — Device build → verified `.oct` (the deliverable)

Exactly the Stage 5 mechanism from `wowcube-boilerplate`:

```powershell
# Windows
powershell -File OCT_wowcube-agent-skills/scripts/build_device.ps1 -AppDir <workspace>/app_video
```
```bash
# Linux
bash OCT_wowcube-agent-skills/scripts/build_device.sh --app-dir <workspace>/app_video
```

This compiles the ARM target (`out/app_video.bin`), launches the sim once to
pack `app_video/app_video.oct`, and verifies the ARM code is actually embedded.
The task is not complete until it exits 0. **The device build must be the last
step** — never run the sim afterwards.

### ⏸ Final checkpoint

Report the absolute path to the verified package:

```
app_video/app_video.oct
```

## Failure modes

| Symptom | Cause / fix |
|---------|-------------|
| Pack step prints nothing, exits 0 | You ran `pack_patched.py` — use `pack.py` (the script already does) |
| `expected 4 BMP_frame ranges` | `app_video_demo.h` layout changed — restore the 4 `addSpriteWithAnim(BMP_frame_<q>_001, BMP_frame_<q>_NNN, ...)` lines or patch manually |
| Sim crashes at launch | Assets not packed / stale `_ids.h` in `src/` — re-run the script (it always syncs ids into `src/`) |
| Sim doesn't start / dies right after a re-slice | Stale `bin/app_video.exe` built for the PREVIOUS video (frame count/ids baked into the binary) — rebuild the sim (Step 5); rebuild is mandatory after every slice |
| `.oct` dead on the cube | It was rewritten by a sim run after the device build — re-run `build_device.*` last |
| Frames look squashed | Source video aspect far from square; the contract is scale-to-cover + center crop — pre-crop the video if a different framing is wanted |
