"""Entry point: python -m sitewatch [--sites sites.json] [--dry-run]"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import report
from .checker import check_all
from .notify import ICON, build_message, send_ntfy
from .waker import keep_awake

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check websites and push alerts via ntfy.")
    parser.add_argument("--sites", default=str(ROOT / "sites.json"), help="path to the sites config")
    parser.add_argument("--dry-run", action="store_true", help="print the alert; do not send or write files")
    parser.add_argument("--test-alert", action="store_true", help="only send a test push to confirm ntfy works")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to cp1252 and choke on emoji
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.test_alert:
        sent = send_ntfy("SiteWatch: test alert", "If you can read this, phone alerts are working.", 4, "test_tube")
        return 0 if sent else 1

    config = json.loads(Path(args.sites).read_text(encoding="utf-8"))
    sites = [s for s in config.get("sites", []) if s.get("url")]
    if not sites:
        print("No sites configured.")
        return 1

    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    results = check_all(sites, config.get("defaults"))
    if any(s.get("wake") for s in sites):
        results = keep_awake(results, sites, config.get("defaults"))
    for r in results:
        print(f"{ICON[r['status']]} {r['status']:<4} {r['name']:<25} code={r['code']} ms={r['ms']} {r['reason']}")

    latest = ROOT / "status" / "latest.json"
    previous = report.load_previous(latest)
    notify_all_ok = os.environ.get("NOTIFY_ALL_OK", "").lower() in ("1", "true", "yes")
    message = build_message(results, previous, notify_all_ok)

    if message is None:
        print("All sites healthy; no notification.")
    elif args.dry_run:
        title, body, priority, tags = message
        print(f"\n--- would send (priority {priority}, tags {tags}) ---\n{title}\n{body}")
    else:
        try:
            send_ntfy(*message)
        except Exception as err:  # never lose the status update because a push failed
            print(f"ntfy push failed: {err}", file=sys.stderr)

    if not args.dry_run:
        report.save_latest(latest, checked_at, results)
        report.append_history(ROOT / "status" / "history.csv", checked_at, results)
        report.update_readme(ROOT / "README.md", report.render_table(checked_at, results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
