"""Checks that a plugin could import Python's standard library here. The packaged Windows server
only carries what it was built with, so the build includes the whole standard library (see
packaging/windows/shelf-server.spec) and the release workflow runs this against the result:

    shelf-server.exe --module shelf.plugins.stdlib_check
"""

import importlib
import sys

# A spread of what plugins are likely to reach for, beyond what Shelf itself uses.
MODULES = [
    "csv", "xml.dom.minidom", "xml.etree.ElementTree", "html.parser", "email.mime.text", "email.utils",
    "zipfile", "tarfile", "gzip", "bz2", "lzma", "shutil", "tempfile", "glob", "fnmatch",
    "statistics", "difflib", "uuid", "hashlib", "hmac", "secrets", "decimal", "fractions", "calendar",
    "textwrap", "string", "pprint", "dataclasses", "enum", "itertools", "functools", "heapq", "bisect",
    "configparser", "plistlib", "wave", "colorsys", "unicodedata", "locale", "gettext", "smtplib",
    "imaplib", "socketserver", "http.server", "http.cookies", "asyncio", "concurrent.futures", "sched",
    "queue", "contextvars", "ipaddress", "mimetypes", "base64", "binascii", "quopri", "struct", "array",
    "copy", "weakref", "abc", "numbers", "cmath", "zoneinfo", "sqlite3", "json", "urllib.request",
    "xmlrpc.client", "graphlib", "tomllib", "shlex", "getpass", "netrc", "ssl", "selectors", "codecs",
]


def missing() -> list[str]:
    out = []
    for name in MODULES:
        try:
            importlib.import_module(name)
        except Exception as e:
            out.append(f"{name}: {e}")
    return out


if __name__ == "__main__":
    gone = missing()
    for line in gone:
        print(f"Missing: {line}")
    print(f"{len(MODULES) - len(gone)} of {len(MODULES)} standard library modules import")
    sys.exit(1 if gone else 0)
