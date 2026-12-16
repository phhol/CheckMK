#!/usr/bin/env python3
# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Rule: Setup > Agents > Other integrations > MKP Updates

Configures the "MKP Updates" special agent, which inspects the MKP
extension packages installed on *this* Checkmk site and looks up the newest
available version of each - the same lookup as the mkp-update command line
tool (package repositories, the package's Download-URL on GitHub/GitLab/Gitea
or any git server, the Checkmk Exchange), using the same sources file.

Since the data this agent collects (the site's own installed packages) is
inherently local to the site the agent runs on, this rule is typically
applied to a host that represents the Checkmk site itself (e.g.
"localhost"), not to a remote/monitored host.
"""

from cmk.rulesets.v1 import Help, Label, Title
from cmk.rulesets.v1.form_specs import (
    BooleanChoice,
    DefaultValue,
    DictElement,
    Dictionary,
    Integer,
    List,
    MatchingScope,
    MultipleChoice,
    MultipleChoiceElement,
    Password,
    RegularExpression,
    String,
    migrate_to_password,
)
from cmk.rulesets.v1.rule_specs import SpecialAgent, Topic

# Keep in sync with _STATUS_LABELS/_STATUS_ORDER in
# .../agent_based/mkp_updates.py -- these are the status identifiers the special
# agent classifies every package into, listed here (most actionable first) so a
# rule author can pick which ones end up in the service details.
_STATUS_CHOICES: tuple[tuple[str, str], ...] = (
    ("update_available", "Update available"),
    ("error", "Check failed"),
    ("no_source", "No update source"),
    ("no_releases", "No releases/tags found"),
    ("unknown", "Versions not comparable"),
    ("ahead", "Ahead of latest known release"),
    ("up_to_date", "Up to date"),
)
_DEFAULT_SHOWN_STATUSES = ("update_available",)


def _formspec_credentials() -> Dictionary:
    return Dictionary(
        title=Title("Git host credential"),
        elements={
            "host_pattern": DictElement(
                required=True,
                parameter_form=RegularExpression(
                    predefined_help_text=MatchingScope.FULL,
                    title=Title("Host name pattern"),
                    help_text=Help(
                        "Matched against the *entire* host name (e.g. 'github\\.com' "
                        "matches only that exact host, never "
                        "'github.com.attacker.example') so a credential can never leak "
                        "to an unrelated host. Use e.g. "
                        "'.*\\.internal\\.example\\.com' to match a whole subdomain."
                    ),
                    prefill=DefaultValue("github\\.com"),
                ),
            ),
            "token": DictElement(
                required=True,
                parameter_form=Password(
                    title=Title("Access token"),
                    help_text=Help(
                        "A personal access token with (at least) read access to "
                        "repository metadata/releases. Used both for the provider's "
                        "REST API and, if a repository has to be queried through git "
                        "directly, as HTTP Basic auth credential. Stored in Checkmk's "
                        "password store; the special agent only ever receives a "
                        "reference to it, never the token itself on its command line."
                    ),
                    migrate=migrate_to_password,
                ),
            ),
        },
    )


def _formspec() -> Dictionary:
    return Dictionary(
        title=Title("MKP Updates (Extension package update check)"),
        help_text=Help(
            "Checks all MKP extension packages installed on this Checkmk site for "
            "available updates, exactly like the mkp-update command line tool: "
            "package repositories (e.g. your organization's approved MKPs), each "
            "package's 'Download-URL' (GitHub/GitLab/Gitea REST API, or plain "
            "'git ls-remote' for any other git server, including an offline one) and, "
            "as a fallback, the Checkmk Exchange catalog. The sources file "
            "$OMD_ROOT/etc/mkp-update.sources is used too. Details: see the README.\n\n"
            "Assign this rule to a host representing *this* Checkmk site (e.g. "
            "'localhost'), not a remote host -- the agent inspects the packages of "
            "the site it runs in.\n\n"
            "Results are cached for 24 hours by default. "
            "The normal Check_MK service interval can remain unchanged. "
            "Set the result cache to zero to disable caching. "
            "Failed lookups are retried after five minutes."
        ),
        elements={
            "cache_minutes": DictElement(
                required=False,
                parameter_form=Integer(
                    title=Title("MKP result cache lifetime"),
                    help_text=Help(
                        "Cache update results to avoid repeated external "
                        "API requests. Default: 1440 minutes (24 hours). "
                        "Zero disables caching. Changes to installed MKPs "
                        "or agent settings invalidate the cache."
                    ),
                    unit_symbol="min",
                    prefill=DefaultValue(1440),
                ),
            ),
            "timeout": DictElement(
                required=False,
                parameter_form=Integer(
                    title=Title("Network timeout per request"),
                    help_text=Help(
                        "Maximum time to wait for a single HTTP request or git "
                        "operation before giving up on that package's version check."
                    ),
                    unit_symbol="s",
                    prefill=DefaultValue(10),
                ),
            ),
            "include_prereleases": DictElement(
                required=False,
                parameter_form=BooleanChoice(
                    title=Title("Consider pre-releases"),
                    help_text=Help(
                        "If enabled, tags/releases marked as pre-release (or "
                        "containing a semver pre-release suffix such as '-rc1' or "
                        "'-beta') are considered when determining the latest "
                        "version. Disabled by default, since most users only care "
                        "about stable releases."
                    ),
                    label=Label("Consider pre-releases as the latest version"),
                    prefill=DefaultValue(False),
                ),
            ),
            "verify_tls": DictElement(
                required=False,
                parameter_form=BooleanChoice(
                    title=Title("Verify TLS certificates"),
                    help_text=Help(
                        "Disable only for internal/offline git servers with a "
                        "self-signed certificate that you cannot add to the site's "
                        "trust store."
                    ),
                    label=Label("Verify TLS certificates"),
                    prefill=DefaultValue(True),
                ),
            ),
            "repositories": DictElement(
                required=False,
                parameter_form=List(
                    title=Title("Package repositories"),
                    help_text=Help(
                        "Directories (searched recursively, e.g. an NFS mount or a git "
                        "checkout) or http(s) directory listings holding .mkp files, "
                        "e.g. your organization's tested and approved packages. A package "
                        "found there is compared against the newest version in the "
                        "repositories, not against its Download-URL. Added to '@repo' "
                        "lines of the sources file."
                    ),
                    element_template=String(title=Title("Directory or URL")),
                    add_element_label=Label("Add repository"),
                    no_element_label=Label("No repositories configured"),
                ),
            ),
            "offline": DictElement(
                required=False,
                parameter_form=BooleanChoice(
                    title=Title("Offline"),
                    help_text=Help(
                        "Don't look anything up on the internet (Download-URLs, "
                        "Checkmk Exchange) - only package repositories and explicit "
                        "per-package sources of the sources file are used. Also "
                        "settable via '@offline' in the sources file."
                    ),
                    label=Label("Only use repositories and explicit sources"),
                    prefill=DefaultValue(False),
                ),
            ),
            "use_sources_file": DictElement(
                required=False,
                parameter_form=BooleanChoice(
                    title=Title("Use the mkp-update sources file"),
                    help_text=Help(
                        "Read $OMD_ROOT/etc/mkp-update.sources (repositories, "
                        "offline mode, per-package sources), so this service and the "
                        "mkp-update command line tool see the same updates."
                    ),
                    label=Label("Read $OMD_ROOT/etc/mkp-update.sources"),
                    prefill=DefaultValue(True),
                ),
            ),
            "use_exchange": DictElement(
                required=False,
                parameter_form=BooleanChoice(
                    title=Title("Also check Checkmk Exchange"),
                    help_text=Help(
                        "Fallback for packages whose Download-URL is missing or "
                        "didn't resolve a version: matches the package name "
                        "against the Checkmk Exchange catalog. One request for "
                        "the whole catalog, cached for 24 hours regardless of "
                        "check interval -- never one request per package, and "
                        "no package name is ever sent anywhere. Never overrides "
                        "a Download-URL result. See the README for details "
                        "(matching logic, name-collision handling)."
                    ),
                    label=Label("Check Checkmk Exchange as a fallback source"),
                    prefill=DefaultValue(True),
                ),
            ),
            "credentials": DictElement(
                required=False,
                parameter_form=List(
                    title=Title("Credentials for private or rate-limited git hosts"),
                    help_text=Help(
                        "Optional. Without credentials, GitHub's public API allows "
                        "only 60 requests per hour and IP address, which can be "
                        "exhausted quickly if many packages point at github.com. "
                        "Add a token here to raise that limit or to check private "
                        "repositories. The first matching entry (by host pattern) is "
                        "used for a given package."
                    ),
                    element_template=_formspec_credentials(),
                    add_element_label=Label("Add credential"),
                    no_element_label=Label("No credentials configured"),
                ),
            ),
            "show_sections": DictElement(
                required=False,
                parameter_form=MultipleChoice(
                    title=Title("Sections shown in the service details"),
                    help_text=Help(
                        "Which status groups to include in the service's "
                        "details, e.g. only 'Update available' to keep it short "
                        "on a site with many packages. Display only -- every "
                        "package is still checked, and the summary/thresholds/"
                        "state always reflect *all* packages regardless of this "
                        "setting."
                    ),
                    elements=[
                        MultipleChoiceElement(name=name, title=Title(title))
                        for name, title in _STATUS_CHOICES
                    ],
                    show_toggle_all=True,
                    prefill=DefaultValue(_DEFAULT_SHOWN_STATUSES),
                ),
            ),
        },
    )


rule_spec_mkp_updates = SpecialAgent(
    name="mkp_updates",
    title=Title("MKP Updates (Extension package update check)"),
    topic=Topic.CONFIGURATION_DEPLOYMENT,
    parameter_form=_formspec,
)
