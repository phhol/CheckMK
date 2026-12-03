# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Reading and verifying .mkp files (gzipped tar archives with a package manifest)."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import tarfile

from .http import SourceError
from .versions import compatible, package_version_key


def read_manifest(path: str) -> dict:
    """The package manifest of an .mkp (`info.json`, or the older Python-literal `info`),
    read without extracting anything else from the archive."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            names = tar.getnames()
            for member, parse in (("info.json", json.loads), ("info", ast.literal_eval)):
                if member in names:
                    fh = tar.extractfile(member)
                    if fh is None:
                        continue
                    manifest = parse(fh.read().decode("utf-8"))
                    if isinstance(manifest, dict):
                        return manifest
    except (tarfile.TarError, OSError, EOFError, ValueError, SyntaxError) as exc:
        raise SourceError(f"{os.path.basename(path)} is not a valid .mkp: {exc}") from exc
    raise SourceError(f"{os.path.basename(path)} contains no package manifest")


def md5sum(path: str) -> str:
    digest = hashlib.md5()  # noqa: S324 - integrity check against a published MD5 only
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_download(path: str, name: str, installed: str, current: str | None,
                    md5: str | None = None, expected_author: str | None = None) -> str:
    """Check that a downloaded .mkp is a newer, compatible version of the expected package.
    Returns the version from its manifest; raises SourceError otherwise.

    `expected_author` (used for Checkmk Exchange matches): package names aren't unique on
    the Exchange and its catalog only lists name and version, so a package by a different
    author with the same name would otherwise be accepted as an update."""
    if md5 and md5sum(path).lower() != md5.lower():
        raise SourceError("checksum mismatch (MD5 differs from the one published by the source)")
    manifest = read_manifest(path)
    if manifest.get("name") != name:
        raise SourceError(f"the .mkp contains package {manifest.get('name')!r}, not {name!r}")
    if expected_author is not None:
        author = str(manifest.get("author") or "").strip()
        if not expected_author.strip() or author != expected_author.strip():
            raise SourceError(f"the .mkp is by author {author!r}, not by {expected_author!r} "
                              "(author of the installed package) - not installed")
    version = str(manifest.get("version") or "")
    if package_version_key(version) <= package_version_key(installed):
        raise SourceError(f"the .mkp contains version {version!r}, which is not newer than "
                          f"the installed {installed}")
    min_required = manifest.get("version.min_required")
    until = manifest.get("version.usable_until")
    if not compatible(min_required, None, current):
        raise SourceError(f"{name} {version} requires Checkmk >= {min_required} "
                          f"(this site runs {current})")
    if not compatible(None, until, current):
        raise SourceError(f"{name} {version} is only usable up to Checkmk {until} "
                          f"(this site runs {current})")
    return version


def safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._+-]", "_", os.path.basename(name)) or "package.mkp"

