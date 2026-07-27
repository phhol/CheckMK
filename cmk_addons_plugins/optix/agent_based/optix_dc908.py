# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Philipp H.
# Developed with assistance from ChatGPT.

from cmk.agent_based.v2 import (
    CheckPlugin,
    Result,
    Service,
    SimpleSNMPSection,
    SNMPTree,
    State,
    StringTable,
    all_of,
    contains,
    startswith,
)


# Detect the hardware model instead of matching site-specific host names.
# The SCC e-label is present on the DC908 system control board and contains
# the product name on the tested firmware.
OPTIX_DETECTION = all_of(
    startswith(
        ".1.3.6.1.2.1.1.2.0",
        ".1.3.6.1.4.1.2011",
    ),
    contains(
        ".1.3.6.1.4.1.2011.2.25.4.70.10.10.10.1.2.41",
        "OptiXtrans DC908",
    ),
)


FAN_STATES = {
    1: "low",
    2: "mid",
    3: "high",
    4: "stopped",
    5: "auto-low",
    6: "auto-mid",
    7: "auto-high",
    9: "auto",
    10: "mid-low",
    11: "mid-high",
}


def parse_optix_fan(string_table: StringTable) -> dict[str, int]:
    parsed: dict[str, int] = {}

    for row in string_table:
        if len(row) < 2:
            continue

        try:
            slot = row[0].strip()
            fan_state = int(row[1])
        except ValueError:
            continue

        parsed[slot] = fan_state

    return parsed


def discover_optix_fan(section: dict[str, int]):
    for slot in section:
        yield Service(item=slot)


def check_optix_fan(item: str, section: dict[str, int]):
    value = section.get(item)

    if value is None:
        yield Result(
            state=State.UNKNOWN,
            summary="Fan not found in SNMP data",
        )
        return

    state_name = FAN_STATES.get(value, f"unknown ({value})")

    if value == 4:
        state = State.CRIT
    elif value not in FAN_STATES:
        state = State.UNKNOWN
    else:
        state = State.OK

    yield Result(
        state=state,
        summary=f"Fan state: {state_name}",
    )


snmp_section_optix_fan_probe = SimpleSNMPSection(
    name="optix_fan_probe",
    supersedes=["huawei_osn_fan"],
    detect=OPTIX_DETECTION,
    fetch=SNMPTree(
        base=".1.3.6.1.4.1.2011.2.25.4.70.20.10.10.1",
        oids=[
            "1",  # fan board slot ID
            "2",  # current fan state
        ],
    ),
    parse_function=parse_optix_fan,
)


check_plugin_optix_fan_probe = CheckPlugin(
    name="optix_fan_probe",
    service_name="OptiX Fan %s",
    discovery_function=discover_optix_fan,
    check_function=check_optix_fan,
)


# ----------------------------------------------------------------------
# Current OptiX alarms
# ----------------------------------------------------------------------

ALARM_NAMES = {
    1: "Receive LOS",
    2: "Transmit LOS",
    25: "Input power abnormal",
    26: "Output power abnormal",
    31: "Input power high",
    32: "Input power low",
    63: "Output power high",
    64: "Output power low",
    115: "Fan failure",
    125: "Power failure",
    166: "Temperature alarm",
    169: "Power major alarm",
    187: "Channel LOS",
    12584: "Insertion loss high",
    12616: "OTS loss of signal",
    12617: "OTS LOS payload",
    12618: "OTS LOS overhead",
    12623: "OMS LOS payload",
    12624: "OMS server signal failure",
    13489: "Remote device powered off",
    13504: "Automatic laser shutdown",
    13715: "Laser failed to start",
    14009: "Fibre break detected",
    14010: "Fibre abnormality detected",
    14011: "Fibre loss changed",
    14039: "Subcard offline",
    14050: "Subcard temperature high",
    14270: "Intra-OTU signal weak",
    14339: "OSNR degraded",
    14340: "OMS route status abnormal",
    42184: "Remote receive LOS",
}


ALARM_SEVERITIES = {
    1: ("critical", State.CRIT, 4),
    2: ("major", State.CRIT, 3),
    3: ("minor", State.WARN, 2),
    4: ("ignored", State.OK, 0),
    5: ("not reported", State.WARN, 1),
}


def _optix_int(value: str) -> int | None:
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return None


def _optix_text(value: str) -> str:
    cleaned = "".join(
        character if character.isprintable() else " "
        for character in value
    )
    return " ".join(cleaned.split())


