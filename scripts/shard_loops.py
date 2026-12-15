#!/usr/bin/env python3
"""Render scene loops and spectrums for one shard of a video package.

Usage: shard_loops.py PACKAGE_DIR SHARD_INDEX SHARD_COUNT OUT_DIR

PACKAGE_DIR contains video/playlist.json, video/audio/NN.mp3,
scenes/scene-NN.webp and scenes/coords*.json. Tracks are assigned to
shards round-robin by their zero-based index, so every shard gets a
spread of the album. Scene configuration matches
render_unique_loops.py exactly (same exterior rotation, seeds, focus,
brightness and saturation by global scene index); only the subset of
scenes rendered differs.
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(SCRIPTS_DIR)
sys.path.insert(0, SCRIPTS_DIR)
from render_unique_loops import adjust_for_crop, load_coords  # noqa: E402


def main():
    package_dir = os.path.abspath(sys.argv[1])
    shard_index = int(sys.argv[2])
    shard_count = int(sys.argv[3])
    out_dir = os.path.abspath(sys.argv[4])
    os.makedirs(out_dir, exist_ok=True)

    scenes_dir = os.path.join(package_dir, "scenes")
    coords = load_coords(scenes_dir)
    files = sorted(glob.glob(os.path.join(scenes_dir, "scene-*.webp")))
    if not files:
        raise SystemExit(f"no scene-*.webp found in {scenes_dir}")
    exteriors = sorted(glob.glob(os.path.join(
        REPO_DIR, "assets", "exteriors", "ext-*")))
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

    mine = [i for i in range(len(scenes)) if i % shard_count == shard_index]
    print(f"shard {shard_index}/{shard_count} tracks "
          f"{[i + 1 for i in mine]}", flush=True)

    def loop_job(i):
        out = os.path.join(out_dir, f"loop-{i + 1:02d}.mp4")
        subprocess.run(
            ["python3", os.path.join(SCRIPTS_DIR, "render_loop.py"),
             config_path, str(i), out + ".tmp.mp4"],
            check=True, stdout=subprocess.DEVNULL)
        os.rename(out + ".tmp.mp4", out)
        print("loop done", i + 1, flush=True)
        return out

    def spectrum_job(i):
        track = i + 1
        audio = os.path.join(package_dir, "video", "audio",
                             f"{track:02d}.mp3")
        out = os.path.join(out_dir, f"spec-{track:02d}.mov")
        color = "white" if track % 2 == 1 else "yellow"
        subprocess.run(
            ["python3", os.path.join(SCRIPTS_DIR, "make_spectrum.py"),
             audio, out, color],
            check=True, stdout=subprocess.DEVNULL)
        print("spectrum done", track, flush=True)
        return out

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(loop_job, mine))
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(spectrum_job, mine))
    print("SHARD_DONE", shard_index, len(mine))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
