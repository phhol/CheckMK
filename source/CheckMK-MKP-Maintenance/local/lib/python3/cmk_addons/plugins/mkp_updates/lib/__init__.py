# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Shared library of the mkp_maintenance extension package.

Used by the command-line tools mkp-cleanup and mkp-update (local/bin) and by the
"MKP Updates" special agent (libexec/agent_mkp_updates). Pure standard library, so the
tools need nothing beyond the site's own Python, and the unit tests need no Checkmk.
"""
