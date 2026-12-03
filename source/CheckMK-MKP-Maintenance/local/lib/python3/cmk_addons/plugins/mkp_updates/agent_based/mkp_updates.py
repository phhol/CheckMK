#!/usr/bin/env python3
# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Check plug-in for the "MKP Updates" special agent.

Creates a single "MKP Updates" service per host that lists every locally
installed MKP extension package together with its installed and latest
known version, in the service details.
"""

from __future__ import annotations

import itertools
import json
import re
import urllib.parse
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from cmk.agent_based.v2 import (
    AgentSection,
    check_levels,
    CheckPlugin,
    Metric,
    Result,
    Service,
    State,
    StringTable,
)

# Status identifiers as produced by ``agent_mkp_updates`` (lib/sources.py).
_STATUS_UPDATE_AVAILABLE = "update_available"
_STATUS_UP_TO_DATE = "up_to_date"
_STATUS_AHEAD = "ahead"
_STATUS_NO_SOURCE = "no_source"
_STATUS_NO_RELEASES = "no_releases"
_STATUS_ERROR = "error"
_STATUS_UNKNOWN = "unknown"

_STATUS_LABELS: Mapping[str, str] = {
    _STATUS_UPDATE_AVAILABLE: "Update available",
    _STATUS_UP_TO_DATE: "Up to date",
    _STATUS_AHEAD: "Ahead of latest known release",
    _STATUS_NO_SOURCE: "No update source",
    _STATUS_NO_RELEASES: "No releases/tags found",
    _STATUS_ERROR: "Check failed",
    _STATUS_UNKNOWN: "Versions not comparable",
}

# Order the details are grouped in: most actionable first, "up to date" (nothing to do)
# last. Any status not listed here (shouldn't normally happen) is still appended, never
# silently dropped.
_STATUS_ORDER: Sequence[str] = (
    _STATUS_UPDATE_AVAILABLE,
    _STATUS_ERROR,
    _STATUS_NO_SOURCE,
    _STATUS_NO_RELEASES,
    _STATUS_UNKNOWN,
    _STATUS_AHEAD,
    _STATUS_UP_TO_DATE,
)

# Statuses for which the per-package line is worth showing installed -> latest version.
_STATUS_SHOW_ARROW: frozenset[str] = frozenset({_STATUS_UPDATE_AVAILABLE, _STATUS_AHEAD})

_DEFAULT_PARAMETERS: Mapping[str, object] = {
    "levels_updates": ("fixed", (1, 1_000_000)),
    "state_no_source": int(State.WARN),
    "state_error": int(State.WARN),
    "excluded_packages": [],
}


def parse_mkp_updates(string_table: StringTable) -> Mapping[str, Any] | None:
    if not string_table:
        return None
    flat = list(itertools.chain.from_iterable(string_table))
    if not flat:
        return None
    try:
        return json.loads(" ".join(flat))
    except (ValueError, TypeError):
        return None


def discover_mkp_updates(section: Mapping[str, Any]) -> Any:
    yield Service()


def _pkg_entry(pkg: Mapping[str, Any], *, show_arrow: bool, excluded: bool) -> str:
    name = str(pkg.get("name", "?"))
    version = str(pkg.get("installed_version", "?"))
    text = f"{name} ({version})"
    if show_arrow and pkg.get("latest_version"):
        text += f" -> {pkg['latest_version']} [{pkg.get('provider') or '-'}]"
    elif pkg.get("status") == _STATUS_UP_TO_DATE and pkg.get("provider"):
        text += f" [{pkg['provider']}]"
    if excluded:
        text += " [excluded from alerting]"
    # Checkmk auto-detects bare http(s):// URLs in check plugin output and turns them
    # into a clickable link icon that opens in a new browser tab (cmk.gui.view_utils.
    # format_plugin_output() / _render_url()) -- appending the plain URL is therefore
    # enough to make it directly clickable, no special markup needed or possible.
    download_url = pkg.get("download_url")
    if download_url:
        text += f" {_display_location(str(download_url))}"
    return text


def _display_location(url: str) -> str:
    """A package in a local repository directory gets a file:// URL as its location, which
    the GUI can't open as a link: show it as the plain path where the .mkp was found."""
    if url.startswith("file://"):
        return urllib.parse.unquote(urllib.parse.urlsplit(url).path) or url
    return url


# Checkmk's service-details renderer does not preserve repeated leading spaces (they
# get collapsed), so indentation cannot be used to show structure. Headings are instead
# set off with a blank line + a horizontal rule of non-whitespace characters (which
# *does* survive), and every package line gets a "- " bullet instead of indentation.
_TOP_RULE = "=" * 32
_SUB_RULE = "-" * 32


def _render_status_group(status: str, packages: Sequence[Mapping[str, Any]], excluded_names: set[str]) -> str:
    label = _STATUS_LABELS.get(status, status)
    lines = [_TOP_RULE, f"{label} ({len(packages)}):"]
    show_arrow = status in _STATUS_SHOW_ARROW

    by_message: dict[str, list[Mapping[str, Any]]] = {}
    for pkg in packages:
        by_message.setdefault(str(pkg.get("message") or ""), []).append(pkg)

    # packages with no message (the common case for update_available/up_to_date/ahead)
    # are listed directly under the status heading; packages that share an identical
    # message (the common case for "check failed"/"no update source", e.g. dozens of
    # packages all hitting the same GitHub rate limit) get that message as its own
    # sub-heading instead of repeating the text once per package.
    for message in sorted(by_message, key=lambda m: (bool(m), m)):
        group = sorted(by_message[message], key=lambda p: str(p.get("name", "")))
        if message:
            lines += ["", _SUB_RULE, message]
        for pkg in group:
            excluded = str(pkg.get("name", "")) in excluded_names
            lines.append(f"- {_pkg_entry(pkg, show_arrow=show_arrow, excluded=excluded)}")

    return "\n".join(lines)


