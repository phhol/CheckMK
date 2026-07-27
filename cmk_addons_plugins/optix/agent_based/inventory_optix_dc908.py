# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Philipp H.
# Developed with assistance from ChatGPT.

from collections.abc import Sequence

from cmk.agent_based.v2 import (
    Attributes,
    InventoryPlugin,
    SNMPSection,
    SNMPTree,
    StringTable,
    TableRow,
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


BOARD_ROLES = {
    "5": "200G line and client transponder",
    "7": "8-channel optical add/drop mux",
    "21": "AC power supply",
    "22": "AC power supply",
    "31": "fan unit",
    "32": "fan unit",
    "33": "fan unit",
    "40": "front panel with LCD",
    "41": "system control and communication",
}


BOARD7_PORT_NAMES = {
    5: "OSC1",
    6: "OSC2",
    8: "R_OUT amplifier",
    12: "T_OUT amplifier",
}


PORT_METADATA = {
    ("5", 1): {
        "role": "dark-fibre line",
        "service": "200G e16QAM",
        "frequency": "192.1 THz",
    },
    ("5", 2): {
        "role": "dark-fibre line",
        "service": "200G e16QAM",
        "frequency": "192.2 THz",
    },
    ("5", 5): {
        "role": "Core switch uplink",
        "service": "100G member of 2x100G LAG",
    },
    ("5", 7): {
        "role": "SAN",
        "service": "FC32G",
    },
    ("5", 8): {
        "role": "SAN",
        "service": "FC32G",
    },
    ("7", 5): {
        "role": "optical supervisory channel",
        "service": "OSC 1491 nm",
    },
    ("7", 6): {
        "role": "optical supervisory channel",
        "service": "OSC 1511 nm",
    },
    ("7", 8): {
        "role": "receive optical amplifier",
        "service": "C-band amplifier",
    },
    ("7", 12): {
        "role": "transmit optical amplifier",
        "service": "C-band amplifier",
    },
}


CIRCUITS = (
    {
        "name": "Dark Fibre 200G L1",
        "source": "slot 5 / L1",
        "passive_path": "slot 7 / A1-D1",
        "frequency": "192.1 THz",
        "service": "200G e16QAM",
    },
    {
        "name": "Dark Fibre 200G L2",
        "source": "slot 5 / L2",
        "passive_path": "slot 7 / A2-D2",
        "frequency": "192.2 THz",
        "service": "200G e16QAM",
    },
    {
        "name": "C3 - 100G Core LAG Member",
        "source": "slot 5 / C3",
        "service": "100G",
    },
    {
        "name": "C5 - SAN FC32G",
        "source": "slot 5 / C5",
        "service": "FC32G",
    },
    {
        "name": "C6 - SAN FC32G",
        "source": "slot 5 / C6",
        "service": "FC32G",
    },
)


def _first_value(table: StringTable) -> str:
    for row in table:
        for value in row:
            if value:
                return value.strip()

    return ""


def _as_int(value: str) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _nonempty(values: dict[str, object]) -> dict[str, object]:
    return {
        key: value
        for key, value in values.items()
        if value not in (None, "")
    }


def _parse_board_blob(raw: str) -> dict[str, dict[str, str]]:
    components: dict[str, dict[str, str]] = {
        "Main_Board": {},
    }

    current = "Main_Board"

    text = (
        raw
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )

    for raw_line in text.splitlines():
        line = raw_line.strip()

        if line.startswith("/$"):
            line = line[2:].strip()

        if not line:
            continue

        if line.startswith("[") and line.endswith("]"):
            section_name = line[1:-1].strip()

            if (
                section_name == "Main_Board"
                or section_name.startswith("Port_")
            ):
                current = section_name
                components.setdefault(current, {})

            continue

        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.removeprefix("/$").strip()

        components[current][key] = value.strip()

    return components


def _board5_port_name(number: int) -> str:
    if number == 1:
        return "L1"

    if number == 2:
        return "L2"

    if 3 <= number <= 18:
        return f"C{number - 2}"

    return f"Port {number}"


def _port_name(slot: str, number: int) -> str:
    if slot == "5":
        return _board5_port_name(number)

    if slot == "7":
        return BOARD7_PORT_NAMES.get(
            number,
            f"Port {number}",
        )

    return f"Port {number}"


def parse_optix_dc908_inventory(
    string_table: Sequence[StringTable],
) -> dict[str, object]:
    sysname = _first_value(string_table[0])

    board_start = 1
    board_end = board_start + len(BOARD_IDS)

    boards: dict[str, dict[str, dict[str, str]]] = {}

    for board_id, table in zip(
        BOARD_IDS,
        string_table[board_start:board_end],
    ):
        raw = _first_value(table)

        if raw:
            boards[board_id] = _parse_board_blob(raw)

    fan_table = string_table[board_end]
    power_table = string_table[board_end + 1]

    fans: dict[str, int] = {}

    for row in fan_table:
        if len(row) < 2:
            continue

        value = _as_int(row[1])

        if value is not None:
            fans[row[0].strip()] = value

    power: dict[str, int] = {}

    for row in power_table:
        if len(row) < 2:
            continue

        value = _as_int(row[1])

        if value is not None:
            power[row[0].strip()] = value

    return {
        "sysname": sysname,
        "boards": boards,
        "fans": fans,
        "power": power,
    }


snmp_section_optix_dc908_inventory = SNMPSection(
    name="optix_dc908_inventory",
    detect=OPTIX_DETECTION,
    fetch=[
        SNMPTree(
            base=".1.3.6.1.2.1.1",
            oids=["5.0"],
        ),

        *[
            SNMPTree(
                base=(
                    ".1.3.6.1.4.1.2011.2.25.4.70."
                    "10.10.10.1.2"
                ),
                oids=[board_id],
            )
            for board_id in BOARD_IDS
        ],

        SNMPTree(
            base=(
                ".1.3.6.1.4.1.2011.2.25.4.70."
                "20.10.10.1"
            ),
            oids=[
                "1",
                "2",
            ],
        ),

        SNMPTree(
            base=(
                ".1.3.6.1.4.1.2011.2.25.4.70."
                "20.20.10.1"
            ),
            oids=[
                "1",
                "2",
            ],
        ),
    ],
    parse_function=parse_optix_dc908_inventory,
)


def inventory_optix_dc908(section):
    sysname = str(section.get("sysname", ""))
    boards = section.get("boards", {})
    fans = section.get("fans", {})
    power = section.get("power", {})

    # Fill the standard Checkmk product node.
    yield Attributes(
        path=[
            "hardware",
            "system",
            "product",
        ],
        inventory_attributes={
            "manufacturer": "Huawei",
            "name": "OptiXtrans DC908",
            "model": "DC908",
            "family": "Optical DCI/WDM multiplexer",
        },
    )

    # Detailed custom OptiX inventory.
    yield Attributes(
        path=[
            "hardware",
            "optix",
            "system",
        ],
        inventory_attributes={
            "manufacturer": "Huawei",
            "product": "OptiXtrans DC908",
            "management_hostname": sysname,
        },
    )

    for slot in sorted(
        boards,
        key=lambda value: (
            int(value)
            if value.isdigit()
            else 999999
        ),
    ):
        components = boards[slot]
        main = components.get("Main_Board", {})

        inventory_columns = _nonempty(
            {
                "role": BOARD_ROLES.get(
                    slot,
                    "hardware unit",
                ),
                "type": main.get("BoardType"),
                "model": (
                    main.get("Model")
                    or main.get("BoardType")
                ),
                "serial": main.get("BarCode"),
                "part_number": main.get("Item"),
                "vendor": main.get("VendorName"),
                "manufactured": main.get("Manufactured"),
                "issue": main.get("IssueNumber"),
                "bom": main.get("BOM"),
                "description": main.get("Description"),
            }
        )

        status_columns: dict[str, object] = {}

        fan_value = fans.get(slot)

        if fan_value is not None:
            status_columns["fan_state"] = FAN_STATES.get(
                fan_value,
                f"unknown ({fan_value})",
            )

        power_value = power.get(slot)

        if power_value is not None:
            status_columns["power_consumption_w"] = (
                power_value
            )

        yield TableRow(
            path=[
                "hardware",
                "optix",
                "boards",
            ],
            key_columns={
                "slot": slot,
            },
            inventory_columns=inventory_columns,
            status_columns=status_columns or None,
        )

        for component_name, properties in sorted(
            components.items()
        ):
            if not component_name.startswith("Port_"):
                continue

            try:
                port_number = int(
                    component_name.split("_", 1)[1]
                )
            except (IndexError, ValueError):
                continue

            if not any(
                properties.get(key)
                for key in (
                    "BoardType",
                    "Model",
                    "BarCode",
                    "Description",
                )
            ):
                continue

            port_name = _port_name(
                slot,
                port_number,
            )

            metadata = PORT_METADATA.get(
                (slot, port_number),
                {},
            )

            module_columns = _nonempty(
                {
                    "physical_port": port_number,
                    "role": metadata.get(
                        "role",
                        "optical module",
                    ),
                    "service": metadata.get("service"),
                    "frequency": metadata.get("frequency"),
                    "type": properties.get("BoardType"),
                    "model": (
                        properties.get("Model")
                        or properties.get("BoardType")
                    ),
                    "serial": properties.get("BarCode"),
                    "part_number": properties.get("Item"),
                    "vendor": properties.get("VendorName"),
                    "manufactured": properties.get(
                        "Manufactured"
                    ),
                    "issue": properties.get("IssueNumber"),
                    "bom": properties.get("BOM"),
                    "description": properties.get(
                        "Description"
                    ),
                }
            )

            yield TableRow(
                path=[
                    "hardware",
                    "optix",
                    "modules",
                ],
                key_columns={
                    "slot": slot,
                    "port": port_name,
                },
                inventory_columns=module_columns,
            )

    # Passive optical paths have no independent DOM sensor.
    for path_name, role, frequency in (
        (
            "L_IN",
            "passive common-line input",
            "",
        ),
        (
            "L_OUT",
            "passive common-line output",
            "",
        ),
        *[
            (
                f"A{channel}/D{channel}",
                "passive add/drop channel",
                f"192.{channel} THz",
            )
            for channel in range(1, 9)
        ],
    ):
        yield TableRow(
            path=[
                "hardware",
                "optix",
                "passive_paths",
            ],
            key_columns={
                "name": path_name,
            },
            inventory_columns=_nonempty(
                {
                    "slot": "7",
                    "role": role,
                    "frequency": frequency,
                    "direct_sensor": "none",
                    "health_source": (
                        "inferred from active line, OSC "
                        "and current alarm state"
                    ),
                }
            ),
        )

    for circuit in CIRCUITS:
        yield TableRow(
            path=[
                "hardware",
                "optix",
                "circuits",
            ],
            key_columns={
                "name": circuit["name"],
            },
            inventory_columns=_nonempty(
                {
                    "source": circuit.get("source"),
                    "passive_path": circuit.get(
                        "passive_path"
                    ),
                    "service": circuit.get("service"),
                    "frequency": circuit.get("frequency"),
                    "health_source": (
                        "current OptiX alarm table"
                    ),
                }
            ),
        )


inventory_plugin_optix_dc908 = InventoryPlugin(
    name="optix_dc908_inventory",
    inventory_function=inventory_optix_dc908,
)
