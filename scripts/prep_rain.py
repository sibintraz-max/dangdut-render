#!/usr/bin/env python3
"""Regenerate the two rain alpha layers from the original Pexels footage.

Sources (Pexels free license, download the HD MP4 by video ID):
  outside rain : Pexels 36344044  heavy rain on black background
  glass drops  : Pexels 15161525  raindrops flowing on glass

Usage:
  prep_rain.py OUTSIDE.mp4 GLASS.mp4 [OUTPUT_DIR]

Output (default: ../assets/rain next to this skill):
  rain-outside.raw  355 frames, 960x540 uint8 grayscale, 24 fps, no header
  rain-glass.raw    383 frames, 960x540 uint8 grayscale, 24 fps, no header

Extraction parameters are the verified production values. Do not change
them without re-checking a rendered loop against the visual lock.
"""
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageFilter

W, H = 960, 540


def gray_frames(src, crop=None):
    vf = (f"{crop}," if crop else "") + f"scale={W}:{H},fps=24,format=gray"
    cmd = ["ffmpeg", "-v", "error", "-i", src,
           "-vf", vf,
           "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    while True:
        raw = proc.stdout.read(W * H)
        if len(raw) < W * H:
            break
        yield np.frombuffer(raw, dtype=np.uint8).reshape(H, W).astype(np.float32)
    proc.wait()


def prep_outside(src, out):
    """Black-background rain: luminance above the floor becomes alpha."""
    n = 0
    with open(out, "wb") as fo:
        for frame in gray_frames(src):
            alpha = np.clip((frame - 6) * 2.4, 0, 255)
            fo.write(alpha.astype(np.uint8).tobytes())
            n += 1
    print(out, n, "frames")
    return n


def prep_glass(src, out):
    """Glass drops: bottom-half crop, high-pass extraction, faint mist."""
    n = 0
    with open(out, "wb") as fo:
        for frame in gray_frames(src, crop="crop=iw:ih/2:0:ih/2"):
            blur = np.asarray(
                Image.fromarray(frame.astype(np.uint8)).filter(
                    ImageFilter.GaussianBlur(6)),
                dtype=np.float32)
            hp = np.clip((frame - blur - 5) * 2.6, 0, 255)
            mix = np.clip(hp + np.clip(frame - 90, 0, None) * 0.22, 0, 255)
            fo.write(mix.astype(np.uint8).tobytes())
            n += 1
    print(out, n, "frames")
    return n


def main():
    if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = sys.argv[3] if len(sys.argv) > 3 else os.path.join(
        skill_dir, "assets", "rain")
    os.makedirs(out_dir, exist_ok=True)
    prep_outside(sys.argv[1], os.path.join(out_dir, "rain-outside.raw"))
    prep_glass(sys.argv[2], os.path.join(out_dir, "rain-glass.raw"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
