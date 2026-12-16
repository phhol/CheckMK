# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""The site's installed packages, read via the site-local `mkp` command line tool.

`mkp list --json` (Checkmk 2.5.0+) returns every stored package version with its full
manifest, plus which of them are installed (active) and which are enabled but inactive -
everything needed, in one call, without parsing the human-readable `mkp list` table.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

STATE_ACTIVE = "Enabled (active on this site)"
STATE_INACTIVE = "Enabled (inactive on this site)"
STATE_DISABLED = "Disabled"


class MkpError(RuntimeError):
    """Raised whenever the `mkp` command line tool fails or its output can't be parsed."""


@dataclass
class Package:
    """One stored version of a package."""
    name: str
    version: str
    title: str = ""
    author: str = ""
    req_version: str = ""
    until_version: str = ""
    files: str = ""
    state: str = STATE_DISABLED
    download_url: str = ""
    reasons: list = field(default_factory=list)  # filled in by mkp-cleanup's classification

    @property
    def is_candidate(self) -> bool:
        return bool(self.reasons)

    @property
    def key(self):
        return (self.name, self.version)

    @property
    def enabled(self) -> bool:
        return self.state != STATE_DISABLED


# --------------------------------------------------------------------------- #
# site context
# --------------------------------------------------------------------------- #

def check_site_context(skip_check: bool) -> None:
    if skip_check:
        return
    if not os.environ.get("OMD_SITE") or not os.environ.get("OMD_ROOT"):
        raise MkpError(
            "This does not look like a Checkmk site shell (OMD_SITE/OMD_ROOT "
            "not set). Run this as the site user, e.g.:\n"
            "  omd su <sitename>\n"
            "or\n"
            "  su - <sitename>\n"
            "Use --skip-site-check to bypass this guard (e.g. for testing)."
        )


def find_mkp_binary() -> str:
    path = shutil.which("mkp")
    if not path:
        raise MkpError("`mkp` was not found on PATH. Make sure you are running this "
                       "inside a Checkmk site shell.")
    return path


def get_current_cmk_version() -> str | None:
    """Best-effort detection of the running Checkmk version, e.g. '2.5.0p16'."""
    omd_root = os.environ.get("OMD_ROOT")
    if not omd_root:
        return None
    try:
        target = os.path.realpath(os.path.join(omd_root, "version"))
    except OSError:
        return None
    # strip the edition suffix: "2.3.0p10.cee" or "2.5.0p16.ultimate" -> version only
    return re.sub(r"\.[a-z]+$", "", os.path.basename(target)) or None


def run_mkp(args: list, mkp_bin: str) -> str:
    try:
        result = subprocess.run([mkp_bin] + args, check=False, capture_output=True, text=True)
    except OSError as exc:
        raise MkpError(f"failed to execute `mkp {' '.join(args)}`: {exc}") from exc
    if result.returncode != 0:
        raise MkpError(f"`mkp {' '.join(args)}` exited with {result.returncode}: "
                       f"{result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


# --------------------------------------------------------------------------- #
# package inventory
# --------------------------------------------------------------------------- #

def _manifest_value(manifest: dict, key: str):
    # `mkp list --json` spells it "version_min_required"; manifests inside .mkp files
    # (and older outputs) use "version.min_required" - accept both
    return manifest.get(key.replace(".", "_"), manifest.get(key))


def _file_count(files) -> str:
    if isinstance(files, dict):
        return str(sum(len(v) for v in files.values() if isinstance(v, (list, tuple))))
    return ""


def parse_mkp_list_json(output: str) -> list:
    try:
        data = json.loads(output)
        installed = {(m["name"], m["version"]) for m in data.get("installed", [])}
        inactive = {(m["name"], m["version"]) for m in data.get("inactive", [])}
        manifests = data.get("stored", {}).get("local", [])
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise MkpError(f"could not parse the output of `mkp list --json`: {exc}") from exc

    packages = []
    for manifest in manifests:
        if not isinstance(manifest, dict) or not manifest.get("name") or not manifest.get("version"):
            continue
        key = (manifest["name"], manifest["version"])
        state = STATE_ACTIVE if key in installed else STATE_INACTIVE if key in inactive else STATE_DISABLED
        until = _manifest_value(manifest, "version.usable_until")
        packages.append(Package(
            name=str(manifest["name"]),
            version=str(manifest["version"]),
            title=str(manifest.get("title") or ""),
            author=str(manifest.get("author") or ""),
            req_version=str(_manifest_value(manifest, "version.min_required") or ""),
            until_version=str(until) if until else "None",
            files=_file_count(manifest.get("files")),
            state=state,
            download_url=str(manifest.get("download_url") or ""),
        ))
    return packages


def fetch_packages(mkp_bin: str) -> list:
    return parse_mkp_list_json(run_mkp(["list", "--json"], mkp_bin))
