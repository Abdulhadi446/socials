"""app.py — Gradio UI for the kinetic typography generator.

Flow:
    audio -> Transcribe (editable word table) -> Preview / Render
"""

from __future__ import annotations

import html
import os
import queue
import random
import shutil
import tempfile
import threading
import time
import traceback

import gradio as gr

from render import (
    RenderCancelled,
    check_ffmpeg,
    normalize_size,
    render_preview,
    render_video,
)
from romanize import has_script, romanize_words
from transcribe import TranscribeCancelled, transcribe

# ---------------------------------------------------------------- config

SIZES = {
    "1080 x 1920 · vertical (default)": (1080, 1920),
    "1920 x 1080 · landscape": (1920, 1080),
    "1080 x 1080 · square": (1080, 1080),
}

MODELS = ["tiny", "base", "small", "medium", "large-v3"]

OUTPUT_ROOT = os.path.join(tempfile.gettempdir(), "kinetic_typography")

# (abspath, mtime, model) -> words
_STT_CACHE: dict = {}

FFMPEG_ERROR = ""
try:
    check_ffmpeg()
except Exception as exc:  # surfaced as a banner in the UI
    FFMPEG_ERROR = str(exc)


def _cleanup_old_outputs(max_age_hours: float = 24.0) -> None:
    """Keep the temp output folder from growing forever."""
    if not os.path.isdir(OUTPUT_ROOT):
        return
    cutoff = time.time() - max_age_hours * 3600
    for name in os.listdir(OUTPUT_ROOT):
        path = os.path.join(OUTPUT_ROOT, name)
        try:
            if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
                os.remove(path)
        except OSError:
            pass


