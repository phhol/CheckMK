#!/usr/bin/env python3

# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Philipp H.
# Developed with assistance from ChatGPT.


import json

from cmk.agent_based.v2 import (
    AgentSection,
    CheckPlugin,
    Result,
    Service,
    State,
    check_levels,
)


NO_LIGHT_DBM = -50.0


def parse_optix_power(string_table):
    section = {}

    for row in string_table:
        if not row:
            continue

        record = json.loads(row[0])
        circuit = str(record["circuit"])

        section[circuit] = {
            "port": str(record["port"]),
            "rx_dbm": record.get("rx_dbm"),
            "tx_dbm": record.get("tx_dbm"),
        }

    return section


agent_section_optix_power = AgentSection(
    name="optix_power",
    parse_function=parse_optix_power,
)


def discover_optix_power(section):
    for circuit, data in section.items():
        parameters = {}

        # Store the commissioned values as deviation references.
        if data.get("rx_dbm") is not None:
            parameters["rx_power"] = float(data["rx_dbm"])

        if data.get("tx_dbm") is not None:
            parameters["tx_power"] = float(data["tx_dbm"])

        yield Service(
            item=circuit,
            parameters=parameters,
        )


def _check_deviation(
    value,
    reference,
    levels,
    label,
    metric_name,
):
    if reference is None or levels is None:
        return

    upper_levels = levels

    if (
        isinstance(upper_levels, tuple)
        and upper_levels[0] == "fixed"
    ):
        warn, crit = upper_levels[1]
        lower_levels = (
            "fixed",
            (-float(warn), -float(crit)),
        )
    else:
        lower_levels = None

    deviation = float(value) - float(reference)

    yield from check_levels(
        value=deviation,
        levels_upper=upper_levels,
        levels_lower=lower_levels,
        label=label,
        metric_name=metric_name,
        render_func=lambda value: f"{value:.1f} dB",
        notice_only=True,
    )


def check_optix_power(item, params, section):
    data = section.get(item)

    if data is None:
        yield Result(
            state=State.UNKNOWN,
            summary="Optical power data missing",
        )
        return

    rx_dbm = data.get("rx_dbm")
    tx_dbm = data.get("tx_dbm")
    port = data.get("port", "unknown")

    if rx_dbm is None or tx_dbm is None:
        yield Result(
            state=State.UNKNOWN,
            summary=(
                f"RX: {'unavailable' if rx_dbm is None else f'{float(rx_dbm):.1f} dBm'}, "
                f"TX: {'unavailable' if tx_dbm is None else f'{float(tx_dbm):.1f} dBm'}"
            ),
            details=f"CLI port: {port}",
        )
        return

    rx_dbm = float(rx_dbm)
    tx_dbm = float(tx_dbm)

    yield Result(
        state=State.OK,
        summary=f"RX: {rx_dbm:.1f} dBm, TX: {tx_dbm:.1f} dBm",
        details=(
            f"CLI port: {port}\n"
            f"RX reference: {params.get('rx_power', 'not recorded')} dBm\n"
            f"TX reference: {params.get('tx_power', 'not recorded')} dBm"
        ),
    )

    # Additional safety net even if no matching rule exists.
    if rx_dbm <= NO_LIGHT_DBM:
        yield Result(
            state=State.CRIT,
            summary=f"RX optical signal absent or below {NO_LIGHT_DBM:.0f} dBm",
        )

    if tx_dbm <= NO_LIGHT_DBM:
        yield Result(
            state=State.CRIT,
            summary=f"TX optical signal absent or below {NO_LIGHT_DBM:.0f} dBm",
        )

    # Absolute RX limits from the standard DOM ruleset.
    yield from check_levels(
        value=rx_dbm,
        levels_lower=params.get("rx_lower_levels"),
        levels_upper=params.get("rx_upper_levels"),
        label="RX signal power",
        metric_name="rx_power_dbm",
        render_func=lambda value: f"{value:.1f} dBm",
        notice_only=True,
    )

    # Absolute TX limits from the standard DOM ruleset.
    yield from check_levels(
        value=tx_dbm,
        levels_lower=params.get("tx_lower_levels"),
        levels_upper=params.get("tx_upper_levels"),
        label="TX signal power",
        metric_name="tx_power_dbm",
        render_func=lambda value: f"{value:.1f} dBm",
        notice_only=True,
    )

    # Deviation from values saved during service discovery.
    yield from _check_deviation(
        value=rx_dbm,
        reference=params.get("rx_power"),
        levels=params.get("deviation_levels"),
        label="RX deviation",
        metric_name="rx_deviation_dbm",
    )

    yield from _check_deviation(
        value=tx_dbm,
        reference=params.get("tx_power"),
        levels=params.get("deviation_levels"),
        label="TX deviation",
        metric_name="tx_deviation_dbm",
    )


check_plugin_optix_power = CheckPlugin(
    name="optix_power",
    service_name="OptiX %s Power",
    discovery_function=discover_optix_power,
    check_function=check_optix_power,
    check_default_parameters={},
    check_ruleset_name="dom",
)
