"""What features taken out of Shelf left behind on a server, cleared once at startup."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

log = logging.getLogger("shelf.leftovers")

# The AI DJ (taken out in 2.1.7) downloaded its voices, its writer and their Python into these.
DJ_DOWNLOADS = ("tts", "tts-chatterbox", "llm", "dj-voice")


def remove_dj_downloads(data_dir: Path) -> None:
    for name in DJ_DOWNLOADS:
        path = data_dir / name
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
            log.info("Removed the old DJ's %s folder", name)
