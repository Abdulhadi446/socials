"""render.py — kinetic typography renderer (Pillow + ffmpeg).

Two passes:

1. **Layout** — every word gets a deterministic sprite (random font, size,
   colour, rotation, position), a start frame, and a cached pop-in animation.
   The RNG is seeded per word, so the same seed always produces the same video.
2. **Frames** — a running RGB canvas receives each word exactly once its
   pop-in finishes; frames are piped as raw RGB into ffmpeg, which encodes
   H.264 and muxes the *original* audio in a single call.

No MoviePy. No per-frame re-composition of the whole scene.
"""

from __future__ import annotations

import colorsys
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(BASE_DIR, "fonts")

# ---------------------------------------------------------------- constants

ANIM_SECONDS = 0.12      # pop-in duration
FADE_SECONDS = 0.06      # alpha 0 -> 1 window
OVERSHOOT = 1.15         # peak scale during the pop
SIZE_MIN, SIZE_MAX = 60.0, 350.0
REFERENCE_SHORT_SIDE = 1080.0

# Punctuation that may cling to a word's edges after Whisper. Internal
# apostrophes / hyphens are kept ("don't", "well-known").
_EDGE_PUNCT = ".,!?;:\"'`´‘’“”()[]{}<>«»…-–—~*_/\\|"

_FONT_CACHE: Dict[Tuple[Optional[str], int], ImageFont.FreeTypeFont] = {}
_FONT_LIST: Optional[List[str]] = None

_FALLBACK_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


# ---------------------------------------------------------------- helpers

def check_ffmpeg() -> None:
    """Raise a readable error if ffmpeg / ffprobe are missing."""
    missing = [b for b in ("ffmpeg", "ffprobe") if shutil.which(b) is None]
    if missing:
        raise RuntimeError(
            "ffmpeg is required but was not found on PATH (missing: "
            + ", ".join(missing)
            + ").\n"
            "  Ubuntu/Debian: sudo apt install ffmpeg\n"
            "  macOS:         brew install ffmpeg\n"
            "  Windows:       winget install Gyan.FFmpeg"
        )


def normalize_size(size: Sequence[int]) -> Tuple[int, int]:
    """Coerce (w, h) to positive, even integers (yuv420p needs even)."""
    if isinstance(size, str):
        w, h = re.split(r"[x×*]", size.strip().lower())
        size = (int(w), int(h))
    w, h = int(size[0]), int(size[1])
    w -= w % 2
    h -= h % 2
    return max(2, w), max(2, h)


def audio_duration(path: str) -> float:
    """Container duration in seconds via ffprobe."""
    check_ffmpeg()
    out = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1",
            path,
        ],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def list_fonts() -> List[str]:
    """All .ttf/.otf files in fonts/ (sorted, cached)."""
    global _FONT_LIST
    if _FONT_LIST is None:
        found: List[str] = []
        if os.path.isdir(FONT_DIR):
            for name in sorted(os.listdir(FONT_DIR)):
                if name.lower().endswith((".ttf", ".otf")):
                    found.append(os.path.join(FONT_DIR, name))
        _FONT_LIST = found
    return _FONT_LIST


def _fallback_font_path() -> Optional[str]:
    for path in _FALLBACK_FONTS:
        if os.path.isfile(path):
            return path
    return None


