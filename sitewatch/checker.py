"""Check one website: reachability, HTTP status, response time, keyword and SSL expiry."""

from __future__ import annotations

import http.cookiejar
import socket
import ssl
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlparse

UP, WARN, DOWN = "up", "warn", "down"
USER_AGENT = "Mozilla/5.0 (compatible; SiteWatch/1.0; +https://github.com)"
MAX_BODY = 2 * 1024 * 1024  # read at most 2 MB when looking for a keyword

DEFAULTS = {
    "timeout_s": 15,
    "slow_ms": 5000,
    "retries": 1,
    "expect_status": [200, 399],  # inclusive range [low, high]
    "ssl_warn_days": 14,
    "keyword": None,
    "keyword_exact": False,  # True: the whole (trimmed) body must equal keyword
    "check_url": None,       # fetch this instead of url (e.g. a health endpoint); url is still shown
}


def _status_ok(code: int, expect) -> bool:
    low, high = expect
    return low <= code <= high


def _fetch(url: str, timeout: float, want_body: bool):
    """Return (status_code, elapsed_ms, body_text_or_None). Raises on network errors."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    # A fresh cookie jar per fetch: some hosts (e.g. Streamlit Cloud) set a cookie during a
    # redirect and loop forever without it.
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    start = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            code = resp.status
            body = resp.read(MAX_BODY).decode("utf-8", "replace") if want_body else None
    except urllib.error.HTTPError as err:  # 4xx/5xx still means the server answered
        code, body = err.code, None
    elapsed = int((time.perf_counter() - start) * 1000)
    return code, elapsed, body


def ssl_days_left(url: str, timeout: float) -> int | None:
    """Days until the site's TLS certificate expires, or None for plain http."""
    parts = urlparse(url)
    if parts.scheme != "https":
        return None
    host, port = parts.hostname, parts.port or 443
    ctx = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            not_after = tls.getpeercert()["notAfter"]
    expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(not_after), tz=timezone.utc)
    return (expires - datetime.now(timezone.utc)).days


def _describe_error(err: Exception) -> str:
    if isinstance(err, urllib.error.URLError):
        err = err.reason if isinstance(err.reason, Exception) else err
    if isinstance(err, (socket.timeout, TimeoutError)):
        return "timed out"
    if isinstance(err, socket.gaierror):
        return "DNS lookup failed"
    if isinstance(err, ssl.SSLCertVerificationError):
        return f"SSL certificate error: {err.verify_message}"
    if isinstance(err, ConnectionRefusedError):
        return "connection refused"
    return f"{type(err).__name__}: {err}"[:200]


def check_site(site: dict, defaults: dict | None = None) -> dict:
    cfg = {**DEFAULTS, **(defaults or {}), **site}
    url = cfg["check_url"] or cfg["url"]
    result = {
        "name": cfg.get("name") or urlparse(url).hostname or url,
        "url": cfg["url"],
        "status": UP,
        "code": None,
        "ms": None,
        "reason": "",
        "ssl_days": None,
    }

    last_error = None
    for attempt in range(int(cfg["retries"]) + 1):
        try:
            code, ms, body = _fetch(url, cfg["timeout_s"], bool(cfg["keyword"]))
            result["code"], result["ms"] = code, ms
            last_error = None
            if _status_ok(code, cfg["expect_status"]):
                break
        except Exception as err:  # network-level failure; retry once
            last_error = err
        if attempt < int(cfg["retries"]):
            time.sleep(2)

    if last_error is not None:
        result.update(status=DOWN, reason=_describe_error(last_error))
        return result
    if result["code"] == 429:  # server is up but throttling us; don't page as an outage
        result.update(status=WARN, reason="HTTP 429 (rate limited; site is responding)")
        return result
    if not _status_ok(result["code"], cfg["expect_status"]):
        result.update(status=DOWN, reason=f"HTTP {result['code']}")
        return result
    if cfg["keyword"]:
        if cfg["keyword_exact"]:
            found = body is not None and body.strip() == cfg["keyword"]
        else:
            found = body is not None and cfg["keyword"] in body
        if not found:
            result.update(status=DOWN, reason=f"expected '{cfg['keyword']}' not found")
            return result

    warnings = []
    if result["ms"] > cfg["slow_ms"]:
        warnings.append(f"slow ({result['ms']} ms > {cfg['slow_ms']} ms)")
    try:
        days = ssl_days_left(url, cfg["timeout_s"])
        result["ssl_days"] = days
        if days is not None and days < cfg["ssl_warn_days"]:
            warnings.append(f"SSL expires in {days} days")
    except Exception as err:
        warnings.append(f"SSL check failed: {_describe_error(err)}")
    if warnings:
        result.update(status=WARN, reason="; ".join(warnings))
    return result


def check_all(sites: list[dict], defaults: dict | None = None, workers: int = 10) -> list[dict]:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda s: check_site(s, defaults), sites))
