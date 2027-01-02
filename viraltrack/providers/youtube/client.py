"""HTTP client for the adopted YouTube foundation (youtube-niche-finder).

ViralTrack talks to niche-finder only through its documented HTTP API
(upstream docs/http-api.md, generated from the code and checked in its CI).
It never imports niche-finder modules, so the foundation can be upgraded or
replaced without touching ViralTrack's domain.

Reads use only routes marked "free" (no YouTube quota). Writes are limited to
the documented collection routes in WRITE_ROUTES; read-only batch POSTs are
limited to READ_POST_ROUTES; any other POST is refused before a request is
made. ViralTrack never calls YouTube itself: the foundation does, under its
own quota enforcement.
"""
from __future__ import annotations

import math
import random
import time
from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from viraltrack.domain import (
    NotFound,
    ProviderAuthFailed,
    ProviderCredentialsMissing,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
    QuotaExhausted,
    RateLimited,
)

PROVIDER_ID = "youtube"

# The only routes ViralTrack may POST to (upstream docs/http-api.md,
# "Collection (spends YouTube quota)").
WRITE_ROUTES = frozenset({"/api/collect/channel", "/api/collect/niche", "/api/refresh"})

# Documented free read-only POST routes (do not spend YouTube quota).
READ_POST_ROUTES = frozenset({"/api/videos/history"})
READ_RETRY_BACKOFF_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 3600

# niche-finder refuses a write without a JSON body or this header (CSRF guard).
CLIENT_HEADER = {"X-NF-Client": "viraltrack"}

# 403 answers that are a plan or mode refusal, not a credentials problem.
_REFUSALS = {"PlanLimit", "FeatureOff", "ReadOnlyView"}