def _new_output_path(seed: int) -> str:
    os.makedirs(OUTPUT_ROOT, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return os.path.join(OUTPUT_ROOT, f"kinetic-{stamp}-seed{seed}.mp4")


# ---------------------------------------------------------------- data

def df_to_words(value) -> list:
    """Turn whatever gr.Dataframe hands back into [{word, start, end}]."""
    rows = []
    if value is None:
        return []
    if isinstance(value, dict):
        rows = value.get("data") or []
    elif hasattr(value, "values") and hasattr(value, "columns"):
        rows = value.values.tolist()
    elif isinstance(value, (list, tuple)):
        rows = value

    words = []
    for row in rows:
        if row is None:
            continue
        if isinstance(row, dict):
            raw_word = row.get("word")
            raw_start = row.get("start")
            raw_end = row.get("end")
        else:
            row = list(row)
            if len(row) < 3:
                continue
            raw_word, raw_start, raw_end = row[0], row[1], row[2]

        word = "" if raw_word is None else str(raw_word).strip()
        if not word:
            continue
        try:
            start = float(raw_start)
            end = float(raw_end)
        except (TypeError, ValueError):
            continue
        if end <= start:
            end = start + 0.05
        words.append({"word": word, "start": start, "end": end})

    words.sort(key=lambda w: w["start"])
    return words


def _words_to_rows(words: list) -> list:
    return [[w["word"], round(w["start"], 3), round(w["end"], 3)] for w in words]


def _bar(fraction: float, detail: str = "", title: str = "Working") -> str:
    """A small HTML progress bar streamed into the page during long jobs."""
    pct = max(0, min(100, round(float(fraction) * 100)))
    detail_html = (
        f'<div class="kbar-detail">{html.escape(detail)}</div>' if detail else ""
    )
    return (
        '<div class="kbar-wrap">'
        f'<div class="kbar-head"><span>{html.escape(title)}</span>'
        f"<b>{pct}%</b></div>"
        f'<div class="kbar"><div class="kbar-fill" style="width:{pct}%"></div></div>'
        f"{detail_html}</div>"
    )


# ---------------------------------------------------------------- cancellation

# The running job's worker checks this event between steps; the Stop button
# sets it. A fresh event per job keeps an old, winding-down worker cancelled
# even if a new job starts right away.
_CURRENT_CANCEL = None


def _new_cancel() -> threading.Event:
    global _CURRENT_CANCEL
    _CURRENT_CANCEL = threading.Event()
    return _CURRENT_CANCEL


def stop_job():
    """Stop whatever is running right now."""
    if _CURRENT_CANCEL is not None:
        _CURRENT_CANCEL.set()
    return "■ Stopped by user.", _bar(0.0, "No job running", "Stopped")


# ---------------------------------------------------------------- job state

# Snapshot of the one running job. Worker threads update it and a gr.Timer on
# the page repaints it, so refreshing the browser brings the progress bar back
# instead of losing it (the job itself keeps running server-side).
_JOB_LOCK = threading.Lock()
_JOB = {
    "id": 0,
    "active": False,
    "final": False,
    "title": "",
    "fraction": 0.0,
    "detail": "",
    "status": "",
}


def _job_start(title: str, status: str) -> int:
    with _JOB_LOCK:
        _JOB["id"] += 1
        _JOB.update(
            active=True, final=False, title=title,
            fraction=0.0, detail="", status=status,
        )
        return _JOB["id"]


def _job_progress(job_id: int, fraction: float, detail: str, status: str) -> None:
    with _JOB_LOCK:
        if _JOB["id"] == job_id and _JOB["active"]:
            _JOB.update(fraction=float(fraction), detail=detail, status=status)


def _job_finish(job_id: int, status: str, detail: str = "") -> None:
    with _JOB_LOCK:
        if _JOB["id"] == job_id:
            _JOB.update(
                active=False, final=True, fraction=1.0,
                detail=detail, status=status,
            )


def _job_hide() -> None:
    """Drop the finished snapshot so it can't overwrite newer messages."""
    with _JOB_LOCK:
        _JOB["final"] = False


def poll_job():
    """gr.Timer tick: repaint the running (or just-finished) job's progress."""
    with _JOB_LOCK:
        if not _JOB["active"] and not _JOB["final"]:
            return gr.skip(), gr.skip()
        return (
            _JOB["status"],
            _bar(_JOB["fraction"], _JOB["detail"], _JOB["title"]),
        )


# ---------------------------------------------------------------- handlers

def _maybe_romanize(words, roman, translate):
    """Non-Latin script -> Roman letters, only when asked and nothing was translated.

    Returns the words plus a short note for the status line ("" when the
    text was left alone).
    """
    if not (roman and not translate):
        return words, ""
    if not any(has_script(w.get("word", "")) for w in words):
        return words, ""
    return romanize_words(words), " · Roman"


def do_transcribe(audio, model_size, speed, translate, roman):
    if not audio:
        raise gr.Error("Upload an audio file first.")

    speed = float(speed or 1.0)
    translate = bool(translate)
    roman = bool(roman)
    notes = ""
    if speed != 1.0:
        notes += f" · slowed to {speed:g}× for the model"
    if translate:
        notes += " · written in English"
    key = (os.path.abspath(audio), os.path.getmtime(audio), model_size, speed, translate)
    if key in _STT_CACHE:
        _job_hide()
        words, roman_note = _maybe_romanize(_STT_CACHE[key], roman, translate)
        rows = _words_to_rows(words)
        last = words[-1]["end"] if words else 0.0
        yield (
            rows,
            f"**{len(words)} words** (cached{notes}{roman_note}) · last word ends at "
            f"**{last:.2f}s**. Fix anything in the table, then preview or render.",
            _bar(1.0, f"{len(words)} words", "Transcription ready"),
        )
        return

    updates = queue.Queue()
    out = {}
    cancel = _new_cancel()
    job_id = _job_start("Transcribing audio", "⏳ Transcribing…")

    def report(fraction, desc=""):
        _job_progress(job_id, fraction, desc, "⏳ Transcribing…")
        updates.put((float(fraction), desc))

    def work():
        try:
            out["words"] = transcribe(
                audio,
                model_size,
                progress=report,
                cancel=cancel.is_set,
                speed=speed,
                translate=translate,
            )
        except TranscribeCancelled:
            _job_finish(job_id, "■ Stopped", "Stopped by user")
        except BaseException as exc:
            out["error"] = exc
            _job_finish(job_id, "Transcription failed", str(exc)[:200])
            traceback.print_exc()
        else:
            words = out["words"]
            if words:
                _job_finish(job_id, "Transcription ready", f"{len(words)} words")
            else:
                _job_finish(job_id, "No speech detected", "Try a larger model")
        finally:
            updates.put(None)

    threading.Thread(target=work, daemon=True).start()
    yield (
        gr.skip(),
        "⏳ Transcribing…",
        _bar(
            0.0,
            f"Loading Whisper {model_size}…{notes}",
            "Transcribing audio",
        ),
    )

    while True:
        if cancel.is_set():
            break
        try:
            item = updates.get(timeout=0.2)
        except queue.Empty:
            continue
        if item is None:
            break
        fraction, desc = item
        yield gr.skip(), "⏳ Transcribing…", _bar(
            fraction, desc, "Transcribing audio"
        )

    if cancel.is_set():
        return

    if "error" in out:
        raise gr.Error(f"Transcription failed: {out['error']}")

    words = out["words"]
    if not words:
        raise gr.Error(
            "No speech detected. Check the audio (or try a larger Whisper model)."
        )

    _STT_CACHE[key] = words
    words, roman_note = _maybe_romanize(words, roman, translate)
    rows = _words_to_rows(words)
    last = words[-1]["end"]
    yield (
        rows,
        f"**{len(words)} words** (transcribed{notes}{roman_note}) · last word ends at "
        f"**{last:.2f}s**. Fix anything in the table, then preview or render.",
        _bar(1.0, f"{len(words)} words", "Transcription ready"),
    )


def do_preview(df, size_label, bg, seed, offset, caps):
    _job_hide()
    words = df_to_words(df)
    if not words:
        raise gr.Error("No words to draw. Run Transcribe first (or add rows).")
    if FFMPEG_ERROR:
        raise gr.Error(FFMPEG_ERROR)

    image = render_preview(
        words,
        size=SIZES.get(size_label, (1080, 1920)),
        bg_image=bg or None,
        seed=int(seed or 0),
        offset=float(offset or 0.0),
        caps=bool(caps),
    )
    return image, f"Preview of the final frame · **{len(words)} words** · seed `{int(seed or 0)}`"


def do_render(
    df, size_label, bg, seed, fps, offset, caps, audio
):
    if FFMPEG_ERROR:
        raise gr.Error(FFMPEG_ERROR)
    if not audio:
        raise gr.Error("Upload an audio file first.")

    words = df_to_words(df)
    if not words:
        raise gr.Error("No words to render. Run Transcribe first (or add rows).")

    out_path = _new_output_path(int(seed or 0))
    updates = queue.Queue()
    out = {}
    cancel = _new_cancel()
    job_id = _job_start("Rendering video", "⏳ Rendering…")

    def report(fraction, desc=""):
        _job_progress(job_id, fraction, desc, "⏳ Rendering…")
        updates.put((float(fraction), desc))

    def work():
        try:
            out["path"] = render_video(
                words,
                audio,
                out_path,
                size=SIZES.get(size_label, (1080, 1920)),
                bg_image=bg or None,
                seed=int(seed or 0),
                fps=int(fps),
                offset=float(offset or 0.0),
                caps=bool(caps),
                progress=report,
                cancel=cancel.is_set,
            )
        except RenderCancelled:
            _job_finish(job_id, "■ Stopped", "Stopped by user")
        except BaseException as exc:
            out["error"] = exc
            _job_finish(job_id, "Render failed", str(exc)[:200])
            traceback.print_exc()
        else:
            size_mb = os.path.getsize(out_path) / (1024 * 1024)
            _job_finish(job_id, "Render complete", f"{len(words)} words · {size_mb:.1f} MB")
        finally:
            updates.put(None)

    worker = threading.Thread(target=work, daemon=True)
    worker.start()

    yield (
        gr.skip(),
        "⏳ Rendering…",
        gr.skip(),
        _bar(0.0, "Building word sprites…", "Rendering video"),
    )

    while True:
        if cancel.is_set():
            break
        try:
            item = updates.get(timeout=0.2)
        except queue.Empty:
            continue
        if item is None:
            break
        fraction, desc = item
        yield gr.skip(), "⏳ Rendering…", gr.skip(), _bar(
            fraction, desc, "Rendering video"
        )

    if cancel.is_set():
        return

    worker.join()
    if "error" in out:
        raise gr.Error(f"Render failed: {out['error']}")

    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    status = (
        f"✅ **Done** · {len(words)} words · seed `{int(seed or 0)}` · "
        f"{size_mb:.1f} MB\n\n`{out_path}`"
    )
    yield out_path, status, out_path, _bar(
        1.0, f"{len(words)} words · {size_mb:.1f} MB", "Render complete"
    )


def reroll_seed():
    return random.randint(0, 999_999)


# ---------------------------------------------------------------- UI

CSS = """
.gradio-container {max-width: 1240px !important;}
#title h1 {font-weight: 800; letter-spacing: -0.03em; margin-bottom: 0;}
#title p {opacity: .65; margin-top: 4px;}
#status {min-height: 44px;}
.kbar-wrap {margin: 6px 0 2px;}
.kbar-head {display: flex; justify-content: space-between; align-items: baseline; font-size: 13px; opacity: .75; margin-bottom: 6px;}
.kbar {height: 10px; border-radius: 999px; background: rgba(127, 127, 127, .22); overflow: hidden;}
.kbar-fill {height: 100%; border-radius: 999px; background: linear-gradient(90deg, #a3e635, #65a30d); transition: width .15s ease-out;}
.kbar-detail {font-size: 12px; opacity: .6; margin-top: 6px; font-variant-numeric: tabular-nums;}
footer {display: none !important;}
"""

with gr.Blocks(
    title="Kinetic Typography",
    theme=gr.themes.Base(primary_hue="lime", neutral_hue="zinc"),
    css=CSS,
) as demo:
    gr.Markdown(
        "# Kinetic Typography\n"
        "Every word lands the instant it is spoken — and stays there, forever. "
        "The screen slowly drowns in type.",
        elem_id="title",
    )

    if FFMPEG_ERROR:
        gr.Markdown(f"### ⚠️ ffmpeg missing\n```\n{FFMPEG_ERROR}\n```")

    with gr.Row():
        # ------------------------------------------------ left: inputs
        with gr.Column(scale=5):
            audio_in = gr.Audio(
                label="Audio (speech)",
                type="filepath",
                sources=["upload", "microphone"],
            )
            bg_in = gr.Image(
                label="Background image (optional)",
                type="filepath",
                height=160,
            )

            with gr.Accordion("Voice-to-text", open=True):
                with gr.Row():
                    model_dd = gr.Dropdown(
                        MODELS, value="small", label="Whisper model", scale=3
                    )
                    slowdown_dd = gr.Dropdown(
                        [
                            ("1× · normal", 1.0),
                            ("0.75× · slower", 0.75),
                            ("0.5× · half speed", 0.5),
                            ("0.25× · very slow", 0.25),
                        ],
                        value=1.0,
                        label="Slowdown (fast speech)",
                        info="Slows the audio only for transcription; the video keeps the original audio.",
                        scale=2,
                    )
                    transcribe_btn = gr.Button(
                        "Transcribe", variant="primary", scale=2
                    )
                translate_cb = gr.Checkbox(
                    value=False,
                    label="Write non-English speech in English",
                    info="Uses Whisper's translation task; timings stay the same.",
                )
                roman_cb = gr.Checkbox(
                    value=True,
                    label="Roman letters instead of native script",
                    info="Any language becomes Latin letters, e.g. 'aap kaise hain' - transliterated, not translated.",
                )

            with gr.Accordion("Look & timing", open=True):
                with gr.Row():
                    size_dd = gr.Dropdown(
                        list(SIZES), value=list(SIZES)[0], label="Canvas", scale=3
                    )
                    fps_sl = gr.Slider(
                        24, 60, value=30, step=1, label="FPS", scale=2
                    )
                with gr.Row():
                    seed_num = gr.Number(
                        value=random.randint(0, 999_999),
                        label="Seed",
                        precision=0,
                        scale=3,
                    )
                    reroll_btn = gr.Button("🎲 Re-roll", scale=2)
                offset_sl = gr.Slider(
                    -0.5, 0.5, value=0.0, step=0.01,
                    label="Timing offset (seconds)",
                )
                caps_cb = gr.Checkbox(value=True, label="ALL CAPS")

        # ------------------------------------------------ right: words + output
        with gr.Column(scale=7):
            with gr.Row():
                preview_btn = gr.Button("Preview last frame")
                render_btn = gr.Button("Render video", variant="primary")
                stop_btn = gr.Button("■ Stop", variant="stop")

            progress_bar = gr.HTML("", elem_id="progress")
            job_timer = gr.Timer(0.5)

            words_df = gr.Dataframe(
                headers=["word", "start", "end"],
                datatype=["str", "number", "number"],
                type="array",
                row_count=(1, "dynamic"),
                column_widths=["50%", "25%", "25%"],
                label="Words (editable — this is what gets rendered)",
                interactive=True,
                wrap=True,
            )
            status_md = gr.Markdown("", elem_id="status")

            with gr.Tabs():
                with gr.Tab("Preview"):
                    preview_img = gr.Image(
                        label="Final collage", type="pil", format="png", height=520
                    )
                with gr.Tab("Video"):
                    video_out = gr.Video(
                        label="Rendered video", autoplay=True, height=520
                    )
                    file_out = gr.File(label="Download MP4")

    # ---------------------------------------------------------------- wiring
    transcribe_event = transcribe_btn.click(
        do_transcribe,
        inputs=[audio_in, model_dd, slowdown_dd, translate_cb, roman_cb],
        outputs=[words_df, status_md, progress_bar],
        api_name="transcribe",
    )
    preview_btn.click(
        do_preview,
        inputs=[words_df, size_dd, bg_in, seed_num, offset_sl, caps_cb],
        outputs=[preview_img, status_md],
        api_name="preview",
    )
    render_event = render_btn.click(
        do_render,
        inputs=[
            words_df, size_dd, bg_in, seed_num, fps_sl, offset_sl, caps_cb, audio_in,
        ],
        outputs=[video_out, status_md, file_out, progress_bar],
        api_name="render",
    )
    reroll_btn.click(reroll_seed, outputs=seed_num, api_name="reroll")

    stop_btn.click(
        stop_job,
        outputs=[status_md, progress_bar],
        cancels=[transcribe_event, render_event],
        # The queue runs one job at a time; Stop must not wait behind it.
        concurrency_limit=None,
        api_name="stop",
    )

    # Repaint the running job every half second so a refreshed page gets its
    # progress bar back (the job keeps running server-side).
    job_timer.tick(
        poll_job,
        outputs=[status_md, progress_bar],
        concurrency_limit=None,
    )


if __name__ == "__main__":
    _cleanup_old_outputs()
    demo.queue(default_concurrency_limit=1)
    demo.launch(
        server_name=os.environ.get("GRADIO_SERVER_NAME", "127.0.0.1"),
        server_port=int(os.environ.get("GRADIO_SERVER_PORT", "7860")),
        # Rendered MP4s live in the temp dir, which is outside Gradio's
        # default allowlist; without this the video/download components 403.
        allowed_paths=[OUTPUT_ROOT],
        inbrowser=False,
        show_error=True,
    )
