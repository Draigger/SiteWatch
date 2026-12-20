"""Build and send the ntfy push notification."""

from __future__ import annotations

import os
import urllib.request

from .checker import DOWN, UP, WARN

ICON = {DOWN: "🔴", WARN: "🟠", UP: "🟢"}


def build_message(results: list[dict], previous: dict[str, str], notify_all_ok: bool = False):
    """Return (title, body, priority, tags) or None when nothing needs sending.

    previous maps url -> status from the last run, used to report recoveries.
    """
    down = [r for r in results if r["status"] == DOWN]
    warn = [r for r in results if r["status"] == WARN]
    recovered = [r for r in results if r["status"] == UP and previous.get(r["url"]) in (DOWN, WARN)]

    if not (down or warn or recovered):
        if not notify_all_ok:
            return None
        return (f"All {len(results)} sites up", "Every site passed its checks.", 2, "white_check_mark")

    lines = []
    for r in down + warn:
        lines.append(f"{ICON[r['status']]} {r['name']}: {r['reason']}\n   {r['url']}")
    for r in recovered:
        lines.append(f"{ICON[UP]} {r['name']}: recovered ({r['ms']} ms)")

    parts = []
    if down:
        parts.append(f"{len(down)} down")
    if warn:
        parts.append(f"{len(warn)} warning")
    if recovered:
        parts.append(f"{len(recovered)} recovered")
    title = "SiteWatch: " + ", ".join(parts)

    if down:
        priority, tags = 5, "rotating_light"
    elif warn and all(r.get("woken") for r in warn):
        priority, tags = 2, "zzz"  # only auto-woken apps: quiet note, nothing to do
    elif warn:
        priority, tags = 4, "warning"
    else:
        priority, tags = 3, "white_check_mark"
    return title, "\n".join(lines), priority, tags


def send_ntfy(title: str, body: str, priority: int, tags: str, click: str | None = None) -> bool:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        print("NTFY_TOPIC not set; skipping push.")
        return False
    # Actions passes unset variables as "", so fall back on empty too, not only on missing.
    server = (os.environ.get("NTFY_SERVER", "").strip() or "https://ntfy.sh").rstrip("/")
    headers = {"Title": title, "Priority": str(priority), "Tags": tags}
    if click:
        headers["Click"] = click
    token = os.environ.get("NTFY_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{server}/{topic}", data=body.encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        print(f"ntfy: HTTP {resp.status}")
        return 200 <= resp.status < 300
