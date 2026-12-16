# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Finding the newest available version of a package - shared by mkp-update and the
"MKP Updates" special agent, so both always come to the same answer.

For each package, `Resolver.resolve()` looks in this order:

1. an explicit source for this package (sources file line / `--source`), nothing else;
2. the package repositories (`@repo` / `--repo`): directories or web server listings
   holding .mkp files for all packages;
3. unless offline: the package's own Download-URL - GitHub, GitLab or Gitea releases and
   tags via their REST APIs, any other git server via `git ls-remote --tags` (the
   provider of an unknown host is detected by probing it), or a direct .mkp URL;
4. unless offline or disabled: the Checkmk Exchange catalog, if step 3 found no usable
   version.

Every lookup yields `Release` candidates; the newest one (skipping pre-releases unless
asked for, preferring versions whose declared Checkmk range fits this site) wins.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from dataclasses import dataclass, field, replace
from pathlib import Path

from .http import Http, SourceError
from .mkpfile import read_manifest
from .packages import MkpError
from .versions import compare_versions, compatible, normalize_version, package_version_key

# --------------------------------------------------------------------------- #
# statuses (also the values the MKP Updates check plug-in understands)
# --------------------------------------------------------------------------- #

STATUS_UPDATE_AVAILABLE = "update_available"
STATUS_UP_TO_DATE = "up_to_date"
STATUS_AHEAD = "ahead"
STATUS_NO_SOURCE = "no_source"
STATUS_NO_RELEASES = "no_releases"
STATUS_ERROR = "error"
STATUS_UNKNOWN = "unknown"
# Only from mkp-update with --pin/--max-bump: a newer version exists, but the limit holds
# the package back (never produced by the special agent, which has no limits).
STATUS_HELD = "held"

# Statuses that leave a package without a usable "latest version" - exactly the ones the
# Checkmk Exchange fallback is worth trying for.
EXCHANGE_ELIGIBLE_STATUSES = frozenset({STATUS_NO_SOURCE, STATUS_ERROR, STATUS_NO_RELEASES})


def classify_update(installed_version: str, latest_version: str | None) -> str:
    if latest_version is None:
        return STATUS_NO_RELEASES
    try:
        result = compare_versions(installed_version, latest_version)
    except Exception:  # noqa: BLE001 - never let one odd version string break a run
        return STATUS_UNKNOWN
    if result < 0:
        return STATUS_UPDATE_AVAILABLE
    if result > 0:
        return STATUS_AHEAD
    return STATUS_UP_TO_DATE


# --------------------------------------------------------------------------- #
# credentials
# --------------------------------------------------------------------------- #

def pick_credential(host: str, credentials) -> str | None:
    """The token whose host pattern matches the *whole* host name.

    fullmatch, not search: a package's Download-URL is untrusted data (any MKP author
    controls it). With search(), a pattern meant for "github.com" would also match
    "github.com.attacker.example" and send the token there.
    """
    for pattern, token in credentials:
        if pattern.fullmatch(host):
            return token
    return None


_URL_CREDENTIALS_RE = re.compile(r"://[^/@\s]+@")


def redact_credentials(text: str) -> str:
    """Strip "user:token@" from URLs in any text that might reach the output (e.g. git's
    own error messages echo the URL they tried, credentials and all)."""
    return _URL_CREDENTIALS_RE.sub("://", text)


def inject_url_credentials(url: str, token: str | None) -> str:
    """The URL with the token as HTTP basic auth userinfo (for `git ls-remote`).
    ssh:// and scp-like URLs are left alone."""
    if not token:
        return url
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return url
    netloc = f"{urllib.parse.quote(token, safe='')}@{parts.hostname}"
    if parts.port:
        netloc += f":{parts.port}"
    return urllib.parse.urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


# --------------------------------------------------------------------------- #
# repository URLs
# --------------------------------------------------------------------------- #

# Path segments that start a provider's sub-pages (.../owner/repo/releases/tag/v1,
# GitLab's .../-/tree/main) - everything from there on is not part of the repo path.
_SUBROUTE_MARKERS = frozenset({
    "-", "tree", "blob", "raw", "commit", "commits", "compare", "releases", "release",
    "tags", "branches", "issues", "pull", "pulls", "merge_requests", "wiki", "actions",
    "pipelines", "settings", "packages",
})
_SCP_LIKE = re.compile(r"^(?:[\w.-]+@)?(?P<host>[\w.-]+):(?!//)(?P<path>.+)$")


@dataclass(frozen=True)
class RepoRef:
    """A repository as referenced by a URL (https, ssh:// or scp-like git@host:path)."""
    host: str
    segments: tuple
    raw_url: str

    @property
    def github_style_path(self) -> str | None:
        """owner/repo - GitHub and Gitea namespaces are flat."""
        return f"{self.segments[0]}/{self.segments[1]}" if len(self.segments) >= 2 else None

    @property
    def full_path(self) -> str | None:
        """The full, possibly nested path - GitLab supports nested groups."""
        return "/".join(self.segments) if len(self.segments) >= 2 else None


def parse_repo_url(url: str) -> RepoRef | None:
    if not url or not url.strip():
        return None
    url = url.strip()
    scp_match = _SCP_LIKE.match(url)
    if "://" not in url and scp_match:
        host, path = scp_match.group("host"), scp_match.group("path")
    else:
        parts = urllib.parse.urlsplit(url)
        if not parts.netloc or parts.scheme not in ("http", "https", "ssh", "git"):
            return None
        host, path = parts.hostname or "", parts.path
    host = host.lower().rstrip(".")
    if not host:
        return None
    path = path.strip("/").removesuffix(".git")
    segments = []
    for segment in (s for s in path.split("/") if s):
        if segment in _SUBROUTE_MARKERS:
            break
        segments.append(segment)
    if len(segments) < 2:
        return None
    return RepoRef(host=host, segments=tuple(segments), raw_url=url)


