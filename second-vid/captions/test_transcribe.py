"""Test transcribe.py on a real English speech clip.

Run:
    python test_transcribe.py [audio] [model]

Default clip: OpenAI Whisper's public-domain JFK test fixture (11 s).
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time

from transcribe import audio_duration, transcribe

DEFAULT_AUDIO = "/tmp/opencode/jfk.flac"
FAILS = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    if not cond:
        FAILS.append(name)


def main() -> int:
    audio = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_AUDIO
    model = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("ASR_MODEL", "base")

    if not os.path.isfile(audio):
        print(f"missing audio: {audio}")
        return 1

    duration = audio_duration(audio)
    print(f"\n[transcribe] {audio} · {duration:.2f}s · model={model}")

    t0 = time.time()
    words = transcribe(audio, model)
    elapsed = time.time() - t0
    print(f"  {len(words)} words in {elapsed:.1f}s")

    check("returns words", len(words) > 5, str(len(words)))
    check(
        "every row has word/start/end",
        all({"word", "start", "end"} <= set(w) for w in words),
    )
    check("timestamps are numeric and ordered",
          all(words[i]["start"] <= words[i + 1]["start"] for i in range(len(words) - 1)))
    check("end >= start",
          all(w["end"] >= w["start"] - 1e-6 for w in words))
    check("first word starts early", words[0]["start"] < 2.0, f"{words[0]['start']}")
    check("last word inside audio", words[-1]["end"] <= duration + 0.5,
          f"{words[-1]['end']} vs {duration}")
    check("no empty words", all(w["word"].strip() for w in words))

    text = " ".join(w["word"] for w in words).lower()
    print("\n  transcript:", text[:300])
    for expected in ("country", "ask"):
        check(f"contains '{expected}'", expected in text.replace(",", "").replace(".", ""))

    # --- mp3 decoding path (faster-whisper shells out to ffmpeg's decoder) ---
    tmp = tempfile.mkdtemp(prefix="kinetic_asr_")
    mp3 = os.path.join(tmp, "clip.mp3")
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", audio, mp3],
        check=True,
    )
    words_mp3 = transcribe(mp3, model)
    check("mp3 input decodes and transcribes", len(words_mp3) > 5, str(len(words_mp3)))

    # --- empty / silent audio -> empty list, no crash ---
    silent = os.path.join(tmp, "silence.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "2", silent],
        check=True,
    )
    silent_words = transcribe(silent, model)
    check("silence returns a list (VAD filters it)", isinstance(silent_words, list),
          f"{len(silent_words)} words")

    # --- Roman output for Urdu and Hindi (transliteration, never translation) ---
    from romanize import romanize_words

    urdu = [{"word": w, "start": 0.0, "end": 0.0} for w in ("آپ", "کیسے", "ہیں،")]
    roman = " ".join(w["word"] for w in romanize_words(urdu))
    check("Urdu is written in Roman letters", roman == "aap kaise hain،", roman)
    hindi = [{"word": w, "start": 0.0, "end": 0.0} for w in ("आप", "कैसे", "हैं")]
    roman_hi = " ".join(w["word"] for w in romanize_words(hindi))
    check("Hindi is written in Roman letters", roman_hi == "aap kaise hain", roman_hi)
    mixed = [{"word": w, "start": 0.0, "end": 0.0} for w in ("मैं", "office", "गया")]
    roman_mixed = " ".join(w["word"] for w in romanize_words(mixed))
    check("mixed Hindi/English keeps English", roman_mixed == "main office gaya", roman_mixed)
    russ = romanize_words([{"word": "привет", "start": 0.0, "end": 0.0}])
    check("other scripts fall back to unidecode", russ[0]["word"] == "privet", russ[0]["word"])
    latin = romanize_words([{"word": "hello", "start": 0.0, "end": 0.0}])
    check("Latin words are left alone", latin[0]["word"] == "hello", latin[0]["word"])

    print("\n" + ("ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