def parse_optix_active_alarms(
    string_table: StringTable,
) -> list[dict[str, int | str]]:
    parsed: list[dict[str, int | str]] = []

    for row in string_table:
        if len(row) < 9:
            continue

        number = _optix_int(row[0])
        event_id = _optix_int(row[1])
        severity = _optix_int(row[2])
        alarm_state = _optix_int(row[3])
        service_effect = _optix_int(row[6])
        object_type = _optix_int(row[7])

        if number is None or event_id is None or severity is None:
            continue

        parsed.append(
            {
                "number": number,
                "event_id": event_id,
                "severity": severity,
                "alarm_state": alarm_state if alarm_state is not None else -1,
                "start_time": _optix_text(row[4]),
                "end_time": _optix_text(row[5]),
                "service_effect": (
                    service_effect if service_effect is not None else -1
                ),
                "object_type": object_type if object_type is not None else -1,
                "parameter": _optix_text(row[8]),
            }
        )

    return parsed


def discover_optix_active_alarms(
    section: list[dict[str, int | str]],
):
    # Always create one alarm summary service, including when no alarms exist.
    yield Service()


def check_optix_active_alarms(
    section: list[dict[str, int | str]],
):
    # The current-alarm table should normally contain only start(1), but
    # ignore any cleared end(3) entries if the device leaves them behind.
    all_active = [
        alarm
        for alarm in section
        if alarm["alarm_state"] != 3
    ]

    # Alarms already assigned to a dedicated circuit service are suppressed
    # here to avoid duplicate CRIT results.
    active = [
        alarm
        for alarm in all_active
        if not any(
            _alarm_matches(item, alarm)
            for item in OPTIX_CIRCUITS
        )
    ]

    if not active:
        if all_active:
            yield Result(
                state=State.OK,
                summary=(
                    f"All {len(all_active)} active alarm(s) are covered "
                    "by dedicated circuit services"
                ),
            )
        else:
            yield Result(
                state=State.OK,
                summary="No active alarms",
            )
        return

    ranked: list[tuple[int, State, str]] = []

    for alarm in active:
        severity_value = int(alarm["severity"])
        severity_name, check_state, rank = ALARM_SEVERITIES.get(
            severity_value,
            (f"unknown severity {severity_value}", State.UNKNOWN, 5),
        )

        event_id = int(alarm["event_id"])
        alarm_name = ALARM_NAMES.get(event_id, f"Alarm ID {event_id}")

        service_effect = (
            "service-affecting"
            if alarm["service_effect"] == 2
            else "non-service-affecting"
        )

        description = (
            f"{alarm_name} [{severity_name}, {service_effect}]"
        )

        parameter = str(alarm["parameter"])
        if parameter:
            description += f": {parameter}"

        ranked.append((rank, check_state, description))

    ranked.sort(key=lambda entry: entry[0], reverse=True)

    worst_rank, worst_state, _ = ranked[0]
    shown = [entry[2] for entry in ranked[:4]]

    if len(ranked) > 4:
        shown.append(f"+{len(ranked) - 4} more")

    yield Result(
        state=worst_state,
        summary=f"{len(active)} active alarm(s): " + "; ".join(shown),
    )


snmp_section_optix_active_alarms = SimpleSNMPSection(
    name="optix_active_alarms",
    supersedes=[
        "huawei_osn_laser",
        "huawei_osn_temp",
        "huawei_entity_optical",
    ],
    detect=OPTIX_DETECTION,
    fetch=SNMPTree(
        base=".1.3.6.1.4.1.2011.2.25.3.40.30.10.10.1",
        oids=[
            "1",  # Alarm number
            "2",  # Alarm event ID
            "3",  # Severity: critical/major/minor/ignored/not-reported
            "4",  # State: start/end
            "5",  # Start time
            "6",  # End time
            "7",  # Service affecting
            "8",  # Object type
            "9",  # Object/board/port parameters
        ],
    ),
    parse_function=parse_optix_active_alarms,
)


check_plugin_optix_active_alarms = CheckPlugin(
    name="optix_active_alarms",
    service_name="OptiX Active Alarms",
    discovery_function=discover_optix_active_alarms,
    check_function=check_optix_active_alarms,
)


# ----------------------------------------------------------------------


# ----------------------------------------------------------------------
# OptiX circuit and dark-fibre health
#
# These services reuse the current-alarm table. They add no SNMP fetches.
# Healthy means that no active alarm targets the mapped board/port/frequency.
# ----------------------------------------------------------------------

ALARM_NAMES.update(
    {
        8: "Receive loss of frame",
        56: "Laser nearing end of life",
        119: "Board status abnormal",
        186: "Multiplex-section LOS",
        188: "Channel added/changed",
        324: "Total input power low",
        393: "Laser module error",
        441: "Ethernet RX no data",
        442: "Ethernet TX no data",
        12544: "Remote fault",
        12545: "Local fault",
        12843: "OSC LOS",
        12956: "Line synchronization fault",
        13186: "OSC backward defect indication",
        13201: "OTU4 server signal failure",
        13208: "ODU4 server signal failure",
        13222: "ODU4 open connection indication",
        13263: "ODU4 backward defect indication",
        13311: "ODUflex server signal failure",
        13314: "ODUflex backward defect indication",
        13318: "ODUflex loss of frame/multiframe",
        13412: "Automatic laser shutdown active",
        13434: "OPUflex client signal failure",
        13436: "OPU4 client signal failure",
        13674: "OTUCn backward defect indication",
        13678: "OTUCn loss of frame",
        13679: "OTUCn server signal failure",
        13681: "ODUCn server signal failure",
        13682: "ODUCn backward defect indication",
        13687: "Encryption authentication failure",
        14102: "DCN channel bit error",
        63509: "Laser shut down",
        63604: "Remote signal failure",
        63629: "Port module offline",
    }
)


