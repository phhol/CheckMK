#!/usr/bin/env python3

from cmk.rulesets.v1 import Title
from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    Dictionary,
    Float,
    LevelDirection,
    LevelsType,
    SimpleLevels,
    migrate_to_float_simple_levels,
)
from cmk.rulesets.v1.rule_specs import (
    CheckParameters,
    HostAndItemCondition,
    Topic,
)


def _level_element(
    title: str,
    direction: LevelDirection,
    defaults: tuple[float, float],
) -> DictElement:
    return DictElement(
        required=False,
        parameter_form=SimpleLevels(
            title=Title(title),
            form_spec_template=Float(unit_symbol="dBm"),
            level_direction=direction,
            prefill_levels_type=DefaultValue(LevelsType.FIXED),
            prefill_fixed_levels=DefaultValue(defaults),
            migrate=migrate_to_float_simple_levels,
        ),
    )


def _parameter_form_dom() -> Dictionary:
    return Dictionary(
        elements={
            "rx_power": DictElement(
                required=False,
                parameter_form=Float(
                    title=Title("Discovered RX reference power"),
                    unit_symbol="dBm",
                ),
            ),
            "tx_power": DictElement(
                required=False,
                parameter_form=Float(
                    title=Title("Discovered TX reference power"),
                    unit_symbol="dBm",
                ),
            ),
            "rx_lower_levels": _level_element(
                "RX signal power: lower levels",
                LevelDirection.LOWER,
                (-10.5, -11.0),
            ),
            "rx_upper_levels": _level_element(
                "RX signal power: upper levels",
                LevelDirection.UPPER,
                (0.0, 0.5),
            ),
            "tx_lower_levels": _level_element(
                "TX signal power: lower levels",
                LevelDirection.LOWER,
                (-7.7, -8.2),
            ),
            "tx_upper_levels": _level_element(
                "TX signal power: upper levels",
                LevelDirection.UPPER,
                (0.0, 0.5),
            ),
            "deviation_levels": _level_element(
                "TX/RX signal power deviation",
                LevelDirection.UPPER,
                (1.0, 2.0),
            ),
        },
    )


rule_spec_dom = CheckParameters(
    name="dom",
    title=Title("Huawei optical signal levels"),
    topic=Topic.NETWORKING,
    parameter_form=_parameter_form_dom,
    condition=HostAndItemCondition(
        item_title=Title("Interface"),
    ),
    create_enforced_service=False,
)