def guess_known_provider(host: str) -> str | None:
    """Hosts known without probing. Everything else is probed (see Resolver._probe)."""
    if host == "github.com":
        return "github"
    if host == "gitlab.com":
        return "gitlab"
    return None


# --------------------------------------------------------------------------- #
# releases and sources
# --------------------------------------------------------------------------- #

@dataclass
class Release:
    version: str
    url: str | None = None          # a downloadable <name>-<version>.mkp, if the source has one
    filename: str | None = None
    page_url: str | None = None     # human-readable release page
    min_required: str | None = None
    usable_until: str | None = None
    prerelease: bool = False
    md5: str | None = None


GIT_PROVIDERS = ("github", "gitlab", "gitea", "generic_git")
_PREFIXES = {
    "github": ("git", "github"),
    "gitlab": ("git", "gitlab"),
    "gitea": ("git", "gitea"),
    "git": ("git", "generic_git"),
    "exchange": ("exchange", None),
    "url": ("url", None),
}
EXCHANGE_URL = "https://exchange.checkmk.com"
EXCHANGE_API_URL = f"{EXCHANGE_URL}/api/packages/all"


@dataclass
class Source:
    kind: str                    # "git", "exchange", "url" or "repo"
    url: str
    origin: str                  # "configured", "repo", "download-url" or "exchange"
    provider: str | None = None  # git sources: forced provider, else detected

    def __str__(self):
        return f"{self.provider or self.kind}: {self.url}"


def parse_source(spec: str, origin: str) -> Source | None:
    """A source from a URL, optionally prefixed with its type ("gitlab:https://..."),
    or None if it isn't recognizable as one (e.g. a link to some documentation)."""
    spec = (spec or "").strip()
    kind = provider = None
    head, sep, rest = spec.partition(":")
    if sep and head in _PREFIXES and not rest.startswith("//"):
        (kind, provider), spec = _PREFIXES[head], rest.strip()
    if spec.startswith("/"):
        spec = Path(spec).as_uri()
    parts = urllib.parse.urlsplit(spec)

    if kind is None:
        if parts.scheme in ("http", "https", "file") and parts.path.endswith(".mkp"):
            kind = "url"
        elif (parts.hostname or "").lower() == "exchange.checkmk.com":
            kind = "exchange"
        elif parse_repo_url(spec):
            kind = "git"
        else:
            return None
    if kind == "git" and parse_repo_url(spec) is None:
        return None
    return Source(kind=kind, url=spec, origin=origin, provider=provider)


def version_from_filename(filename: str, name: str) -> str | None:
    # the version must start with a digit, so that for a package "foo" the file
    # "foo-bar-1.0.mkp" (package "foo-bar") is not mistaken for foo version "bar-1.0"
    match = re.fullmatch(re.escape(name) + r"-(\d.*)\.mkp", filename or "")
    return match.group(1) if match else None


def select_release(releases: list, include_prereleases: bool, current: str | None) -> Release | None:
    pool = [r for r in releases if include_prereleases or not r.prerelease]
    usable = [r for r in pool if compatible(r.min_required, r.usable_until, current)] or pool
    return max(usable, key=lambda r: package_version_key(r.version), default=None)


# --------------------------------------------------------------------------- #
# sources file
# --------------------------------------------------------------------------- #

@dataclass
class Config:
    """The sources file, plus --source/--repo/--offline (or the special agent rule)."""
    packages: dict = field(default_factory=dict)  # package name -> source spec, or "-"
    repos: list = field(default_factory=list)
    offline: bool = False


def default_sources_file() -> str | None:
    omd_root = os.environ.get("OMD_ROOT")
    return os.path.join(omd_root, "etc", "mkp-update.sources") if omd_root else None


