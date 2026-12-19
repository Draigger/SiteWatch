"""Persist results: status/latest.json, status/history.csv and the README status table."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .notify import ICON

START, END = "<!-- STATUS:START -->", "<!-- STATUS:END -->"


def load_previous(latest_path: Path) -> dict[str, str]:
    try:
        data = json.loads(latest_path.read_text(encoding="utf-8"))
        return {r["url"]: r["status"] for r in data.get("results", [])}
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        return {}


def save_latest(latest_path: Path, checked_at: str, results: list[dict]) -> None:
    latest_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"checked_at": checked_at, "results": results}
    latest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def append_history(history_path: Path, checked_at: str, results: list[dict]) -> None:
    new = not history_path.exists()
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        if new:
            writer.writerow(["checked_at", "name", "url", "status", "code", "ms", "ssl_days", "reason"])
        for r in results:
            writer.writerow([checked_at, r["name"], r["url"], r["status"], r["code"], r["ms"], r["ssl_days"], r["reason"]])


def render_table(checked_at: str, results: list[dict]) -> str:
    rows = [
        f"_Last checked: {checked_at}_",
        "",
        "| | Site | HTTP | Response | SSL days left | Notes |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        ms = f"{r['ms']} ms" if r["ms"] is not None else "–"
        ssl_days = r["ssl_days"] if r["ssl_days"] is not None else "–"
        note = (r["reason"] or "OK").replace("|", "\\|")
        rows.append(f"| {ICON[r['status']]} | [{r['name']}]({r['url']}) | {r['code'] or '–'} | {ms} | {ssl_days} | {note} |")
    return "\n".join(rows)


def update_readme(readme_path: Path, table: str) -> bool:
    try:
        text = readme_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    if START not in text or END not in text:
        return False
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    readme_path.write_text(f"{head}{START}\n{table}\n{END}{tail}", encoding="utf-8")
    return True
