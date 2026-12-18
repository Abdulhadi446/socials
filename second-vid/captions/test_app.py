"""End-to-end test: launch the Gradio app, drive it through its HTTP API.

Run:
    python test_app.py [audio]

Requires the same venv as the app (gradio_client ships with gradio).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request

FAILS = []
PORT = int(os.environ.get("TEST_PORT", "7861"))
AUDIO = sys.argv[1] if len(sys.argv) > 1 else "/tmp/opencode/jfk.flac"
SIZE = "1080 x 1920 · vertical (default)"


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))
    if not cond:
        FAILS.append(name)


def table(rows):
    """Build the dataframe payload the UI itself sends (Gradio's DataframeData)."""
    return {"headers": ["word", "start", "end"], "data": [list(r) for r in rows]}


def path_of(value):
    """Gradio returns VideoData/FileData dicts to API clients; pull the path out."""
    if isinstance(value, dict):
        for key in ("video", "path", "name"):
            if key in value:
                return path_of(value[key])
        return ""
    return value or ""


def wait_for_server(url: str, timeout: float = 180.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def main() -> int:
    if not os.path.isfile(AUDIO):
        print(f"missing audio: {AUDIO}")
        return 1

    env = dict(os.environ, GRADIO_SERVER_PORT=str(PORT), GRADIO_SERVER_NAME="127.0.0.1")
    log_path = "/tmp/opencode/gradio_test.log"
    log = open(log_path, "w")
    proc = subprocess.Popen(
        [sys.executable, "app.py"],
        env=env, stdout=log, stderr=subprocess.STDOUT, text=True,
    )

    try:
        print(f"[app] starting on :{PORT} …")
        up = wait_for_server(f"http://127.0.0.1:{PORT}/")
        check("Gradio server boots", up)
        if not up:
            log.flush()
            print(open(log_path).read()[-3000:])
            return 1

        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/") as resp:
            html = resp.read().decode("utf-8", "replace")
        check("page contains the app title", "Kinetic Typography" in html)

        from gradio_client import Client, handle_file

        client = Client(f"http://127.0.0.1:{PORT}/", verbose=False)
        api = client.view_api(return_format="dict", print_info=False)
        named = api.get("named_endpoints", {})
        for endpoint in ("/transcribe", "/preview", "/render"):
            check(f"endpoint {endpoint} exists", endpoint in named)

        # 1. transcribe
        print("\n[1] /transcribe")
        result = client.predict(
            handle_file(AUDIO), "tiny", 1.0, False, True, api_name="/transcribe"
        )
        rows, status = result[0], result[1]
        bar = result[2] if len(result) > 2 else ""
        if isinstance(rows, dict):  # gradio may send {headers, data}
            rows = rows.get("data", [])
        print(f"  status: {status[:120]}")
        check("transcribe returned rows", len(rows) > 5, f"{len(rows)} rows")
        check("progress bar reaches 100%", 'class="kbar"' in bar and "100%" in bar, bar[:90])
        check("rows are [word, start, end]",
              all(len(r) == 3 for r in rows), str(rows[:2]))
        check("timestamps are floats",
              isinstance(rows[0][1], (int, float)) and isinstance(rows[0][2], (int, float)))

        # 2. preview (uses the returned, editable table as input)
        print("\n[2] /preview")
        preview, pstatus = client.predict(table(rows), SIZE, None, 424242, 0.0, True, api_name="/preview")
        check("preview PNG written", os.path.isfile(preview), preview)
        check("preview status mentions seed", "424242" in pstatus)
        from PIL import Image
        with Image.open(preview) as im:
            check("preview is 1080x1920", im.size == (1080, 1920), str(im.size))

        # 3. render video
        print("\n[3] /render")
        t0 = time.time()
        video, vstatus, download, rbar = client.predict(
            table(rows), SIZE, None, 424242, 24, 0.0, True, handle_file(AUDIO),
            api_name="/render",
        )
        elapsed = time.time() - t0
        video, download = path_of(video), path_of(download)
        check("render shows a completed progress bar", "Render complete" in rbar and "100%" in rbar, rbar[:90])
        check("render returned a video path", bool(video) and os.path.isfile(video), str(video))
        # Video and File each get their own cache copy of the same MP4.
        check("download file is the same video",
              bool(download) and os.path.isfile(download)
              and os.path.getsize(download) == os.path.getsize(video),
              f"{download}")
        print(f"  rendered in {elapsed:.1f}s: {video}")

        if video and os.path.isfile(video):
            info = json.loads(subprocess.run(
                ["ffprobe", "-v", "error", "-show_streams", "-show_format",
                 "-of", "json", video],
                capture_output=True, text=True,
            ).stdout)
            kinds = [s["codec_type"] for s in info["streams"]]
            check("output has video + audio", kinds.count("video") == 1 and kinds.count("audio") == 1, str(kinds))
            check("output duration ~ audio duration (11s)",
                  abs(float(info["format"]["duration"]) - 11.0) < 0.5,
                  info["format"]["duration"])
            check("output is playable h264", any(
                s.get("codec_name") == "h264" for s in info["streams"] if s["codec_type"] == "video"
            ))

        # 4. edited-table path: drop rows / add a row, make sure render reads the table
        print("\n[4] edited table is what gets rendered")
        edited = [list(r) for r in rows[:6]]
        edited.append(["INJECTED", 10.0, 10.5])
        video2, _, _, _ = client.predict(
            table(edited), "1080 x 1080 · square", None, 1, 24, 0.0, False, handle_file(AUDIO),
            api_name="/render",
        )
        video2 = path_of(video2)
        check("renders from an edited table", bool(video2) and os.path.isfile(video2), str(video2))
        if video2 and os.path.isfile(video2):
            info = json.loads(subprocess.run(
                ["ffprobe", "-v", "error", "-show_streams", "-select_streams", "v:0",
                 "-of", "json", video2],
                capture_output=True, text=True,
            ).stdout)
            v = info["streams"][0]
            check("square size honoured", (v["width"], v["height"]) == (1080, 1080),
                  f"{v['width']}x{v['height']}")

        # 5. empty table -> clean error, not a crash
        print("\n[5] empty table")
        try:
            client.predict(table([["", None, None]]), SIZE, None, 1, 24, 0.0, True, handle_file(AUDIO),
                           api_name="/render")
            check("empty table raises a user-facing error", False)
        except Exception as exc:
            check("empty table raises a user-facing error", "No words" in str(exc), str(exc)[:160])

        # 6. seed reroll endpoint
        print("\n[6] /reroll")
        new_seed = client.predict(api_name="/reroll")
        check("reroll returns an int seed", isinstance(new_seed, (int, float)), str(new_seed))

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()

    print("\n" + ("ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