def _load_font(path: Optional[str], size: int) -> ImageFont.FreeTypeFont:
    """Load a font at *size*, picking a heavy weight for variable fonts."""
    size = max(4, int(size))
    key = (path, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    font: Optional[ImageFont.FreeTypeFont] = None
    if path and os.path.isfile(path):
        try:
            font = ImageFont.truetype(path, size)
        except Exception:
            font = None

    if font is None:
        fb = _fallback_font_path()
        if fb:
            try:
                font = ImageFont.truetype(fb, size)
            except Exception:
                font = None

    if font is None:
        # Pillow >= 10.1 accepts a size for the built-in font.
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:  # very old Pillow
            font = ImageFont.load_default()

    # Variable fonts default to their lightest axis; push weight to maximum.
    try:
        axes = font.get_variation_axes()
        if axes:
            values = []
            for axis in axes:
                name = axis.get("name", b"")
                if isinstance(name, bytes):
                    name = name.decode("utf-8", "ignore")
                if str(name).lower() in ("weight", "wght"):
                    values.append(axis.get("maximum", axis.get("default")))
                else:
                    values.append(axis.get("default"))
            font.set_variation_by_axes(values)
    except Exception:
        pass

    _FONT_CACHE[key] = font
    return font


def clean_word(raw, caps: bool = True) -> str:
    """Strip clinging punctuation, collapse whitespace, optionally uppercase."""
    if raw is None:
        return ""
    text = str(raw).replace("\n", " ").replace("\r", " ").strip()
    text = text.strip(_EDGE_PUNCT)
    text = " ".join(text.split())
    if caps:
        text = text.upper()
    return text


def _random_color(rng: random.Random) -> Tuple[int, int, int, int]:
    """High-saturation, high-brightness colour — never muddy."""
    h = rng.random()
    s = rng.uniform(0.70, 1.0)
    v = rng.uniform(0.85, 1.0)
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return (int(r * 255), int(g * 255), int(b * 255), 255)


def _ease_out_cubic(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) ** 3


def _scale_at(t: float, peak: float) -> float:
    """0.6 -> peak (overshoot) -> 1.0, ease-out-back flavoured."""
    if t >= 1.0:
        return 1.0
    if t < 0.7:
        return 0.6 + (peak - 0.6) * _ease_out_cubic(t / 0.7)
    return peak + (1.0 - peak) * _ease_out_cubic((t - 0.7) / 0.3)


def make_background(size: Tuple[int, int], bg_image: Optional[str]) -> Image.Image:
    """Solid black, or a cover-cropped image with a 40% dark overlay."""
    w, h = size
    if not bg_image:
        return Image.new("RGB", (w, h), (0, 0, 0))

    img = Image.open(bg_image)
    img = ImageOps.exif_transpose(img).convert("RGB")

    # cover-crop: scale so both dimensions are >= target, then centre-crop
    scale = max(w / img.width, h / img.height)
    nw = max(w, int(math.ceil(img.width * scale)))
    nh = max(h, int(math.ceil(img.height * scale)))
    img = img.resize((nw, nh), Image.LANCZOS)
    left = (nw - w) // 2
    top = (nh - h) // 2
    img = img.crop((left, top, left + w, top + h))

    # 40% black overlay keeps bright text readable
    return Image.blend(img, Image.new("RGB", (w, h), (0, 0, 0)), 0.40)


# ---------------------------------------------------------------- sprites

def _make_sprite(
    text: str,
    font_path: Optional[str],
    font_size: int,
    angle: float,
    color: Tuple[int, int, int, int],
    stroke: int,
    max_width: int,
) -> Image.Image:
    """Render one word to a tightly-cropped, rotated RGBA sprite."""
    font = _load_font(font_path, font_size)
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))

    bbox = probe.textbbox((0, 0), text, font=font, stroke_width=stroke)
    width = bbox[2] - bbox[0]

    # Keep absurdly long words from allocating gigantic bitmaps before the
    # rotation/fit guardrail runs.
    if width > max_width > 0:
        font_size = max(8, int(font_size * max_width / width))
        font = _load_font(font_path, font_size)
        bbox = probe.textbbox((0, 0), text, font=font, stroke_width=stroke)

    pad = stroke + 6
    # Soft dark halo under the glyphs keeps bright words readable on busy
    # backgrounds (it is invisible on the default black canvas). Room for
    # the blur is added to the padding so the shadow is never clipped.
    blur = max(2, int(round(font_size / 16)))
    pad += blur
    w = int(bbox[2] - bbox[0] + pad * 2)
    h = int(bbox[3] - bbox[1] + pad * 2)
    img = Image.new("RGBA", (max(1, w), max(1, h)), (0, 0, 0, 0))

    draw = ImageDraw.Draw(img)
    draw.text(
        (pad - bbox[0], pad - bbox[1]),
        text,
        font=font,
        fill=color,
        stroke_width=stroke,
        stroke_fill=(0, 0, 0, 255) if stroke else None,
    )

    # Blur the glyph alpha into a dark backing and put it underneath.
    shadow = img.getchannel("A").filter(ImageFilter.GaussianBlur(blur))
    shadow = shadow.point(lambda v: int(v * 0.85))
    backing = Image.new("RGBA", img.size, (0, 0, 0, 0))
    backing.putalpha(shadow)
    img = Image.alpha_composite(backing, img)

    if abs(angle) > 0.01:
        img = img.rotate(
            angle, expand=True, resample=Image.BICUBIC, fillcolor=(0, 0, 0, 0)
        )
    return img


def _build_anim(
    sprite: Image.Image,
    x: int,
    y: int,
    canvas_w: int,
    canvas_h: int,
    n_frames: int,
    peak: float,
) -> List[Tuple[Image.Image, Tuple[int, int]]]:
    """Pre-render the handful of frames used by the pop-in animation."""
    w, h = sprite.size
    cx, cy = x + w / 2.0, y + h / 2.0
    out: List[Tuple[Image.Image, Tuple[int, int]]] = []

    for i in range(n_frames):
        t = i / (n_frames - 1) if n_frames > 1 else 1.0
        scale = _scale_at(t, peak)
        alpha = min(1.0, t * (ANIM_SECONDS / FADE_SECONDS))  # 1.0 by t=0.5
        flash = max(0.0, 0.85 * (1.0 - t / 0.55))           # white-hot pop

        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        img = sprite.resize((nw, nh), Image.LANCZOS)

        if flash > 0.01:
            white = Image.new("RGBA", img.size, (255, 255, 255, 255))
            white.putalpha(img.getchannel("A"))
            img = Image.blend(img, white, min(1.0, flash))

        if alpha < 0.999:
            img.putalpha(img.getchannel("A").point(lambda v: int(v * alpha)))

        ax = int(round(cx - nw / 2.0))
        ay = int(round(cy - nh / 2.0))
        ax = min(max(0, ax), max(0, canvas_w - nw))
        ay = min(max(0, ay), max(0, canvas_h - nh))
        out.append((img, (ax, ay)))

    return out


