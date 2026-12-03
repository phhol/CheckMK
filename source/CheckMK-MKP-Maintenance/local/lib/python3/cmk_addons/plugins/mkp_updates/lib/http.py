# Copyright (C) 2026 Christian Wirtz <doc@snowheaven.de>
# License: GPL-2.0-only, see LICENSE in the repository root.
"""Minimal HTTP client on top of urllib (no third-party dependency)."""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass, field

USER_AGENT = "checkmk-mkp-maintenance (+https://gitlab.thatsallmine.de/checkmk1/checkmk_mkp-maintenance)"


class SourceError(RuntimeError):
    """An update source couldn't be queried or returned nothing usable."""


@dataclass
class Response:
    status: int
    body: bytes = b""
    headers: dict = field(default_factory=dict)

    def header(self, name: str) -> str | None:
        for key, value in self.headers.items():
            if key.lower() == name.lower():
                return value
        return None

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self):
        try:
            return json.loads(self.body)
        except ValueError as exc:
            raise SourceError(f"invalid JSON response: {exc}") from exc


class Http:
    def __init__(self, timeout: float = 30, verify_tls: bool = True, user_agent: str = USER_AGENT):
        self.timeout = timeout
        self.user_agent = user_agent
        self._context = None if verify_tls else ssl._create_unverified_context()  # noqa: S323

    def _request(self, url: str, auth: dict | None, accept: str | None):
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        if accept:
            req.add_header("Accept", accept)
        for key, value in (auth or {}).items():
            # unredirected: a credential must never follow a redirect to another host
            req.add_unredirected_header(key, value)
        return req

    def get(self, url: str, auth: dict | None = None, accept: str | None = None,
            timeout: float | None = None) -> Response:
        """GET a URL. HTTP error statuses are returned, not raised - callers decide what a
        404 or a rate-limit 403 means. Network errors raise SourceError."""
        try:
            with urllib.request.urlopen(self._request(url, auth, accept), timeout=timeout or self.timeout,
                                        context=self._context) as resp:
                return Response(resp.status or 200, resp.read(), dict(resp.headers.items()))
        except urllib.error.HTTPError as exc:
            return Response(exc.code, exc.read() if exc.fp else b"", dict(exc.headers.items()))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise SourceError(f"cannot fetch {url}: {getattr(exc, 'reason', exc)}") from exc

    def get_ok(self, url: str, auth: dict | None = None, accept: str | None = None) -> Response:
        resp = self.get(url, auth, accept)
        if not resp.ok:
            raise SourceError(f"HTTP {resp.status} for {url}")
        return resp

    def download(self, url: str, dest: str, auth: dict | None = None) -> None:
        tmp = dest + ".part"
        try:
            with urllib.request.urlopen(self._request(url, auth, None), timeout=self.timeout,
                                        context=self._context) as resp, open(tmp, "wb") as fh:
                while chunk := resp.read(65536):
                    fh.write(chunk)
            os.replace(tmp, dest)
        except urllib.error.HTTPError as exc:
            raise SourceError(f"HTTP {exc.code} for {url}") from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise SourceError(f"cannot download {url}: {getattr(exc, 'reason', exc)}") from exc
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
