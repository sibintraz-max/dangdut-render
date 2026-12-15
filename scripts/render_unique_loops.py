#!/usr/bin/env python3
"""Render one 32s loop per unique scene and build a contact sheet.

Usage:
  render_unique_loops.py SCENES_DIR LOOPS_DIR [WORKERS]

SCENES_DIR must contain scene-01.webp ... scene-NN.webp (one per track)
and coords*.json files mapping each scene file to its verified cup and
lamp positions as fractions of the scene image, for example:
  {"scene-01.webp": {"cup": [0.474, 0.886], "lamp": [0.276, 0.731],
                     "setting": "small village coffee stall"}}
Use null for cup or lamp when the object is not clearly visible. Never
guess a position: a missing effect is better than steam floating beside
the cup or glow floating beside the lamp.

Exterior backgrounds rotate from ../assets/exteriors in this skill.
Rain layers are read by render_loop.py from $RAIN_DIR or ../assets/rain.
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_coords(scenes_dir):
    coords = {}
    for path in sorted(glob.glob(os.path.join(scenes_dir, "coords*.json"))):
        data = json.load(open(path))
        if "scenes" in data:
            for key, value in data["scenes"].items():
                name = value.get("file", key + ".webp")
                cup = value.get("coffee_cup")
                lamp = value.get("petromax_lamp")
                coords[name] = {
                    "cup": [cup["center"][0] / 1000, cup["center"][1] / 1000]
                           if cup else None,
                    "lamp": [lamp["center"][0] / 1000, lamp["center"][1] / 1000]
                            if lamp else None,
                    "setting": value.get("setting", ""),
                }
        else:
            coords.update(data)
    return coords


def adjust_for_crop(point, width, height):
    """Convert fractions of the source image to fractions of its 16:9 crop."""
    if not point:
        return None
    target_h = width * 9 // 16
    if height > target_h:
        return [point[0], (point[1] * height - (height - target_h) / 2) / target_h]
    if height < target_h:
        target_w = height * 16 // 9
        return [(point[0] * width - (width - target_w) / 2) / target_w, point[1]]
    return point


def main():
    if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    scenes_dir = os.path.abspath(sys.argv[1])
    loops_dir = os.path.abspath(sys.argv[2])
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    os.makedirs(loops_dir, exist_ok=True)

    coords = load_coords(scenes_dir)
    files = sorted(glob.glob(os.path.join(scenes_dir, "scene-*.webp")))
    if not files:
        raise SystemExit(f"no scene-*.webp found in {scenes_dir}")

    exteriors = sorted(glob.glob(os.path.join(
        SKILL_DIR, "assets", "exteriors", "ext-*")))
    if not exteriors:
        raise SystemExit("no exterior backgrounds in assets/exteriors")

    from PIL import Image

    scenes, hashes = [], []
    for i, fg in enumerate(files):
        name = os.path.basename(fg)
        entry = coords.get(name) or coords.get(fg) or {}
        digest = hashlib.sha256(open(fg, "rb").read()).hexdigest()
        hashes.append(digest)
        width, height = Image.open(fg).size
        bg = exteriors[i % len(exteriors)]
        scenes.append({
            "fg": fg,
            "bg": bg,
            "bg_crop_frame": bg.endswith(".webp"),
            "flip_bg": (i // len(exteriors)) % 2 == 1,
            "bg_bright": 0.78 + 0.05 * ((i * 7) % 5),
            "bg_sat": 0.9 + 0.08 * ((i * 3) % 4),
            "lamp": adjust_for_crop(entry.get("lamp"), width, height),
            "cup": adjust_for_crop(entry.get("cup"), width, height),
            "seed": 100 + i + 1,
            "name": entry.get("setting", name),
            "scene_file": name,
            "scene_hash": digest,
            "focusA": [0.35, 0.55],
            "focusB": [0.62, 0.47],
        })
    if len(hashes) != len(set(hashes)):
        raise SystemExit("duplicate scene hash: scenes must be unique")

    config_path = os.path.join(scenes_dir, "scenes.json")
    json.dump({"scenes": scenes}, open(config_path, "w"), indent=1)

    def job(i):
        out = os.path.join(loops_dir, f"loop-{i + 1:02d}.mp4")
        if os.path.exists(out) and os.path.getsize(out) > 1_000_000:
            return out
        subprocess.run(
            ["python3", os.path.join(SKILL_DIR, "scripts", "render_loop.py"),
             config_path, str(i), out + ".tmp.mp4"],
            check=True, stdout=subprocess.DEVNULL)
        os.rename(out + ".tmp.mp4", out)
        print("loop", out, flush=True)
        return out

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(job, range(len(scenes))))

    from PIL import ImageDraw

    thumbs = []
    for i in range(len(scenes)):
        frame = os.path.join(loops_dir, f"sample-{i + 1:02d}.jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", "8",
             "-i", os.path.join(loops_dir, f"loop-{i + 1:02d}.mp4"),
             "-frames:v", "1", frame], check=True)
        thumb = Image.open(frame).resize((426, 240))
        ImageDraw.Draw(thumb).text(
            (8, 8), f"{i + 1:02d}", fill=(255, 255, 0))
        thumbs.append(thumb)
    cols = 3
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 426, rows * 240))
    for i, thumb in enumerate(thumbs):
        sheet.paste(thumb, ((i % cols) * 426, (i // cols) * 240))
    sheet_path = os.path.join(loops_dir, "contact-sheet.jpg")
    sheet.save(sheet_path, quality=88)
    print("LOOPS_DONE", len(scenes), "contact sheet", sheet_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
