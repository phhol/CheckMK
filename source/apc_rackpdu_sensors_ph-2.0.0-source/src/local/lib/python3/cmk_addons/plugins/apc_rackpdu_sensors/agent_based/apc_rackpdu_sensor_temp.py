#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# APC RackPDU external temperature sensor check for Checkmk 2.5
#
# Copyright (C) 2021 Marius Rieder
# Community package maintenance: Philipp H.
# Developed with assistance from ChatGPT.
#
# SPDX-License-Identifier: GPL-2.0-only

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from cmk.agent_based.v2 import (
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    Metric,
    Result,
    Service,
    SNMPSection,
    SNMPTree,
    State,
    StringTable,
    all_of,
    exists,
    startswith,
)


@dataclass(frozen=True)
class TemperatureSensor:
    temperature_c: float
    apc_status: int
    warn_c: float
    crit_c: float


APC_STATUS_STATES = {
    1: State.CRIT,     # not present
    2: State.CRIT,     # below minimum
    3: State.WARN,     # below low warning
    4: State.OK,       # normal
    5: State.WARN,     # above high warning
    6: State.CRIT,     # above maximum
}


def parse_apc_rackpdu_sensor_temp(
    string_table: Sequence[StringTable],
) -> Mapping[str, TemperatureSensor]:
    config_table, status_table = string_table

    config_by_name: dict[str, tuple[float, float]] = {}
    for row in config_table:
        if len(row) < 3:
            continue
        name, warn_raw, crit_raw = row[:3]
        try:
            config_by_name[name] = (float(warn_raw), float(crit_raw))
        except (TypeError, ValueError):
            continue

    parsed: dict[str, TemperatureSensor] = {}
    for row in status_table:
        if len(row) < 3:
            continue
        name, temperature_raw, status_raw = row[:3]
        levels = config_by_name.get(name)
        if levels is None:
            continue
        try:
            temperature_c = float(temperature_raw) / 10.0
            apc_status = int(status_raw)
        except (TypeError, ValueError):
            continue

        warn_c, crit_c = levels
        parsed[name] = TemperatureSensor(
            temperature_c=temperature_c,
            apc_status=apc_status,
            warn_c=warn_c,
            crit_c=crit_c,
        )

    return parsed


snmp_section_apc_rackpdu_sensor_temp = SNMPSection(
    name="apc_rackpdu_sensor_temp",
    detect=all_of(
        startswith(".1.3.6.1.2.1.1.1.0", "APC Web/SNMP"),
        exists(".1.3.6.1.4.1.318.1.1.26.10.2.2.1.8.*"),
    ),
    fetch=[
        SNMPTree(
            base=".1.3.6.1.4.1.318.1.1.26.10.2.1.1",
            oids=[
                "3",   # rPDU2SensorTempHumidityConfigName
                "11",  # rPDU2SensorTempHumidityConfigTempHighThreshC
                "10",  # rPDU2SensorTempHumidityConfigTempMaxThreshC
            ],
        ),
        SNMPTree(
            base=".1.3.6.1.4.1.318.1.1.26.10.2.2.1",
            oids=[
                "3",  # rPDU2SensorTempHumidityStatusName
                "8",  # rPDU2SensorTempHumidityStatusTempC, tenths of degree C
                "9",  # rPDU2SensorTempHumidityStatusTempStatus
            ],
        ),
    ],
    parse_function=parse_apc_rackpdu_sensor_temp,
)


def discover_apc_rackpdu_sensor_temp(
    section: Mapping[str, TemperatureSensor],
) -> DiscoveryResult:
    for name, sensor in section.items():
        if sensor.apc_status != 1:
            yield Service(item=name)


def check_apc_rackpdu_sensor_temp(
    item: str,
    section: Mapping[str, TemperatureSensor],
) -> CheckResult:
    sensor = section.get(item)
    if sensor is None:
        yield Result(state=State.UNKNOWN, summary="Sensor data missing")
        return

    state = APC_STATUS_STATES.get(sensor.apc_status, State.UNKNOWN)
    yield Result(
        state=state,
        summary=(
            f"Temperature: {sensor.temperature_c:.1f} °C, "
            f"APC status: {sensor.apc_status}, "
            f"levels: warn/crit {sensor.warn_c:g}/{sensor.crit_c:g} °C"
        ),
    )
    yield Metric(
        "temp",
        sensor.temperature_c,
        levels=(sensor.warn_c, sensor.crit_c),
    )


check_plugin_apc_rackpdu_sensor_temp = CheckPlugin(
    name="apc_rackpdu_sensor_temp",
    service_name="%s Temperature",
    discovery_function=discover_apc_rackpdu_sensor_temp,
    check_function=check_apc_rackpdu_sensor_temp,
)
