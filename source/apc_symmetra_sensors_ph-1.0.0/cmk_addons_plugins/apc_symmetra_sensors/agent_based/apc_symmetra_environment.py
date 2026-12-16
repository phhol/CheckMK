#!/usr/bin/env python3
# Author: Philipp H.
# Developed with assistance from ChatGPT.
# APC Symmetra NMC2/NMC3 Environmental Sensors
# Checkmk 2.5 - Check API v2
# Version: 1.0.0

from math import isfinite

from cmk.agent_based.v2 import (
    CheckPlugin,
    SNMPSection,
    SNMPTree,
    OIDEnd,
    Service,
    Result,
    State,
    all_of,
    exists,
    startswith,
    get_value_store,
)

from cmk.plugins.lib.humidity import check_humidity
from cmk.plugins.lib.temperature import check_temperature

BASE = ".1.3.6.1.4.1.318.1.1.25.1.2.1"
LEGACY = ".1.3.6.1.4.1.318.1.1.10.2.3.2.1"


def number(raw):
    try:
        value = float(raw)
    except (ValueError, TypeError):
        return None

    return value if isfinite(value) else None


def parse_apc_symmetra_environment(string_table):
    sensors, legacy, native_mem = string_table

    section = {
        "sensors": {},
        "legacy_temperature": bool(legacy or native_mem),
        "native_humidity": bool(native_mem),
    }

    for row in sensors:
        if len(row) != 4:
            continue

        index, name, raw_temp, raw_hum = row

        if not index:
            continue

        temp = number(raw_temp)
        hum = number(raw_hum)

        if temp is not None and not -40 <= temp <= 100:
            temp = None

        if hum is not None and not 0 <= hum <= 100:
            hum = None

        section["sensors"][index] = {
            "name": name,
            "temperature": temp,
            "humidity": hum,
        }

    return section


def discover_temperature(section):
    if section["legacy_temperature"]:
        return

    for item, data in section["sensors"].items():
        if data["temperature"] is not None:
            yield Service(item=item)


def discover_humidity(section):
    if section["native_humidity"]:
        return

    for item, data in section["sensors"].items():
        if data["humidity"] is not None:
            yield Service(item=item)


def check_sensor(item, section, key):
    data = section["sensors"].get(item)

    if data is None:
        return None, "Sensor missing"

    if data[key] is None:
        return None, "Sensor reading unavailable"

    return data[key], data["name"]


def check_environment_temperature(item, params, section):
    reading, name = check_sensor(
        item, section, "temperature"
    )

    if reading is None:
        yield Result(state=State.UNKNOWN, summary=name)
        return

    if name:
        yield Result(
            state=State.OK,
            summary=f"Sensor: {name}",
        )

    yield from check_temperature(
        reading=reading,
        params=params,
        unique_name=f"apc_environment_{item}",
        value_store=get_value_store(),
    )


def check_environment_humidity(item, params, section):
    reading, name = check_sensor(
        item, section, "humidity"
    )

    if reading is None:
        yield Result(state=State.UNKNOWN, summary=name)
        return

    if name:
        yield Result(
            state=State.OK,
            summary=f"Sensor: {name}",
        )

    yield from check_humidity(reading, params)


snmp_section_apc_symmetra_environment = SNMPSection(
    name="apc_symmetra_environment",
    detect=all_of(
        startswith(
            ".1.3.6.1.2.1.1.2.0",
            ".1.3.6.1.4.1.318",
        ),
        exists(BASE + ".6.*"),
    ),
    fetch=[
        SNMPTree(
            base=BASE,
            oids=[OIDEnd(), "3", "6", "7"],
        ),
        SNMPTree(
            base=LEGACY,
            oids=["4"],
        ),
        SNMPTree(
            base=".1.3.6.1.4.1.318.1.1.10.4.2.3.1",
            oids=["3", "5", "6"],
        ),
    ],
    parse_function=parse_apc_symmetra_environment,
)


check_plugin_apc_symmetra_environment_temp = CheckPlugin(
    name="apc_symmetra_environment_temp",
    sections=["apc_symmetra_environment"],
    service_name="Temperature External %s",
    discovery_function=discover_temperature,
    check_function=check_environment_temperature,
    check_ruleset_name="temperature",
    check_default_parameters={
        "levels": (30.0, 35.0),
    },
)


check_plugin_apc_symmetra_environment_humidity = CheckPlugin(
    name="apc_symmetra_environment_humidity",
    sections=["apc_symmetra_environment"],
    service_name="Humidity External %s",
    discovery_function=discover_humidity,
    check_function=check_environment_humidity,
    check_ruleset_name="humidity",
    check_default_parameters={
        "levels": (60.0, 65.0),
        "levels_lower": (40.0, 35.0),
    },
)
