#!/usr/bin/env python3

from cmk.agent_based.v2 import (
    CheckPlugin,
    Metric,
    Result,
    Service,
    SNMPSection,
    SNMPTree,
    State,
    all_of,
    exists,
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


def parse_apc_rackpdu_sensor_temp(string_table):
    parsed = {}

    if len(string_table) < 2:
        return parsed

    sensor_config, sensor_status = string_table

    # Status table:
    # name, temperature in 0.1 C, status
    for row in sensor_status:
        if len(row) < 3:
            continue

        name, temperature, status = row[:3]

        if not name:
            continue

        try:
            parsed[name] = {
                "temperature": int(temperature) / 10.0,
                "status": int(status),
                "warn": None,
                "crit": None,
            }
        except ValueError:
            continue

    # Config table:
    # name, high warning C, max critical C
    for row in sensor_config:
        if len(row) < 3:
            continue

        name, warning, critical = row[:3]

        if name not in parsed:
            continue

        try:
            parsed[name]["warn"] = float(warning)
            parsed[name]["crit"] = float(critical)
        except ValueError:
            pass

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
                "8",  # rPDU2SensorTempHumidityStatusTempC, value / 10
                "9",  # rPDU2SensorTempHumidityStatusTempStatus
            ],
        ),
    ],
    parse_function=parse_apc_rackpdu_sensor_temp,
)


def discovery_apc_rackpdu_sensor_temp(section):
    for sensor, data in section.items():
        if data.get("status") == 1:
            continue
        yield Service(item=sensor)


def check_apc_rackpdu_sensor_temp(item, section):
    if item not in section:
        return

    data = section[item]

    temperature = data["temperature"]
    status = data["status"]
    warn = data.get("warn")
    crit = data.get("crit")

    state = APC_RACKPDU_SENSOR_LEVEL_STATES.get(status, State.UNKNOWN)

    # Also evaluate numeric thresholds if the device provides them.
    if crit is not None and temperature >= crit:
        state = State.worst(state, State.CRIT)
    elif warn is not None and temperature >= warn:
        state = State.worst(state, State.WARN)

    yield Metric("temp", temperature)

    details = [f"Temperature: {temperature:.1f} °C", f"APC status: {status}"]
    if warn is not None and crit is not None:
        details.append(f"levels: warn/crit {warn:g}/{crit:g} °C")

    yield Result(state=state, summary=", ".join(details))


check_plugin_apc_rackpdu_sensor_temp = CheckPlugin(
    name="apc_rackpdu_sensor_temp",
    service_name="%s Temperature",
    discovery_function=discovery_apc_rackpdu_sensor_temp,
    check_function=check_apc_rackpdu_sensor_temp,
)
