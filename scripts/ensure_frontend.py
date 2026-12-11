"""Build the web interface if it is missing or older than its sources.

Used by start.bat / start.command so a fresh checkout, or one updated with ``git pull``,
gets an up-to-date UI without remembering to run ``npm run build``. Release downloads ship
the UI already built and without ``frontend/``: for them this does nothing, and Node.js is
never needed.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
BUILT = ROOT / "backend" / "src" / "orbis" / "static" / "index.html"
SOURCES = ("src", "public", "index.html", "package-lock.json", "vite.config.ts")


def newest_source_mtime() -> float:
    newest = 0.0
    for name in SOURCES:
        p = FRONTEND / name
        files = p.rglob("*") if p.is_dir() else [p]
        for f in files:
            if f.is_file():
                newest = max(newest, f.stat().st_mtime)
    return newest


def needs_build() -> bool:
    return not BUILT.is_file() or newest_source_mtime() > BUILT.stat().st_mtime


def main() -> int:
    if not FRONTEND.is_dir():  # a release download: the interface comes prebuilt
        if BUILT.is_file():
            return 0
        print(
            "This copy of Orbis has no web interface. Download the latest release zip from\n"
            "https://github.com/gaetanosettembre/Orbis-EO-Data-Explorer/releases",
            file=sys.stderr,
        )
        return 1
    if not needs_build():
        return 0
    npm = shutil.which("npm")
    if npm is None:
        print(
            "The web interface needs to be built, but npm was not found.\n"
            "Install Node.js (https://nodejs.org) and run this again, or use a release download\n"
            "(https://github.com/gaetanosettembre/Orbis-EO-Data-Explorer/releases), which\n"
            "includes the interface already built.",
            file=sys.stderr,
        )
        return 1
    print("Building the web interface (this happens after installing or updating)...", flush=True)
    if not (FRONTEND / "node_modules").is_dir():
        subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)
    subprocess.run([npm, "run", "build"], cwd=FRONTEND, check=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as exc:
        print(f"Building the web interface failed ({exc}).", file=sys.stderr)
        sys.exit(1)
