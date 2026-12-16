
import fcntl
import re

from cmk.gui.nonfree.pro.mkp_manager import (
    ModeMKPManagerUploadPackage,
    ModeMKPManagerPackages,
)
from cmk.gui.utils.urls import makeactionuri
from cmk.gui.utils.transaction_manager import transactions
from cmk.gui.utils.csrf_token import check_csrf_token

import os
import json
import time
import hashlib
from pathlib import Path
from html import escape

from cmk.ccc.exceptions import MKGeneralException
from cmk.gui.htmllib.header import make_header
from cmk.gui.breadcrumb import Breadcrumb
from cmk.gui.htmllib.html import html
from cmk.gui.logged_in import user
from cmk.gui.pages import Page
from cmk.server_side_programs.v1_unstable import Storage


# BA_MKP_PORTABILITY_V1

def ba_manager_site():
    import os

    site = os.environ.get("OMD_SITE", "")

    if not site:
        raise RuntimeError("OMD_SITE is not configured")

    return site


def ba_manager_settings():
    import json
    import re
    from pathlib import Path

    path = (
        Path.home()
        / "etc/ba_mkp_manager.json"
    )

    settings = {
        "enabled": True,
        "site": ba_manager_site(),
        "agent_host": "agent.updates",
    }

    if path.is_file():
        data = json.loads(path.read_text())

        if not isinstance(data, dict):
            raise ValueError(
                "Invalid MKP Manager configuration"
            )

        settings.update(data)

    if not isinstance(settings["enabled"], bool):
        raise ValueError(
            "Invalid manager enabled setting"
        )

    if settings["site"] != ba_manager_site():
        settings["enabled"] = False

    host = settings["agent_host"]

    if not isinstance(host, str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]+", host
    ):
        raise ValueError(
            "Invalid MKP Updates agent hostname"
        )

    return settings


def ba_manager_enabled():
    return ba_manager_settings()["enabled"]


def ba_manager_agent_host():
    return ba_manager_settings()["agent_host"]


def ba_manager_title():
    return (
        "Extension management - "
        + ba_manager_site().capitalize()
    )





def read_cache():
    raw = Storage(
        "mkp_updates", ba_manager_agent_host()
    ).read("result-v1", "")

    if not raw:
        return {}

    data = json.loads(raw)

    if not isinstance(data.get("payload"), dict):
        raise ValueError("Invalid cache payload")

    return data




def cache_is_fresh(cache):
    try:
        age = time.time() - float(cache["created"])
        ttl = float(cache["ttl"])
        return 0 <= age < ttl
    except (KeyError, TypeError, ValueError, OverflowError):
        return False


def safe_link(url, label):
    from urllib.parse import urlsplit

    url = str(url or "")

    try:
        u = urlsplit(url)

        if (
            u.scheme in ("http", "https")
            and u.hostname
            and not u.username
            and not u.password
            and not u.query
            and not u.fragment
            and not any(ord(c) < 32 for c in url)
        ):
            return (
                '<a style="text-decoration:underline" href="'
                + escape(url, quote=True)
                + '" target="_blank" rel="noopener noreferrer">'
                + escape(label)
                + '</a>'
            )
    except ValueError:
        pass

    return escape(label)


def provider_cell(p):
    from urllib.parse import urlsplit
    from cmk_addons.plugins.mkp_updates.lib.sources import load_sources_file
    provider = str(p.get("provider") or "")
    cfg = load_sources_file(str(Path.home() / "etc/mkp-update.sources"))
    explicit = cfg.packages.get(p.get("name"))
    if explicit == "-":
        return "Frozen"
    url = str(p.get("release_url") or "")
    if provider == "github" and urlsplit(url).hostname == "raw.githubusercontent.com":
        parts = urlsplit(url).path.split("/")
        url = "https://github.com/" + "/".join(parts[1:3])
    if provider == "exchange":
        url = url or "https://exchange.checkmk.com/"
    if explicit and provider and provider != "exchange":
        url = re.sub(r"^(github|gitlab|gitea|git|url):", "", explicit)
    return safe_link(url, provider.title()) if provider else "-"


def live_inventory():
    import subprocess

    result = subprocess.run(
        [str(Path.home() / "bin/mkp"), "list", "--json"],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )

    return json.loads(result.stdout)


def merge_active(packages, data):
    cached = {
        (str(p["name"]), str(p["installed_version"])): p
        for p in packages
    }

    result = []

    for m in data["installed"]:
        name = str(m["name"])
        version = str(m["version"])

        p = dict(cached.get((name, version), {}))

        p.update({
            "name": name,
            "installed_version": version,
            "_metadata": m,
        })

        p.setdefault("status", "not_checked")
        p.setdefault("download_url", m.get("download_url"))

        result.append(p)

    return result


def status_text(value, color):
    return (
        '<span style="color:' + color
        + ';font-weight:600">'
        + escape(str(value)) + '</span>'
    )


def build_table(headers, rows):
    return (
        '<table class="data" style="width:100%;'
        'border-collapse:collapse">'
        '<thead><tr>'
        + "".join(
            '<th style="text-align:left;padding:8px">'
            + escape(h) + '</th>'
            for h in headers
        )
        + '</tr></thead><tbody>'
        + "".join(
            '<tr>'
            + "".join(
                '<td style="padding:8px;vertical-align:top;'
                'border-bottom:1px solid #68707844">'
                + cell + '</td>'
                for cell in row
            )
            + '</tr>'
            for row in rows
        )
        + '</tbody></table>'
    )



def native_package_actions(ctx, name, version, state, inventory):
    from cmk.gui.nonfree.pro import mkp_manager as native

    package_id = native.packaging.PackageID.model_validate({
        "name": name,
        "version": version,
    })

    identity = package_id.model_dump_json()

    installed = {
        (str(m["name"]), str(m["version"]))
        for m in inventory["installed"]
    }

    inactive = {
        (str(m["name"]), str(m["version"]))
        for m in inventory["inactive"]
    }

    stored = {
        (str(m["name"]), str(m["version"]))
        for m in inventory["stored"]["local"]
    }

    key = (name, version)
    disabled = stored - installed - inactive

    if state == "active" and key not in installed:
        return "-"

    if state == "inactive" and key not in inactive:
        return "-"

    if state in ("disabled", "duplicate") and key not in disabled:
        return "-"

    def link(url, label, color="inherit"):
        return (
            '<a style="text-decoration:underline;'
            'white-space:nowrap;color:' + color + '" href="'
            + escape(str(url), quote=True) + '">'
            + escape(label) + '</a>'
        )

    def action_url(action):
        return makeactionuri(
            ctx.request,
            transactions,
            [
                (action, identity),
            ],
            filename="ba_mkp_manager.py",
            delvars=["review", "_ba_prepare",
                     "_install", "_disable", "_remove"],
        )

    def confirm(action, title, message, button):
        return native.make_confirm_delete_link(
            url=action_url(action),
            title=title,
            message=message,
            confirm_button=button,
            cancel_button="Cancel",
            post_confirm_waiting_text=title,
        )

    actions = []

    if state == "active":
        details = native.makeuri_contextless(
            ctx.request,
            [
                ("mode", "mkps_edit"),
                ("package", identity),
            ],
            filename="wato.py",
        )

        actions.append(link(details, "Details"))

    if state in ("active", "inactive"):
        url = confirm(
            "_disable",
            "Disable extension package " + name,
            "Version: " + version
            + ". Verify distributed site usage before disabling.",
            "Disable",
        )

        actions.append(link(url, "Disable", "#e5a832"))

    if key in stored:
        download = native.makeuri(
            ctx.request,
            [("package", identity)],
            filename="download_mkp.py",
            delvars=["view", "review", "_ba_prepare"],
        )

        actions.append(link(download, "Download"))

    if state in ("disabled", "duplicate"):
        other_enabled = any(
            n == name for n, v in installed | inactive
        )

        if not other_enabled:
            url = confirm(
                "_install",
                "Enable extension package " + name,
                "Version: " + version,
                "Enable",
            )

            actions.append(link(url, "Enable", "#69b978"))

        url = confirm(
            "_remove",
            "Remove extension package " + name,
            "Version: " + version
            + ". Download a backup and verify distributed site usage first.",
            "Remove",
        )

        actions.append(link(url, "Remove", "#ef5350"))

    return (
        '<span style="white-space:nowrap">'
        + ' &nbsp;|&nbsp; '.join(actions)
        + '</span>'
    ) if actions else "-"


