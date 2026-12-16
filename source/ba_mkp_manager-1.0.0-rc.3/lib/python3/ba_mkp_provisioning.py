
"""BA MKP Manager provisioning planner.

Planning only. No configuration changes or activation.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProvisioningPlan:
    site: str
    host: str
    action: str
    reason: str


def build_plan(
    *,
    site: str,
    host: str,
    enabled: bool,
    backend_available: bool,
    host_exists: bool,
    matching_rule_count: int,
    existing_host_compatible: bool = True,
    configuration_known: bool = True,
) -> ProvisioningPlan:

    def result(action, reason):
        return ProvisioningPlan(site, host, action, reason)

    if not enabled:
        return result("disabled", "Manager disabled")

    if not backend_available:
        return result("blocked", "Backend unavailable")

    if not configuration_known:
        return result("blocked", "Configuration not verified")

    if matching_rule_count < 0:
        return result("blocked", "Invalid rule inventory")

    if matching_rule_count > 1:
        return result("blocked", "Multiple matching rules")

    if host_exists and not existing_host_compatible:
        return result("blocked", "Existing host incompatible")

    if host_exists and matching_rule_count == 1:
        return result("ready", "Existing configuration preserved")

    if host_exists:
        return result("create_rule", "Host already exists")

    if matching_rule_count == 1:
        return result("create_host", "Matching rule already exists")

    return result("create_host_and_rule", "New installation")


# BA_MKP_NATIVE_PROVISIONING_V1411

def inspect_rules(rules, hostname):
    """Conservative inventory without exposing rule values."""

    exact = 0
    ambiguous = 0

    for folder, index, rule in rules:
        if rule.is_disabled():
            continue

        conditions = rule.get_rule_conditions()
        names = conditions.host_name

        if isinstance(names, list) and all(
            isinstance(name, str) for name in names
        ):
            if hostname not in names:
                continue

            if (
                conditions.host_tags
                or conditions.host_label_groups
                or conditions.service_description
                or conditions.service_label_groups
            ):
                ambiguous += 1
                continue

            exact += 1
            continue

        # Global, negated or regex conditions require
        # native matching before any automatic write.
        ambiguous += 1

    return exact, ambiguous


def inspect_native_configuration(settings):
    """Read native configuration in an authorized GUI context."""

    from pathlib import Path
    import os

    from cmk.gui.watolib.hosts_and_folders import Host
    from cmk.gui.watolib.rulesets import (
        AllRulesets,
        RuleGroup,
    )

    site = settings["site"]
    hostname = settings["agent_host"]

    backend = (
        Path.home()
        / "local/lib/python3/cmk_addons/plugins/"
        "mkp_updates/libexec/agent_mkp_updates"
    )

    available = (
        backend.is_file()
        and os.access(backend, os.X_OK)
    )

    if not settings["enabled"] or not available:
        return build_plan(
            site=site,
            host=hostname,
            enabled=settings["enabled"],
            backend_available=available,
            host_exists=False,
            matching_rule_count=0,
        )

    host = Host.host(hostname)

    compatible = True

    if host is not None:
        compatible = (
            str(host.site_id()) == site
            and host.tag("agent") in (
                "special-agents",
                "all-agents",
            )
        )

    rulesets = AllRulesets.load_all_rulesets()
    ruleset_name = RuleGroup.SpecialAgents("mkp_updates")
    ruleset = rulesets.get_rulesets().get(ruleset_name)

    if ruleset is None:
        return ProvisioningPlan(
            site,
            hostname,
            "blocked",
            "Native ruleset unavailable",
        )

    exact, ambiguous = inspect_rules(
        ruleset.get_rules(),
        hostname,
    )

    # Existing rules must also belong to the host folder
    # or one of its ancestors.
    if exact:
        host_folder = (
            str(host.folder().path())
            if host is not None else ""
        )

        for folder, index, rule in ruleset.get_rules():
            if rule.is_disabled():
                continue

            conditions = rule.get_rule_conditions()
            names = conditions.host_name

            if isinstance(names, list) and hostname in names:
                rule_folder = str(conditions.host_folder)

                if rule_folder and not (
                    host_folder == rule_folder
                    or host_folder.startswith(
                        rule_folder + "/"
                    )
                ):
                    ambiguous += 1

    return build_plan(
        site=site,
        host=hostname,
        enabled=settings["enabled"],
        backend_available=available,
        host_exists=host is not None,
        matching_rule_count=exact,
        existing_host_compatible=compatible,
        configuration_known=ambiguous == 0,
    )


def create_native_host(folder, hostname):
    """Create dedicated special-agent host using native WATO."""

    from cmk.gui.config import active_config
    from cmk.gui.logged_in import user

    user.need_permission("wato.edit")

    folder.create_hosts(
        [
            (
                hostname,
                {
                    "tag_agent": "special-agents",
                    "tag_address_family": "no-ip",
                },
                None,
            )
        ],
        pprint_value=active_config.wato_pprint_config,
        use_git=active_config.wato_use_git,
    )


def create_native_rule(folder, hostname, value):
    """Validate and persist a native special-agent rule."""

    from cmk.gui.config import active_config
    from cmk.gui.logged_in import user
    from cmk.gui.utils import gen_id

    from cmk.gui.watolib.rulesets import (
        FolderRulesets,
        RuleGroup,
        Rule,
        RuleConditions,
        RuleOptions,
    )

    from cmk.gui.openapi.endpoints.rule import (
        _retrieve_from_rulesets,
        _need_may_edit_ruleset,
        _validate_value,
    )

    user.need_permission("wato.edit")
    user.need_permission("wato.rulesets")

    folder.permissions.need_permission("write")

    rulesets = FolderRulesets.load_folder_rulesets(folder)

    ruleset = _retrieve_from_rulesets(
        rulesets,
        RuleGroup.SpecialAgents("mkp_updates"),
    )

    _need_may_edit_ruleset(ruleset)
    _validate_value(ruleset, value)

    rule = Rule(
        gen_id(),
        folder,
        ruleset,
        RuleConditions(
            host_folder=folder.path(),
            host_name=[hostname],
        ),
        RuleOptions.from_config({
            "description": "BA MKP Manager automatic setup",
        }),
        value,
    )

    index = ruleset.append_rule(folder, rule)

    rulesets.save_folder(
        pprint_value=active_config.wato_pprint_config,
        debug=active_config.debug,
    )

    ruleset.add_new_rule_change(
        index,
        folder,
        rule,
        use_git=active_config.wato_use_git,
    )

    return rule.id


# BA_MKP_PROVISIONING_TRANSACTION_V1412

def execute_provisioning(settings, rule_value):
    """Authorized provisioning without monitoring activation."""

    import fcntl
    from pathlib import Path

    from cmk.gui.logged_in import user
    from cmk.gui.watolib.hosts_and_folders import (
        Host,
        folder_tree,
    )

    user.need_permission("wato.manage_mkps")
    user.need_permission("wato.add_or_modify_executables")
    user.need_permission("wato.edit")
    user.need_permission("wato.rulesets")

    lockpath = (
        Path.home() / "tmp/ba-mkp-provisioning.lock"
    )

    with lockpath.open("a") as lock:
        fcntl.flock(
            lock,
            fcntl.LOCK_EX | fcntl.LOCK_NB,
        )

        plan = inspect_native_configuration(settings)

        if plan.action in ("ready", "disabled", "blocked"):
            return plan

        hostname = plan.host
        host = Host.host(hostname)

        folder = (
            host.folder()
            if host is not None
            else folder_tree().root_folder()
        )

        folder.permissions.need_permission("write")

        if str(folder.site_id()) != plan.site:
            return ProvisioningPlan(
                plan.site,
                hostname,
                "blocked",
                "Target folder belongs to another site",
            )

        # Validate rule parameters before creating a host.
        if plan.action in (
            "create_rule",
            "create_host_and_rule",
        ):
            from cmk.gui.watolib.rulesets import (
                FolderRulesets,
                RuleGroup,
            )

            from cmk.gui.openapi.endpoints.rule import (
                _retrieve_from_rulesets,
                _need_may_edit_ruleset,
                _validate_value,
            )

            rulesets = FolderRulesets.load_folder_rulesets(
                folder
            )

            ruleset = _retrieve_from_rulesets(
                rulesets,
                RuleGroup.SpecialAgents("mkp_updates"),
            )

            _need_may_edit_ruleset(ruleset)
            _validate_value(ruleset, rule_value)

        if plan.action in (
            "create_host",
            "create_host_and_rule",
        ):
            create_native_host(folder, hostname)

        if plan.action in (
            "create_rule",
            "create_host_and_rule",
        ):
            create_native_rule(
                folder,
                hostname,
                rule_value,
            )

        return ProvisioningPlan(
            plan.site,
            hostname,
            "pending_activation",
            "Native configuration created",
        )
