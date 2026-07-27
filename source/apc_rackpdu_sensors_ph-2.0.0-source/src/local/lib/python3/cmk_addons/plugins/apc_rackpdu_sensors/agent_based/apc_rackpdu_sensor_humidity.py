#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# APC RackPDU external humidity sensor check for Checkmk 2.5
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
class HumiditySensor:
    humidity_percent: float
    apc_status: int
    warn_low_percent: float
    crit_low_percent: float


APC_STATUS_STATES = {
    1: State.CRIT,     # not present
    2: State.CRIT,     # below minimum
    3: State.WARN,     # below low warning
    4: State.OK,       # normal
    5: State.WARN,     # above high warning
    6: State.CRIT,     # above maximum
}


def parse_apc_rackpdu_sensor_humidity(
    string_table: Sequence[StringTable],
) -> Mapping[str, HumiditySensor]:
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

    parsed: dict[str, HumiditySensor] = {}
    for row in status_table:
        if len(row) < 3:
            continue
        name, humidity_raw, status_raw = row[:3]
        levels = config_by_name.get(name)
        if levels is None:
            continue
        try:
            humidity_percent = float(humidity_raw)
            apc_status = int(status_raw)
        except (TypeError, ValueError):
            continue

        warn_low, crit_low = levels
        parsed[name] = HumiditySensor(
            humidity_percent=humidity_percent,
            apc_status=apc_status,
            warn_low_percent=warn_low,
            crit_low_percent=crit_low,
        )

    return parsed


snmp_section_apc_rackpdu_sensor_humidity = SNMPSection(
    name="apc_rackpdu_sensor_humidity",
    detect=all_of(
        startswith(".1.3.6.1.2.1.1.1.0", "APC Web/SNMP"),
        exists(".1.3.6.1.4.1.318.1.1.26.10.2.2.1.10.*"),
    ),
    fetch=[
        SNMPTree(
            base=".1.3.6.1.4.1.318.1.1.26.10.2.1.1",
            oids=[
                "3",   # rPDU2SensorTempHumidityConfigName
                "13",  # rPDU2SensorTempHumidityConfigHumidityLowThresh
                "14",  # rPDU2SensorTempHumidityConfigHumidityMinThresh
            ],
        ),
        SNMPTree(
            base=".1.3.6.1.4.1.318.1.1.26.10.2.2.1",
            oids=[
                "3",   # rPDU2SensorTempHumidityStatusName
                "10",  # rPDU2SensorTempHumidityStatusRelativeHumidity
                "11",  # rPDU2SensorTempHumidityStatusHumidityStatus
            ],
        ),
    ],
    parse_function=parse_apc_rackpdu_sensor_humidity,
)


def discover_apc_rackpdu_sensor_humidity(
    section: Mapping[str, HumiditySensor],
) -> DiscoveryResult:
    for name, sensor in section.items():
        if sensor.apc_status != 1:
            yield Service(item=name)


def check_apc_rackpdu_sensor_humidity(
    item: str,
    section: Mapping[str, HumiditySensor],
) -> CheckResult:
    sensor = section.get(item)
    if sensor is None:
        yield Result(state=State.UNKNOWN, summary="Sensor data missing")
        return

    state = APC_STATUS_STATES.get(sensor.apc_status, State.UNKNOWN)
    yield Result(
        state=state,
        summary=(
            f"Humidity: {sensor.humidity_percent:g} %, "
            f"APC status: {sensor.apc_status}, "
            f"lower levels: warn/crit "
            f"{sensor.warn_low_percent:g}/{sensor.crit_low_percent:g} %"
        ),
    )
    yield Metric(
        "humidity",
        sensor.humidity_percent,
        boundaries=(0.0, 100.0),
    )


check_plugin_apc_rackpdu_sensor_humidity = CheckPlugin(
    name="apc_rackpdu_sensor_humidity",
    service_name="%s Humidity",
    discovery_function=discover_apc_rackpdu_sensor_humidity,
    check_function=check_apc_rackpdu_sensor_humidity,
)
