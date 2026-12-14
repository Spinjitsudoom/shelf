"""install.sh: where it downloads Shelf from (issue #1: it asked for .../tags/v2.1.5v2.1.5.tar.gz)."""

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "install.sh"


def urls(tag: str) -> list[str]:
    body = SCRIPT.read_text()
    start = body.index("source_urls() {")
    func = body[start:body.index("\n}\n", start) + 3]
    out = subprocess.run(["bash", "-c", f'REPO=Spinjitsudoom/shelf\n{func}\nsource_urls "$1"', "_", tag],
                         capture_output=True, text=True, check=True).stdout
    return out.split()


def test_a_release_is_downloaded_by_its_tag():
    assert urls("v2.1.5") == ["https://github.com/Spinjitsudoom/shelf/archive/refs/tags/v2.1.5.tar.gz",
                              "https://codeload.github.com/Spinjitsudoom/shelf/tar.gz/refs/tags/v2.1.5"]


def test_no_release_gets_the_latest_code():
    assert urls("")[0] == "https://github.com/Spinjitsudoom/shelf/archive/refs/heads/main.tar.gz"
