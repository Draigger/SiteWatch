# SiteWatch

Checks a list of websites three times a day with GitHub Actions and sends a push notification to your phone (via [ntfy](https://ntfy.sh)) when any site is down or misbehaving. Free, no server, no dependencies: plain Python standard library.

## Current status

<!-- STATUS:START -->
_Last checked: 2026-12-28 12:17 UTC_

| | Site | HTTP | Response | SSL days left | Notes |
|---|---|---|---|---|---|
| 🟢 | [Portfolio (sumitsinghsolutions.com)](https://sumitsinghsolutions.com) | 200 | 1184 ms | 53 | OK |
| 🟢 | [Hopp link-in-bio](https://hopp.bio/sumitsinghsolutions) | 200 | 415 ms | 38 | OK |
| 🟢 | [SS Waves MP3 Player](https://ss-waves-mp3player.netlify.app/) | 200 | 456 ms | 81 | OK |
| 🟢 | [AI Employee Roster Generator](https://ai-employee-roster-generator.netlify.app/) | 200 | 447 ms | 81 | OK |
| 🟠 | [Ask Your Book (Streamlit)](https://ask-your-book.streamlit.app/) | 200 | 303 ms | 72 | was asleep; woken up automatically |
| 🟠 | [AI Shark Tank Investor (Streamlit)](https://ai-shark-tank-investor.streamlit.app/) | 200 | 235 ms | 72 | was asleep; woken up automatically |
| 🟠 | [Jarvis Human-in-the-Loop (Streamlit)](https://jarvis-human-in-the-loop.streamlit.app/) | 200 | 223 ms | 72 | was asleep; woken up automatically |
<!-- STATUS:END -->

## What it checks

| Check | Result if it fails |
|---|---|
| Site unreachable, DNS failure, timeout (retried once) | 🔴 down |
| HTTP status outside the expected range (default 200–399) | 🔴 down |
| Expected `keyword` missing from the page (optional) | 🔴 down |
| Response slower than `slow_ms` (default 5000 ms) | 🟠 warning |
| SSL certificate expires within `ssl_warn_days` (default 14) | 🟠 warning |
| HTTP 429: site is up but rate-limiting the checker | 🟠 warning |
| Streamlit app asleep (`wake: "streamlit"`): woken automatically | 🟠 quiet note |
| Streamlit app asleep and won't wake within 3 minutes | 🔴 down |

You get **one push per run** listing only the failing sites, plus a 🟢 "recovered" line when a site comes back. Down = urgent priority (breaks through quiet mode), warning = high, recovery = normal, auto-woken app only = low (no sound).

## Setup (about 5 minutes)

1. **Phone:** install the ntfy app ([Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy) / [iOS](https://apps.apple.com/app/ntfy/id1625396347)), tap **+**, and subscribe to a long random topic name, e.g. `sitewatch-k7f3q9x2`. Anyone who knows the name can read it, so don't use something guessable.
2. **Sites:** edit `sites.json` (see below).
3. **GitHub:** push this folder to a new repository, then in *Settings → Secrets and variables → Actions*:
   - Secret `NTFY_TOPIC` = your topic name
   - Variables `COMMIT_NAME` / `COMMIT_EMAIL` (your noreply email) so status commits count on your contribution graph
4. **Test:** *Actions → Website check → Run workflow*, tick **Only send a test push**, and run. A "SiteWatch: test alert" should arrive on your phone within seconds.

Optional: `NOTIFY_ALL_OK=true` (variable) for an "all good" push every run; `NTFY_TOKEN` (secret) / `NTFY_SERVER` (variable) for a protected or self-hosted ntfy.

## sites.json

```json
{
  "defaults": { "timeout_s": 15, "slow_ms": 5000, "retries": 1, "expect_status": [200, 399], "ssl_warn_days": 14 },
  "sites": [
    { "name": "My shop", "url": "https://myshop.com", "keyword": "Add to cart" },
    { "name": "API health", "url": "https://api.myshop.com/health", "slow_ms": 2000 },
    { "name": "Admin (login wall)", "url": "https://admin.myshop.com", "expect_status": [200, 403] }
  ]
}
```

Any default can be overridden per site. Two extra per-site options:

- `check_url`: fetch a different URL (such as a health endpoint) while alerts and the table still show `url`. Streamlit Cloud apps are checked through `/~/+/_stcore/health`, which answers `ok` when the app server is running.
- `keyword_exact: true`: the whole response body must equal `keyword`, not just contain it.
- `wake: "streamlit"`: free Streamlit Community Cloud apps sleep after 12 hours without a visitor, and plain HTTP checks don't count as visits. With this option every run also opens the app in headless Chromium (Playwright), which counts as a visit. If the app was asleep, it clicks the wake button, waits up to 3 minutes and rechecks: you get a quiet 🟠 "woken up automatically" note, or an urgent 🔴 alert if it won't wake. Playwright is only needed for this option; it's installed in the workflow.

## Run locally

```bash
python -m sitewatch --dry-run           # check and print the alert, send/write nothing
NTFY_TOPIC=your-topic python -m sitewatch   # real run: push + update status/ and this README
python -m unittest discover -s tests -v
```

## Schedule

Runs three times a day: 03:37, 09:57 and 15:37 UTC (09:07 / 15:27 / 21:07 IST). Change the `cron` lines in `.github/workflows/check.yml`. GitHub may start scheduled runs a few minutes late.

Results are kept in `status/latest.json` and `status/history.csv`.
