"""Shelf: a self-hosted music server for your own CD rips."""

import logging

__version__ = "2.1.5-test3"


def main() -> None:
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
    from pathlib import Path

    cfg = load_config(Path(args.config) if args.config else None)
    app = create_app(cfg)
    print(f"\n  Shelf is running at http://localhost:{cfg.port}\n")
    import os

    from .proxyauth import wrap

    # X-Forwarded-For is applied for the proxies in FORWARDED_ALLOW_IPS, as uvicorn does, after
    # the connecting address is noted (proxy sign-in checks that one).
    served = wrap(app, os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1"))
    uvicorn.run(served, host=cfg.host, port=cfg.port, log_level="warning", proxy_headers=False)
