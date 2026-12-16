# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Terminal output and logging helpers shared by mkp-cleanup and mkp-update."""

from __future__ import annotations

import datetime
import os
import sys

# The package version; build_mkp.sh writes the released version in here.
VERSION = "1.1.1"


class Colors:
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, text): return self._wrap("1", text)
    def red(self, text): return self._wrap("31", text)
    def yellow(self, text): return self._wrap("33", text)
    def green(self, text): return self._wrap("32", text)
    def dim(self, text): return self._wrap("2", text)


def print_table(headers: list, rows: list) -> None:
    if not rows:
        print("  (none)")
        return
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))
    fmt = "  ".join("{:<%d}" % w for w in widths)
    print("  " + fmt.format(*headers))
    print("  " + fmt.format(*["-" * w for w in widths]))
    for row in rows:
        print("  " + fmt.format(*[str(c) for c in row]))


def default_log_path(prog: str) -> str:
    omd_root = os.environ.get("OMD_ROOT")
    if omd_root:
        return os.path.join(omd_root, "var", "log", f"{prog}.log")
    return os.path.join(os.getcwd(), f"{prog}.log")


def log_line(log_file: str, message: str) -> None:
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    line = f"{ts} | {os.environ.get('USER', '?')} | {message}\n"
    try:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError as exc:
        print(f"warning: could not write log file {log_file}: {exc}", file=sys.stderr)


def confirm(prompt: str) -> bool:
    try:
        answer = input(f"{prompt} [y/N]: ").strip().lower()
    except EOFError:
        return False
    return answer in ("y", "yes")