_SOURCE_PREAMBLE = (
    'Versions are looked up in the package repositories, if configured, else at the '
    'address in each package\'s "Homepage" field (named Download-URL in the MKP '
    "manifest itself), shown after each package that has one -- click it to open it "
    "in a new tab. A package without one shows where its new version was found: a "
    "link, or the path of the .mkp in a repository directory. The name in brackets is where the version was found: [repo] a "
    "package repository, [github]/[gitlab]/[gitea]/[generic_git]/[url] the "
    "Homepage/Download-URL, [exchange] the Checkmk Exchange as a fallback because "
    "the Homepage/Download-URL didn't produce a version (or there wasn't one)."
)


def _render_details(
    packages: Sequence[Mapping[str, Any]],
    excluded_names: set[str],
    show_statuses: Sequence[str] | None = None,
) -> str:
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for pkg in packages:
        groups.setdefault(str(pkg.get("status") or _STATUS_UNKNOWN), []).append(pkg)

    # Every part (the preamble, notes, and each status group) is separated from the
    # next by exactly one blank line -- see _TOP_RULE/_SUB_RULE's docstring for why a
    # blank line + a rule of non-whitespace characters is used instead of indentation.
    parts = [_SOURCE_PREAMBLE]

    # show_statuses only ever limits what is *rendered* here -- the counts/state above
    # are always computed from every package, regardless of this setting (see
    # check_mkp_updates()), so a hidden "Check failed" group never hides itself from
    # alerting, only from this text.
    if show_statuses is not None:
        allowed = set(show_statuses)
        hidden = sorted(s for s in groups if s not in allowed)
        if hidden:
            hidden_labels = ", ".join(_STATUS_LABELS.get(s, s) for s in hidden)
            parts.append(
                f"{len(hidden)} more section{'s' if len(hidden) != 1 else ''} not shown "
                f"here (configured in the special agent rule's \"Sections shown in the "
                f"service details\"): {hidden_labels}. All packages are still counted "
                "in the summary above regardless of this setting."
            )
        groups = {status: pkgs for status, pkgs in groups.items() if status in allowed}

    ordered_statuses = [s for s in _STATUS_ORDER if s in groups]
    ordered_statuses += sorted(s for s in groups if s not in _STATUS_ORDER)

    if not ordered_statuses:
        parts.append(
            "No packages to show with the currently selected sections. Adjust "
            '"Sections shown in the service details" in the special agent rule.'
        )
    else:
        parts += [
            _render_status_group(status, groups[status], excluded_names) for status in ordered_statuses
        ]

    return "\n\n".join(parts)


def check_mkp_updates(params: Mapping[str, object], section: Mapping[str, Any]) -> Any:
    packages: Sequence[Mapping[str, Any]] = section.get("packages", [])
    agent_errors: Sequence[str] = section.get("errors", [])

    exclude_patterns = [re.compile(p) for p in params.get("excluded_packages", ())]
    excluded_names = {
        str(pkg.get("name", ""))
        for pkg in packages
        if any(p.search(str(pkg.get("name", ""))) for p in exclude_patterns)
    }

    counts: Counter[str] = Counter(
        "excluded" if str(pkg.get("name", "")) in excluded_names else str(pkg.get("status", _STATUS_UNKNOWN))
        for pkg in packages
    )

    total = len(packages)
    updates = counts[_STATUS_UPDATE_AVAILABLE]

    yield Result(
        state=State.OK,
        summary=f"{total} package{'s' if total != 1 else ''} installed",
    )

    yield from check_levels(
        updates,
        levels_upper=params.get("levels_updates", _DEFAULT_PARAMETERS["levels_updates"]),
        metric_name="mkp_updates_available",
        render_func=lambda v: str(int(v)),
        label="Updates available",
    )
    yield Metric(name="mkp_packages_total", value=total)

    no_source = counts[_STATUS_NO_SOURCE]
    if no_source:
        yield Result(
            state=State(params.get("state_no_source", _DEFAULT_PARAMETERS["state_no_source"])),
            summary=(
                f"{no_source} package{'s' if no_source != 1 else ''} without an update source "
                "(cannot be checked)"
            ),
        )

    errors = counts[_STATUS_ERROR]
    if errors:
        yield Result(
            state=State(params.get("state_error", _DEFAULT_PARAMETERS["state_error"])),
            summary=f"{errors} package{'s' if errors != 1 else ''} could not be checked",
        )

    excluded_count = counts["excluded"]
    if excluded_count:
        yield Result(
            state=State.OK,
            notice=f"{excluded_count} package{'s' if excluded_count != 1 else ''} excluded from alerting",
        )

    for agent_error in agent_errors:
        yield Result(state=State.WARN, notice=f"Agent warning: {agent_error}")

    if packages:
        show_statuses = section.get("show_statuses")
        details = _render_details(packages, excluded_names, show_statuses)
        # Result requires at least one of summary/notice -- "notice" is used here since,
        # unlike "summary", it contributes nothing to the one-line service summary while
        # state stays OK (see cmk.agent_based.v1._checking_classes._create_result_fields).
        # The explicit "details=" then wins over "notice" as the details-view text.
        yield Result(state=State.OK, notice="Package details", details=details)


agent_section_mkp_updates = AgentSection(
    name="mkp_updates",
    parse_function=parse_mkp_updates,
)

check_plugin_mkp_updates = CheckPlugin(
    name="mkp_updates",
    service_name="MKP Updates",
    discovery_function=discover_mkp_updates,
    check_function=check_mkp_updates,
    check_default_parameters=_DEFAULT_PARAMETERS,
    check_ruleset_name="mkp_updates",
)