def render_table(packages, ctx=None, inventory=None):
    priority = {
        "update_available": 0,
        "error": 1,
        "no_source": 2,
        "not_checked": 3,
        "up_to_date": 4,
    }

    colors = {
        "update_available": "#e5a832",
        "up_to_date": "#69b978",
        "no_source": "#a0a8af",
        "error": "#ef5350",
    }

    headers = [
        "Name", "Status", "Installed", "Available",
        "Provider", "Actions", "Author",
        "Req. Version", "Until Version", "Contents",
    ]

    rows = []

    for p in sorted(
        packages,
        key=lambda p: (
            priority.get(p.get("status"), 5),
            p.get("name", ""),
        )
    ):
        name = p["name"]
        status = p.get("status", "unknown")
        latest = p.get("latest_version") or "-"
        installed = p.get("installed_version") or "-"

        actions = "-"

        if ctx is not None and inventory is not None:
            actions = native_package_actions(
                ctx, name, str(installed),
                "active", inventory
            )

        if (
            ctx is not None
            and status == "update_available"
        ):
            from urllib.parse import quote

            update_link = (
                '<a style="color:#e5a832;'
                'font-weight:600;text-decoration:underline" '
                'href="ba_mkp_manager.py?review='
                + quote(str(name), safe="")
                + '">Update</a>'
            )

            actions = (
                update_link
                if actions == "-"
                else update_link + " &nbsp;|&nbsp; " + actions
            )

        meta = metadata_cells(p.get("_metadata", {}))

        rows.append([
            escape(name),
            status_text(
                status.replace("_", " ").title(),
                colors.get(status, "#a0a8af")
            ),
            escape(str(installed)),
            escape(str(latest)),
            provider_cell(p),
            actions,
            meta[1],
            meta[2],
            meta[3],
            meta[4],
        ])

    return build_table(headers, rows)



# BA_MKP_SELF_UPDATE_PROTECTION_V10

BA_PROTECTED_UPDATE_PACKAGES = frozenset({
    "mkp_maintenance",
    "ba_mkp_manager",
})


def ba_protected_update_package(name):

    return name in BA_PROTECTED_UPDATE_PACKAGES


def update_selection(review):

    if ba_protected_update_package(review):
        raise MKGeneralException(
            "Infrastructure package: use native MKP management"
        )

    cache = read_cache()

    if not cache_is_fresh(cache):
        raise MKGeneralException("Update cache expired")

    inventory = live_inventory()

    rows = [
        p for p in merge_active(
            cache["payload"]["packages"],
            inventory
        )
        if p.get("status") == "update_available"
        and not ba_protected_update_package(p["name"])
        and (review == "*" or p["name"] == review)
    ]

    if not rows:
        raise MKGeneralException(
            "No matching eligible updates"
        )

    return sorted(rows, key=lambda p: p["name"])


def selection_digest(rows):
    return hashlib.sha256(json.dumps([
        [p.get(k) for k in ("name", "installed_version", "latest_version", "provider", "release_url", "author")]
        for p in rows], sort_keys=True).encode()).hexdigest()


def render_update_section(packages):
    updates = sorted((p for p in packages if p.get("status") == "update_available"), key=lambda p: p["name"])
    if not updates:
        return
    html.h3(f"Available updates ({len(updates)})")
    eligible = [
        p for p in updates
        if not ba_protected_update_package(p["name"])
    ]

    if eligible:
        html.write_html('<p><a class="button" href="ba_mkp_manager.py?review=%2A">Update all</a></p>')

    if len(eligible) != len(updates):
        html.write_html(
            '<p>Infrastructure updates require '
            'native MKP management.</p>'
        )
    rows = []
    from urllib.parse import quote
    for p in updates:

        protected = ba_protected_update_package(p["name"])

        action = (
            "Native MKP management required"
            if protected else
            '<a href="ba_mkp_manager.py?review='
            + quote(p["name"], safe="")
            + '">Update</a>'
        )

        rows.append([
            escape(p["name"]),
            status_text("Update available", "#e5a832"),
            escape(str(p["installed_version"])),
            escape(str(p["latest_version"])),
            provider_cell(p),
            action
        ])
    html.write_html(build_table(["Name", "Status", "Installed", "Available", "Provider", "Update"], rows))



# BA_MKP_REPOSITORY_FINGERPRINT_V8

def _ba_repository_config_hash(root):

    path = root / "etc/mkp-update.github-repos.json"

    if path.is_symlink():
        raise RuntimeError(
            "Invalid GitHub repository configuration"
        )

    if not path.exists():
        return "missing"

    if not path.is_file():
        raise RuntimeError(
            "Invalid GitHub repository configuration"
        )

    return "sha256:" + hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def update_sources_digest():
    root = Path.home()
    paths = [
        root / "etc/mkp-update.sources",
        root / "local/lib/python3/cmk_addons/plugins/mkp_updates/lib/sources.py",
        root / "local/bin/mkp-update",
    ]
    digest = hashlib.sha256()
    for path in paths:
        digest.update(str(path).encode())
        digest.update(path.read_bytes())

    digest.update(
        b"BA-MKP-github-repositories-v8:"
    )
    digest.update(
        _ba_repository_config_hash(root).encode()
    )

    return digest.hexdigest()


