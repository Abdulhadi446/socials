"""Download bold / display Google Fonts into fonts/.

Usage:
    python download_fonts.py          # skip fonts that already exist
    python download_fonts.py --force  # re-download everything

Fonts are pulled from the google/fonts GitHub repository (OFL / Apache),
which is the same source as fonts.google.com. Failures are reported but do
not abort the whole run, so a partial download still gives you a usable set.
"""

from __future__ import annotations

import argparse
import os
import sys
import urllib.error
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(BASE_DIR, "fonts")
RAW = "https://raw.githubusercontent.com/google/fonts/main/"

# folder path inside google/fonts -> local filename
FONTS = {
    "ofl/anton/Anton-Regular.ttf": "Anton-Regular.ttf",
    "ofl/archivoblack/ArchivoBlack-Regular.ttf": "ArchivoBlack-Regular.ttf",
    "ofl/bangers/Bangers-Regular.ttf": "Bangers-Regular.ttf",
    "ofl/bebasneue/BebasNeue-Regular.ttf": "BebasNeue-Regular.ttf",
    "ofl/blackopsone/BlackOpsOne-Regular.ttf": "BlackOpsOne-Regular.ttf",
    "ofl/lobster/Lobster-Regular.ttf": "Lobster-Regular.ttf",
    "apache/luckiestguy/LuckiestGuy-Regular.ttf": "LuckiestGuy-Regular.ttf",
    "ofl/pacifico/Pacifico-Regular.ttf": "Pacifico-Regular.ttf",
    "apache/permanentmarker/PermanentMarker-Regular.ttf": "PermanentMarker-Regular.ttf",
    "ofl/righteous/Righteous-Regular.ttf": "Righteous-Regular.ttf",
    "ofl/russoone/RussoOne-Regular.ttf": "RussoOne-Regular.ttf",
    "ofl/alfaslabone/AlfaSlabOne-Regular.ttf": "AlfaSlabOne-Regular.ttf",
    "ofl/titanone/TitanOne-Regular.ttf": "TitanOne-Regular.ttf",
    "ofl/staatliches/Staatliches-Regular.ttf": "Staatliches-Regular.ttf",
    "ofl/fugazone/FugazOne-Regular.ttf": "FugazOne-Regular.ttf",
    "apache/ultra/Ultra-Regular.ttf": "Ultra-Regular.ttf",
    "ofl/shrikhand/Shrikhand-Regular.ttf": "Shrikhand-Regular.ttf",
    "ofl/paytoneone/PaytoneOne-Regular.ttf": "PaytoneOne-Regular.ttf",
    "ofl/rubikmonoone/RubikMonoOne-Regular.ttf": "RubikMonoOne-Regular.ttf",
    "ofl/bowlbyone/BowlbyOne-Regular.ttf": "BowlbyOne-Regular.ttf",
    "ofl/changaone/ChangaOne-Regular.ttf": "ChangaOne-Regular.ttf",
    "ofl/bungee/Bungee-Regular.ttf": "Bungee-Regular.ttf",
    "ofl/oswald/Oswald[wght].ttf": "Oswald-Variable.ttf",
}


def _download(url: str, dest: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "kinetic-typography/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    if len(data) < 1024:
        raise ValueError("downloaded file is suspiciously small")
    with open(dest, "wb") as fh:
        fh.write(data)


def _validate(path: str) -> None:
    """Make sure Pillow can actually open the file as a font."""
    try:
        from PIL import ImageFont
    except ImportError:
        return  # script can run before `pip install -r requirements.txt`
    ImageFont.truetype(path, 24)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="re-download existing fonts")
    args = parser.parse_args()

    os.makedirs(FONT_DIR, exist_ok=True)

    ok, skipped, failed = [], [], []
    for remote, local in FONTS.items():
        dest = os.path.join(FONT_DIR, local)
        if os.path.isfile(dest) and not args.force:
            skipped.append(local)
            continue
        try:
            print(f"  ↓ {local}")
            _download(RAW + remote, dest)
            _validate(dest)
            ok.append(local)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError, OSError) as exc:
            failed.append((local, str(exc)))
            if os.path.exists(dest):
                os.remove(dest)  # never leave a half-written font behind
        except Exception as exc:  # invalid font data
            failed.append((local, str(exc)))
            if os.path.exists(dest):
                os.remove(dest)

    print(f"\n✅ {len(ok)} downloaded, {len(skipped)} already present", end="")
    if failed:
        print(f", ❌ {len(failed)} failed")
        for name, err in failed:
            print(f"   {name}: {err}")
        print("\nYou can drop any .ttf/.otf into fonts/ manually instead.")
    else:
        print(" — fonts/ is ready.")

    total = len([n for n in os.listdir(FONT_DIR) if n.lower().endswith((".ttf", ".otf"))])
    print(f"fonts/ now contains {total} font file(s).")
    return 0 if total else 1


if __name__ == "__main__":
    sys.exit(main())