class FoundationClient:
    def __init__(
        self,
        base_url: str,
        api_token: str | None = None,
        timeout_seconds: float = 20,
        http_client: httpx.Client | None = None,
        collect_timeout_seconds: float = 120,
        *,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random.random,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        retry_backoff_seconds: float = READ_RETRY_BACKOFF_SECONDS,
    ):
        # niche-finder defaults to Russian (NF_DEFAULT_LOCALE=ru) for hints and errors.
        headers = {"Accept": "application/json", "X-NF-Locale": "en"}
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(timeout=timeout_seconds)
        self._timeout = timeout_seconds
        self._collect_timeout = collect_timeout_seconds
        self._base_url = base_url.rstrip("/")
        self._headers = headers
        self._sleep = sleep
        self._jitter = jitter
        self._clock = clock
        if (
            isinstance(retry_backoff_seconds, bool)
            or not isinstance(retry_backoff_seconds, (int, float))
            or not math.isfinite(retry_backoff_seconds)
            or retry_backoff_seconds < 0
        ):
            raise ValueError("retry_backoff_seconds must be a finite number >= 0")
        self._retry_backoff = float(retry_backoff_seconds)

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def get(self, path: str, params: dict | None = None) -> dict:
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        return self._send("GET", path, params=clean)

    def post(self, path: str, body: dict) -> dict:
        if path not in WRITE_ROUTES:
            raise ValueError(f"{path} is not a documented collection route")
        clean = {k: v for k, v in body.items() if v is not None}
        # One attempt only: a timed-out POST may already have spent YouTube quota.
        return self._send("POST", path, json=clean, headers=CLIENT_HEADER,
                          timeout=self._collect_timeout)

    def post_read(self, path: str, body: dict, *, timeout: float | None = None) -> dict:
        if path not in READ_POST_ROUTES:
            raise ValueError(f"{path} is not a documented read-only POST route")
        if timeout is not None and (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("timeout must be a positive finite number")
        clean = {k: v for k, v in body.items() if v is not None}
        req_timeout = self._timeout if timeout is None else timeout
        for attempt in range(2):
            try:
                return self._send_once(
                    "POST", path, json=clean, headers=CLIENT_HEADER, timeout=req_timeout
                )
            except ProviderError as exc:
                if attempt == 0 and _is_retryable_read_error(exc):
                    jitter = max(0.0, min(1.0, float(self._jitter())))
                    delay = self._retry_backoff * (1.0 + jitter)
                    if delay > 0:
                        self._sleep(delay)
                    continue
                raise
        raise AssertionError("unreachable")  # pragma: no cover

    def _send(self, method: str, path: str, params: dict | None = None, json: dict | None = None,
              headers: dict | None = None, timeout=httpx.USE_CLIENT_DEFAULT) -> dict:
        return self._send_once(method, path, params=params, json=json,
                               headers=headers, timeout=timeout)

    def _send_once(self, method: str, path: str, params: dict | None = None, json: dict | None = None,
                   headers: dict | None = None, timeout=httpx.USE_CLIENT_DEFAULT) -> dict:
        try:
            resp = self._http.request(method, f"{self._base_url}{path}", params=params, json=json,
                                      headers={**self._headers, **(headers or {})}, timeout=timeout)
        except (httpx.ReadTimeout, httpx.WriteTimeout) as exc:
            # The request was (or may have been) delivered: the foundation can still finish it.
            raise ProviderTimeout(
                PROVIDER_ID,
                f"client timeout after waiting for {method} {path}; this is NOT a confirmed failure: "
                "the foundation may still complete the operation and a collection may already have "
                "spent quota. It was not retried. Check /api/health before trying again.",
                outcome_unknown=True) from exc
        except (httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise ProviderTimeout(
                PROVIDER_ID, f"client timeout connecting to the foundation at {self._base_url}; "
                "the request was not delivered", outcome_unknown=False) from exc
        except httpx.TransportError as exc:
            raise ProviderUnavailable(PROVIDER_ID,
                                      f"foundation unreachable at {self._base_url}: {exc}") from exc
        if resp.status_code >= 400:
            raise _error(resp, path, now=self._clock())
        try:
            body = resp.json()
        except ValueError as exc:
            raise ProviderError(PROVIDER_ID, f"{path} returned non-JSON",
                                resp.status_code) from exc
        if not isinstance(body, dict):
            raise ProviderError(PROVIDER_ID, f"{path} returned unexpected JSON", resp.status_code)
        return body


def _is_retryable_read_error(exc: ProviderError) -> bool:
    if isinstance(exc, ProviderTimeout):
        return not exc.outcome_unknown and isinstance(exc.__cause__, httpx.ConnectTimeout)
    return type(exc) is ProviderError and exc.status == 503


def _error(resp: httpx.Response, path: str, now: datetime | None = None) -> ProviderError:
    status = resp.status_code
    body = _body(resp)
    kind = body.get("error") if isinstance(body.get("error"), str) else None
    detail = body.get("detail") if isinstance(body.get("detail"), str) else None
    if status == 404:
        return NotFound(PROVIDER_ID, detail or f"{path} not found", 404)
    if status == 428:
        return ProviderCredentialsMissing(
            PROVIDER_ID, "the foundation has no YOUTUBE_API_KEY configured", 428)
    if status == 429:
        if kind == "QuotaExceeded":
            return QuotaExhausted(PROVIDER_ID, detail or "YouTube quota exhausted", 429)
        return RateLimited(PROVIDER_ID, detail or "the foundation asked to wait", 429,
                           retry_after=_retry_after(resp, body, now=now))
    if status in (401, 403) and kind not in _REFUSALS:
        return ProviderAuthFailed(PROVIDER_ID, "foundation refused the request "
                                  "(set VT_YOUTUBE_FOUNDATION_TOKEN in multi-user mode)", status)
    return ProviderError(PROVIDER_ID, detail or f"HTTP {status}", status)


def _body(resp: httpx.Response) -> dict:
    try:
        body = resp.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _retry_after(resp: httpx.Response, body: dict, now: datetime | None = None) -> int | None:
    candidates = ((True, resp.headers.get("Retry-After")), (False, body.get("retryAfter")))
    for is_header, value in candidates:
        if value is None or isinstance(value, bool):
            continue
        if isinstance(value, int):
            if value >= 0:
                return min(MAX_RETRY_AFTER_SECONDS, value)
            continue
        if not isinstance(value, str):
            continue
        text = value.strip()
        if not text:
            continue
        if text.isascii() and text.isdigit():
            stripped = text.lstrip("0")
            if len(stripped) > len(str(MAX_RETRY_AFTER_SECONDS)):
                return MAX_RETRY_AFTER_SECONDS
            try:
                return min(MAX_RETRY_AFTER_SECONDS, int(stripped or "0"))
            except (TypeError, ValueError, OverflowError):
                return MAX_RETRY_AFTER_SECONDS
        if not is_header:
            continue
        try:
            dt = parsedate_to_datetime(text)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ref_now = (
                datetime.now(timezone.utc)
                if now is None
                else (
                    now.replace(tzinfo=timezone.utc)
                    if now.tzinfo is None
                    else now.astimezone(timezone.utc)
                )
            )
            delta = (dt - ref_now).total_seconds()
            return min(MAX_RETRY_AFTER_SECONDS, max(0, math.ceil(delta)))
        except (TypeError, ValueError, OverflowError):
            continue
    return None