def load_sources_file(path: str) -> Config:
    """`<package_name> <source>` per line (`<package_name> -` disables its lookups), plus
    the directives `@repo <dir-or-url>` (repeatable) and `@offline`."""
    config = Config()
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except FileNotFoundError:
        return config
    except OSError as exc:
        raise MkpError(f"cannot read sources file {path}: {exc}") from exc
    for lineno, raw in enumerate(lines, 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if parts[0] == "@offline" and len(parts) == 1:
            config.offline = True
        elif parts[0] == "@repo" and len(parts) == 2:
            config.repos.append(parts[1].strip())
        elif parts[0].startswith("@"):
            raise MkpError(f"{path}:{lineno}: unknown directive {raw.strip()!r} "
                           f"(known: '@repo <dir-or-url>', '@offline')")
        elif len(parts) == 2:
            config.packages[parts[0]] = parts[1].strip()
        else:
            raise MkpError(f"{path}:{lineno}: expected '<package_name> <source>', got {raw.strip()!r}")
    return config


# --------------------------------------------------------------------------- #
# package repositories
# --------------------------------------------------------------------------- #

@dataclass
class RepoIndex:
    """All .mkp files of the configured repositories, scanned once per run."""
    entries: list = field(default_factory=list)  # (Source, package name or None, Release)
    errors: list = field(default_factory=list)


def repo_source(spec: str) -> Source:
    spec = spec.strip()
    if spec.startswith(("http://", "https://")):
        return Source(kind="repo", url=spec if spec.endswith("/") else spec + "/", origin="repo")
    if spec.startswith("file://"):
        spec = urllib.parse.unquote(urllib.parse.urlsplit(spec).path)
    return Source(kind="repo", url=os.path.abspath(os.path.expanduser(spec)), origin="repo")


def scan_local_repo(source: Source) -> list:
    """Walk a directory (recursively, skipping hidden dirs like .git) and read each .mkp's
    own manifest - name and version never depend on the file name here."""
    if not os.path.isdir(source.url):
        raise SourceError(f"repository directory {source.url} does not exist")
    entries = []
    for root, dirs, files in os.walk(source.url):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for filename in sorted(files):
            if not filename.endswith(".mkp"):
                continue
            path = os.path.join(root, filename)
            try:
                manifest = read_manifest(path)
            except SourceError:
                continue  # not a usable package - ignored like any other stray file
            if not manifest.get("name") or not manifest.get("version"):
                continue
            entries.append((source, str(manifest["name"]), Release(
                version=str(manifest["version"]),
                url=Path(path).as_uri(),
                filename=filename,
                page_url=path,
                min_required=manifest.get("version.min_required") or None,
                usable_until=manifest.get("version.usable_until") or None,
            )))
    return entries


def scan_http_repo(source: Source, http: Http) -> list:
    """The .mkp links of a web server directory listing (nginx/Apache autoindex). Package
    names are only known from file names here, so they are matched per package later."""
    page = http.get_ok(source.url).text()
    entries = []
    for href in re.findall(r'href=["\']([^"\'#?]+\.mkp)["\']', page, re.IGNORECASE):
        url = urllib.parse.urljoin(source.url, html.unescape(href))
        filename = urllib.parse.unquote(os.path.basename(urllib.parse.urlsplit(url).path))
        entries.append((source, None, Release(version="", url=url, filename=filename, page_url=url)))
    return entries


def build_repo_index(specs: list, http: Http) -> RepoIndex:
    index = RepoIndex()
    for spec in specs:
        source = repo_source(spec)
        try:
            if source.url.startswith(("http://", "https://")):
                index.entries.extend(scan_http_repo(source, http))
            else:
                index.entries.extend(scan_local_repo(source))
        except SourceError as exc:
            index.errors.append(f"repository {spec}: {exc}")
    return index


def lookup_repo(index: RepoIndex, name: str, current: str | None, accept=None):
    """(Source, Release) of the newest version of `name` across all repositories
    (only versions `accept(version)` allows, if given)."""
    found = []
    for source, pkg_name, release in index.entries:
        if pkg_name == name:
            found.append((source, release))
        elif pkg_name is None:
            version = version_from_filename(release.filename, name)
            if version:
                found.append((source, replace(release, version=version)))
    if accept is not None:
        found = [f for f in found if accept(f[1].version)]
    if not found:
        return None
    best = select_release([r for _, r in found], True, current)
    return next(f for f in found if f[1] is best)


# --------------------------------------------------------------------------- #
# Checkmk Exchange catalog
# --------------------------------------------------------------------------- #

# exchange.checkmk.com/api/packages/all is undocumented and unofficial. One request
# returns all packages (each with the download link, and so the version, of its latest
# release plus its minimum Checkmk version). To keep the load on it low and bounded
# regardless of how many sites run this or how often, the catalog is cached on disk and
# re-fetched at most once per `max_age` (one day for the special agent).
EXCHANGE_CACHE_MAX_AGE = 24 * 60 * 60


def exchange_cache_path() -> Path:
    omd_root = os.environ.get("OMD_ROOT")
    if not omd_root:
        return Path(tempfile.gettempdir()) / "mkp_maintenance_exchange_packages.json"
    return Path(omd_root) / "var" / "check_mk" / "cache" / "mkp_maintenance" / "exchange_packages.json"


class ExchangeAmbiguous(SourceError):
    """Several Exchange listings share the package's name, and none of them can be told
    to be the installed one."""


class ExchangeCatalog:
    def __init__(self, http: Http, max_age: float = EXCHANGE_CACHE_MAX_AGE, cache_path: Path | None = None):
        self.http = http
        self.max_age = max_age
        self.cache_path = cache_path or exchange_cache_path()
        self._lock = threading.Lock()
        self._loaded = False
        self._packages = None

    def _read_cache(self, ignore_age: bool):
        try:
            if not ignore_age and time.time() - self.cache_path.stat().st_mtime > self.max_age:
                return None
            data = json.loads(self.cache_path.read_text())
        except (OSError, ValueError):
            return None
        return data if isinstance(data, list) else None

    def packages(self):
        """The catalog (from cache if fresh enough), or None if it can't be had at all."""
        with self._lock:
            if not self._loaded:
                self._loaded = True
                self._packages = self._read_cache(ignore_age=False)
                if self._packages is None:
                    try:
                        data = self.http.get_ok(EXCHANGE_API_URL, accept="application/json").json()
                        packages = data.get("data", {}).get("packages") if isinstance(data, dict) else None
                        if not isinstance(packages, list):
                            raise SourceError("unexpected response shape")
                        self._packages = packages
                        try:
                            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                            self.cache_path.write_text(json.dumps(packages))
                        except OSError:
                            pass  # caching is best effort
                    except SourceError:
                        self._packages = self._read_cache(ignore_age=True)  # stale beats nothing
            return self._packages

    def match(self, name: str, installed: str | None = None) -> Release | None:
        """The newest Exchange release of a package named `name`.

        The catalog has no name field, only the download link, whose file name follows
        `mkp package`'s "<name>-<version>.mkp". Matching the known local name as a prefix
        avoids guessing where a name ends and a version (which may contain hyphens, e.g.
        "0.4.9-20260506") begins. Names aren't unique on the Exchange; among several
        listings with the same name, the highest version wins.

        With `installed`, several listings of that name are a name collision (different
        packages by different authors, e.g. three unrelated "fail2ban" packages): the one
        whose latest version is the installed version is taken as the installed package.
        If none or several are, it's unclear which is meant - ExchangeAmbiguous is raised
        instead of guessing.
        """
        candidates = self._candidates(name)
        if installed is not None and len(candidates) > 1:
            same = [r for r in candidates if _same_version(r.version, installed)]
            if len(same) == 1:
                return same[0]
            versions = ", ".join(sorted((r.version for r in candidates), key=package_version_key))
            raise ExchangeAmbiguous(
                f"{len(candidates)} different packages named {name!r} on the Checkmk Exchange "
                f"(versions {versions}), "
                + ("none" if not same else "several") + f" at the installed version {installed} - "
                "unclear which one is installed, skipped. Give it a source in the sources file, "
                "or exclude it")
        return max(candidates, key=lambda r: package_version_key(r.version), default=None)

    def _candidates(self, name: str) -> list:
        found = []
        for entry in self.packages() or []:
            latest = entry.get("latest_version") if isinstance(entry, dict) else None
            link = latest.get("link") if isinstance(latest, dict) else None
            if not isinstance(link, str) or not link:
                continue
            filename = link.rsplit("/", 1)[-1]
            version = version_from_filename(filename, name)
            if version is None:
                continue
            found.append(Release(version=version, url=link, filename=filename, page_url=link,
                                 min_required=latest.get("min_version") or None))
        return found


def _same_version(a: str, b: str) -> bool:
    try:
        return package_version_key(a) == package_version_key(b)
    except Exception:  # noqa: BLE001
        return a == b


# --------------------------------------------------------------------------- #
# git hosting providers
# --------------------------------------------------------------------------- #

def _asset_for(name: str, tag_version: str, assets: list):
    """(url, filename, version) of the release asset that is this package's .mkp."""
    matches = []
    for filename, url in assets:
        version = version_from_filename(filename or "", name)
        if version and url:
            matches.append((url, filename, version))
    for match in matches:
        if normalize_version(match[2]) == tag_version:
            return match
    return matches[0] if matches else (None, None, None)


def _release(name: str, tag: str, assets: list, page_url: str | None, prerelease: bool) -> Release:
    version = normalize_version(tag)
    url, filename, asset_version = _asset_for(name, version, assets)
    if asset_version and not re.match(r"\d", version):
        version = asset_version  # a tag like "release-2024" - the asset knows better
    return Release(version=version, url=url, filename=filename, page_url=page_url, prerelease=prerelease)


def _is_github_rate_limited(resp) -> bool:
    return resp.status in (403, 429) and resp.header("X-RateLimit-Remaining") == "0"



# BA_MKP_GENERIC_GITHUB_REPOSITORIES_V5

def _github_mkp_repositories():

    import json
    import os
    import re

    from pathlib import Path

    root = Path(os.environ["OMD_ROOT"])

    config = (
        root / "etc/mkp-update.github-repos.json"
    )

    if not config.exists():
        return frozenset()

    if config.is_symlink() or not config.is_file():

        raise SourceError(
            "Invalid GitHub repository configuration"
        )

    try:

        data = json.loads(
            config.read_text()
        )

    except (OSError, ValueError) as exc:

        raise SourceError(
            "Cannot read GitHub repository configuration"
        ) from exc

    if not isinstance(data, dict):

        raise SourceError(
            "Invalid GitHub repository configuration"
        )

    if set(data) != {"repositories"}:

        raise SourceError(
            "Unknown GitHub repository configuration fields"
        )

    repositories = data["repositories"]

    if not isinstance(repositories, list):

        raise SourceError(
            "GitHub repositories must be a list"
        )

    result = set()

    for repository in repositories:

        if (
            not isinstance(repository, str)
            or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9-]*/"
                r"[A-Za-z0-9_.-]+",
                repository
            )
            or repository.split("/")[-1] in (".", "..")
        ):

            raise SourceError(
                "Invalid GitHub repository identifier"
            )

        normalized = repository.lower()

        if normalized in result:

            raise SourceError(
                "Duplicate GitHub repository configuration"
            )

        result.add(normalized)

    return frozenset(result)


