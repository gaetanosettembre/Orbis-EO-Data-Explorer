"""Open a file's containing folder in the OS file manager (local clients only)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


class RevealError(RuntimeError):
    pass


def reveal_in_file_manager(path: str) -> None:
    """Show ``path`` selected in Explorer/Finder, or open its folder elsewhere.

    The path always comes from the index, never from the request.
    """
    p = Path(path)
    if not p.exists():
        raise RevealError(f"path not found or not reachable: {path}")
    try:
        if sys.platform == "win32":
            # explorer.exe returns exit code 1 even on success; do not check it.
            subprocess.Popen(["explorer", f"/select,{p}"])
        elif sys.platform == "darwin":
            subprocess.run(["open", "-R", str(p)], check=True, timeout=10)
        else:
            subprocess.run(["xdg-open", str(p.parent)], check=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RevealError(f"could not open the file manager: {exc}") from exc