@dataclass
class WordSprite:
    """A laid-out word: where it goes, when it appears, how it pops in."""

    text: str
    x: int
    y: int
    start_frame: int
    sprite: Image.Image
    canvas_size: Tuple[int, int]
    n_anim: int
    peak: float
    order: int = 0
    _anim: Optional[List[Tuple[Image.Image, Tuple[int, int]]]] = field(
        default=None, repr=False
    )

    def anim_frame(self, index: int):
        """Lazily build (and cache) the animation frames on first need."""
        if self._anim is None:
            self._anim = _build_anim(
                self.sprite, self.x, self.y,
                self.canvas_size[0], self.canvas_size[1],
                self.n_anim, self.peak,
            )
        return self._anim[min(index, len(self._anim) - 1)]

    def release_anim(self) -> None:
        """Drop cached animation bitmaps once the word is committed."""
        self._anim = None


# ---------------------------------------------------------------- layout

def build_layout(
    words: Sequence[dict],
    size: Tuple[int, int],
    bg_image: Optional[str] = None,
    seed: int = 0,
    fps: int = 30,
    offset: float = 0.0,
    caps: bool = True,
) -> List[WordSprite]:
    """Deterministic layout pass: one sprite + placement per word."""
    w, h = normalize_size(size)
    fonts = list_fonts()
    has_bg = bool(bg_image)
    short = min(w, h)
    scale = short / REFERENCE_SHORT_SIDE
    n_anim = max(2, int(round(ANIM_SECONDS * fps)))

    layout: List[WordSprite] = []

    for index, item in enumerate(words):
        text = clean_word(item.get("word"), caps=caps)
        if not text:
            continue

        try:
            start_s = float(item.get("start", 0.0))
        except (TypeError, ValueError):
            continue

        rng = random.Random(f"{seed}:{index}")

        font_path = rng.choice(fonts) if fonts else _fallback_font_path()
        # Prefer smaller type but keep every size possible: raising the
        # uniform fraction to a power pushes draws toward the small end.
        size_frac = rng.random() ** 3.0
        font_size = int(round((SIZE_MIN + (SIZE_MAX - SIZE_MIN) * size_frac) * scale))
        angle = rng.uniform(-90.0, 90.0)
        color = _random_color(rng)

        # Thin dark outline only when sitting on a photo.
        stroke = max(2, int(round(font_size / 40))) if has_bg else 0

        sprite = _make_sprite(
            text, font_path, font_size, angle, color, stroke, max_width=int(w * 2.6)
        )

        # Guardrail: never let a rotated sprite exceed the canvas.
        sw, sh = sprite.size
        if sw > w or sh > h:
            factor = min(w / sw, h / sh)
            sprite = sprite.resize(
                (max(1, int(sw * factor)), max(1, int(sh * factor))), Image.LANCZOS
            )
            sw, sh = sprite.size

        # Position anywhere, fully on screen.
        x = rng.randint(0, max(0, w - sw))
        y = rng.randint(0, max(0, h - sh))

        start_frame = max(0, int(round((start_s + offset) * fps)))

        # Cap the overshoot so even the biggest word stays fully on screen.
        peak = min(OVERSHOOT, w / sw, h / sh) if sw and sh else OVERSHOOT
        peak = max(1.0, peak)

        layout.append(
            WordSprite(
                text=text,
                x=x,
                y=y,
                start_frame=start_frame,
                sprite=sprite,
                canvas_size=(w, h),
                n_anim=n_anim,
                peak=peak,
                order=index,
            )
        )

    # Stable sort by time: draw order == time order (newest on top).
    layout.sort(key=lambda s: (s.start_frame, s.order))
    return layout


# ---------------------------------------------------------------- render

def _stamp(canvas: Image.Image, sprite: Image.Image, xy: Tuple[int, int]) -> None:
    """Alpha-composite an RGBA sprite onto an RGB canvas.

    ``canvas.paste(sprite, xy, sprite)`` would convert the RGBA *sprite* to
    luminance for the mask, so the alpha band must be passed explicitly.
    """
    canvas.paste(sprite, xy, sprite.getchannel("A"))