class Resolver:
    def __init__(self, http: Http, *, config: Config | None = None, credentials=(),
                 current: str | None = None, include_prereleases: bool = False,
                 exchange_fallback: bool = True, exchange_max_age: float = EXCHANGE_CACHE_MAX_AGE,
                 verify_tls: bool = True, probe_timeout: float = 5.0):
        self.http = http
        self.config = config or Config()
        self.credentials = list(credentials)
        self.current = current
        self.include_prereleases = include_prereleases
        self.exchange_fallback = exchange_fallback and not self.config.offline
        self.exchange = ExchangeCatalog(http, exchange_max_age)
        self.verify_tls = verify_tls
        self.probe_timeout = probe_timeout
        self.repo_index = build_repo_index(self.config.repos, http) if self.config.repos else None
        self._probed: dict = {}
        self._probe_lock = threading.Lock()

        # BA_GITHUB_SHARED_REPOSITORY_CACHE
        self._github_repo_lock = threading.Lock()
        self._github_repo_cache = {}
        self._github_repo_errors = {}
        self._github_rate_limits = {}
        self._github_mkp_repositories = _github_mkp_repositories()
        self._local = threading.local()  # per-call version limit (resolve() runs in threads)
        self._local.accept, self._local.limit = None, ""

    # -- public ------------------------------------------------------------- #

    def resolve(self, name: str, installed: str, download_url: str = "", accept=None,
                limit: str = "") -> "Result":
        """`accept(version) -> bool` limits which versions may be offered as the update
        (mkp-update's --pin/--max-bump, described by `limit`); a newer version beyond it
        is reported as held back."""
        self._local.accept, self._local.limit = accept, limit
        try:
            return self._resolve(name, installed, download_url)
        finally:
            self._local.accept, self._local.limit = None, ""

    def _resolve(self, name: str, installed: str, download_url: str) -> "Result":
        spec = self.config.packages.get(name)
        if spec is not None:
            if spec.strip() == "-":
                return Result(STATUS_NO_SOURCE, message="lookups disabled in the sources file")
            source = parse_source(spec, "configured")
            if source is None:
                return Result(STATUS_ERROR, message=f"unrecognized source {spec!r} in the sources file")
            return self._lookup(source, name, installed)

        repo_errors = self.repo_index.errors if self.repo_index else []
        if self.repo_index and (newest := lookup_repo(self.repo_index, name, self.current)):
            accept = self._local.accept
            hit = lookup_repo(self.repo_index, name, self.current, accept) if accept else newest
            source = (hit or newest)[0]
            return self._result(installed, source, hit[1] if hit else None, "repo", source.url,
                                newest=newest[1])

        if self.config.offline:
            if repo_errors:
                return Result(STATUS_ERROR, message="; ".join(repo_errors))
            return Result(STATUS_NO_SOURCE, message="not in any repository (offline)"
                          if self.repo_index else "no repository configured (offline)")

        source = parse_source(download_url, "download-url") if download_url else None
        if source is None:
            result = Result(STATUS_NO_SOURCE, message=(
                "The package's Download-URL is not a recognized update source." if download_url
                else "The package's Download-URL field is empty."))
        else:
            result = self._lookup(source, name, installed)

        # Compare public Git and Exchange releases while preserving
        # explicitly configured sources and private repository priority.
        fallback = result.status in EXCHANGE_ELIGIBLE_STATUSES
        compare_git = (
            source is not None
            and source.kind == "git"
            and result.release is not None
            and getattr(self._local, "accept", None) is None
        )

        if self.exchange_fallback and (fallback or compare_git):
            exchange = Source("exchange", EXCHANGE_URL, "exchange")
            try:
                release = self.exchange.match(name, installed)
            except ExchangeAmbiguous as exc:
                if fallback:
                    result = Result(
                        STATUS_ERROR, source=exchange,
                        provider="exchange", message=str(exc)
                    )
            else:
                if release is not None and compatible(
                    release.min_required,
                    release.usable_until,
                    self.current,
                ):
                    # A higher Exchange version must not silently
                    # replace a Git package of unverified identity.
                    same_installed = (
                        compare_versions(release.version, installed) == 0
                    )
                    newer_than_git = (
                        result.release is not None
                        and compare_versions(
                            release.version, result.release.version
                        ) > 0
                    )

                    if fallback or (
                        compare_git
                        and same_installed
                        and newer_than_git
                    ):
                        result = self._result(
                            installed, exchange, release,
                            "exchange", "packages/all"
                        )
        if repo_errors and result.status in EXCHANGE_ELIGIBLE_STATUSES:
            result.message = "; ".join(filter(None, [result.message] + repo_errors))
        return result

    # -- internals ---------------------------------------------------------- #

    def _result(self, installed, source, release, provider, detail, newest=None) -> "Result":
        """`release`: the version to offer; `newest`: the newest one regardless of the
        version limit (defaults to `release`, and to the limit check for a single one)."""
        accept = getattr(self._local, "accept", None)
        if newest is None:
            newest = release
            if release is not None and accept is not None and not accept(release.version):
                release = None
        if release is not None and newest is release:
            return Result(classify_update(installed, release.version), source=source,
                          release=release, provider=provider, provider_detail=detail)
        limit = getattr(self._local, "limit", "") or "version limit"
        newest_status = classify_update(installed, newest.version)
        offered = classify_update(installed, release.version) if release is not None else None
        if offered == STATUS_UPDATE_AVAILABLE:
            if newest_status == STATUS_UPDATE_AVAILABLE and newest.version != release.version:
                return Result(offered, source=source, release=release, provider=provider,
                              provider_detail=detail, held_version=newest.version,
                              message=f"{newest.version} held back ({limit})")
            return Result(offered, source=source, release=release, provider=provider,
                          provider_detail=detail)
        if newest_status == STATUS_UPDATE_AVAILABLE:
            return Result(STATUS_HELD, source=source, release=newest, provider=provider,
                          provider_detail=detail, held_version=newest.version,
                          message=f"{newest.version} held back ({limit})")
        return Result(newest_status, source=source, release=newest, provider=provider,
                      provider_detail=detail)

    def _lookup(self, source: Source, name: str, installed: str) -> "Result":
        provider, detail = source.provider or source.kind, ""
        try:
            if source.kind == "git":
                ref = parse_repo_url(source.url)
                provider = source.provider or guess_known_provider(ref.host) or self._probe(ref.host)
                releases, detail = self._git(ref, provider, name)
            elif source.kind == "exchange":
                release = self.exchange.match(name, installed)
                if release is None and self.exchange.packages() is None:
                    raise SourceError("the Checkmk Exchange catalog is not available")
                releases, detail = [release] if release else [], "packages/all"
            else:  # "url"
                filename = urllib.parse.unquote(os.path.basename(urllib.parse.urlsplit(source.url).path))
                version = version_from_filename(filename, name)
                if version is None:
                    raise SourceError(f"file name {filename!r} doesn't look like '{name}-<version>.mkp'")
                releases = [Release(version=version, url=source.url, filename=filename, page_url=source.url)]
        except SourceError as exc:
            return Result(STATUS_ERROR, source=source, provider=provider,
                          message=redact_credentials(str(exc)))
        except Exception as exc:  # noqa: BLE001 - one bad package must not abort the run
            return Result(STATUS_ERROR, source=source, provider=provider,
                          message=redact_credentials(f"Unexpected error: {exc}"))

        release = select_release(releases, self.include_prereleases, self.current)
        accept = getattr(self._local, "accept", None)
        if release is not None and accept is not None:
            allowed = select_release([r for r in releases if accept(r.version)],
                                     self.include_prereleases, self.current)
            return self._result(installed, source, allowed, provider, detail, newest=release)
        if release is None:
            return Result(STATUS_NO_RELEASES, source=source, provider=provider,
                          message="no releases or tags found" if source.kind == "git"
                          else f"no '{name}-<version>.mkp' found")
        return self._result(installed, source, release, provider, detail)

    def _git(self, ref: RepoRef, provider: str, name: str):
        token = pick_credential(ref.host, self.credentials)
        if provider == "github":
            if (
                ref.host == "github.com"
                and ref.github_style_path.lower() in self._github_mkp_repositories
            ):
                return self._github_mkp_tree(ref, name, token)
            return self._github(ref, name, token)
        if provider == "gitlab":
            return self._gitlab(ref, name, token)
        if provider == "gitea":
            return self._gitea(ref, name, token)
        return self._generic_git(ref, token)

    def _probe(self, host: str) -> str:
        """Classify an unknown git host by its API endpoints, once per host and run."""
        with self._probe_lock:
            if host in self._probed:
                return self._probed[host]
        provider = "generic_git"
        timeout = min(self.http.timeout, self.probe_timeout)

        def json_dict(resp) -> bool:
            try:
                return isinstance(resp.json(), dict)
            except SourceError:
                return False

        for url, check, result in (
            (f"https://{host}/api/v4/version", lambda r: r.status in (200, 401) and json_dict(r), "gitlab"),
            (f"https://{host}/api/v1/version", lambda r: r.status == 200 and json_dict(r), "gitea"),
            (f"https://{host}/api/v3", lambda r: r.status in (200, 401, 403)
             and r.header("X-GitHub-Request-Id") is not None and json_dict(r), "github"),
        ):
            try:
                if check(self.http.get(url, timeout=timeout)):
                    provider = result
                    break
            except SourceError:
                continue
        with self._probe_lock:
            self._probed[host] = provider
        return provider



    def _github_cached_json(self, url, token, accept):

        import hashlib
        from datetime import datetime

        identity = hashlib.sha256(
            (token or "").encode()
        ).hexdigest()

        key = (identity, url, accept)

        with self._github_repo_lock:

            if key in self._github_repo_cache:
                return self._github_repo_cache[key]

            if identity in self._github_rate_limits:
                raise SourceError(
                    self._github_rate_limits[identity]
                )

            if key in self._github_repo_errors:
                raise SourceError(
                    self._github_repo_errors[key]
                )

            auth = (
                {"Authorization": f"Bearer {token}"}
                if token else {}
            )

            try:

                response = self.http.get(
                    url, auth, accept
                )

                if _is_github_rate_limited(response):

                    reset = response.header(
                        "X-RateLimit-Reset"
                    )

                    message = "GitHub API rate limit reached."

                    if reset:
                        try:
                            reset_time = datetime.fromtimestamp(
                                int(reset)
                            ).astimezone()

                            message += (
                                " Next API reset: "
                                + reset_time.strftime(
                                    "%Y-%m-%d %H:%M:%S %Z"
                                )
                                + "."
                            )

                        except (
                            ValueError,
                            OverflowError,
                            OSError
                        ):
                            pass

                    message += (
                        " Retry the update check after reset."
                    )

                    self._github_rate_limits[
                        identity
                    ] = message

                    raise SourceError(message)

                if not response.ok:

                    raise SourceError(
                        f"GitHub API HTTP {response.status} "
                        f"for {url}"
                    )

                data = response.json()

            except SourceError as exc:

                self._github_repo_errors[key] = str(exc)

                raise

            self._github_repo_cache[key] = data

            return data


    def _github_mkp_tree(self, ref, name, token):
        import ast
        import hashlib

        path = ref.github_style_path
        api = f"https://api.github.com/repos/{path}"
        auth = {"Authorization": f"Bearer {token}"} if token else {}
        accept = "application/vnd.github+json"

        repo = self._github_cached_json(api, token, accept)

        if repo.get("full_name", "").lower() != path.lower():
            raise SourceError("GitHub repository identity mismatch")

        branch = repo.get("default_branch")
        if not branch:
            raise SourceError("GitHub default branch missing")

        commit = self._github_cached_json(
            f"{api}/commits/{urllib.parse.quote(branch, safe='')}",
            token, accept
        ).get("sha", "")

        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise SourceError("Invalid GitHub commit ID")

        entries = self._github_cached_json(
            f"{api}/contents/mkp?ref={commit}",
            token, accept
        )

        if not isinstance(entries, list) or len(entries) >= 1000:
            raise SourceError("Invalid or truncated GitHub directory")

        local_path = (
            Path(os.environ["OMD_ROOT"])
            / "var/check_mk/packages" / name
        )

        raw = local_path.read_text()
        try:
            local = json.loads(raw)
        except ValueError:
            local = ast.literal_eval(raw)

        author = str(local.get("author") or "").strip()
        if not author:
            raise SourceError("Installed package author unknown")

        release_assets = []

        for page in range(1, 101):
            rows = self._github_cached_json(
                f"{api}/releases?per_page=100&page={page}",
                token, accept
            )

            if not isinstance(rows, list):
                raise SourceError("Invalid GitHub releases response")

            for release in rows:
                if release.get("draft"):
                    continue
                for asset in release.get("assets") or []:
                    filename = asset.get("name", "")
                    if version_from_filename(filename, name) is None:
                        continue

                    url = asset.get("browser_download_url", "")
                    parts = urllib.parse.urlsplit(url)

                    if (
                        parts.scheme != "https"
                        or parts.netloc.lower() != "github.com"
                        or not parts.path.lower().startswith(
                            f"/{path.lower()}/releases/download/"
                        )
                        or urllib.parse.unquote(
                            parts.path.rsplit("/", 1)[-1]
                        ) != filename
                    ):
                        raise SourceError("Invalid GitHub release asset URL")

                    release_assets.append({
                        "name": filename,
                        "type": "file",
                        "path": "mkp/" + filename,
                        "_release_url": url,
                        "_prerelease": bool(release.get("prerelease")),
                    })

            if len(rows) < 100:
                break
        else:
            raise SourceError("GitHub release pagination limit exceeded")

        releases = []

        seen_versions = []
        for entry in release_assets + entries:
            filename = entry.get("name", "")

            if entry.get("type") != "file":
                continue
            if entry.get("path") != "mkp/" + filename:
                continue

            version = version_from_filename(filename, name)
            if version is None:
                continue

            encoded = urllib.parse.quote(filename, safe="")
            url = (
                f"https://raw.githubusercontent.com/"
                f"{path}/{commit}/mkp/{encoded}"
            )

            url = entry.get("_release_url", url)

            with tempfile.TemporaryDirectory() as tmp:
                dest = os.path.join(tmp, "candidate.mkp")
                self.http.download(url, dest, {})
                manifest = read_manifest(dest)
                digest = hashlib.sha256(Path(dest).read_bytes()).hexdigest()

            if manifest.get("name") != name:
                raise SourceError("MKP package name mismatch")

            # BA_MKP_HISTORICAL_AUTHOR_V7
            actual = str(manifest.get("version") or "")
            if not actual or compare_versions(actual, version) != 0:
                raise SourceError("MKP version mismatch")

            installed_version = str(local.get("version") or "").strip()
            if not installed_version:
                raise SourceError("Installed package version unknown")

            if str(manifest.get("author") or "").strip() != author:
                if compare_versions(actual, installed_version) < 0:
                    continue
                raise SourceError("MKP author mismatch")

            duplicate = False
            for previous, previous_digest in seen_versions:
                if compare_versions(actual, previous) == 0:
                    if digest != previous_digest:
                        raise SourceError(
                            f"Conflicting MKP contents: {name} {actual}"
                        )
                    duplicate = True
                    break
            if duplicate:
                continue
            seen_versions.append((actual, digest))

            minimum = manifest.get("version.min_required")
            maximum = manifest.get("version.usable_until")

            if not compatible(minimum, maximum, self.current):
                continue

            prerelease = bool(re.search(
                r"[-.](?:alpha|beta|rc|dev|pre)(?:[.0-9]|$)",
                actual, re.IGNORECASE
            ))

            releases.append(Release(
                version=actual,
                url=url,
                filename=filename,
                page_url=url,
                min_required=minimum,
                usable_until=maximum,
                prerelease=prerelease or entry.get("_prerelease", False)
            ))

        return releases, "releases+repository-mkp"

    def _github(self, ref: RepoRef, name: str, token: str | None):
        path = ref.github_style_path
        base = "https://api.github.com" if ref.host == "github.com" else f"https://{ref.host}/api/v3"
        auth = {"Authorization": f"Bearer {token}"} if token else {}
        accept = "application/vnd.github+json"

        resp = self.http.get(f"{base}/repos/{path}/releases?per_page=30", auth, accept)
        if _is_github_rate_limited(resp):
            raise SourceError("GitHub API rate limit exceeded (a token raises it)")
        if resp.status == 404:
            raise SourceError("repository not found (renamed, deleted, or private without credentials)")
        if resp.ok:
            releases = [
                _release(name, r["tag_name"],
                         [(a.get("name"), a.get("browser_download_url")) for a in r.get("assets") or []],
                         r.get("html_url"), bool(r.get("prerelease")))
                for r in resp.json() if isinstance(r, dict) and r.get("tag_name") and not r.get("draft")
            ]
            if releases:
                return releases, "releases"
        resp = self.http.get(f"{base}/repos/{path}/tags?per_page=30", auth, accept)
        if _is_github_rate_limited(resp):
            raise SourceError("GitHub API rate limit exceeded (a token raises it)")
        if not resp.ok:
            raise SourceError(f"GitHub API returned HTTP {resp.status}")
        return [_release(name, t["name"], [], f"https://{ref.host}/{path}/releases/tag/{t['name']}", False)
                for t in resp.json() if isinstance(t, dict) and t.get("name")], "tags"


    def _gitlab_mkp_tree(self, ref, name, token):
        api = f"https://{ref.host}/api/v4"
        auth = {"PRIVATE-TOKEN": token} if token else {}

        def rows(endpoint, params):
            for page in range(1, 101):
                query = urllib.parse.urlencode({
                    **params, "per_page": 100, "page": page
                })
                response = self.http.get_ok(
                    f"{api}/{endpoint}?{query}",
                    auth, "application/json"
                )
                data = response.json()
                if not isinstance(data, list):
                    raise SourceError("Unexpected GitLab response")
                yield from data
                if len(data) < 100:
                    return
            raise SourceError("GitLab pagination limit exceeded")

        matches = [
            project for project in rows("projects", {"search": name})
            if project.get("path_with_namespace") == ref.full_path
        ]

        if len(matches) != 1:
            raise SourceError("GitLab project identity not unique")

        project = matches[0]
        pid = int(project["id"])
        branch = project.get("default_branch")

        if not branch:
            raise SourceError("GitLab project has no default branch")

        commits = self.http.get_ok(
            f"{api}/projects/{pid}/repository/commits?"
            + urllib.parse.urlencode({
                "ref_name": branch, "per_page": 1
            }),
            auth, "application/json"
        ).json()

        if not isinstance(commits, list) or not commits:
            raise SourceError("Cannot resolve GitLab commit")

        commit = commits[0]["id"]

        if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
            raise SourceError("Invalid GitLab commit ID")

        installed_manifest = (
            Path(os.environ["OMD_ROOT"])
            / "var/check_mk/packages" / name
        )

        import ast
        raw = installed_manifest.read_text()
        try:
            local = json.loads(raw)
        except ValueError:
            local = ast.literal_eval(raw)

        author = str(local.get("author") or "").strip()
        if not author:
            raise SourceError("Installed package author unknown")

        releases = []

        for entry in rows(
            f"projects/{pid}/repository/tree",
            {"path": "mkp", "ref": commit}
        ):
            filename = entry.get("name", "")
            path = entry.get("path", "")

            if entry.get("type") != "blob":
                continue
            if path != "mkp/" + filename:
                continue

            version = version_from_filename(filename, name)
            if version is None:
                continue

            encoded = urllib.parse.quote(path, safe="/")
            url = (
                f"https://{ref.host}/{ref.full_path}"
                f"/-/raw/{commit}/{encoded}"
            )

            with tempfile.TemporaryDirectory() as tmp:
                dest = os.path.join(tmp, "candidate.mkp")
                self.http.download(url, dest, auth)
                manifest = read_manifest(dest)

            if manifest.get("name") != name:
                raise SourceError("MKP package name mismatch")

            # BA_MKP_HISTORICAL_AUTHOR_V7
            actual = str(manifest.get("version") or "")
            if not actual or compare_versions(actual, version) != 0:
                raise SourceError("MKP version mismatch")

            installed_version = str(local.get("version") or "").strip()
            if not installed_version:
                raise SourceError("Installed package version unknown")

            if str(manifest.get("author") or "").strip() != author:
                if compare_versions(actual, installed_version) < 0:
                    continue
                raise SourceError("MKP author mismatch")

            minimum = manifest.get("version.min_required")
            maximum = manifest.get("version.usable_until")

            if not compatible(minimum, maximum, self.current):
                continue

            prerelease = bool(re.search(
                r"[-.](?:alpha|beta|rc|dev|pre)(?:[.0-9]|$)",
                actual, re.IGNORECASE
            ))

            releases.append(Release(
                version=actual,
                url=url,
                filename=filename,
                page_url=url,
                min_required=minimum,
                usable_until=maximum,
                prerelease=prerelease
            ))

        return releases, "repository-mkp"

    def _gitlab(self, ref: RepoRef, name: str, token: str | None):

        if ref.host == "thl-cmk.hopto.org" and token is None:
            return self._gitlab_mkp_tree(ref, name, token)
        path = ref.full_path
        base = f"https://{ref.host}/api/v4/projects/{urllib.parse.quote(path, safe='')}"
        auth = {"PRIVATE-TOKEN": token} if token else {}

        resp = self.http.get(f"{base}/releases?per_page=100", auth, "application/json")
        if resp.ok:
            releases = []
            for r in resp.json():
                if not isinstance(r, dict) or not r.get("tag_name"):
                    continue
                links = (r.get("assets") or {}).get("links") or []
                assets = [(link.get("name"), link.get("direct_asset_url") or link.get("url")) for link in links]
                releases.append(_release(name, r["tag_name"], assets,
                                         f"https://{ref.host}/{path}/-/releases/{r['tag_name']}",
                                         bool(r.get("upcoming_release"))))
            if releases:
                return releases, "releases"
        resp = self.http.get(f"{base}/repository/tags?per_page=100", auth, "application/json")
        if resp.status in (401, 403):
            raise SourceError("GitLab API rejected the request (missing/invalid credentials for a private project?)")
        if resp.status == 404:
            raise SourceError("project not found")
        if not resp.ok:
            raise SourceError(f"GitLab API returned HTTP {resp.status}")
        return [_release(name, t["name"], [], f"https://{ref.host}/{path}/-/tags/{t['name']}", False)
                for t in resp.json() if isinstance(t, dict) and t.get("name")], "tags"

    def _gitea(self, ref: RepoRef, name: str, token: str | None):
        path = ref.github_style_path
        base = f"https://{ref.host}/api/v1/repos/{path}"
        auth = {"Authorization": f"token {token}"} if token else {}

        resp = self.http.get(f"{base}/releases?limit=50", auth, "application/json")
        if resp.ok:
            releases = [
                _release(name, r["tag_name"],
                         [(a.get("name"), a.get("browser_download_url")) for a in r.get("assets") or []],
                         r.get("html_url"), bool(r.get("prerelease")))
                for r in resp.json() if isinstance(r, dict) and r.get("tag_name") and not r.get("draft")
            ]
            if releases:
                return releases, "releases"
        resp = self.http.get(f"{base}/tags?limit=50", auth, "application/json")
        if resp.status == 404:
            raise SourceError("repository not found")
        if not resp.ok:
            raise SourceError(f"Gitea API returned HTTP {resp.status}")
        return [_release(name, t["name"], [], f"https://{ref.host}/{path}/releases/tag/{t['name']}", False)
                for t in resp.json() if isinstance(t, dict) and t.get("name")], "tags"

    def _generic_git(self, ref: RepoRef, token: str | None):
        """Any other git server, including an offline one without a REST API - only the git
        protocol has to be reachable. Tags only, so nothing to download."""
        if shutil.which("git") is None:
            raise SourceError("the 'git' command is not available on this server")
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        if not self.verify_tls:
            env["GIT_SSL_NO_VERIFY"] = "true"
        try:
            proc = subprocess.run(
                ["git", "ls-remote", "--tags", "--refs", inject_url_credentials(ref.raw_url, token)],
                capture_output=True, text=True, timeout=self.http.timeout, env=env, check=False)
        except subprocess.TimeoutExpired as exc:
            raise SourceError(f"'git ls-remote' timed out after {self.http.timeout:.0f}s") from exc
        except OSError as exc:
            raise SourceError(f"failed to execute git: {exc}") from exc
        if proc.returncode != 0:
            lines = proc.stderr.strip().splitlines()
            raise SourceError(f"'git ls-remote' failed: {lines[-1] if lines else f'exit code {proc.returncode}'}")
        tags = [line.partition("\t")[2].removeprefix("refs/tags/")
                for line in proc.stdout.splitlines() if "\trefs/tags/" in line]
        return [Release(version=normalize_version(tag)) for tag in tags], "git-tags"


@dataclass
class Result:
    status: str
    source: Source | None = None
    release: Release | None = None
    provider: str | None = None
    provider_detail: str = ""
    message: str = ""
    held_version: str | None = None  # newer version held back by a --pin/--max-bump limit

    @property
    def latest_version(self) -> str | None:
        return self.release.version if self.release else None
