#!/usr/bin/env python3
"""Assemble the full album video from playlist, audio, and scene loops.

Usage:
  make_video.py VIDEO_DIR LOOPS_DIR

VIDEO_DIR contains playlist.json and audio/01.mp3 ... audio/NN.mp3.
If an audio file is missing and its track has drive_file_id, it is
downloaded with the Google Drive connector CLI when available.
LOOPS_DIR contains loop-01.mp4 ... loop-NN.mp4 from
render_unique_loops.py, one loop per track in playlist order.

The builder creates spectrum overlays, main pieces, 2 second crossfade
pieces with running text, concatenates them without re-encoding, then
verifies the result and extracts QC frames. Existing pieces are reused,
so delete VIDEO_DIR/work/pieces after changing playlist or loops.
"""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRIVE_CLI = "/opt/hatch/bin/hatch_gws_cli"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
ENC = ["-c:v", "libx264", "-preset", "superfast", "-crf", "29",
       "-maxrate", "1400k", "-bufsize", "2800k", "-threads", "2",
       "-r", "24", "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
       "-video_track_timescale", "24000"]


def run(cmd, **kwargs):
    subprocess.run(cmd, check=True, **kwargs)


def main():
    if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    work = os.path.abspath(sys.argv[1])
    loops_dir = os.path.abspath(sys.argv[2])
    playlist = json.load(open(os.path.join(work, "playlist.json")))
    tracks = playlist["tracks"]
    num = playlist.get("video", "000")
    slug = playlist.get("slug", "mix")
    for folder in ["audio", "work/spectrum", "work/pieces"]:
        os.makedirs(os.path.join(work, folder), exist_ok=True)
    os.chdir(work)

    def download(track):
        out = f"audio/{track['track']:02d}.mp3"
        if os.path.exists(out) and os.path.getsize(out) > 100_000:
            return
        if not track.get("drive_file_id") or not os.path.exists(DRIVE_CLI):
            raise SystemExit(f"missing audio {out} and no Drive download route")
        print("download", track.get("drive_file_name", out), flush=True)
        run([DRIVE_CLI, "drive", "files", "get",
             "--params", json.dumps(
                 {"fileId": track["drive_file_id"], "alt": "media"}),
             "--output", os.path.abspath(out)],
            stdout=subprocess.DEVNULL)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(download, tracks))

    for track in tracks:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", f"audio/{track['track']:02d}.mp3"])
        track["duration_s"] = float(out)
    total = sum(t["duration_s"] for t in tracks) - 2 * (len(tracks) - 1)
    start = 0.0
    for track in tracks:
        track["start_s"] = round(start, 2)
        start += track["duration_s"] - 2
    playlist["crossfade_s"] = 2
    playlist["total_s"] = total
    json.dump(playlist, open("playlist.json", "w"), indent=1,
              ensure_ascii=False)
    print(num, playlist.get("artist", ""), len(tracks),
          "tracks total_min", round(total / 60, 2), flush=True)

    def spectrum(track):
        out = f"work/spectrum/spec-{track['track']:02d}.mov"
        if os.path.exists(out) and os.path.getsize(out) > 100_000:
            return
        color = "white" if track["track"] % 2 == 1 else "yellow"
        run(["python3",
             os.path.join(SKILL_DIR, "scripts", "make_spectrum.py"),
             f"audio/{track['track']:02d}.mp3", out, color],
            stdout=subprocess.DEVNULL)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(spectrum, tracks))
    print("spectrum done", flush=True)

    def phrase(track):
        return (f"NOSTALGIA {track['artist'].upper()} FULL ALBUM . "
                f"TRACK {track['track']} . {track['title'].upper()}   "
                "\u2022   ")

    def loop_path(track):
        return os.path.join(loops_dir, f"loop-{track['track']:02d}.mp4")

    def drawtext(track, alpha_expr=None):
        color = "white" if track["track"] % 2 == 1 else "0xFFE100"
        text_file = f"work/text-{track['track']:02d}.txt"
        open(text_file, "w").write(phrase(track))
        alpha = f":alpha='{alpha_expr}'" if alpha_expr else ":alpha=0.88"
        base = (f"drawtext=fontfile={FONT}:textfile={text_file}:"
                f"fontsize=32:fontcolor={color}{alpha}:"
                "borderw=2:bordercolor=black@0.67:y=1038:")
        return (base + "x='-mod(t*87\\,tw)',"
                + base + "x='-mod(t*87\\,tw)+tw'")

    jobs = []
    for i, track in enumerate(tracks):
        nn = f"{track['track']:02d}"
        dur = track["duration_s"]
        piece_start = 0 if i == 0 else 2
        piece_end = dur if i == len(tracks) - 1 else dur - 2
        out = f"work/pieces/p{2 * i + 1:02d}-main{nn}.mp4"
        fc = (f"[0:v]trim=duration={piece_end - piece_start},"
              "setpts=PTS-STARTPTS,scale=1920:1080:flags=bilinear,"
              f"{drawtext(track)}[v0];"
              "[2:v]scale=480:84[sp];"
              "[v0][sp]overlay=1344:936:format=auto,format=yuv420p[v]")
        cmd = ["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1",
               "-i", loop_path(track),
               "-ss", str(piece_start), "-i", f"audio/{nn}.mp3",
               "-ss", str(piece_start),
               "-i", f"work/spectrum/spec-{nn}.mov",
               "-filter_complex", fc, "-map", "[v]", "-map", "1:a",
               "-t", str(piece_end - piece_start)] + ENC + [out]
        jobs.append((out, cmd))

        if i < len(tracks) - 1:
            nxt = tracks[i + 1]
            n2 = f"{nxt['track']:02d}"
            out2 = f"work/pieces/p{2 * i + 2:02d}-xfade{nn}.mp4"
            fc2 = (
                "[0:v]trim=duration=2,setpts=PTS-STARTPTS,"
                "scale=1920:1080:flags=bilinear[a];"
                "[1:v]trim=duration=2,setpts=PTS-STARTPTS,"
                "scale=1920:1080:flags=bilinear[b];"
                "[a][b]xfade=transition=fade:duration=2:offset=0,"
                f"{drawtext(track, '0.88*(1-t/2)')},"
                f"{drawtext(nxt, '0.88*(t/2)')}[vx];"
                "[2:v]scale=480:84,format=rgba,colorchannelmixer=aa=0.5[sp1];"
                "[3:v]scale=480:84,format=rgba,colorchannelmixer=aa=0.5[sp2];"
                "[vx][sp1]overlay=1344:936:format=auto[vx2];"
                "[vx2][sp2]overlay=1344:936:format=auto,format=yuv420p[v];"
                "[4:a][5:a]acrossfade=d=2[aout]")
            cmd2 = ["ffmpeg", "-y", "-v", "error",
                    "-stream_loop", "-1", "-i", loop_path(track),
                    "-stream_loop", "-1", "-i", loop_path(nxt),
                    "-ss", str(dur - 2),
                    "-i", f"work/spectrum/spec-{nn}.mov",
                    "-i", f"work/spectrum/spec-{n2}.mov",
                    "-ss", str(dur - 2), "-i", f"audio/{nn}.mp3",
                    "-i", f"audio/{n2}.mp3",
                    "-filter_complex", fc2, "-map", "[v]", "-map", "[aout]",
                    "-t", "2"] + ENC + [out2]
            jobs.append((out2, cmd2))

    def build(job):
        out, cmd = job
        if os.path.exists(out) and os.path.getsize(out) > 100_000:
            print(out, "exists", flush=True)
            return
        print("piece", out, flush=True)
        run(cmd[:-1] + [out + ".tmp.mp4"])
        os.rename(out + ".tmp.mp4", out)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(build, jobs))

    with open("work/pieces/list.txt", "w") as handle:
        for out, _ in jobs:
            handle.write(f"file '{os.path.basename(out)}'\n")
    final = f"video-{num}-{slug}-1080p.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", "work/pieces/list.txt", "-c", "copy",
         "-movflags", "+faststart", final])
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size",
         "-show_entries", "stream=codec_type,width,height",
         "-of", "json", final])
    print("FINAL", final, probe.decode(), flush=True)
    checks = [("awal", 30), ("tengah", total / 2),
              ("ganti", tracks[1]["start_s"] + 1), ("akhir", total - 30)]
    for label, second in checks:
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(second),
             "-i", final, "-frames:v", "1", f"work/frame-{label}.jpg"])
    print("DONE", num, final)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
