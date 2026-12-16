#!/usr/bin/env python3
# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Metric/graph/perfometer definitions for the "MKP Updates" service."""

from cmk.graphing.v1 import Title
from cmk.graphing.v1.graphs import Graph, MinimalRange
from cmk.graphing.v1.metrics import Color, DecimalNotation, Metric, Unit
from cmk.graphing.v1.perfometers import Closed, FocusRange, Perfometer

UNIT_COUNT = Unit(DecimalNotation(""))

metric_mkp_updates_available = Metric(
    name="mkp_updates_available",
    title=Title("Packages with an available update"),
    unit=UNIT_COUNT,
    color=Color.ORANGE,
)

metric_mkp_packages_total = Metric(
    name="mkp_packages_total",
    title=Title("Installed packages"),
    unit=UNIT_COUNT,
    color=Color.BLUE,
)

graph_mkp_updates = Graph(
    name="mkp_updates",
    title=Title("MKP updates"),
    simple_lines=["mkp_packages_total", "mkp_updates_available"],
    minimal_range=MinimalRange(0, 10),
)

perfometer_mkp_updates = Perfometer(
    name="mkp_updates_available",
    focus_range=FocusRange(Closed(0), Closed("mkp_packages_total")),
    segments=["mkp_updates_available"],
)
