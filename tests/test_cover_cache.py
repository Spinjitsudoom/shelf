"""Cover thumbnails made once even when several requests ask for the same one at once (a page
showing the album twice, or the scanner warming covers): on Windows two of them writing the same
file made 'WinError 32: being used by another process' and a missing cover."""

import io
import threading
import time

from PIL import Image

from shelf import covers


def test_the_same_cover_asked_for_at_once_is_made_once(tmp_path, monkeypatch):
    buf = io.BytesIO()
    Image.new("RGB", (800, 800), "red").save(buf, "JPEG")
    loads = []

    def slow_load(src):
        loads.append(src)
        time.sleep(0.2)  # long enough for every thread to be waiting on the same cover
        return buf.getvalue()

    monkeypatch.setattr(covers, "_load_source_bytes", slow_load)
    src = tmp_path / "music" / "cover.jpg"
    src.parent.mkdir()
    src.write_bytes(buf.getvalue())
    cache = tmp_path / "covers"
    cache.mkdir()
    results, errors = [], []

    def ask():
        try:
            results.append(covers.get_cover(cache, f"file:{src}", 320))
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=ask) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == [] and len(set(results)) == 1 and results[0].is_file()
    assert len(loads) == 1
    assert not list(cache.glob("*.tmp"))
