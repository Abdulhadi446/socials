"""Standalone tests for render.py — no Whisper, no Gradio needed.

Run:
    python test_render.py

Builds synthetic audio with ffmpeg, renders tiny videos, and asserts that
words appear on the exact frames they should, that the mp4 has audio, and
that the guardrails (fit-to-screen, negative offset) hold.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import traceback

from PIL import Image

import render

WORK = os.path.join(tempfile.gettempdir(), "kinetic_render_tests")
os.makedirs(WORK, exist_ok=True)

FAILS = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def make_wav(path: str, seconds: float, freq: int = 440) -> str:
    result = run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",
        "-c:a", "pcm_s16le", path,
    ])
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return path


def probe(path: str) -> dict:
    out = run([
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-count_frames", "-of", "json", path,
    ]).stdout
    import json

    return json.loads(out)


def grab(mp4: str, frame_index: int, dest: str) -> str:
    """Extract one exact frame (decoded, not keyframe-snapped)."""
    # Older ffmpeg builds need -vsync 0 here; ffmpeg 8 removed the option and
    # does the right thing with -frames:v 1.
    result = run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", mp4, "-vf", f"select=eq(n\\,{frame_index})",
        "-frames:v", "1", dest,
    ])
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return dest


def ink(path: str) -> int:
    """Number of clearly-lit pixels (anything that is not black bg)."""
    with Image.open(path) as im:
        gray = im.convert("L")
        hist = gray.histogram()
    return sum(hist[24:])


# ---------------------------------------------------------------- tests

def test_timing():
    print("\n[1] timing: one word at 1.0s must appear on frame 30")
    audio = make_wav(os.path.join(WORK, "timing.wav"), 3.0)
    out = os.path.join(WORK, "timing.mp4")
    render.render_video(
        [{"word": "HELLO", "start": 1.0, "end": 1.5}],
        audio, out, size=(540, 960), fps=30, seed=3,
    )

    before = grab(out, 29, os.path.join(WORK, "f29.png"))
    at = grab(out, 31, os.path.join(WORK, "f31.png"))
    after = grab(out, 60, os.path.join(WORK, "f60.png"))

    check("frame 29 (0.967s) is empty", ink(before) == 0, f"{ink(before)} lit px")
    # alpha is 0 on the exact pop frame, so check the next frame for ink
    check("word appears right after 1.000s (frame 31)", ink(at) > 0, f"{ink(at)} lit px")
    check("frame 60 still shows the word", ink(after) > 0, f"{ink(after)} lit px")

    info = probe(out)
    streams = {s["codec_type"]: s for s in info["streams"]}
    check("has a video stream", "video" in streams)
    check("has an audio stream", "audio" in streams)
    check("video codec is h264", streams.get("video", {}).get("codec_name") == "h264")
    check("audio codec is aac", streams.get("audio", {}).get("codec_name") == "aac")
    check(
        "resolution is 540x960",
        (streams["video"]["width"], streams["video"]["height"]) == (540, 960),
    )
    check("exactly 90 frames", int(streams["video"]["nb_read_frames"]) == 90,
          streams["video"]["nb_read_frames"])
    check("duration matches audio", abs(float(info["format"]["duration"]) - 3.0) < 0.15,
          info["format"]["duration"])


def test_growth_and_offset():
    print("\n[2] accumulation + negative offset clamp")
    audio = make_wav(os.path.join(WORK, "growth.wav"), 3.0)
    out = os.path.join(WORK, "growth.mp4")
    words = [
        {"word": "ONE", "start": 0.2, "end": 0.4},
        {"word": "TWO", "start": 1.0, "end": 1.2},
        {"word": "THREE", "start": 1.8, "end": 2.0},
    ]
    # Negative offset would make the first word start at -0.6s -> clamped to 0.
    render.render_video(words, audio, out, size=(540, 960), fps=30, offset=-0.5, seed=11)

    f1 = grab(out, 1, os.path.join(WORK, "g1.png"))
    f5 = grab(out, 5, os.path.join(WORK, "g5.png"))
    f25 = grab(out, 25, os.path.join(WORK, "g25.png"))
    f60 = grab(out, 60, os.path.join(WORK, "g60.png"))
    f80 = grab(out, 80, os.path.join(WORK, "g80.png"))
    a, b, c, d = ink(f5), ink(f25), ink(f60), ink(f80)
    check("negative offset is clamped, word starts at frame 0", ink(f1) > 0, f"{ink(f1)} px")
    # No word is ever removed, so the inked area only grows (settled frames only).
    check("ink grows as words accumulate", a < b < c, f"{a} < {b} < {c}")
    check("last word stays on screen", d == c, f"{d} == {c}")

    # determinism: same seed -> identical frame
    out2 = os.path.join(WORK, "growth_seed11_again.mp4")
    render.render_video(words, audio, out2, size=(540, 960), fps=30, offset=-0.5, seed=11)
    f80b = grab(out2, 80, os.path.join(WORK, "g80b.png"))
    check("same seed reproduces the same frame", ink(f80b) == d, f"{ink(f80b)} == {d}")


def test_guardrail():
    print("\n[3] guardrail: giant word is scaled to fit")
    audio = make_wav(os.path.join(WORK, "guard.wav"), 2.0)
    out = os.path.join(WORK, "guard.mp4")
    render.render_video(
        [{"word": "SUPERCALIFRAGILISTICEXPIALIDOCIOUS", "start": 0.0, "end": 1.0}],
        audio, out, size=(540, 960), fps=24, seed=5,
    )
    frame = grab(out, 20, os.path.join(WORK, "guard.png"))
    with Image.open(frame) as im:
        w, h = im.size
        bbox = im.convert("L").point(lambda v: 255 if v > 20 else 0).getbbox()
    check("frame size is 540x960", (w, h) == (540, 960))
    inside = bbox is not None and bbox[0] >= 0 and bbox[1] >= 0 and bbox[2] <= w and bbox[3] <= h
    check("sprite is fully inside the canvas", inside, str(bbox))


def test_preview_and_bg():
    print("\n[4] preview collage + image background")
    bg_path = os.path.join(WORK, "bg.png")
    Image.new("RGB", (200, 400), (220, 30, 40)).save(bg_path)

    words = [{"word": "WOW", "start": 0.0, "end": 1.0}, {"word": "YES", "start": 0.5, "end": 1.0}]
    img = render.render_preview(words, size=(1080, 1080), bg_image=bg_path, seed=2)
    check("preview is 1080x1080", img.size == (1080, 1080), str(img.size))
    px = img.getpixel((5, 5))
    check("cover-crop kept the red bg (darkened ~40%)", px[0] > 100 and px[1] < 60, str(px))

    preview_black = render.render_preview(words, size=(540, 960), seed=2)
    with Image.open(bg_path) as _:
        pass
    check("black-background preview has ink", ink_from_image(preview_black) > 0)

    # image bg render must not crash and must include the photo
    audio = make_wav(os.path.join(WORK, "bg.wav"), 2.0)
    out = os.path.join(WORK, "bg.mp4")
    render.render_video(words, audio, out, size=(540, 960), bg_image=bg_path, fps=24, seed=2)
    frame = grab(out, 40, os.path.join(WORK, "bg_frame.png"))
    with Image.open(frame) as im:
        px = im.getpixel((2, 2))
    check("rendered video has the image background", px[0] > 80 and px[1] < 80, str(px))


def ink_from_image(img: Image.Image) -> int:
    return sum(img.convert("L").histogram()[24:])


def test_errors():
    print("\n[5] error handling")
    audio = make_wav(os.path.join(WORK, "err.wav"), 1.0)
    try:
        render.render_video([], audio, os.path.join(WORK, "err.mp4"), size=(320, 320))
        check("empty word list raises", False)
    except ValueError as exc:
        check("empty word list raises", "No drawable words" in str(exc), str(exc))

    try:
        render.audio_duration(os.path.join(WORK, "nope.mp3"))
        check("missing audio raises", False)
    except Exception:
        check("missing audio raises", True)


def test_fullsize_speed():
    print("\n[6] full-size 1080x1920 performance")
    audio = make_wav(os.path.join(WORK, "big.wav"), 8.0)
    out = os.path.join(WORK, "big.mp4")
    words = [
        {"word": f"WORD{i}", "start": 0.2 + i * 0.18, "end": 0.4 + i * 0.18}
        for i in range(40)
    ]
    t0 = time.time()
    render.render_video(words, audio, out, size=(1080, 1920), fps=30, seed=9)
    elapsed = time.time() - t0
    check("rendered 8s of 1080x1920 in < 90s", elapsed < 90, f"{elapsed:.1f}s")
    check("output is > 100KB", os.path.getsize(out) > 100_000, f"{os.path.getsize(out)} bytes")
    print(f"       -> {elapsed:.1f}s for 240 frames ({240 / elapsed:.1f} fps)")


def main() -> int:
    print(f"artifacts: {WORK}")
    for fn in (
        test_timing,
        test_growth_and_offset,
        test_guardrail,
        test_preview_and_bg,
        test_errors,
        test_fullsize_speed,
    ):
        try:
            fn()
        except Exception:
            traceback.print_exc()
            FAILS.append(fn.__name__ + " crashed")

    print("\n" + ("ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
