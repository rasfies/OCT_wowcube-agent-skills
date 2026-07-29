#!/usr/bin/env python3
"""
video_to_app.py — WowCube video-app pipeline (slice + assets + source patch + pack).

Turns a video file into the asset set of the existing `app_video` application,
reproducing EXACTLY the reference layout of `frames_quad_20fps_121_IMG_5198/`:

  frames_quad_20fps_121_<VIDEO_STEM>/
      top_left/     frame_0001.jpg .. frame_NNNN.jpg   (121x121, 4-digit, 1-based)
      top_right/    ...
      bottom_left/  ...
      bottom_right/ ...

Then (unless --slice-only):
  1. Rebuilds app_video/art/exported/ as frame_{tl,tr,bl,br}_NNN.png
     (121x121 RGB PNG, 3-digit, 1-based) + the reserved 0.png.
  2. Patches the last-frame constants in app_video/src/app_video_demo.h
     (BMP_frame_xx_001, BMP_frame_xx_<LAST>) to the new frame count.
  3. Runs pack_patched.py: art/packed/*.png + *.raw, pal.png and
     src/app_video_demo_ids.h.

FIXED parameters (do not change — they are the contract with app_video):
  FPS = 20, quadrant size = 121x121, JPEG quality 2, naming as above.
Only the number of frames varies with the video length (max 999).

Usage:
  python video_to_app.py <video> [--workspace DIR] [--slice-only] [--skip-pack]

Requires: ffmpeg + ffprobe on PATH, Pillow, numpy (for pack).
"""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    print("Required: pip install Pillow", file=sys.stderr)
    sys.exit(1)

# ---- fixed contract with app_video (reference: frames_quad_20fps_121_IMG_5198)
FPS = 20
QUAD = 121                      # each quadrant is 121x121 px
CANVAS = QUAD * 2               # 242x242 before quartering
MAX_FRAMES = 999                # exported naming is 3-digit
APP_NAME = "app_video"
SRC_HEADER = "src/app_video_demo.h"
IDS_HEADER = "src/app_video_demo_ids.h"
QUADRANTS = {                   # folder name -> (short, left, top)
    "top_left":     ("tl", 0,    0),
    "top_right":    ("tr", QUAD, 0),
    "bottom_left":  ("bl", 0,    QUAD),
    "bottom_right": ("br", QUAD, QUAD),
}


def fail(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd, **kw):
    print("  $", " ".join(str(c) for c in cmd))
    r = subprocess.run([str(c) for c in cmd], **kw)
    if r.returncode != 0:
        fail(f"command failed (exit {r.returncode}): {cmd[0]}")
    return r


# --------------------------------------------------------------------------
# Step 1 — slice: video -> frames_quad_20fps_121_<stem>/<quadrant>/frame_NNNN.jpg
# --------------------------------------------------------------------------
def slice_video(video: Path, workspace: Path) -> Path:
    if not shutil.which("ffmpeg"):
        fail("ffmpeg not on PATH — install it first (winget install Gyan.FFmpeg)")

    stem = video.stem
    frames_dir = workspace / f"frames_quad_{FPS}fps_{QUAD}_{stem}"
    tmp = frames_dir / "_full"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    tmp.mkdir(parents=True)

    # 20 fps, scale-to-cover 242x242, center-crop 242x242
    vf = (f"fps={FPS},"
          f"scale={CANVAS}:{CANVAS}:force_original_aspect_ratio=increase,"
          f"crop={CANVAS}:{CANVAS}")
    print(f"==> Slicing {video.name} @ {FPS} fps to {CANVAS}x{CANVAS} ...")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", video,
         "-vf", vf, "-q:v", "2", "-start_number", "1",
         tmp / "frame_%04d.jpg"])

    full = sorted(tmp.glob("frame_*.jpg"))
    if not full:
        fail("ffmpeg produced no frames")
    if len(full) > MAX_FRAMES:
        print(f"    video yields {len(full)} frames; trimming to {MAX_FRAMES} "
              f"(naming limit)")
        for f in full[MAX_FRAMES:]:
            f.unlink()
        full = full[:MAX_FRAMES]

    print(f"==> Quartering {len(full)} frames into {QUAD}x{QUAD} quadrants ...")
    for q in QUADRANTS:
        (frames_dir / q).mkdir()
    for i, f in enumerate(full, start=1):
        im = Image.open(f).convert("RGB")
        if im.size != (CANVAS, CANVAS):
            fail(f"{f.name} is {im.size}, expected {(CANVAS, CANVAS)}")
        for q, (_, x, y) in QUADRANTS.items():
            im.crop((x, y, x + QUAD, y + QUAD)).save(
                frames_dir / q / f"frame_{i:04d}.jpg", quality=92)
    shutil.rmtree(tmp)

    print(f"    {frames_dir.name}: {len(full)} frames x 4 quadrants")
    return frames_dir


