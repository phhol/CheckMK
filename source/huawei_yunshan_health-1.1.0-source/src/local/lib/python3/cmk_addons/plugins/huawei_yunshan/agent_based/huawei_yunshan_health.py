#!/usr/bin/env python3
from typing import Sequence

from cmk.agent_based.v2 import (
    CheckPlugin,
    DiscoveryResult,
    OIDEnd,
    Result,
    Service,
    SNMPSection,
    SNMPTree,
    State,
    StringTable,
    any_of,
    contains,
)

CPU_WARN = 80
CPU_CRIT = 90
MEM_WARN = 80
MEM_CRIT = 90
TEMP_WARN = 75
TEMP_CRIT = 85


def clean(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip()
    if isinstance(value, list) and value:
        return clean(value[0])
    return str(value).strip()


def to_int(value):
    try:
        return int(clean(value))
    except ValueError:
        return None


def model_name(raw: str) -> str:
    name = clean(raw)

    # Entity names usually look like:
    # S5755-H48UM4Y2CZ 1
    # S6750-H36C 1
    # We only want the main model family in service names:
    # S5755, S6750, ...
    parts = name.split()
    if len(parts) >= 2 and parts[-1].isdigit():
        name = " ".join(parts[:-1])

    if "-" in name:
        name = name.split("-", 1)[0]

    return name


def is_yunshan_cloudengine(name: str) -> bool:
    n = name.upper()
    return (
        "CLOUDENGINE S57" in n
        or "CLOUDENGINE S67" in n
        or "S575" in n
        or "S675" in n
    )


def is_board_name(name: str) -> bool:
    n = name.upper()

    if n.startswith("CLOUDENGINE"):
        return False
    if n.startswith("POWER"):
        return False
    if n.startswith("FAN"):
        return False
    if "SLOT" in n:
        return False
    if "SFP" in n or "QSFP" in n or "TRANSCEIVER" in n:
        return False

    return "S575" in n or "S675" in n


def parse_huawei_yunshan_health(string_table: Sequence[StringTable]) -> dict:
    names_raw, cpu_raw, mem_raw, status_raw, temp_raw = string_table

    names = {clean(index): clean(name) for index, name in names_raw}

    if not any(is_yunshan_cloudengine(name) for name in names.values()):
        return {}

    cpu = {clean(index): to_int(value) for index, value in cpu_raw}
    mem = {clean(index): to_int(value) for index, value in mem_raw}
    status = {clean(index): to_int(value) for index, value in status_raw}
    temp = {clean(index): to_int(value) for index, value in temp_raw}

    boards = {}
    for index, name in names.items():
        if is_board_name(name):
            boards[model_name(name)] = index

    psus = {}
    board_item = next(iter(boards), "YunShan")

    for index, name in names.items():
        if name.startswith("POWER ") and not name.lower().startswith("power slot"):
            psu_num = name.replace("POWER ", "").strip()
            psus[f"{board_item} Powersupply {psu_num}"] = index

    return {
        "boards": boards,
        "psus": psus,
        "cpu": cpu,
        "mem": mem,
        "status": status,
        "temp": temp,
    }


snmp_section_huawei_yunshan_health = SNMPSection(
    name="huawei_yunshan_health",
    detect=any_of(
        contains(".1.3.6.1.2.1.1.1.0", "S575"),
        contains(".1.3.6.1.2.1.1.1.0", "S675"),
    ),
    parse_function=parse_huawei_yunshan_health,
    fetch=[
        SNMPTree(base=".1.3.6.1.2.1.47.1.1.1.1", oids=[OIDEnd(), "7"]),
        SNMPTree(base=".1.3.6.1.4.1.2011.5.25.31.1.1.1.1", oids=[OIDEnd(), "5"]),
        SNMPTree(base=".1.3.6.1.4.1.2011.5.25.31.1.1.1.1", oids=[OIDEnd(), "7"]),
        SNMPTree(base=".1.3.6.1.4.1.2011.5.25.31.1.1.1.1", oids=[OIDEnd(), "2"]),
        SNMPTree(base=".1.3.6.1.4.1.2011.5.25.31.1.1.1.1", oids=[OIDEnd(), "11"]),
    ],
)


def state_upper(value, warn, crit):
    if value >= crit:
        return State.CRIT
    if value >= warn:
        return State.WARN
    return State.OK


def discover_huawei_yunshan_cpu(section) -> DiscoveryResult:
    for item, index in section.get("boards", {}).items():
        if section.get("cpu", {}).get(index) is not None:
            yield Service(item=item)


def check_huawei_yunshan_cpu(item, section):
    index = section.get("boards", {}).get(item)
    if not index:
        yield Result(state=State.UNKNOWN, summary="Board index not found")
        return

    value = section.get("cpu", {}).get(index)
    if value is None:
        yield Result(state=State.UNKNOWN, summary="CPU value not found")
        return

    yield Result(
        state=state_upper(value, CPU_WARN, CPU_CRIT),
        summary=f"CPU utilization: {value}%",
    )


check_plugin_huawei_yunshan_cpu = CheckPlugin(
    name="huawei_yunshan_cpu",
    service_name="%s CPU",
    sections=["huawei_yunshan_health"],
    discovery_function=discover_huawei_yunshan_cpu,
    check_function=check_huawei_yunshan_cpu,
)


def discover_huawei_yunshan_mem(section) -> DiscoveryResult:
    for item, index in section.get("boards", {}).items():
        if section.get("mem", {}).get(index) is not None:
            yield Service(item=item)


def check_huawei_yunshan_mem(item, section):
    index = section.get("boards", {}).get(item)
    if not index:
        yield Result(state=State.UNKNOWN, summary="Board index not found")
        return

    value = section.get("mem", {}).get(index)
    if value is None:
        yield Result(state=State.UNKNOWN, summary="Memory value not found")
        return

    yield Result(
        state=state_upper(value, MEM_WARN, MEM_CRIT),
        summary=f"Memory utilization: {value}%",
    )


check_plugin_huawei_yunshan_mem = CheckPlugin(
    name="huawei_yunshan_mem",
    service_name="%s Memory",
    sections=["huawei_yunshan_health"],
    discovery_function=discover_huawei_yunshan_mem,
    check_function=check_huawei_yunshan_mem,
)


def discover_huawei_yunshan_temp(section) -> DiscoveryResult:
    for item, index in section.get("boards", {}).items():
        value = section.get("temp", {}).get(index)
        if value is not None and value != 0:
            yield Service(item=item)


def check_huawei_yunshan_temp(item, section):
    index = section.get("boards", {}).get(item)
    if not index:
        yield Result(state=State.UNKNOWN, summary="Board index not found")
        return

    value = section.get("temp", {}).get(index)
    if value is None:
        yield Result(state=State.UNKNOWN, summary="Temperature value not found")
        return

    yield Result(
        state=state_upper(value, TEMP_WARN, TEMP_CRIT),
        summary=f"Temperature: {value} °C",
    )


check_plugin_huawei_yunshan_temp = CheckPlugin(
    name="huawei_yunshan_temp",
    service_name="%s Temperature",
    sections=["huawei_yunshan_health"],
    discovery_function=discover_huawei_yunshan_temp,
    check_function=check_huawei_yunshan_temp,
)


def discover_huawei_yunshan_psu(section) -> DiscoveryResult:
    for item in sorted(section.get("psus", {})):
        yield Service(item=item)


def check_huawei_yunshan_psu(item, section):
    index = section.get("psus", {}).get(item)
    if not index:
        yield Result(state=State.UNKNOWN, summary="PSU index not found")
        return

    value = section.get("status", {}).get(index)

    if value == 3:
        yield Result(state=State.OK, summary="Status normal")
    elif value == 2:
        yield Result(state=State.WARN, summary="Status absent/not present")
    elif value is None:
        yield Result(state=State.UNKNOWN, summary="Status value not found")
    else:
        yield Result(state=State.CRIT, summary=f"Status not normal: {value}")


check_plugin_huawei_yunshan_psu = CheckPlugin(
    name="huawei_yunshan_psu",
    service_name="%s",
    sections=["huawei_yunshan_health"],
    discovery_function=discover_huawei_yunshan_psu,
    check_function=check_huawei_yunshan_psu,
)
