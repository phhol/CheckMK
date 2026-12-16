# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Package selection shared by mkp-update and mkp-cleanup.

A selection decides which installed packages a run looks at, and - for mkp-update - how far
a package may be updated:

* name patterns: includes (none = all) and excludes; an exclude always wins
* author and Download-URL patterns, include and exclude
* package states: active, inactive (enabled but not active on this site), disabled
* pins (never update past a version) and a maximum update step (patch/minor/major)

Patterns are regular expressions by default. A ``glob:`` prefix makes one a shell-style
wildcard (``glob:checkmk_*``), ``re:`` forces a regex; ``default_kind="glob"`` (the
command lines' ``--glob``) turns plain patterns into globs. Package names must match
*completely*; author and URL patterns match *anywhere* in the value.

The same rules can be kept in a filter file, one per line (``#`` starts a comment)::

    include   checkmk_.*
    exclude   glob:*_test
    author    Christian Wirtz
    exclude-author  ACME
    url       gitlab\\.example\\.com
    exclude-url  github\\.com
    state     active
    pin       checkmk_tapo  1.4.2
    max-bump  minor
    max-bump  checkmk_docker  patch
"""

from __future__ import annotations

import fnmatch
import os
import re
import shlex
from dataclasses import dataclass, field

from .packages import STATE_ACTIVE, STATE_DISABLED, STATE_INACTIVE
from .versions import normalize_version, package_version_key

STATE_NAMES = {
    "active": {STATE_ACTIVE},
    "inactive": {STATE_INACTIVE},
    "enabled": {STATE_ACTIVE, STATE_INACTIVE},
    "disabled": {STATE_DISABLED},
    "all": {STATE_ACTIVE, STATE_INACTIVE, STATE_DISABLED},
}

BUMP_LEVELS = ("patch", "minor", "major")

FILTER_FILE_NAME = "mkp-update.filter"


class SelectionError(ValueError):
    """An invalid pattern, state, version or filter file line."""


@dataclass
class Pattern:
    spec: str                     # as given, for messages
    regex: re.Pattern
    whole: bool                   # True: fullmatch (names), False: search (author/URL)

    def matches(self, value: str) -> bool:
        return bool((self.regex.fullmatch if self.whole else self.regex.search)(value or ""))


def compile_pattern(spec: str, *, ignore_case: bool = False, default_kind: str = "regex",
                    whole: bool = True) -> Pattern:
    kind, body = default_kind, spec
    for prefix in ("glob:", "re:", "regex:"):
        if spec.startswith(prefix):
            kind, body = ("glob" if prefix == "glob:" else "regex"), spec[len(prefix):]
            break
    if not body:
        raise SelectionError(f"empty pattern {spec!r}")
    if kind == "glob":
        # a glob matches the whole value; "anywhere" means *glob*
        source = fnmatch.translate(body if whole else f"*{body}*")
        whole = True
    else:
        source = body
    try:
        return Pattern(spec, re.compile(source, re.IGNORECASE if ignore_case else 0), whole)
    except re.error as exc:
        raise SelectionError(f"invalid regex {spec!r}: {exc}") from exc


def parse_states(names) -> set:
    states: set = set()
    for name in names:
        for part in str(name).split(","):
            part = part.strip().lower()
            if not part:
                continue
            if part not in STATE_NAMES:
                raise SelectionError(f"unknown state {part!r} (one of: {', '.join(STATE_NAMES)})")
            states |= STATE_NAMES[part]
    return states


def _bump_level(level: str) -> str:
    level = level.strip().lower()
    if level not in BUMP_LEVELS:
        raise SelectionError(f"unknown max-bump level {level!r} (one of: {', '.join(BUMP_LEVELS)})")
    return level


def _numeric_parts(version: str) -> list:
    release = normalize_version(version).split("+", 1)[0].partition("-")[0]
    parts = []
    for part in release.split("."):
        match = re.match(r"\d+", part)
        parts.append(int(match.group()) if match else 0)
    return (parts + [0, 0, 0])[:3]


def within_bump(installed: str, candidate: str, level: str) -> bool:
    """Whether going from `installed` to `candidate` stays within a patch/minor/major step."""
    if level == "major":
        return True
    a, b = _numeric_parts(installed), _numeric_parts(candidate)
    if level == "minor":
        return a[0] == b[0]
    return a[:2] == b[:2]


@dataclass
class Selection:
    includes: list = field(default_factory=list)
    excludes: list = field(default_factory=list)
    authors: list = field(default_factory=list)
    exclude_authors: list = field(default_factory=list)
    urls: list = field(default_factory=list)
    exclude_urls: list = field(default_factory=list)
    states: set = field(default_factory=set)        # empty: the caller's default
    pins: list = field(default_factory=list)        # [(Pattern, version)]
    max_bump: str | None = None
    bump_overrides: list = field(default_factory=list)  # [(Pattern, level)], first match wins
    used_includes: set = field(default_factory=set)

    # -- matching ----------------------------------------------------------- #

    def name_selected(self, name: str) -> bool:
        if self.includes:
            hits = [p for p in self.includes if p.matches(name)]
            if not hits:
                return False
            self.used_includes.update(p.spec for p in hits)
        return not any(p.matches(name) for p in self.excludes)

    def package_selected(self, name: str, author: str = "", download_url: str = "") -> bool:
        """Name, author and URL filters - not the state (that depends on the tool)."""
        if not self.name_selected(name):
            return False
        if self.authors and not any(p.matches(author) for p in self.authors):
            return False
        if any(p.matches(author) for p in self.exclude_authors):
            return False
        if self.urls and not any(p.matches(download_url) for p in self.urls):
            return False
        return not any(p.matches(download_url) for p in self.exclude_urls)

    def state_selected(self, state: str, default: set) -> bool:
        return state in (self.states or default)

    def unused_includes(self) -> list:
        return [p.spec for p in self.includes if p.spec not in self.used_includes]

    # -- update limits ------------------------------------------------------ #

    def pin_for(self, name: str) -> str | None:
        return next((v for p, v in self.pins if p.matches(name)), None)

    def bump_for(self, name: str) -> str | None:
        return next((lvl for p, lvl in self.bump_overrides if p.matches(name)), self.max_bump)

    def has_limits(self) -> bool:
        return bool(self.pins or self.max_bump or self.bump_overrides)

    def version_filter(self, name: str, installed: str):
        """A callable(version) -> bool accepting the versions `name` may be updated to,
        and a short description of the limit - or (None, "") without a limit."""
        pin, bump = self.pin_for(name), self.bump_for(name)
        if pin is None and bump in (None, "major"):
            return None, ""
        reasons = []
        if pin is not None:
            reasons.append(f"pinned to <= {pin}")
        if bump not in (None, "major"):
            reasons.append(f"max-bump {bump}")

        def accept(version: str) -> bool:
            try:
                if pin is not None and package_version_key(version) > package_version_key(pin):
                    return False
                return bump in (None, "major") or within_bump(installed, version, bump)
            except Exception:  # noqa: BLE001 - an odd version string is simply not accepted
                return False

        return accept, ", ".join(reasons)


# --------------------------------------------------------------------------- #
# building a selection
# --------------------------------------------------------------------------- #

def default_filter_file() -> str | None:
    omd_root = os.environ.get("OMD_ROOT")
    if not omd_root:
        return None
    path = os.path.join(omd_root, "etc", FILTER_FILE_NAME)
    return path if os.path.isfile(path) else None


def load_filter_file(path: str, selection: Selection, *, ignore_case: bool = False,
                     default_kind: str = "regex") -> Selection:
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError as exc:
        raise SelectionError(f"cannot read filter file {path}: {exc}") from exc

    def pat(spec, whole=True):
        return compile_pattern(spec, ignore_case=ignore_case, default_kind=default_kind, whole=whole)

    for number, raw in enumerate(lines, 1):
        where = f"{path}:{number}"
        try:
            words = shlex.split(raw, comments=True)
        except ValueError as exc:
            raise SelectionError(f"{where}: {exc}") from exc
        if not words:
            continue
        key, values = words[0].lower(), words[1:]
        try:
            if key in ("include", "exclude", "author", "exclude-author", "url", "exclude-url"):
                if len(values) != 1:
                    raise SelectionError(f"'{key}' takes exactly one pattern")
                whole = key in ("include", "exclude")
                target = {"include": selection.includes, "exclude": selection.excludes,
                          "author": selection.authors, "exclude-author": selection.exclude_authors,
                          "url": selection.urls, "exclude-url": selection.exclude_urls}[key]
                target.append(pat(values[0], whole))
            elif key == "state":
                if not values:
                    raise SelectionError("'state' needs at least one state")
                selection.states |= parse_states(values)
            elif key == "pin":
                if len(values) != 2:
                    raise SelectionError("'pin' takes a package pattern and a version")
                selection.pins.append((pat(values[0]), values[1]))
            elif key == "max-bump":
                if len(values) == 1:
                    selection.max_bump = _bump_level(values[0])
                elif len(values) == 2:
                    selection.bump_overrides.append((pat(values[0]), _bump_level(values[1])))
                else:
                    raise SelectionError("'max-bump' takes a level, or a package pattern and a level")
            else:
                raise SelectionError(f"unknown keyword {key!r}")
        except SelectionError as exc:
            raise SelectionError(f"{where}: {exc}") from exc
    return selection


def parse_pin(spec: str, *, ignore_case: bool = False, default_kind: str = "regex"):
    name, sep, version = spec.partition("=")
    if not sep or not name or not version:
        raise SelectionError(f"--pin expects PACKAGE=VERSION, got {spec!r}")
    return compile_pattern(name, ignore_case=ignore_case, default_kind=default_kind), version


def build_selection(*, includes=(), excludes=(), authors=(), exclude_authors=(), urls=(),
                    exclude_urls=(), states=(), pins=(), max_bump=None, filter_file=None,
                    ignore_case=False, glob=False) -> Selection:
    """Command line values plus an optional filter file. Command line patterns are added to
    the file's; a command line state or max-bump replaces the file's."""
    kind = "glob" if glob else "regex"
    selection = Selection()
    if filter_file:
        load_filter_file(filter_file, selection, ignore_case=ignore_case, default_kind=kind)

    def pats(specs, whole):
        return [compile_pattern(s, ignore_case=ignore_case, default_kind=kind, whole=whole) for s in specs]

    selection.includes += pats(includes, True)
    selection.excludes += pats(excludes, True)
    selection.authors += pats(authors, False)
    selection.exclude_authors += pats(exclude_authors, False)
    selection.urls += pats(urls, False)
    selection.exclude_urls += pats(exclude_urls, False)
    if states:
        selection.states = parse_states(states)
    # command line pins are checked first: the first matching pin wins
    selection.pins[:0] = [parse_pin(s, ignore_case=ignore_case, default_kind=kind) for s in pins]
    if max_bump:
        selection.max_bump = _bump_level(max_bump)
    return selection


def add_arguments(parser, *, update: bool) -> None:
    """The selection options both command line tools share (mkp-update also gets the
    update limits)."""
    group = parser.add_argument_group("package selection")
    group.add_argument("-I", "--include", action="append", default=[], metavar="PATTERN",
                       help="only packages whose name matches (repeatable; default: all)")
    group.add_argument("-x", "--exclude", action="append", default=[], metavar="PATTERN",
                       help="skip packages whose name matches (repeatable; wins over --include)")
    group.add_argument("--author", action="append", default=[], metavar="PATTERN",
                       help="only packages whose author contains a match (repeatable)")
    group.add_argument("--exclude-author", action="append", default=[], metavar="PATTERN",
                       help="skip packages whose author contains a match (repeatable)")
    group.add_argument("--url", action="append", default=[], metavar="PATTERN",
                       help="only packages whose Download-URL contains a match (repeatable)")
    group.add_argument("--exclude-url", action="append", default=[], metavar="PATTERN",
                       help="skip packages whose Download-URL contains a match (repeatable)")
    group.add_argument("--state", action="append", default=[], metavar="STATE",
                       help="only packages in this state: active, inactive, enabled (= active + "
                            "inactive), disabled, all; repeatable or comma-separated "
                            f"(default: {'enabled' if update else 'all'})")
    group.add_argument("--glob", action="store_true",
                       help="treat patterns as shell wildcards (checkmk_*) instead of regular "
                            "expressions; a 'glob:' or 're:' prefix decides per pattern")
    group.add_argument("-i", "--ignore-case", action="store_true",
                       help="match all patterns case-insensitively")
    group.add_argument("--filter-file", metavar="PATH", default=None,
                       help=(f"read selection rules from this file (default: $OMD_ROOT/etc/"
                             f"{FILTER_FILE_NAME} if it exists; '-' for none)") if update else
                       "read selection rules from this file (pin/max-bump lines are ignored)")
    if update:
        group.add_argument("--list-selection", action="store_true",
                           help="only print which packages the selection picks, then exit (no lookups)")
        group.add_argument("--pin", action="append", default=[], metavar="PACKAGE=VERSION",
                           help="never update PACKAGE (pattern) past VERSION (repeatable)")
        group.add_argument("--max-bump", choices=BUMP_LEVELS, default=None,
                           help="largest update step to take: patch (1.2.x), minor (1.x) or major")