# Name: ({board/port endpoints}, {optical frequencies in MHz})
OPTIX_CIRCUITS = {
    "Dark Fibre 200G L1": (
        {(5, 1)},
        {192100000},
    ),
    "Dark Fibre 200G L2": (
        {(5, 2)},
        {192200000},
    ),
    "Mux Common Path": (
        {(7, 7), (7, 8), (7, 11), (7, 12)},
        set(),
    ),
    "C3 - 100G Core LAG Member": (
        {(5, 5)},
        set(),
    ),
    "C5 - SAN FC32G": (
        {(5, 7)},
        set(),
    ),
    "C6 - SAN FC32G": (
        {(5, 8)},
        set(),
    ),
    "OSC 1": (
        {(7, 5)},
        set(),
    ),
    "OSC 2": (
        {(7, 6)},
        set(),
    ),
}


def _alarm_fields(parameter):
    fields = {}

    for part in str(parameter).strip(";").split(","):
        if "=" not in part:
            continue

        key, value = part.split("=", 1)
        fields[key.strip()] = value.strip().strip(";")

    return fields


def _field_int(fields, key):
    try:
        return int(fields[key])
    except (KeyError, TypeError, ValueError):
        return None


def _alarm_matches(item, alarm):
    circuit = OPTIX_CIRCUITS.get(item)

    if circuit is None:
        return False

    endpoints, frequencies = circuit
    fields = _alarm_fields(alarm.get("parameter", ""))

    board = _field_int(fields, "board")
    port = _field_int(fields, "port")
    frequency = _field_int(fields, "freq")

    if (
        board is not None
        and port is not None
        and (board, port) in endpoints
    ):
        return True

    return (
        frequency is not None
        and frequency in frequencies
    )


def discover_optix_link_health(section):
    for item in OPTIX_CIRCUITS:
        yield Service(item=item)


def check_optix_link_health(item, section):
    if item not in OPTIX_CIRCUITS:
        yield Result(
            state=State.UNKNOWN,
            summary=f"No circuit mapping defined for {item}",
        )
        return

    alarms = [
        alarm
        for alarm in section
        if int(alarm.get("alarm_state", -1)) != 3
        and _alarm_matches(item, alarm)
    ]

    if not alarms:
        yield Result(
            state=State.OK,
            summary="Alarm state clear, link inferred up",
        )
        return

    ranked = []

    for alarm in alarms:
        try:
            severity = int(alarm.get("severity", -1))
        except (TypeError, ValueError):
            severity = -1

        severity_name, check_state, rank = ALARM_SEVERITIES.get(
            severity,
            (f"unknown severity {severity}", State.UNKNOWN, 5),
        )

        try:
            event_id = int(alarm.get("event_id", -1))
        except (TypeError, ValueError):
            event_id = -1

        alarm_name = ALARM_NAMES.get(
            event_id,
            f"Alarm ID {event_id}",
        )

        try:
            service_affecting = (
                int(alarm.get("service_effect", -1)) == 2
            )
        except (TypeError, ValueError):
            service_affecting = False

        effect_text = (
            "service-affecting"
            if service_affecting
            else "non-service-affecting"
        )

        parameter = str(alarm.get("parameter", ""))

        description = (
            f"{alarm_name} [{severity_name}, {effect_text}]"
        )

        if parameter:
            description += f": {parameter}"

        ranked.append(
            (rank, check_state, alarm_name, description)
        )

    ranked.sort(key=lambda entry: entry[0], reverse=True)

    worst_state = ranked[0][1]

    shown_names = [
        entry[2]
        for entry in ranked[:3]
    ]

    if len(ranked) > 3:
        shown_names.append(f"+{len(ranked) - 3} more")

    yield Result(
        state=worst_state,
        summary=(
            f"{len(ranked)} active link alarm(s): "
            + "; ".join(shown_names)
        ),
        details="\n".join(
            f"- {entry[3]}"
            for entry in ranked
        ),
    )


check_plugin_optix_link_health = CheckPlugin(
    name="optix_link_health",
    sections=["optix_active_alarms"],
    service_name="OptiX %s",
    discovery_function=discover_optix_link_health,
    check_function=check_optix_link_health,
)
