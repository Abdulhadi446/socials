# Sample audio

Ready-to-use English speech for the app. Drop any file into the **Audio** box,
hit **Transcribe**, and render.

| File | Length | Voice | Content |
| --- | --- | --- | --- |
| [`jfk-inaugural.flac`](jfk-inaugural.flac) | 11 s | John F. Kennedy | Excerpt from the 1961 inaugural address |
| [`osr-female-34s.wav`](osr-female-34s.wav) | 34 s | female | Harvard sentences |
| [`osr-male-47s.wav`](osr-male-47s.wav) | 47 s | male | Harvard sentences |
| [`osr-male-48s.wav`](osr-male-48s.wav) | 48 s | male | Harvard sentences |

The JFK clip is short and dense — good for checking word timing. The three
Harvard passages are longer and have pauses, so the screen really fills up;
they also give you a female and male voice to compare.

All four were transcribed with `base` during setup: 22, 82, 80 and 83 words
respectively, with clean timestamps.

## Render one from the command line

```bash
.venv/bin/python - <<'PY'
from transcribe import transcribe
from render import render_video

audio = "samples/osr-female-34s.wav"
words = transcribe(audio, "base")
render_video(words, audio, "osr-demo.mp4", size=(1080, 1920), seed=2026)
PY
```

## Sources

- **JFK excerpt** — public domain (work of the U.S. federal government),
  downloaded from the [Whisper test fixtures](https://github.com/openai/whisper/blob/main/tests/jfk.flac).
- **`osr-*.wav`** — Harvard sentences read by American English speakers, from
  the [Open Speech Repository](https://www.voiptroubleshooter.com/open_speech/),
  16-bit PCM, 8 kHz mono. Their terms allow testing, research and other
  reasonable use and require identifying the source as **Open Speech
  Repository**.

To fetch them again:

```bash
curl -fL -o samples/jfk-inaugural.flac \
  https://raw.githubusercontent.com/openai/whisper/main/tests/jfk.flac
curl -fL -o samples/osr-female-34s.wav \
  https://www.voiptroubleshooter.com/open_speech/american/OSR_us_000_0010_8k.wav
curl -fL -o samples/osr-male-47s.wav \
  https://www.voiptroubleshooter.com/open_speech/american/OSR_us_000_0030_8k.wav
curl -fL -o samples/osr-male-48s.wav \
  https://www.voiptroubleshooter.com/open_speech/american/OSR_us_000_0040_8k.wav
```
