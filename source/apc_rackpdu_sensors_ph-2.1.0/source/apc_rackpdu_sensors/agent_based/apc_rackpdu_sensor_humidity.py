#!/usr/bin/env python3

# Author: Philipp H.
# Based on v1.2 by Marius Rieder.
# Developed with assistance from ChatGPT.
# Version: 2.1.0

from math import isfinite
from cmk.plugins.lib.humidity import check_humidity

from cmk.agent_based.v2 import (
    CheckPlugin,
    Metric,
    Result,
    Service,
    SNMPSection,
    SNMPTree,
    State,
    startswith,
)

APC_RACKPDU_SENSOR_LEVEL_STATES = {
    1: State.CRIT,   # not present
    2: State.CRIT,   # low critical
    3: State.WARN,   # low warning
    4: State.OK,     # normal
    5: State.WARN,   # high warning
    6: State.CRIT,   # high critical
}


def parse_apc_rackpdu_sensor_humidity(string_table):
    parsed = {}

    if len(string_table) < 2:
        return parsed

    sensor_config, sensor_status = string_table

    for row in sensor_status:
        if len(row) < 3:
            continue

        name, humidity, status = row[:3]

        if not name:
            continue

        try:
            parsed[name] = {
                "humidity": float(humidity),
                "status": int(status),
                "warn_low": None,
                "crit_low": None,
            }
        except ValueError:
            continue

    for row in sensor_config:
        if len(row) < 3:
            continue

        name, warning_low, critical_low = row[:3]

        if name not in parsed:
            continue

        try:
            parsed[name]["warn_low"] = float(warning_low)
            parsed[name]["crit_low"] = float(critical_low)
        except ValueError:
            pass

    return parsed


snmp_section_apc_rackpdu_sensor_humidity = SNMPSection(
    name="apc_rackpdu_sensor_humidity",
    detect=startswith(".1.3.6.1.2.1.1.1.0", "APC Web/SNMP"),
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


def discovery_apc_rackpdu_sensor_humidity(section):
    for sensor, data in section.items():
        if data.get("status") == 1:
            continue
        yield Service(item=sensor)


def check_apc_rackpdu_sensor_humidity(item, params, section):
    if item not in section:
        yield Result(
            state=State.UNKNOWN,
            summary="Sensor missing",
        )
        return

    data = section[item]
    humidity = data["humidity"]
    status = data["status"]

    if status == 1:
        yield Result(
            state=State.CRIT,
            summary="APC sensor not present",
        )
        return

    if status not in APC_RACKPDU_SENSOR_LEVEL_STATES:
        yield Result(
            state=State.UNKNOWN,
            summary=f"Unknown APC status: {status}",
        )
        return

    if not isfinite(humidity) or not 0 <= humidity <= 100:
        yield Result(
            state=State.UNKNOWN,
            summary="Invalid humidity reading",
        )
        return

    yield from check_humidity(humidity, params)

    yield Result(
        state=State.OK,
        summary=f"APC status: {status}",
    )

    warn_low = data.get("warn_low")
    crit_low = data.get("crit_low")

    if warn_low is not None and crit_low is not None:
        yield Result(
            state=State.OK,
            notice=(
                f"Device lower levels: "
                f"{warn_low:g}/{crit_low:g} % "
                "(informational only)"
            ),
        )


check_plugin_apc_rackpdu_sensor_humidity = CheckPlugin(
    name="apc_rackpdu_sensor_humidity",
    service_name="%s Humidity",
    discovery_function=discovery_apc_rackpdu_sensor_humidity,
    check_function=check_apc_rackpdu_sensor_humidity,
    check_ruleset_name="humidity",
    check_default_parameters={
        "levels": (60.0, 65.0),
        "levels_lower": (15.0, 10.0),
    },
)
