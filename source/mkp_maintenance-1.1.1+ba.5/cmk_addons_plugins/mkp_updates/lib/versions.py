# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Version comparison.

Two different kinds of versions are compared here, with different rules:

* *Package* versions (and git tags): ordered like Checkmk's own mkp tool orders them
  (cmk.mkp_tool PackageVersion.sort_key, semver-compatible). A pre-release sorts
  *before* its release (1.1.0-rc.1 < 1.1.0), "+build" metadata is ignored, and a leading
  "v" of a git tag ("v1.2.0") is dropped.
* *Checkmk* versions (2.5.0p16, 3.0.0-2026.10.19, 2.5.99): plain digit/non-digit
  alternation, so that 2.5.0p16 > 2.5.0 and a daily build's date suffix sorts after the
  base version - the way Checkmk version ranges of packages are meant.
"""

from __future__ import annotations

import re

_LEADING_V = re.compile(r"^[vV](?=[0-9])")


def normalize_version(raw: str) -> str:
    """Strip a leading 'v' as in git tags like 'v1.2.3' (only if a digit follows)."""
    return _LEADING_V.sub("", (raw or "").strip())


def package_version_key(version: str) -> tuple:
    def identifiers(ids: str):
        for part in ids.split("."):
            yield (1, int(part), "") if part.isdigit() else (0, 0, part)

    release, _, prerelease = normalize_version(version).split("+", 1)[0].partition("-")
    return (tuple(identifiers(release))
            + (tuple(identifiers(prerelease)) if prerelease else ())
            + ((2, 0, ""),))


def compare_versions(a: str, b: str) -> int:
    """-1, 0 or 1 if package version a is lower than, equal to or higher than b."""
    key_a, key_b = package_version_key(a), package_version_key(b)
    return (key_a > key_b) - (key_a < key_b)


def cmk_version_key(version: str) -> list:
    """Sort key for Checkmk versions, e.g. '2' < '10', '2.5.0' < '2.5.0p16'."""
    key = []
    for part in re.findall(r"\d+|\D+", version or ""):
        key.append((1, int(part), "") if part.isdigit() else (0, 0, part))
    return key


def _is_version(value) -> bool:
    return bool(value) and str(value).lower() != "none" and bool(re.search(r"\d", str(value)))


def compatible(min_required, usable_until, current: str | None) -> bool:
    """Whether a package declaring this Checkmk version range fits the running version.
    Unknown values (no current version, no or non-version bounds) never exclude."""
    if not current:
        return True
    if _is_version(min_required) and cmk_version_key(str(min_required)) > cmk_version_key(current):
        return False
    if _is_version(usable_until) and cmk_version_key(current) > cmk_version_key(str(usable_until)):
        return False
    return True


def until_exceeded(usable_until, current: str | None) -> bool:
    return bool(current) and _is_version(usable_until) and \
        cmk_version_key(current) > cmk_version_key(str(usable_until))
