#!/usr/bin/env python3
"""Decide whether this run of the daily workflow should write a brief.

GitHub starts scheduled runs late, sometimes by many hours, so the brief
no longer has one fixed time. The workflow wakes every hour and this
script says yes at most twice a day:

  - the first run of the day (from 05:00 UTC) that finds no brief for today
  - one run 1 to 3.5 hours before the next deadline, when team news from
    the press conferences is out, unless a brief was written inside that
    window already

A run someone started by hand always goes ahead, unless it was started
with gated=true: that is the outside scheduler standing in for GitHub's
schedule, and the workflow passes it here as a scheduled run. The 21:00
schedule is the price alert and never writes a brief.

Reads EVENT and SCHEDULE from the environment and data/brief.json.
Writes run_brief and reason to GITHUB_OUTPUT. Stdlib only.
"""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

FIRST_HOUR = 5
WINDOW = (1.0, 3.5)   # hours before the deadline


def parse(stamp):
    try:
        t = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def decide(event, schedule, now, brief, brief_today):
    """(run, reason). `brief` is brief.json as a dict, or {}."""
    if event != "schedule":
        return True, "started by hand"
    if schedule == "0 21 * * *":
        return False, "price alert schedule"
    deadline = parse(brief.get("deadline") or "")
    if deadline:
        hours = (deadline - now).total_seconds() / 3600
        if WINDOW[0] < hours <= WINDOW[1]:
            written = parse(brief.get("written") or "")
            if written is None or written < deadline - timedelta(hours=WINDOW[1]):
                return True, f"deadline run, {hours:.1f}h before the deadline"
            return False, "deadline run already done"
    if not brief_today and now.hour >= FIRST_HOUR:
        return True, "first brief today"
    return False, "today's brief exists" if brief_today else "too early"


def main():
    now = datetime.now(timezone.utc)
    try:
        brief = json.loads(Path("data/brief.json").read_text(encoding="utf-8"))
    except Exception:
        brief = {}
    today = Path(f"data/briefs/{now:%Y-%m-%d}.md").exists()
    run, reason = decide(os.environ.get("EVENT", ""), os.environ.get("SCHEDULE", ""), now, brief, today)
    print(f"run_brief={'true' if run else 'false'} ({reason})")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"run_brief={'true' if run else 'false'}\nreason={reason}\n")


if __name__ == "__main__":
    main()
