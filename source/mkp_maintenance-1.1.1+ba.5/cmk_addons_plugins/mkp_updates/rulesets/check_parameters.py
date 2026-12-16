#!/usr/bin/env python3
# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Rule: Setup > Service monitoring rules > Applications, Processes & Services
> MKP Updates

Controls the state/thresholds of the "MKP Updates" service created by the
``mkp_updates`` check plug-in.
"""

from cmk.rulesets.v1 import Help, Label, Title
from cmk.rulesets.v1.form_specs import (
    DefaultValue,
    DictElement,
    Dictionary,
    Integer,
    LevelDirection,
    List,
    MatchingScope,
    RegularExpression,
    ServiceState,
    SimpleLevels,
)
from cmk.rulesets.v1.rule_specs import CheckParameters, HostCondition, Topic


def _formspec() -> Dictionary:
    return Dictionary(
        title=Title("MKP Updates"),
        help_text=Help(
            "Configures when the 'MKP Updates' service should raise a warning "
            "or critical state, and which packages to leave out of the "
            "count/alerting entirely (they are still listed in the service "
            "details)."
        ),
        elements={
            "levels_updates": DictElement(
                required=True,
                parameter_form=SimpleLevels(
                    title=Title("Number of packages with an available update"),
                    form_spec_template=Integer(),
                    level_direction=LevelDirection.UPPER,
                    prefill_fixed_levels=DefaultValue(value=(1, 1_000_000)),
                ),
            ),
            "state_no_source": DictElement(
                required=True,
                parameter_form=ServiceState(
                    title=Title("State if a package has no update source"),
                    help_text=Help(
                        "Packages found in no package repository, without a "
                        "Download-URL pointing at a repository or release, and not on "
                        "the Checkmk Exchange cannot be checked for updates "
                        "automatically."
                    ),
                    prefill=DefaultValue(ServiceState.WARN),
                ),
            ),
            "state_error": DictElement(
                required=True,
                parameter_form=ServiceState(
                    title=Title("State if a package's version could not be determined"),
                    help_text=Help(
                        "Used e.g. if the repository could not be reached, the "
                        "provider's API returned an error, or no comparable "
                        "release/tag was found."
                    ),
                    prefill=DefaultValue(ServiceState.WARN),
                ),
            ),
            "excluded_packages": DictElement(
                required=False,
                parameter_form=List(
                    title=Title("Packages excluded from alerting"),
                    help_text=Help(
                        "Package names matching any of these regular expressions "
                        "are still listed in the service details, but are not "
                        "counted towards the update count or any of the states "
                        "above."
                    ),
                    element_template=RegularExpression(
                        predefined_help_text=MatchingScope.FULL,
                        title=Title("Package name pattern"),
                    ),
                    add_element_label=Label("Add pattern"),
                    no_element_label=Label("No packages excluded"),
                ),
            ),
        },
    )


rule_spec_mkp_updates = CheckParameters(
    name="mkp_updates",
    title=Title("MKP Updates"),
    topic=Topic.CONFIGURATION_DEPLOYMENT,
    parameter_form=_formspec,
    condition=HostCondition(),
)
