"""Shelf: a self-hosted music server for your own CD rips."""

import logging

__version__ = "2.1.7"


# numpy's maths library spreads each sum over every core, and on a 4-core server that took
# about twice the processor time for the same answer (Home: 4.1 s of CPU in 2.0 s, against 2.3 s
# in 2.3 s on one). Shelf serves several people and measures songs alongside: one each is plenty.
MATHS_THREADS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")


def one_maths_thread() -> None:
    """Before numpy loads: one maths thread, unless set otherwise in the environment."""
    import os

    for name in MATHS_THREADS:
        os.environ.setdefault(name, "1")


def main() -> None:
    one_maths_thread()
    import sys

    # The packaged app runs its measuring helpers as itself: `shelf --module shelf.sound ...`.
    if len(sys.argv) > 2 and sys.argv[1] == "--module":
        import runpy

        module, sys.argv = sys.argv[2], [sys.argv[2], *sys.argv[3:]]
        runpy.run_module(module, run_name="__main__", alter_sys=True)
        return

    import argparse

    import uvicorn

    from . import trust

    trust.install()  # https everywhere trusts Mozilla's authorities too (Windows lacks newer ones)

    from .app import create_app
    from .config import load_config

    parser = argparse.ArgumentParser(prog="shelf", description="Self-hosted music server")
    parser.add_argument("--config", help="path to config.toml (default: ./config.toml)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    import os

    # Through logging, not print: print to a file (the Windows tray's server.log) waits in a
    # buffer, so a start (and so a restart after a crash) never showed in the log.
    logging.getLogger("shelf").info("Shelf %s starting (process %d)", __version__, os.getpid())
    from pathlib import Path

    cfg = load_config(Path(args.config) if args.config else None)
    app = create_app(cfg)
    print(f"\n  Shelf is running at http://localhost:{cfg.port}\n", flush=True)

    from .proxyauth import wrap

    # X-Forwarded-For is applied for the proxies in FORWARDED_ALLOW_IPS, as uvicorn does, after
    # the connecting address is noted (proxy sign-in checks that one).
    served = wrap(app, os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1"))
    uvicorn.run(served, host=cfg.host, port=cfg.port, log_level="warning", proxy_headers=False)
