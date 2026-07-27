#!/usr/bin/env python3

# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Philipp H.
# Developed with assistance from ChatGPT.


from cmk.rulesets.v1 import Help, Title
from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    Dictionary,
    Password,
    String,
    migrate_to_password,
)
from cmk.rulesets.v1.rule_specs import (
    SpecialAgent,
    Topic,
)


def _parameter_form():
    return Dictionary(
        title=Title("Huawei OptiX optical power via SSH"),
        help_text=Help(
            "Collect RX and TX optical power from Huawei OptiX "
            "multiplexers using the read-only SSH CLI."
        ),
        elements={
            "user": DictElement(
                required=True,
                parameter_form=String(
                    title=Title("SSH username"),
                    prefill=DefaultValue("checkmk"),
                ),
            ),
            "password": DictElement(
                required=True,
                parameter_form=Password(
                    title=Title("SSH password"),
                    migrate=migrate_to_password,
                ),
            ),
        },
    )


rule_spec_optix_power = SpecialAgent(
    name="optix_power",
    title=Title("Huawei OptiX optical power via SSH"),
    topic=Topic.NETWORKING,
    parameter_form=_parameter_form,
)
