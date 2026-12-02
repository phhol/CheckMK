#!/usr/bin/env python3
from cmk.agent_based.v2 import (
    CheckPlugin,
    Result,
    Service,
    SNMPSection,
    SNMPTree,
    State,
    StringTable,
    contains,
)

CPU_WARN = 80
CPU_CRIT = 90
MEM_WARN = 80
MEM_CRIT = 90
TEMP_WARN = 70
TEMP_CRIT = 80

BOARD_MEMBERS = ["1", "2", "3", "4"]
PSU_ITEMS = ["1/1", "1/2", "2/1", "2/2", "3/1", "3/2", "4/1", "4/2"]


def clean(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip()
    if isinstance(value, list) and value:
        return clean(value[0])
    return str(value).strip()


def to_int(value):
    try:
        return int(clean(value))
    except (TypeError, ValueError):
        return None


def flat_values(string_table: StringTable) -> list:
    values = []

    def walk(obj):
        if isinstance(obj, (list, tuple)):
            for item in obj:
                walk(item)
        else:
            values.append(obj)

    walk(string_table)
    return values


def state_upper(value, warn, crit):
    if value is None:
        return State.UNKNOWN
    if value >= crit:
        return State.CRIT
    if value >= warn:
        return State.WARN
    return State.OK


def parse_huawei_ce6881_health(string_table: StringTable) -> dict:
    vals = flat_values(string_table)
    section = {}

    # Expected flattened order:
    # name,cpu,mem,temp,status repeated 4 times
    for i, member in enumerate(BOARD_MEMBERS):
        pos = i * 5
        if len(vals) < pos + 5:
            break

        name = clean(vals[pos])
        cpu = to_int(vals[pos + 1])
        mem = to_int(vals[pos + 2])
        temp = to_int(vals[pos + 3])
        status = to_int(vals[pos + 4])

        # Do not require name match too hard here; exact OIDs already restrict us.
        if cpu is None and mem is None and temp is None:
            continue

        section[member] = {
            "name": name,
            "cpu": cpu,
            "mem": mem,
            "temp": temp,
            "status": status,
        }

    return section


snmp_section_huawei_ce6881_health = SNMPSection(
    name="huawei_ce6881_health",
    detect=contains(".1.3.6.1.2.1.1.1.0", "CE6881-48S6CQ"),
    parse_function=parse_huawei_ce6881_health,
    fetch=[
        SNMPTree(
            base=".1.3.6.1",
            oids=[
                "2.1.47.1.1.1.1.7.16842753",
                "4.1.2011.5.25.31.1.1.1.1.5.16842753",
                "4.1.2011.5.25.31.1.1.1.1.7.16842753",
                "4.1.2011.5.25.31.1.1.1.1.11.16842753",
                "4.1.2011.5.25.31.1.1.1.1.2.16842753",

                "2.1.47.1.1.1.1.7.16908289",
                "4.1.2011.5.25.31.1.1.1.1.5.16908289",
                "4.1.2011.5.25.31.1.1.1.1.7.16908289",
                "4.1.2011.5.25.31.1.1.1.1.11.16908289",
                "4.1.2011.5.25.31.1.1.1.1.2.16908289",

                "2.1.47.1.1.1.1.7.16973825",
                "4.1.2011.5.25.31.1.1.1.1.5.16973825",
                "4.1.2011.5.25.31.1.1.1.1.7.16973825",
                "4.1.2011.5.25.31.1.1.1.1.11.16973825",
                "4.1.2011.5.25.31.1.1.1.1.2.16973825",

                "2.1.47.1.1.1.1.7.17039361",
                "4.1.2011.5.25.31.1.1.1.1.5.17039361",
                "4.1.2011.5.25.31.1.1.1.1.7.17039361",
                "4.1.2011.5.25.31.1.1.1.1.11.17039361",
                "4.1.2011.5.25.31.1.1.1.1.2.17039361",
            ],
        )
    ],
)


def discover_cpu(section):
    for member, data in sorted(section.items()):
        if data.get("cpu") is not None:
            yield Service(item=member)


def check_cpu(item, section):
    data = section.get(item)
    if not data:
        yield Result(state=State.UNKNOWN, summary="Board not found")
        return
    value = data.get("cpu")
    yield Result(state=state_upper(value, CPU_WARN, CPU_CRIT), summary=f"CPU utilization: {value}%")


check_plugin_huawei_ce6881_cpu = CheckPlugin(
    name="huawei_ce6881_cpu",
    service_name="CE6881 CPU %s",
    sections=["huawei_ce6881_health"],
    discovery_function=discover_cpu,
    check_function=check_cpu,
)


def discover_mem(section):
    for member, data in sorted(section.items()):
        if data.get("mem") is not None:
            yield Service(item=member)


def check_mem(item, section):
    data = section.get(item)
    if not data:
        yield Result(state=State.UNKNOWN, summary="Board not found")
        return
    value = data.get("mem")
    yield Result(state=state_upper(value, MEM_WARN, MEM_CRIT), summary=f"Memory utilization: {value}%")


check_plugin_huawei_ce6881_mem = CheckPlugin(
    name="huawei_ce6881_mem",
    service_name="CE6881 Memory %s",
    sections=["huawei_ce6881_health"],
    discovery_function=discover_mem,
    check_function=check_mem,
)


def discover_temp(section):
    for member, data in sorted(section.items()):
        if data.get("temp") not in (None, 0):
            yield Service(item=member)


def check_temp(item, section):
    data = section.get(item)
    if not data:
        yield Result(state=State.UNKNOWN, summary="Board not found")
        return
    value = data.get("temp")
    yield Result(state=state_upper(value, TEMP_WARN, TEMP_CRIT), summary=f"Temperature: {value} °C")


check_plugin_huawei_ce6881_temp = CheckPlugin(
    name="huawei_ce6881_temp",
    service_name="CE6881 Temperature %s",
    sections=["huawei_ce6881_health"],
    discovery_function=discover_temp,
    check_function=check_temp,
)


def parse_huawei_ce6881_psu(string_table: StringTable) -> dict:
    vals = flat_values(string_table)
    section = {}

    # Expected flattened order:
    # slot,sn,registered,mode,present,state,current_ma,voltage_mv,desc repeated 8 times
    for i, item in enumerate(PSU_ITEMS):
        pos = i * 9
        if len(vals) < pos + 9:
            break

        present = to_int(vals[pos + 4])
        state = to_int(vals[pos + 5])

        section[item] = {
            "slot": to_int(vals[pos]),
            "sn": to_int(vals[pos + 1]),
            "registered": to_int(vals[pos + 2]),
            "mode": to_int(vals[pos + 3]),
            "present": present,
            "state": state,
            "current_ma": to_int(vals[pos + 6]),
            "voltage_mv": to_int(vals[pos + 7]),
            "desc": clean(vals[pos + 8]),
        }

    return section


snmp_section_huawei_ce6881_psu = SNMPSection(
    name="huawei_ce6881_psu",
    detect=contains(".1.3.6.1.2.1.1.1.0", "CE6881-48S6CQ"),
    parse_function=parse_huawei_ce6881_psu,
    fetch=[
        SNMPTree(
            base=".1.3.6.1.4.1.2011.5.25.31.1.1.18.1",
            oids=[
                "1.1.1", "2.1.1", "3.1.1", "4.1.1", "5.1.1", "6.1.1", "7.1.1", "8.1.1", "9.1.1",
                "1.1.2", "2.1.2", "3.1.2", "4.1.2", "5.1.2", "6.1.2", "7.1.2", "8.1.2", "9.1.2",
                "1.2.1", "2.2.1", "3.2.1", "4.2.1", "5.2.1", "6.2.1", "7.2.1", "8.2.1", "9.2.1",
                "1.2.2", "2.2.2", "3.2.2", "4.2.2", "5.2.2", "6.2.2", "7.2.2", "8.2.2", "9.2.2",
                "1.3.1", "2.3.1", "3.3.1", "4.3.1", "5.3.1", "6.3.1", "7.3.1", "8.3.1", "9.3.1",
                "1.3.2", "2.3.2", "3.3.2", "4.3.2", "5.3.2", "6.3.2", "7.3.2", "8.3.2", "9.3.2",
                "1.4.1", "2.4.1", "3.4.1", "4.4.1", "5.4.1", "6.4.1", "7.4.1", "8.4.1", "9.4.1",
                "1.4.2", "2.4.2", "3.4.2", "4.4.2", "5.4.2", "6.4.2", "7.4.2", "8.4.2", "9.4.2",
            ],
        )
    ],
)


def discover_psu(section):
    for item, data in sorted(section.items()):
        if data.get("present") == 1:
            yield Service(item=item)


def check_psu(item, section):
    data = section.get(item)
    if not data:
        yield Result(state=State.UNKNOWN, summary="PSU not found")
        return

    desc = data.get("desc") or item
    present = data.get("present")
    state = data.get("state")
    mode = data.get("mode")
    current_ma = data.get("current_ma")
    voltage_mv = data.get("voltage_mv")

    mode_txt = {1: "unknown", 2: "DC", 3: "AC", 4: "HVDC"}.get(mode, f"unknown({mode})")

    if present != 1:
        yield Result(state=State.CRIT, summary=f"{desc}: not present")
        return

    if state == 1:
        state_obj = State.OK
        state_txt = "supply"
    elif state == 2:
        state_obj = State.CRIT
        state_txt = "not supplying"
    elif state == 3:
        state_obj = State.WARN
        state_txt = "sleep"
    elif state == 4:
        state_obj = State.UNKNOWN
        state_txt = "unknown"
    else:
        state_obj = State.UNKNOWN
        state_txt = f"unknown({state})"

    extra = ""
    if current_ma is not None and voltage_mv is not None:
        watt = current_ma * voltage_mv / 1000000.0
        extra = f", {current_ma / 1000.0:.2f} A, {voltage_mv / 1000.0:.1f} V, approx. {watt:.1f} W"

    yield Result(state=state_obj, summary=f"{desc}: {state_txt}, mode {mode_txt}{extra}")


check_plugin_huawei_ce6881_psu = CheckPlugin(
    name="huawei_ce6881_psu",
    service_name="CE6881 PSU %s",
    sections=["huawei_ce6881_psu"],
    discovery_function=discover_psu,
    check_function=check_psu,
)
