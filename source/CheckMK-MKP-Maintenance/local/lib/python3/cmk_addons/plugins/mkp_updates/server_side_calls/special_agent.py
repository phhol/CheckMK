#!/usr/bin/env python3
# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Maps the "MKP Updates" WATO rule to the agent_mkp_updates command line.

Each configured credential's token is passed as "--credential-token-id" (a
password-store reference), not "--credential-token" (the literal secret) -
Secret.pass_safely defaults to True, which means Checkmk never puts the
actual token on the command line; agent_mkp_updates resolves the reference
itself via cmk.password_store.v1_unstable.dereference_secret(), exactly
like the official special agents (e.g. cmk.plugins.activemq) do. The host
pattern each token belongs to is passed alongside it as a plain
"--credential-host" argument, paired by position.
"""

from collections.abc import Iterable, Mapping

from cmk.server_side_calls.v1 import (
    HostConfig,
    noop_parser,
    Secret,
    SpecialAgentCommand,
    SpecialAgentConfig,
)

# Keep in sync with _DEFAULT_SHOWN_STATUSES in .../rulesets/special_agent.py: applied
# whenever a rule doesn't have "show_sections" stored at all (e.g. it was created
# before this option existed and was never re-saved), so upgrading to this version
# doesn't silently keep showing everything -- it adopts the new, shorter default too.
_DEFAULT_SHOWN_STATUSES = ("update_available",)


def _agent_mkp_updates_arguments(
    params: Mapping[str, object],
    _host_config: HostConfig,
) -> Iterable[SpecialAgentCommand]:
    args: list[str | Secret] = [
        "--cache-host", _host_config.name,
        "--cache-minutes", str(params.get("cache_minutes", 1440)),
    ]

    timeout = params.get("timeout")
    if timeout is not None:
        args += ["--timeout", str(timeout)]

    if params.get("include_prereleases"):
        args.append("--include-prereleases")

    if params.get("verify_tls") is False:
        args.append("--insecure")

    if params.get("use_exchange") is False:
        args.append("--no-exchange")

    for repo in params.get("repositories") or ():
        args += ["--repo", str(repo)]

    if params.get("offline"):
        args.append("--offline")

    if params.get("use_sources_file") is False:
        args.append("--no-sources-file")

    for status in params.get("show_sections", _DEFAULT_SHOWN_STATUSES):
        args += ["--show-status", str(status)]

    for entry in params.get("credentials") or ():
        assert isinstance(entry, Mapping)
        host_pattern = str(entry["host_pattern"])
        token = entry["token"]
        assert isinstance(token, Secret)
        args += ["--credential-host", host_pattern, "--credential-token-id", token]

    yield SpecialAgentCommand(command_arguments=args)


special_agent_mkp_updates = SpecialAgentConfig(
    name="mkp_updates",
    parameter_parser=noop_parser,
    commands_function=_agent_mkp_updates_arguments,
)