def _report(progress, fraction: float, desc: str) -> None:
    if progress is None:
        return
    try:
        progress(min(1.0, max(0.0, fraction)), desc=desc)
    except TypeError:
        try:
            progress(fraction)
        except Exception:
            pass
    except Exception:
        pass


def render_preview(
    words: Sequence[dict],
    size: Tuple[int, int] = (1080, 1920),
    bg_image: Optional[str] = None,
    seed: int = 0,
    offset: float = 0.0,
    fps: int = 30,
    caps: bool = True,
) -> Image.Image:
    """The final collage: every word drawn at full size, in time order."""
    w, h = normalize_size(size)
    canvas = make_background((w, h), bg_image)
    for item in build_layout(
        words, (w, h), bg_image=bg_image, seed=seed,
        fps=fps, offset=offset, caps=caps,
    ):
        _stamp(canvas, item.sprite, (item.x, item.y))
    return canvas


class RenderCancelled(Exception):
    """Raised when a render is stopped from the UI."""


def render_video(
    words: Sequence[dict],
    audio_path: str,
    out_path: str,
    size: Tuple[int, int] = (1080, 1920),
    bg_image: Optional[str] = None,
    seed: int = 0,
    fps: int = 30,
    offset: float = 0.0,
    progress: Optional[Callable] = None,
    caps: bool = True,
    cancel: Optional[Callable[[], bool]] = None,
) -> str:
    """Render the video and mux the original audio. Returns *out_path*."""
    check_ffmpeg()
    if not os.path.isfile(audio_path):
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    w, h = normalize_size(size)
    fps = max(1, int(round(fps)))

    duration = audio_duration(audio_path)
    if duration <= 0:
        raise ValueError("Could not read the audio duration (empty file?).")

    layout = build_layout(
        words, (w, h), bg_image=bg_image, seed=seed,
        fps=fps, offset=offset, caps=caps,
    )
    if not layout:
        raise ValueError("No drawable words: the transcription is empty.")

    total_frames = max(1, int(round(duration * fps)))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)

    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        # raw frames from stdin
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
        # original audio
        "-i", audio_path,
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        out_path,
    ]

    canvas = make_background((w, h), bg_image)
    active: List[WordSprite] = []
    next_word = 0
    started = time.time()
    report_every = max(1, total_frames // 100)

    # stderr goes to a temp file: avoids a pipe deadlock if ffmpeg gets chatty.
    with tempfile.TemporaryFile() as errfile:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errfile
        )
        assert proc.stdin is not None
        broken = False
        cancelled = False

        try:
            for frame_index in range(total_frames):
                # The Stop button flips this flag; bail out between frames.
                if cancel is not None and cancel():
                    cancelled = True
                    break

                # 1. new words start here and begin their pop-in
                while (
                    next_word < len(layout)
                    and layout[next_word].start_frame <= frame_index
                ):
                    active.append(layout[next_word])
                    next_word += 1

                # 2. commit words whose animation just finished (once, ever)
                if active:
                    still_animating = []
                    for item in active:
                        if frame_index - item.start_frame >= item.n_anim:
                            _stamp(canvas, item.sprite, (item.x, item.y))
                            item.release_anim()
                        else:
                            still_animating.append(item)
                    active = still_animating

                # 3. pop-in frames are drawn on a temp copy, never committed
                if active:
                    frame_img = canvas.copy()
                    for item in active:
                        img, pos = item.anim_frame(frame_index - item.start_frame)
                        _stamp(frame_img, img, pos)
                else:
                    frame_img = canvas

                try:
                    proc.stdin.write(frame_img.tobytes())
                except (BrokenPipeError, OSError):
                    broken = True
                    break

                if progress is not None and (
                    frame_index % report_every == 0 or frame_index == total_frames - 1
                ):
                    frac = (frame_index + 1) / total_frames
                    elapsed = time.time() - started
                    eta = (elapsed / frac - elapsed) if frac > 0 else 0
                    _report(
                        progress,
                        frac,
                        f"Rendering frame {frame_index + 1}/{total_frames} "
                        f"· {frac * 100:.0f}% · ETA {eta:.0f}s",
                    )
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass
            if cancelled:
                proc.terminate()
            code = proc.wait()
            errfile.seek(0)
            stderr = errfile.read().decode("utf-8", "replace").strip()

    if cancelled:
        # Kill the half-written file so the temp folder isn't left with junk.
        try:
            os.remove(out_path)
        except OSError:
            pass
        raise RenderCancelled("Render stopped by user.")

    if code != 0 or broken:
        raise RuntimeError(f"ffmpeg failed (exit {code}):\n{stderr[-4000:]}")

    if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
        raise RuntimeError("ffmpeg reported success but produced no output file.")

    _report(progress, 1.0, "Video ready")
    return out_path
