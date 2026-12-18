"""Word-level speech-to-text using faster-whisper.

Whisper models are cached per size so switching seeds / canvas sizes in the
UI never reloads weights (or re-downloads them).
"""

from __future__ import annotations

import os
import subprocess
from typing import Dict, List, Optional

import numpy as np

SAMPLE_RATE = 16_000

# Loaded models keyed by size, e.g. {"small": WhisperModel(...)}
_MODEL_CACHE: Dict[str, object] = {}


class TranscribeCancelled(Exception):
    """Raised when transcription is stopped from the UI."""


def _cuda_available() -> bool:
    """faster-whisper runs on CTranslate2, so ask CTranslate2 directly
    instead of pulling in torch just to check the GPU."""
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def load_model(model_size: str = "small"):
    """Load (and cache) a WhisperModel, preferring GPU float16."""
    if model_size in _MODEL_CACHE:
        return _MODEL_CACHE[model_size]

    from faster_whisper import WhisperModel

    if _cuda_available():
        try:
            model = WhisperModel(model_size, device="cuda", compute_type="float16")
        except Exception as exc:  # missing cuDNN / driver mismatch / OOM
            print(f"[transcribe] CUDA unavailable ({exc}); using CPU int8")
            model = WhisperModel(model_size, device="cpu", compute_type="int8")
    else:
        model = WhisperModel(model_size, device="cpu", compute_type="int8")

    _MODEL_CACHE[model_size] = model
    return model


def _atempo_chain(speed: float) -> str:
    """Build an ffmpeg ``atempo`` filter chain for *speed*.

    Each atempo stage only accepts 0.5–100, so extreme speeds are split into
    several stages (e.g. 0.25 → ``atempo=0.5,atempo=0.5``). atempo changes the
    pace while keeping the pitch, which is what Whisper expects.
    """
    stages = []
    remaining = float(speed)
    while remaining < 0.5:
        stages.append("atempo=0.5")
        remaining /= 0.5
    while remaining > 100:
        stages.append("atempo=100")
        remaining /= 100
    stages.append(f"atempo={remaining:g}")
    return ",".join(stages)


def _decode_audio(
    path: str, sample_rate: int = SAMPLE_RATE, speed: float = 1.0
) -> np.ndarray:
    """Decode any ffmpeg-readable file to mono float32 at 16 kHz.

    ``speed`` < 1 slows the audio down (pitch preserved) before decoding; the
    returned array is then ``1 / speed`` times longer than the original.

    faster-whisper hands string paths to PyAV, whose API drifts between
    releases (PyAV 19 dropped ``metadata_errors``, which breaks
    faster-whisper's decoder). ffmpeg is already a hard dependency here, so
    decoding it ourselves keeps transcription working on any PyAV version.
    """
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-i",
        path,
        "-vn",
    ]
    if speed != 1.0:
        cmd += ["-filter:a", _atempo_chain(speed)]
    cmd += [
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "f32le",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:
        raise RuntimeError(
            "ffmpeg was not found on PATH; it is required to decode audio."
        ) from exc

    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()[-400:]
        raise RuntimeError(f"Could not decode audio with ffmpeg: {detail}")

    audio = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    if audio.size == 0:
        raise RuntimeError("Decoded audio is empty (no samples).")
    return audio


def transcribe(
    audio_path: str,
    model_size: str = "small",
    progress=None,
    cancel=None,
    speed: float = 1.0,
    translate: bool = False,
) -> List[dict]:
    """Transcribe *audio_path* and return ``[{word, start, end}, ...]``.

    ``progress`` is an optional callable ``progress(fraction, desc=...)``
    (Gradio's ``gr.Progress()`` fits) driven by segment timestamps.
    ``cancel`` is an optional callable returning True when the job should stop.
    ``speed`` < 1 slows the audio before transcription (fast speech is easier
    for the model at half speed); timestamps are mapped back to the original
    timeline, so the returned ``start``/``end`` always match the untouched
    audio that gets muxed into the final video.
    ``translate`` switches Whisper to its English translation task, so speech
    in any language is written in English (timestamps are unaffected).
    """
    if not audio_path or not os.path.isfile(audio_path):
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    speed = float(speed or 1.0)
    if not 0 < speed <= 4:
        raise ValueError(f"speed must be in (0, 4], got {speed}")

    audio = _decode_audio(audio_path, speed=speed)
    model = load_model(model_size)
    if cancel is not None and cancel():
        raise TranscribeCancelled("Transcription stopped by user.")
    segments, info = model.transcribe(
        audio,
        task="translate" if translate else "transcribe",
        word_timestamps=True,
        vad_filter=True,
        beam_size=5,
        condition_on_previous_text=False,
    )

    duration = float(getattr(info, "duration", 0.0) or 0.0)
    if duration <= 0:
        duration = len(audio) / SAMPLE_RATE
    words: List[dict] = []

    # ``segments`` is a lazy generator: decoding happens while iterating, so
    # this is also where we can report progress.
    for segment in segments:
        if cancel is not None and cancel():
            raise TranscribeCancelled("Transcription stopped by user.")
        for w in segment.words or []:
            text = (w.word or "").strip()
            if not text:
                continue
            # Slowed audio stretches time by 1/speed: map back to the original.
            words.append(
                {
                    "word": text,
                    "start": round(float(w.start) * speed, 3),
                    "end": round(float(w.end) * speed, 3),
                }
            )
        if progress is not None and duration > 0:
            frac = min(1.0, max(0.0, float(segment.end) / duration))
            _report(progress, 0.05 + 0.9 * frac, f"Transcribing… {frac * 100:.0f}%")

    if progress is not None:
        _report(progress, 1.0, f"Transcribed {len(words)} words")

    return words


def _report(progress, fraction: float, desc: str) -> None:
    """Be tolerant of plain callables and Gradio's Progress alike."""
    try:
        progress(fraction, desc=desc)
    except TypeError:
        try:
            progress(fraction)
        except Exception:
            pass
    except Exception:
        pass


def audio_duration(path: str) -> Optional[float]:
    """Duration in seconds via ffprobe (returns None if unknown)."""
    try:
        out = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                path,
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return float(out)
    except Exception:
        return None