def prepare_update(ctx, review, fingerprint):
    import subprocess
    import tempfile
    from cmk_addons.plugins.mkp_updates.lib.mkpfile import verify_download, read_manifest
    from cmk_addons.plugins.mkp_updates.lib.packages import get_current_cmk_version
    check_csrf_token()
    if not transactions.check_transaction():
        raise MKGeneralException("Invalid transaction")
    with (Path.home() / "tmp/ba-mkp-update.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rows = update_selection(review)
        if selection_digest(rows) != fingerprint:
            raise MKGeneralException("Selection changed; review again")
        backup = Path(tempfile.mkdtemp(prefix="dynamic-update-", dir=ensure_backup_root()))
        plan = []
        sources_digest = update_sources_digest()
        current = get_current_cmk_version()
        for p in rows:
            name, old, target = (str(p[k]) for k in ("name", "installed_version", "latest_version"))
            if not all(re.fullmatch(r"[A-Za-z0-9_.+-]+", x) and x not in (".", "..") for x in (name, old, target)):
                raise MKGeneralException("Invalid package identity")
            original = Path.home() / "var/check_mk/packages_local" / f"{name}-{old}.mkp"
            saved = backup / original.name
            saved.write_bytes(original.read_bytes())
            author = str(read_manifest(str(saved)).get("author") or "")
            if not author or author != p.get("author"):
                raise MKGeneralException("Original author mismatch")
            pattern = re.escape(name)
            cmd = [str(Path.home() / "local/bin/mkp-update"), "--no-color"]
            resolved = json.loads(subprocess.run(cmd + ["--json", pattern], capture_output=True, text=True, check=True, timeout=180).stdout)
            matches = [r for r in resolved if r["name"] == name]
            if len(matches) != 1:
                raise MKGeneralException("Resolver selection mismatch")
            r = matches[0]
            if (
                r["installed"],
                r["available"],
                r["provider"],
                r["status"],
            ) != (
                old,
                target,
                p["provider"],
                "update_available",
            ):
                # BA_MKP_REVIEW_MESSAGE_V22

                if (
                    r["installed"] == old
                    and r["provider"] == p["provider"]
                    and r["status"] == "update_available"
                    and r["available"] != target
                ):
                    raise MKGeneralException(
                        name + ": Update review required. "
                        + "\\n\\nInstalled version: " + old
                        + "\\nCached update: " + target
                        + "\\nCurrently available: "
                        + str(r["available"])
                        + "\\n\\nAvailable updates are checked "
                        "every 24 hours. The available release "
                        "has changed since the last monitoring check. "
                        "For security reasons, only previously "
                        "reviewed versions may be installed."
                        + "\\n\\nPlease wait for the next scheduled "
                        "update check or ask a Checkmk administrator "
                        "to refresh the update cache."
                        + "\\n\\nNo packages have been modified."
                    )

                raise MKGeneralException(
                    name + ": Resolver package state or source changed. "
                    "Please review the package inventory and wait "
                    "for the next scheduled update check. "
                    "Updates are checked every 24 hours. "
                    "No packages have been modified."
                )

            reviewed_url = p.get("release_url")

            resolved_urls = {
                url for url in (
                    r.get("release_page"),
                    r.get("download_url"),
                ) if url
            }

            if (
                not reviewed_url
                or reviewed_url not in resolved_urls
            ):
                raise MKGeneralException(
                    name + ": Resolver source changed."
                    " Review again after the monitoring cache refresh."
                )
            dest = backup / (name + "-download")
            dest.mkdir()
            import runpy
            from types import SimpleNamespace
            from urllib.parse import urlsplit

            cli = runpy.run_path(cmd[0])
            url = r.get("download_url") or ""
            parsed = urlsplit(url)

            if (parsed.scheme != "https" or not parsed.hostname
                    or parsed.username or parsed.password):
                raise MKGeneralException("Unsafe download URL")

            parser = cli["build_parser"]()
            args = parser.parse_args([])
            credentials = cli["build_credentials"](parser, args.credential)
            item = SimpleNamespace(
                result=SimpleNamespace(provider=r["provider"])
            )
            auth = cli["download_auth"](item, url, credentials)

            artifact = dest / f"{name}-{target}.mkp"
            http = cli["Http"](timeout=30, verify_tls=True)
            http.download(url, str(artifact), auth=auth)
            if verify_download(str(artifact), name, old, current, expected_author=author) != target:
                raise MKGeneralException("Target version mismatch")
            plan.append(dict(name=name, old=old, target=target, original=str(saved), artifact=str(artifact), old_digest=hashlib.sha256(saved.read_bytes()).hexdigest(), digest=hashlib.sha256(artifact.read_bytes()).hexdigest()))
        (backup / "plan.json").write_text(json.dumps(plan))
        if update_sources_digest() != sources_digest:
            raise MKGeneralException("Sources changed during preparation")
        (backup / "selection.json").write_text(json.dumps({
            "review": review,
            "fingerprint": fingerprint,
            "created": time.time(),
            "sources_digest": sources_digest,
            "user": str(user.id),
        }))
        return backup, plan


def execute_dynamic_update(ctx, token):
    from cmk.gui.nonfree.pro import mkp_manager as native
    from cmk_addons.plugins.mkp_updates.lib.mkpfile import verify_download, read_manifest
    from cmk_addons.plugins.mkp_updates.lib.packages import get_current_cmk_version
    check_csrf_token()
    if not transactions.check_transaction():
        raise MKGeneralException("Invalid transaction")
    if not re.fullmatch(r"dynamic-update-[A-Za-z0-9_]+", token):
        raise MKGeneralException("Invalid review token")
    backup = Path.home() / "mkp-backups" / token
    with (Path.home() / "tmp/ba-mkp-update.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = json.loads((backup / "plan.json").read_text())
        selection = json.loads((backup / "selection.json").read_text())
        age = time.time() - float(selection["created"])
        if not 0 <= age <= 900:
            raise MKGeneralException("Update review expired")
        if selection["user"] != str(user.id):
            raise MKGeneralException("Review belongs to another user")
        if selection["sources_digest"] != update_sources_digest():
            raise MKGeneralException("Sources changed; review again")
        if selection_digest(update_selection(selection["review"])) != selection["fingerprint"]:
            raise MKGeneralException("Selection changed; review again")
        def validate(p):
            inv = live_inventory()
            enabled = [str(m["version"]) for m in inv["installed"] + inv["inactive"] if str(m["name"]) == p["name"]]
            if enabled != [p["old"]]:
                raise MKGeneralException("Installed version changed")
            original = Path.home() / "var/check_mk/packages_local" / f'{p["name"]}-{p["old"]}.mkp'
            for path, digest in ((original, p["old_digest"]), (Path(p["original"]), p["old_digest"]), (Path(p["artifact"]), p["digest"])):
                if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise MKGeneralException("Checksum mismatch")
            if verify_download(p["artifact"], p["name"], p["old"], get_current_cmk_version(), expected_author=read_manifest(str(original))["author"]) != p["target"]:
                raise MKGeneralException("Target changed")
            if any(str(m["name"]) == p["name"] and str(m["version"]) == p["target"] for m in inv["stored"]["local"]):
                raise MKGeneralException("Target already stored")
        for p in plan:
            validate(p)
        results = []
        # Reject protected packages before any native upload.
        if any(
            ba_protected_update_package(item["name"])
            for item in plan
        ):
            raise MKGeneralException(
                "Infrastructure package: use native MKP management"
            )

        for p in plan:
            try:
                validate(p)
                manifest = ModeMKPManagerUploadPackage()._upload_mkp(Path(p["artifact"]).read_bytes(), use_git=ctx.config.wato_use_git, debug=ctx.config.debug)
                if (str(manifest.name), str(manifest.version)) != (p["name"], p["target"]):
                    raise MKGeneralException("Unexpected uploaded manifest")
                with ctx.request.stashed_vars():
                    for var in ("_install", "_disable", "_remove", "_release", "_ba_apply", "_transid"):
                        ctx.request.del_var(var)
                    ctx.request.set_var("_install", manifest.id.model_dump_json())
                    transid = transactions.fresh_transid()
                    transactions.store_new()
                    ctx.request.set_var("_transid", transid)
                    native.ModeMKPManagerPackages().action(ctx.config)
                if not any(str(m["name"]) == p["name"] and str(m["version"]) == p["target"] for m in live_inventory()["installed"]):
                    raise MKGeneralException("Native installation not verified")
                results.append(p["name"] + ": installed")
            except Exception as exc:
                results.append(p["name"] + ": FAILED (" + type(exc).__name__ + ")")
                for remaining in plan[len(results):]:
                    results.append(
                        remaining["name"] + ": Not processed"
                    )
                break
        return backup, results


def cleanup_inventory(data):
    def key(p):
        return str(p["name"]), str(p["version"])

    installed = {
        key(p) for p in data["installed"]
    }

    inactive = {
        key(p) for p in data["inactive"]
    }

    stored = {
        key(p) for p in data["stored"]["local"]
    }

    if installed & inactive:
        raise ValueError("Conflicting package states")

    active_versions = {}

    for name, version in sorted(installed):
        active_versions.setdefault(name, []).append(version)

    def rows(keys):
        return [
            (
                name,
                version,
                ", ".join(active_versions.get(name, [])) or "-"
            )
            for name, version in sorted(keys)
        ]

    return rows(inactive), rows(stored - installed - inactive)


def render_cleanup_table(rows, state):
    if not rows:
        return "<p>No packages.</p>"

    headers = [
        "Package", "Version", "Active version",
        "Status", "Action"
    ]

    result = [
        '<table class="data" style="width:100%;'
        'border-collapse:collapse">',
        "<thead><tr>",
    ]

    for header in headers:
        result.append(
            '<th style="text-align:left;padding:12px 14px">'
            + escape(header) + "</th>"
        )

    result.append("</tr></thead><tbody>")

    for name, version, active in rows:
        action = (
            "Review distributed sites"
            if state == "Enabled inactive"
            else "Stored for rollback"
        )

        result.append("<tr>")

        for value in (name, version, active, state, action):
            result.append(
                '<td style="padding:10px 14px;'
                'border-bottom:1px solid #68707844">'
                + escape(str(value)) + "</td>"
            )

        result.append("</tr>")

    result.append("</tbody></table>")
    return "".join(result)


def render_cleanup():
    import subprocess

    try:
        result = subprocess.run(
            [str(Path.home() / "bin/mkp"), "list", "--json"],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )

        inactive, disabled = cleanup_inventory(
            json.loads(result.stdout)
        )

    except Exception:
        html.h3("Package cleanup")
        html.p("Local package inventory unavailable.")
        return

    html.h3(
        f"Enabled inactive packages ({len(inactive)})"
    )

    html.write_html(
        render_cleanup_table(inactive, "Enabled inactive")
    )

    html.h3(
        f"Disabled packages ({len(disabled)})"
    )

    html.write_html(
        render_cleanup_table(disabled, "Disabled")
    )

    html.p(
        "Local inventory only. Remote site usage must "
        "be verified before disabling or removing packages."
    )

    html.write_html(
        '<p><a class="button" href="wato.py?mode=mkps">'
        'Manage extension packages</a></p>'
    )



def package_metadata(data):
    result = {}
    for group in (
        data["stored"]["local"],
        data["inactive"],
        data["installed"],
    ):
        for p in group:
            key = (str(p["name"]), str(p["version"]))
            result[key] = p
    return result


def metadata_inventory():
    import subprocess
    result = subprocess.run(
        [str(Path.home() / "bin/mkp"), "list", "--json"],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return package_metadata(json.loads(result.stdout))


def metadata_cells(p):
    from urllib.parse import urlsplit

    files = p.get("files") or {}
    count = sum(len(v) for v in files.values())

    contents = []
    for group, paths in sorted(files.items()):
        contents.append(
            escape(str(group)) + ": "
            + escape(str(len(paths)))
        )

    details = (
        "<details><summary>"
        + str(count) + " files</summary>"
        + "<br>".join(contents)
        + "</details>"
    )

    url = str(p.get("download_url") or "")
    repository = "-"

    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme in ("http", "https")
            and parsed.hostname
            and not parsed.username
            and not parsed.password
        ):
            repository = (
                '<a href="' + escape(url, quote=True)
                + '" target="_blank" rel="noopener noreferrer">'
                + "Repository</a>"
            )
    except ValueError:
        pass

    return [
        escape(str(p.get("title") or "-")),
        escape(str(p.get("author") or "-")),
        escape(str(p.get("version_min_required") or "-")),
        escape(str(p.get("version_usable_until") or "-")),
        details,
        repository,
    ]


METADATA_HEADERS = [
    "Title", "Author", "Req. Version",
    "Until Version", "Contents", "Repository"
]


def render_metadata_table(rows, state, metadata):
    if not rows:
        return "<p>No packages.</p>"

    headers = [
        "Package", "Version", "Active version", "Status"
    ] + METADATA_HEADERS + ["Action"]

    out = [
        '<table class="data" style="width:100%">',
        "<thead><tr>",
    ]

    for h in headers:
        out.append("<th>" + escape(h) + "</th>")

    out.append("</tr></thead><tbody>")

    for name, version, active in rows:
        p = metadata.get((name, version), {})
        action = (
            "Review distributed sites"
            if state == "Enabled inactive"
            else ("Stored for rollback" if state == "Disabled" else "-")
        )

        cells = [
            escape(name),
            escape(version),
            escape(active),
            escape(state),
        ] + metadata_cells(p) + [escape(action)]

        out.append(
            "<tr>"
            + "".join(
                '<td style="padding:8px 10px">'
                + c + "</td>" for c in cells
            )
            + "</tr>"
        )

    out.append("</tbody></table>")
    return "".join(out)


FILTERS = (
    ("installed", "Installed", "#a0a8af"),
    ("up_to_date", "Up to date", "#69b978"),
    ("update_available", "Updates available", "#e5a832"),
    ("no_source", "No source", "#a0a8af"),
    ("inactive", "Inactive", "#e5a832"),
    ("disabled", "Disabled", "#ef5350"),
    ("duplicates", "Disabled duplicates", "#ef5350"),
)


def select_packages(packages, view):
    if view == "installed":
        return packages

    return [
        p for p in packages
        if p.get("status") == view
    ]


def select_cleanup(data, view):
    inactive, disabled = cleanup_inventory(data)

    if view == "inactive":
        return inactive

    if view == "disabled":
        return disabled

    if view == "duplicates":
        return [
            r for r in disabled
            if r[2] != "-"
        ]

    return []


def render_filter_cards(packages, data, selected):
    output = [
        '<style>'
        '.ba-mkp-filter:hover{'
        'background:rgba(100,150,210,.18)!important;'
        'border-color:#8ebcf0!important}'
        '.ba-mkp-filter:focus-visible{'
        'outline:2px solid #8ebcf0;outline-offset:2px}'
        '</style>'
        '<div style="display:grid;'
        'grid-template-columns:repeat(auto-fit,minmax(145px,1fr));'
        'gap:12px;margin:16px 0 22px">'
    ]

    for key, label, color in FILTERS:

        if key in ("inactive", "disabled", "duplicates"):
            count = len(select_cleanup(data, key))
        else:
            count = len(select_packages(packages, key))

        active = key == selected
        border = "#8ebcf0" if active else "#68707866"
        bg = "rgba(100,150,210,.13)" if active else "transparent"
        current = ' aria-current="page"' if active else ""

        output.append(
            '<a class="ba-mkp-filter" href="ba_mkp_manager.py?view=' + key + '"'
            + current
            + ' style="display:block;'
            'cursor:pointer;text-decoration:none;color:inherit;'
            'padding:16px;min-width:0;'
            'border-radius:6px;'
            'border:1px solid ' + border + ';'
            'background:' + bg + '">'
            '<div style="font-size:13px;'
            'display:flex;justify-content:space-between;gap:8px">'
            '<span style="text-decoration:underline">'
            + escape(label) + '</span>'
            '<span aria-hidden="true">&#8250;</span></div>'
            '<div style="font-size:32px;'
            'font-weight:bold;color:' + color + '">'
            + str(count) + '</div></a>'
        )

    output.append("</div>")
    return "".join(output)


def render_cleanup_view(data, view, ctx=None):
    packages = select_cleanup(data, view)

    titles = {
        "inactive": "Enabled inactive packages",
        "disabled": "Disabled packages",
        "duplicates": "Disabled duplicate packages",
    }

    html.h3(f"{titles[view]} ({len(packages)})")

    if not packages:
        html.p("No packages.")
        return

    rows = []

    for name, version, active in packages:

        if view == "inactive":
            status = "Enabled inactive"
            color = "#e5a832"
            note = "Verify distributed sites"

        elif active != "-":
            status = "Disabled duplicate"
            color = "#ef5350"
            note = "Rollback candidate"

        else:
            status = "Disabled"
            color = "#a0a8af"
            note = "Review before removal"

        state = (
            "inactive" if view == "inactive"
            else "duplicate" if active != "-"
            else "disabled"
        )

        actions = (
            native_package_actions(
                ctx, name, version, state, data
            )
            if ctx is not None else "-"
        )

        rows.append([
            actions,
            "<strong>" + escape(name) + "</strong>",
            status_text(version, color),
            status_text(active, "#69b978")
                if active != "-" else "-",
            status_text(status, color),
            escape(note),
        ])

    html.write_html(build_table(
        [
            "Actions",
            "Package",
            "Stored version",
            "Active version",
            "Status",
            "Recommendation",
        ],
        rows
    ))

    html.p(
        "Local inventory only. Verify remote site usage "
        "before removing packages."
    )

    html.write_html(
        '<p><a class="button" href="wato.py?mode=mkps">'
        'Manage extension packages</a></p>'
    )



def execute_native_action(ctx):
    from cmk.gui.nonfree.pro import mkp_manager as native

    actions = [
        action for action in ("_install", "_disable", "_remove")
        if ctx.request.var(action)
    ]

    if not actions:
        return None

    if len(actions) != 1:
        raise MKGeneralException("Multiple native actions rejected")

    user.need_permission("wato.manage_mkps")
    user.need_permission("wato.add_or_modify_executables")
    check_csrf_token()

    if ctx.request.var("_release"):
        raise MKGeneralException("Release not supported")

    action = actions[0]

    package_id = ctx.request.get_model_mandatory(
        native.packaging.PackageID, action
    )

    name = str(package_id.name)
    version = str(package_id.version)

    lock_path = Path.home() / "tmp/ba-mkp-update.lock"

    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        before = live_inventory()

        def states(data):
            active = {
                (str(m["name"]), str(m["version"]))
                for m in data["installed"]
            }
            inactive = {
                (str(m["name"]), str(m["version"]))
                for m in data["inactive"]
            }
            stored = {
                (str(m["name"]), str(m["version"]))
                for m in data["stored"]["local"]
            }
            return active, inactive, stored

        active, inactive, stored = states(before)
        key = (name, version)
        enabled = active | inactive

        if action == "_remove":
            if key not in stored or key in enabled:
                raise MKGeneralException(
                    "Only disabled local packages can be removed"
                )

        elif action == "_disable":
            if key not in enabled:
                raise MKGeneralException("Package is not enabled")

        elif action == "_install":
            if key not in stored or key in enabled:
                raise MKGeneralException(
                    "Package is not a disabled local package"
                )

            other = {
                v for n, v in enabled if n == name
            }

            if other:
                raise MKGeneralException("Use reviewed Update action")


        manager = native.ModeMKPManagerPackages()

        # Native Checkmk handler owns the transaction check,
        # package operations, audit, bakery and migrations.
        manager.action(ctx.config)

        after = live_inventory()
        new_active, new_inactive, new_stored = states(after)
        new_enabled = new_active | new_inactive

        if action == "_install":
            success = key in new_active
        elif action == "_disable":
            success = key not in new_enabled
        else:
            success = key not in new_stored

        if not success:
            raise MKGeneralException(
                "Native operation not verified. Inspect package state."
            )

        return (
            action.lstrip("_").capitalize()
            + " successful: " + name + " " + version
        )



def disabled_local_packages(inventory):
    enabled = {
        (str(m["name"]), str(m["version"]))
        for m in inventory["installed"] + inventory["inactive"]
    }

    stored = {
        (str(m["name"]), str(m["version"]))
        for m in inventory["stored"]["local"]
    }

    return sorted(stored - enabled)


def bulk_remove_snapshot(inventory):
    import re

    result = []

    for name, version in disabled_local_packages(inventory):
        filename = f"{name}-{version}.mkp"

        if not re.fullmatch(r"[A-Za-z0-9_.+~-]+", filename):
            raise MKGeneralException("Invalid package filename")

        path = (
            Path.home() / "var/check_mk/packages_local"
            / filename
        )

        if not path.is_file() or path.is_symlink():
            raise MKGeneralException(
                "Original package unavailable: " + filename
            )

        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        result.append((name, version, digest))

    return result


def bulk_remove_fingerprint(snapshot):
    return hashlib.sha256(
        json.dumps(snapshot, separators=(",", ":")).encode()
    ).hexdigest()


def render_bulk_remove_review(ctx, inventory):
    snapshot = bulk_remove_snapshot(inventory)

    html.h3(f"Remove all disabled ({len(snapshot)})")

    if not snapshot:
        html.p("No disabled local packages.")
        return

    html.p(
        "Only disabled local packages are included. "
        "Enabled packages are excluded."
    )

    rows = [
        [escape(name), escape(version), "Disabled"]
        for name, version, digest in snapshot
    ]

    html.write_html(build_table(
        ["Name", "Version", "Status"], rows
    ))

    url = makeactionuri(
        ctx.request,
        transactions,
        [("_ba_backup_remove", bulk_remove_fingerprint(snapshot))],
        filename="ba_mkp_manager.py",
        delvars=["bulk_remove", "_install", "_disable", "_remove"],
    )

    html.write_html(
        '<p><a class="button" href="'
        + escape(url, quote=True)
        + '">Confirm backup and remove all disabled</a></p>'
    )


def prepare_bulk_remove(ctx, fingerprint):
    import tempfile

    check_csrf_token()

    if not transactions.check_transaction():
        raise MKGeneralException("Invalid transaction")

    lock_path = Path.home() / "tmp/ba-mkp-update.lock"

    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        snapshot = bulk_remove_snapshot(live_inventory())

        if not snapshot:
            raise MKGeneralException("No disabled packages")

        if bulk_remove_fingerprint(snapshot) != fingerprint:
            raise MKGeneralException(
                "Package inventory changed. Review again."
            )

        backup = Path(tempfile.mkdtemp(
            prefix="bulk-remove-",
            dir=ensure_backup_root(),
        ))

        for name, version, digest in snapshot:
            filename = f"{name}-{version}.mkp"

            source = (
                Path.home() / "var/check_mk/packages_local"
                / filename
            )

            content = source.read_bytes()

            if hashlib.sha256(content).hexdigest() != digest:
                raise MKGeneralException("Source checksum changed")

            target = backup / filename
            target.write_bytes(content)
            target.chmod(0o600)

            if hashlib.sha256(
                target.read_bytes()
            ).hexdigest() != digest:
                raise MKGeneralException("Backup verification failed")

        if bulk_remove_snapshot(live_inventory()) != snapshot:
            raise MKGeneralException("Inventory changed during backup")

        (backup / "manifest.json").write_text(
            json.dumps(snapshot, indent=2)
        )

        return backup, snapshot



def execute_bulk_remove(ctx, backup, snapshot):
    from cmk.gui.nonfree.pro import mkp_manager as native

    results = []

    for name, version, digest in snapshot:
        filename = f"{name}-{version}.mkp"

        try:
            saved = backup / filename

            if hashlib.sha256(
                saved.read_bytes()
            ).hexdigest() != digest:
                raise MKGeneralException("Backup checksum mismatch")

            live = bulk_remove_snapshot(live_inventory())

            if (name, version, digest) not in live:
                raise MKGeneralException(
                    "Package state or checksum changed"
                )

            package_id = native.packaging.PackageID.model_validate({
                "name": name,
                "version": version,
            })

            with ctx.request.stashed_vars():
                for var in (
                    "_install", "_disable", "_remove",
                    "_release", "_ba_prepare",
                    "_ba_backup_remove", "_transid",
                ):
                    ctx.request.del_var(var)

                ctx.request.set_var(
                    "_remove",
                    package_id.model_dump_json()
                )

                transid = transactions.fresh_transid()
                transactions.store_new()

                ctx.request.set_var("_transid", transid)

                result = execute_native_action(ctx)

                if not result:
                    raise MKGeneralException(
                        "Native action returned no result"
                    )

            results.append((name, version, "Removed"))

        except Exception as exc:
            results.append((
                name, version,
                "FAILED: " + type(exc).__name__
            ))
            break

    return results


def render_bulk_remove_result(backup, snapshot, results):
    html.h3("Bulk removal results")
    html.p("Verified backup: " + str(backup))

    completed = {
        (name, version): status
        for name, version, status in results
    }

    rows = []

    for name, version, digest in snapshot:
        status = completed.get(
            (name, version), "Not processed"
        )

        color = (
            "#69b978" if status == "Removed"
            else "#ef5350" if status.startswith("FAILED")
            else "#e5a832"
        )

        rows.append([
            escape(name),
            escape(version),
            status_text(escape(status), color),
        ])

    html.write_html(build_table(
        ["Package", "Version", "Result"], rows
    ))

    removed = sum(
        status == "Removed"
        for _, _, status in results
    )

    html.p(f"Removed: {removed} / {len(snapshot)}")

    if removed != len(snapshot):
        html.p(
            "Processing stopped. "
            "Inspect package state before retrying."
        )

    html.p("No automatic activation performed.")

    html.write_html(
        '<p><a class="button" '
        'href="ba_mkp_manager.py?view=disabled">'
        'Return to disabled packages</a></p>'
    )



# BA_MKP_MANAGER_V2


# BA_MKP_TRANSACTION_FIX_V21

def clean_update_action_url(ctx, values):
    from urllib.parse import (
        urlsplit, urlunsplit, parse_qsl, urlencode
    )

    stale = (
        "_transid",
        "_csrf_token",
        "_ba_prepare",
        "_ba_check_now",
        "_ba_apply",
        "_install",
        "_disable",
        "_remove",
        "_release",
        "_ba_backup_remove",
        "review",
        "fingerprint",
        "update_result",
        "bulk_remove",
    )

    with ctx.request.stashed_vars():

        for key in stale:
            ctx.request.del_var(key)

        fresh = transactions.fresh_transid()

        # Native URL builder supplies the CSRF token.
        native_url = makeactionuri(
            ctx.request,
            transactions,
            values,
            filename="ba_mkp_manager.py",
        )

        parsed = urlsplit(str(native_url))

        pairs = parse_qsl(
            parsed.query,
            keep_blank_values=True,
        )

        csrf = [
            value for key, value in pairs
            if key == "_csrf_token"
        ]

        if len(csrf) != 1 or not csrf[0]:
            raise MKGeneralException(
                "Could not create a secure action URL"
            )

        # Use the exact freshly generated transaction,
        # not the cached ID returned by get().
        pairs = [
            (key, value)
            for key, value in pairs
            if key != "_transid"
        ]

        pairs.append(("_transid", fresh))

        result = urlunsplit(
            parsed._replace(query=urlencode(pairs))
        )

        # The normal Checkmk request lifecycle stores
        # generated transaction IDs after rendering.
        # Do not manually call store_new() here.

        return result


def manager_header():
    make_header(
        html, "MKP Update Manager", Breadcrumb()
    )

    # BA_MKP_SORTABLE_TABLES

    html.write_html(
        '<div id="ba-mkp-table-context" hidden '
        'data-user="'
        + escape(str(user.id), quote=True)
        + '"></div>'
        '<script src="js/ba_mkp_manager_tables.js">'
        '</script>'
    )

    html.write_html(
        '<script src="js/'
        'ba_mkp_manager_navigation_v2.js?v=3">'
        '</script>'
    )


def render_manager_error(message):
    manager_header()

    html.h2(ba_manager_title())

    html.write_html(
        '<div style="padding:14px;'
        'border:1px solid #a67b30;'
        'border-radius:5px;'
        'margin:12px 0">'
        '<strong style="color:#e5a832">'
        + (
            "Update review required"
            if "Update review required" in str(message)
            else "Action stopped"
        )
        + '</strong><p>'
        + escape(str(message)).replace("\n", "<br>")
        + '</p>'
        '<p>No automatic retry was performed. '
        'Inspect package state before trying again.</p>'
        '</div>'
    )

    html.write_html(
        '<p><a href="ba_mkp_manager.py">'
        'Return to MKP Update Manager</a></p>'
    )

    html.footer()



# BA_MANUAL_UPDATE_CHECK


# BA_MKP_PROVISIONING_GUI_V1412

def ba_manager_provision(rule_value):
    from ba_mkp_provisioning import execute_provisioning

    check_csrf_token()

    if not transactions.check_transaction():
        raise MKGeneralException("Invalid transaction")

    return execute_provisioning(
        ba_manager_settings(),
        rule_value,
    )


# BA_MKP_FINAL_INTEGRATION_V15

def ensure_backup_root():
    path = Path.home() / "mkp-backups"

    if path.is_symlink():
        raise MKGeneralException(
            "Invalid backup directory"
        )

    path.mkdir(mode=0o700, parents=True, exist_ok=True)

    if not path.is_dir():
        raise MKGeneralException(
            "Invalid backup directory"
        )

    return path


def render_provisioning_success():
    manager_header()
    html.h2(ba_manager_title())

    html.write_html(
        '<h3 style="color:#69b978">'
        'Monitoring configuration created successfully'
        '</h3>'
    )

    html.p(
        "The dedicated host and special-agent rule "
        "are configured."
    )

    html.p(
        "Review pending changes and complete native "
        "service discovery for MKP Updates."
    )

    html.p(
        "Activation remains manual. "
        "No packages were installed."
    )

    html.write_html(
        '<p><a class="button" '
        'href="wato.py?mode=changelog">'
        'Review pending changes</a></p>'
        '<p><a href="ba_mkp_manager.py">'
        'Return to MKP Update Manager</a></p>'
    )

    html.footer()


def manual_update_check():
    import subprocess
    import tempfile

    check_csrf_token()

    if not transactions.check_transaction():
        raise MKGeneralException("Invalid transaction")

    root = Path.home()

    backup_root = ensure_backup_root()
    lockpath = root / "tmp/ba-mkp-update.lock"

    with lockpath.open("a") as lock:

        try:
            fcntl.flock(
                lock,
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )
        except BlockingIOError:
            raise MKGeneralException(
                "Manual update check: Another package "
                "operation is currently running."
            )

        storage = Storage(
            "mkp_updates", ba_manager_agent_host()
        )

        raw = storage.read("result-v1", "")

        backup = Path(tempfile.mkdtemp(
            prefix="manual-check-",
            dir=backup_root
        ))

        if raw:
            saved = backup / "result-v1.json"
            saved.write_text(raw)
            saved.chmod(0o600)

            if saved.read_text() != raw:
                raise MKGeneralException(
                    "Manual update check: "
                    "Cache backup verification failed."
                )

        started = time.time()

        storage.unset("result-v1")

        try:
            subprocess.run(
                [
                    str(root / "bin/cmk"),
                    "-nv",
                    "--no-cache",
                    "--detect-plugins=mkp_updates",
                    ba_manager_agent_host()
                ],
                capture_output=True,
                text=True,
                timeout=240,
                check=False
            )

        except subprocess.TimeoutExpired:
            raise MKGeneralException(
                "Manual update check timed out. "
                "Please return to the overview and "
                "check whether fresh results are available. "
                "No packages were installed."
            )

        fresh = read_cache()

        if (
            not fresh
            or not cache_is_fresh(fresh)
            or float(fresh.get("created", 0)) < started
            or not isinstance(
                fresh.get("payload", {}).get("packages"),
                list
            )
        ):
            raise MKGeneralException(
                "Manual update check: No new cache "
                "was generated. Please contact a "
                "Checkmk administrator. "
                "No packages were installed."
            )

        payload = fresh["payload"]

        if payload.get("errors"):
            raise MKGeneralException(
                "Manual update check: The resolver "
                "reported errors. Review the current "
                "MKP Updates service before installing "
                "any packages."
            )

        return True


def render_manual_update_check(ctx, cache):

    url = clean_update_action_url(
        ctx,
        [("_ba_check_now", "1")]
    )

    html.write_html(
        '<div style="display:flex;'
        'justify-content:space-between;'
        'align-items:center;gap:12px;'
        'flex-wrap:wrap;margin:12px 0">'
        '<span style="opacity:.8">'
        'Automatic update check: every 24 hours. '
        'Manual checks do not install packages.'
        '</span>'
        '<a class="button" href="'
        + escape(str(url), quote=True)
        + '">Check for updates now</a>'
        '</div>'
    )



# BA_MKP_UPDATE_RECEIPT

def save_update_receipt(backup, results):
    import tempfile

    selection = json.loads(
        (backup / "selection.json").read_text()
    )

    if selection["user"] != str(user.id):
        raise MKGeneralException(
            "Review belongs to another user"
        )

    receipt = {
        "user": str(user.id),
        "completed": time.time(),
        "results": list(results),
    }

    with tempfile.NamedTemporaryFile(
        mode="w",
        dir=backup,
        delete=False,
    ) as f:
        json.dump(receipt, f)
        temp = Path(f.name)

    try:
        temp.chmod(0o600)
        os.replace(temp, backup / "receipt.json")
    finally:
        temp.unlink(missing_ok=True)


def render_update_receipt(token):

    if not re.fullmatch(
        r"dynamic-update-[A-Za-z0-9_]+", token
    ):
        raise MKGeneralException("Invalid review token")

    root = Path.home() / "mkp-backups"
    backup = root / token

    if (
        not backup.is_dir()
        or backup.is_symlink()
        or backup.resolve().parent != root.resolve()
    ):
        raise MKGeneralException("Update result unavailable")

    for name in ("receipt.json", "plan.json"):

        p = backup / name

        if not p.is_file() or p.is_symlink():
            raise MKGeneralException(
                "Update result unavailable"
            )

    receipt = json.loads(
        (backup / "receipt.json").read_text()
    )

    if receipt["user"] != str(user.id):
        raise MKGeneralException(
            "Review belongs to another user"
        )

    plan = json.loads(
        (backup / "plan.json").read_text()
    )

    results = receipt["results"]

    result_map = {}

    for result in results:
        name, sep, state = result.partition(": ")

        if sep:
            result_map[name] = state

    successful = sum(
        result_map.get(p["name"]) == "installed"
        for p in plan
    )

    complete = bool(plan) and successful == len(plan)

    manager_header()
    html.h2(ba_manager_title())

    heading = (
        "Update completed successfully"
        if complete
        else "Update completed with warnings"
    )

    color = "#69b978" if complete else "#e5a832"

    html.write_html(
        '<h3 style="color:' + color + '">'
        + escape(heading) + '</h3>'
    )

    html.p(
        "Successfully installed: "
        + str(successful)
        + " / " + str(len(plan))
    )

    rows = []

    for p in plan:

        state = result_map.get(
            p["name"], "Not processed"
        )

        state_color = (
            "#69b978"
            if state == "installed"
            else "#ef5350"
            if state.startswith("FAILED")
            else "#e5a832"
        )

        rows.append([
            escape(str(p["name"])),
            escape(str(p["old"])),
            escape(str(p["target"])),
            status_text(
                state.capitalize(), state_color
            ),
        ])

    html.write_html(build_table(
        [
            "Package",
            "Previous version",
            "Target version",
            "Result",
        ],
        rows,
    ))

    html.write_html(
        '<div style="margin:20px 0;padding:16px;'
        'border:1px solid #a67b30;'
        'border-radius:6px">'
        '<strong style="color:#e5a832">'
        + (
            "Manual activation required"
            if successful
            else "Review pending changes"
        )
        + '</strong>'
        '<p>Review the pending changes in Checkmk '
        'and manually activate them on the affected '
        'monitoring sites.</p>'
        '<p>No automatic activation has been performed.</p>'
        '</div>'
    )

    if not complete:

        html.p(
            "Processing stopped before all updates "
            "were completed. Inspect the package inventory "
            "and pending changes before retrying. "
            "A failed operation may have created pending changes."
        )

    html.write_html(
        '<div style="display:flex;gap:12px;'
        'flex-wrap:wrap;margin:16px 0">'
        '<a class="button" href="wato.py?mode=changelog">'
        'Review pending changes</a>'
        '<a class="button" href="ba_mkp_manager.py">'
        'Return to MKP Update Manager</a>'
        '</div>'
    )

    html.write_html(
        '<details style="margin:16px 0">'
        '<summary>Backup and verification details</summary>'
        '<p>' + escape(str(backup)) + '</p>'
        + build_table(
            ["Package", "SHA256"],
            [
                [
                    escape(str(p["name"])),
                    escape(str(p["digest"])),
                ]
                for p in plan
            ],
        )
        + '</details>'
    )

    html.footer()


class PageBAMKPManager(Page):
    def page(self, ctx):

        if not ba_manager_enabled():
            raise MKGeneralException(
                "MKP Manager is not enabled for this site"
            )

        user.need_permission("wato.manage_mkps")
        user.need_permission("wato.add_or_modify_executables")

        try:
            return self._manager_page(ctx)

        except MKGeneralException as exc:

            allowed = (
                "Invalid transaction",
                "Update result unavailable",
                "Invalid review token",
                "Review belongs to another user",
                "Manual update check",
                "Resolver ",
                "Update review required",
                "Selection changed",
                "Sources changed",
                "Update review expired",
                "Update cache expired",
                "No matching updates",
                "Installed version changed",
                "Target already stored",
                "Checksum mismatch",
                "Target changed",
                "Original author mismatch",
                "Target version mismatch",
                "Could not create",
            )

            message = str(exc)

            if any(text in message for text in allowed):
                return render_manager_error(message)

            raise

    def _manager_page(self, ctx):

        if ctx.request.var("_ba_check_now"):

            user.need_permission("wato.manage_mkps")
            user.need_permission(
                "wato.add_or_modify_executables"
            )

            if any(ctx.request.var(a) for a in (
                "_ba_prepare", "_ba_apply",
                "_install", "_disable", "_remove",
                "_release", "_ba_backup_remove"
            )):
                raise MKGeneralException(
                    "Conflicting actions"
                )

            # BA_MKP_PROVISIONING_TRIGGER_V1413
            from ba_mkp_provisioning import (
                inspect_native_configuration,
            )

            plan = inspect_native_configuration(
                ba_manager_settings()
            )

            if plan.action == "ready":
                manual_update_check()

            elif plan.action in (
                "create_host",
                "create_rule",
                "create_host_and_rule",
            ):
                result = ba_manager_provision({
                    "cache_minutes": 1440,
                    "timeout": 10,
                    "offline": False,
                    "use_exchange": True,
                    "use_sources_file": True,
                })

                if result.action != "pending_activation":
                    raise MKGeneralException(
                        "Manual update check: "
                        + result.reason
                    )

                return render_provisioning_success()

            else:
                raise MKGeneralException(
                    "Manual update check: "
                    + plan.reason
                )

            from cmk.gui.exceptions import (
                HTTPRedirect as ManualCheckRedirect
            )

            raise ManualCheckRedirect(
                "ba_mkp_manager.py?view=installed"
            )

        if not ba_manager_enabled():
            raise MKGeneralException(
                "MKP Manager is not enabled for this site"
            )

        user.need_permission("wato.manage_mkps")
        user.need_permission("wato.add_or_modify_executables")

        if any(ctx.request.var(a) for a in ("_ba_prepare", "_ba_apply")) and any(ctx.request.var(a) for a in ("_install", "_disable", "_remove", "_release", "_ba_backup_remove")):
            raise MKGeneralException("Conflicting actions")
        if ctx.request.var("_ba_apply") and ctx.request.var("_ba_prepare"):
            raise MKGeneralException("Conflicting update actions")
        bulk_backup = None
        bulk_results = None

        bulk_request = ctx.request.var("_ba_backup_remove")

        if bulk_request:
            if any(ctx.request.var(a) for a in (
                "_install", "_disable", "_remove",
                "_release", "_ba_prepare",
            )):
                raise MKGeneralException("Conflicting actions")

            bulk_backup = prepare_bulk_remove(ctx, bulk_request)

            backup, snapshot = bulk_backup

            bulk_results = execute_bulk_remove(
                ctx, backup, snapshot
            )

        result_token = ctx.request.var("update_result")

        if result_token:

            if any(ctx.request.var(a) for a in (
                "_ba_apply",
                "_ba_prepare",
                "_ba_check_now",
                "_ba_backup_remove",
                "_install",
                "_disable",
                "_remove",
                "_release",
            )):
                raise MKGeneralException(
                    "Conflicting actions"
                )

            render_update_receipt(result_token)
            return

        applied = execute_dynamic_update(ctx, ctx.request.var("_ba_apply")) if ctx.request.var("_ba_apply") else None

        if applied:

            backup, results = applied

            try:
                save_update_receipt(backup, results)
            except Exception:
                # Keep the existing result rendering as fallback.
                # Never repeat an installation on receipt failure.
                pass
            else:
                from cmk.gui.exceptions import HTTPRedirect
                from urllib.parse import quote

                raise HTTPRedirect(
                    "ba_mkp_manager.py?update_result="
                    + quote(backup.name, safe="")
                )
        native_result = execute_native_action(ctx)

        # Successful actions must leave the consumed transaction URL.
        from cmk.gui.exceptions import HTTPRedirect

        if bulk_backup and bulk_results:
            backup, snapshot = bulk_backup
            if (
                len(bulk_results) == len(snapshot)
                and all(
                    status == "Removed"
                    for _, _, status in bulk_results
                )
            ):
                raise HTTPRedirect(
                    "ba_mkp_manager.py?view=disabled"
                )

        if native_result:
            target = (
                "disabled"
                if ctx.request.var("_remove")
                or ctx.request.var("_disable")
                else "installed"
            )
            raise HTTPRedirect(
                "ba_mkp_manager.py?view=" + target
            )

        # Update results are rendered from a clean receipt URL.
        # On receipt failure, retain the existing inline result.

        prepared = None

        requested = ctx.request.var("_ba_prepare")
        review = ctx.request.var("review")

        if requested:
            prepared = prepare_update(ctx, requested, ctx.request.var("fingerprint"))

        cache_error = False
        try:
            cache = read_cache()
            payload = cache.get("payload", {})
            packages = payload.get("packages", [])
            if not isinstance(packages, list):
                raise ValueError("Invalid package list")
            if not all(
                isinstance(p, dict)
                and "name" in p
                and "installed_version" in p
                for p in packages
            ):
                raise ValueError("Invalid package entry")
        except Exception:
            cache = {}
            packages = []
            cache_error = True

        cache_fresh = cache_is_fresh(cache)
        if not cache_fresh:
            packages = []

        manager_header()

        html.h2(ba_manager_title())

        if bulk_backup:
            backup, snapshot = bulk_backup

            render_bulk_remove_result(
                backup, snapshot, bulk_results
            )

            html.footer()
            return

        if native_result:
            html.h3(native_result)
            html.p(
                "Native Checkmk operation verified. "
                "Pending changes require normal activation."
            )
            html.write_html(
                '<p><a class="button" href="ba_mkp_manager.py">'
                'Return to MKP Update Manager</a></p>'
            )
            html.footer()
            return

        if applied:
            backup, results = applied
            html.h3("Update results")
            html.p("Backup: " + str(backup))
            for result in results:
                html.p(result)
            html.p("Manual activation required. No automatic activation has been performed.")

            html.write_html(
                '<p><a class="button" '
                'href="wato.py?mode=changelog">'
                'Review pending changes</a></p>'
            )
            if any(": FAILED (" in result for result in results):
                html.p(
                    "Processing stopped. Inspect active and inactive "
                    "package versions before retrying. "
                    "Original packages are retained in the backup."
                )
            html.write_html(
                '<p><a class="button" href="ba_mkp_manager.py">'
                'Return to MKP Update Manager</a></p>'
            )
            html.footer()
            return
        if prepared is not None:
            backup, plan = prepared
            html.h3("Verified updates - confirm installation")
            for p in plan:
                html.p(p["name"] + " " + p["old"] + " -> " + p["target"] + " SHA256: " + p["digest"])
            html.p("Backup: " + str(backup))
            url = clean_update_action_url(
                ctx, [("_ba_apply", backup.name)]
            )
            html.write_html('<p><a class="button" href="' + escape(url, quote=True) + '">Install verified updates</a></p>')
            html.write_html(
                '<p><a href="ba_mkp_manager.py?view=update_available">'
                'Cancel and return to available updates</a></p>'
            )
            html.footer()
            return


        try:
            inventory = live_inventory()
            packages = merge_active(packages, inventory)
            inactive, disabled = cleanup_inventory(inventory)
        except Exception:
            html.p("Local package inventory unavailable.")
            html.footer()
            return

        if cache_error:
            html.p("Update cache invalid. Local package management remains available.")
        elif not cache:
            html.p("No update cache available.")
        elif not cache_fresh:
            html.p("Update cache expired. Waiting for the next monitoring refresh.")

        age = 0
        if cache_fresh:
            age = max(
                0, int(time.time() - float(cache["created"]))
            )

        view = ctx.request.var("view") or "installed"

        if view not in {key for key, _, _ in FILTERS}:
            view = "installed"

        if review:
            view = "update_available"

        if cache_fresh:
            html.write_text(
                f"Cache age: {age // 60} minutes"
            )

        if not review:
            render_manual_update_check(ctx, cache)

        html.write_html(
            render_filter_cards(packages, inventory, view)
        )

        if review and not cache_fresh:
            html.p("Update review unavailable until the cache is refreshed.")
            html.footer()
            return

        if review:
            selected_updates = update_selection(review)
            html.h3("Review updates")
            for p in selected_updates:
                html.p(p["name"] + " " + p["installed_version"] + " -> " + p["latest_version"])
                html.write_html(provider_cell(p))
            url = clean_update_action_url(
                ctx,
                [
                    ("_ba_prepare", review),
                    ("fingerprint", selection_digest(selected_updates)),
                ],
            )
            html.write_html('<p><a class="button" href="' + escape(url, quote=True) + '">Prepare updates</a></p>')
            html.write_html(
                '<p><a href="ba_mkp_manager.py?view=update_available">'
                'Cancel review</a></p>'
            )
            html.footer()
            return

        if view in ("installed", "update_available"):
            render_update_section(packages)

        if view == "update_available":
            if not select_packages(packages, view):
                html.p("No verified updates available.")
            html.footer()
            return

        if view in ("inactive", "disabled", "duplicates"):
            if view == "disabled":
                if ctx.request.var("bulk_remove") == "review":
                    render_bulk_remove_review(ctx, inventory)
                else:
                    count = len(disabled_local_packages(inventory))

                    if count:
                        html.write_html(
                            '<p><a class="button" href="'
                            'ba_mkp_manager.py?view=disabled'
                            '&amp;bulk_remove=review">'
                            f'Remove all disabled ({count})'
                            '</a></p>'
                        )

            render_cleanup_view(inventory, view, ctx)
        else:
            selected = select_packages(packages, view)

            titles = {
                "installed": "Installed extension packages",
                "up_to_date": "Up to date packages",
                "update_available": "Available updates",
                "no_source": "Packages without source",
            }

            html.h3(f"{titles[view]} ({len(selected)})")

            if selected:
                html.write_html(render_table(selected, ctx, inventory))
            else:
                html.p("No packages.")
        html.p(
            "Only verified updates can be prepared. "
            "No automatic installation."
        )

        html.footer()
