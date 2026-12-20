"""Wake sleeping Streamlit Community Cloud apps with a headless browser.

Free Streamlit apps sleep after 12 hours without a visitor. Plain HTTP requests don't
count as visits and can't press the "get this app back up" button, so this module opens
each app in Chromium (Playwright). The visit itself counts as traffic, which keeps awake
apps from falling asleep; a sleeping app gets its wake button clicked and is rechecked.

Playwright is optional: without it, sleeping apps are reported with a note instead.
"""

from __future__ import annotations

import re
import time
from typing import Callable

from .checker import DOWN, UP, WARN, check_site

WAKE_BUTTON = re.compile(r"get this app back up", re.IGNORECASE)  # "Yes, get this app back up!"
WAKE_WAIT_S = 180     # how long a woken app gets to boot before we give up
RECHECK_EVERY_S = 15


def browser_visit(url: str) -> str:
    """Open url in headless Chromium. Returns 'woke' if a wake button was clicked, else 'visited'."""
    from playwright.sync_api import sync_playwright  # imported lazily: optional dependency

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(8_000)  # let the sleep page or app shell render
            for frame in page.frames:     # the button may sit inside an iframe
                button = frame.get_by_role("button", name=WAKE_BUTTON)
                if button.count():
                    button.first.click(timeout=15_000)
                    page.wait_for_timeout(5_000)
                    return "woke"
            return "visited"
        finally:
            browser.close()


def keep_awake(
    results: list[dict],
    sites: list[dict],
    defaults: dict | None = None,
    visit: Callable[[str], str] = browser_visit,
    recheck: Callable[[dict, dict | None], dict] = check_site,
    wait_s: int = WAKE_WAIT_S,
    every_s: int = RECHECK_EVERY_S,
) -> list[dict]:
    """Visit every site with "wake": "streamlit"; wake and recheck the ones that were down."""
    by_url = {s["url"]: s for s in sites}
    out = []
    for r in results:
        site = by_url.get(r["url"], {})
        if site.get("wake") != "streamlit":
            out.append(r)
            continue
        try:
            action = visit(r["url"])
        except ImportError:
            if r["status"] == DOWN:
                r = {**r, "reason": r["reason"] + " (likely asleep; auto-wake needs Playwright)"}
            out.append(r)
            continue
        except Exception as err:
            print(f"browser visit failed for {r['url']}: {err}")
            if r["status"] == DOWN:
                r = {**r, "reason": r["reason"] + f" (likely asleep; wake attempt failed: {type(err).__name__})"}
            out.append(r)
            continue

        if r["status"] != DOWN:
            out.append(r)  # was up; the visit just counted as traffic
            continue

        # It was down: give it time to boot, then recheck.
        deadline = time.monotonic() + wait_s
        fresh = r
        while time.monotonic() < deadline:
            time.sleep(every_s)
            fresh = recheck(site, defaults)
            if fresh["status"] != DOWN:
                break
        if fresh["status"] == DOWN:
            note = "asleep and did not wake" if action == "woke" else "down; no wake button found"
            out.append({**fresh, "reason": f"{fresh['reason']} ({note} after {wait_s}s)"})
        else:
            out.append({**fresh, "status": WARN, "woken": True, "reason": "was asleep; woken up automatically"})
    return out


__all__ = ["keep_awake", "browser_visit", "UP", "WARN", "DOWN"]