# --------------------------------------------------------------------------
# Step 2 — frames -> app_video/art/exported/frame_<q>_NNN.png (+ 0.png)
# --------------------------------------------------------------------------
def frames_to_exported(frames_dir: Path, app_dir: Path) -> int:
    counts = {}
    for q in QUADRANTS:
        d = frames_dir / q
        if not d.is_dir():
            fail(f"missing quadrant folder: {d}")
        counts[q] = sorted(d.glob("frame_*.jpg"))
    n = {len(v) for v in counts.values()}
    if len(n) != 1:
        fail(f"quadrant frame counts differ: { {k: len(v) for k, v in counts.items()} }")
    total = n.pop()
    if total == 0:
        fail("no frames found")
    if total > MAX_FRAMES:
        fail(f"{total} frames > {MAX_FRAMES} naming limit")

    exported = app_dir / "art" / "exported"
    if exported.exists():
        shutil.rmtree(exported)
    exported.mkdir(parents=True)

    # reserved transparent sprite — packer expects it; never generated from video
    zero = app_dir / "art" / "0.png"
    if not zero.is_file():
        fail(f"missing reserved sprite {zero}")
    shutil.copy2(zero, exported / "0.png")

    print(f"==> Converting {total} x 4 frames to {exported} ...")
    for q, (short, _, _) in QUADRANTS.items():
        for i, jpg in enumerate(counts[q], start=1):
            im = Image.open(jpg).convert("RGB")
            if im.size != (QUAD, QUAD):
                fail(f"{jpg} is {im.size}, expected {(QUAD, QUAD)}")
            im.save(exported / f"frame_{short}_{i:03d}.png")
    return total


# --------------------------------------------------------------------------
# Step 3 — patch BMP_frame_xx_<LAST> in app_video_demo.h
# --------------------------------------------------------------------------
def patch_source(app_dir: Path, last: int) -> None:
    header = app_dir / SRC_HEADER
    if not header.is_file():
        fail(f"missing {header}")
    text = header.read_text(encoding="utf-8")
    pat = re.compile(r"(BMP_frame_(tl|tr|bl|br)_001\s*,\s*BMP_frame_\2_)\d+")
    text2, nsub = pat.subn(lambda m: f"{m.group(1)}{last:03d}", text)
    if nsub != 4:
        fail(f"expected 4 BMP_frame ranges in {header.name}, patched {nsub} — "
             f"source layout changed, fix manually")
    header.write_text(text2, encoding="utf-8")
    print(f"==> Patched {header.name}: animation ranges now end at "
          f"BMP_frame_xx_{last:03d}")


# --------------------------------------------------------------------------
# Step 4 — pack: exported -> packed (*.png + *.raw, pal.png) + ids header
# --------------------------------------------------------------------------
def pack(app_dir: Path, scripts_dir: Path, last: int) -> None:
    # NOTE: pack.py is the canonical packer. pack_patched.py in this repo is
    # truncated (no __main__ guard) and exits silently doing nothing.
    packer = scripts_dir / "pack.py"
    packed = app_dir / "art" / "packed"
    if packed.exists():
        shutil.rmtree(packed)
    packed.mkdir(parents=True)

    print(f"==> Packing via {packer.name} (this can take a while) ...")
    import os
    env = dict(os.environ, PYTHONPATH=str(scripts_dir))
    run([sys.executable, packer,
         "--exported-dir", app_dir / "art" / "exported",
         "--packed-dir", packed,
         "--output-dir", packed,
         "--raw-dir", packed,
         "--art-dir", app_dir / "art",
         "--build-palette", "--build-ids", "--emit-raw",
         "--ids-output", app_dir / IDS_HEADER],
        env=env)

    ids = app_dir / IDS_HEADER
    if not ids.is_file():
        fail(f"pack did not produce {ids}")
    ids_text = ids.read_text(encoding="utf-8")
    for short, *_ in QUADRANTS.values():
        if f"BMP_frame_{short}_{last:03d}" not in ids_text:
            fail(f"{ids.name} is missing BMP_frame_{short}_{last:03d} — "
                 f"pack output inconsistent with frame count")
    raws = len(list(packed.glob("*.raw")))
    pngs = len(list(packed.glob("*.png")))
    print(f"    packed: {pngs} png / {raws} raw, ids -> {ids}")


# --------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("video", nargs="?", help="input video file")
    ap.add_argument("--frames-dir", help="use an existing frames_quad_* folder "
                                         "instead of slicing a video")
    ap.add_argument("--workspace", default=None,
                    help="workspace root holding app_video/ "
                         "(default: parent of this skills repo)")
    ap.add_argument("--slice-only", action="store_true",
                    help="only produce the frames_quad_* folder, do not touch app_video")
    ap.add_argument("--skip-pack", action="store_true",
                    help="do everything except the pack step")
    args = ap.parse_args()

    scripts_dir = Path(__file__).resolve().parent
    workspace = Path(args.workspace).resolve() if args.workspace \
        else scripts_dir.parent.parent
    app_dir = workspace / APP_NAME

    if args.frames_dir:
        frames_dir = Path(args.frames_dir).resolve()
        if not frames_dir.is_dir():
            fail(f"no such frames folder: {frames_dir}")
    else:
        if not args.video:
            fail("pass a <video> file or --frames-dir")
        video = Path(args.video).resolve()
        if not video.is_file():
            fail(f"no such video: {video}")
        frames_dir = slice_video(video, workspace)

    if args.slice_only:
        print(f"DONE (slice only): {frames_dir}")
        return

    if not app_dir.is_dir():
        fail(f"missing {app_dir} — the pipeline targets the existing app_video")

    total = frames_to_exported(frames_dir, app_dir)
    patch_source(app_dir, total)
    if not args.skip_pack:
        pack(app_dir, scripts_dir, total)

    print(f"\nDONE: {total} frames per quadrant -> {app_dir}")
    print("Next: rebuild the simulator, then run build_device.ps1/.sh "
          "to produce the verified app_video.oct")


if __name__ == "__main__":
    main()
# end of file
