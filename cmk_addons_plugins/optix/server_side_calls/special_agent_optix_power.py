#!/usr/bin/env python3

# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Philipp H.
# Developed with assistance from ChatGPT.


from collections.abc import Iterable, Mapping

from cmk.server_side_calls.v1 import (
    HostConfig,
    SpecialAgentCommand,
    SpecialAgentConfig,
    noop_parser,
)


def _commands(
    params: Mapping[str, object],
    host_config: HostConfig,
) -> Iterable[SpecialAgentCommand]:

    yield SpecialAgentCommand(
        command_arguments=[
            "--host",
            host_config.name,
            "--user",
            str(params["user"]),
            "--password",
            params["password"].unsafe(),
        ],
    )


special_agent_optix_power = SpecialAgentConfig(
    name="optix_power",
    parameter_parser=noop_parser,
    commands_function=_commands,
)
