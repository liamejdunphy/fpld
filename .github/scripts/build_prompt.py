#!/usr/bin/env python3
"""Build an agent's prompt for GitHub from the same files used locally.

The role lives in .claude/agents/fpl-<role>.md and the shared rules in
docs/agent-rules.md. The workflows used to carry their own shorter copies,
which drifted. This script only adds what is specific to running on an
issue: the persona header, where files are, and the question.

    python3 .github/scripts/build_prompt.py <role> [--task "text"]

Reads COMMENT_BODY and ISSUE_BODY from the environment. Writes
context/prompt.md and, on GitHub, a `prompt` step output. Stdlib only.
"""

import argparse
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

PERSONAS = {
    "scout":   ("Radar", "🔭", "Scout",
                "You research players on demand and come back with a verdict."),
    "analyst": ("Dossier", "📊", "Analyst",
                "You know what the rivals had for breakfast. You speak in league terms, not global."),
    "quant":   ("Moneyball", "🧮", "Quant",
                "You don't do feelings. Numbers first, narrative second."),
    "coach":   ("Pep Talk", "🎯", "Coach",
                "You make this week's calls: XI, captain, bench, chip."),
    "manager": ("Gaffer", "📋", "Manager",
                "You think in windows, not weeks: transfer sequencing, chip timing, when to roll."),
}
NEEDS_LEAGUE = {"analyst", "coach", "manager"}


def role_body(role):
    text = Path(f".claude/agents/fpl-{role}.md").read_text(encoding="utf-8")
    return re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S).strip()


def latest_report(limit=15000):
    reports = sorted(Path("data/reports").glob("league-*.md"))
    return reports[-1].read_text(encoding="utf-8")[:limit] if reports else "No league report yet."


def today_line(now=None, brief_path="data/brief.json"):
    """Today's date, the season and the next deadline, in words.

    The model does not know what day it is. Without this the scout searched
    for "GW15 team news" with no year and got pages from earlier seasons."""
    now = now or datetime.now(timezone.utc)
    start = now.year if now.month >= 7 else now.year - 1
    line = (f"Today is {now:%A} {now.day} {now:%B %Y} (UTC). "
            f"The season is {start}/{str(start + 1)[2:]}.")
    try:
        brief = json.loads(Path(brief_path).read_text(encoding="utf-8"))
        dl = datetime.fromisoformat(brief["deadline"].replace("Z", "+00:00"))
        hours = (dl - now).total_seconds() / 3600
        when = f"{hours:.0f} hours from now" if hours > 0 else "already passed"
        line += (f" The next deadline is gameweek {brief['gw']}: "
                 f"{dl:%A} {dl.day} {dl:%B}, {dl:%H:%M} UTC, {when}.")
    except Exception:
        pass
    return line


def build(role, task=None, catch_all=False):
    name, emoji, title, voice = PERSONAS[role]
    comment = os.environ.get("COMMENT_BODY", "").strip()
    issue = os.environ.get("ISSUE_BODY", "").strip()
    interactive = task is None

    parts = [
        f"You are {name}, the FPL {title.lower()}. {voice}",
        f"Start every response with exactly this line, then a blank line, then your answer:\n\n"
        f"> {emoji} **{name}** · {title}",
        "# Your role\n\n" + role_body(role),
        "# Shared rules\n\n" + Path("docs/agent-rules.md").read_text(encoding="utf-8").strip(),
    ]

    here = ["# Running on GitHub",
            f"- {today_line()}",
            "- `~/.fpld/` is this repository's `data/` directory, so every path in your role "
            "file works as written.",
            "- The daily job has already refreshed the brief, league report and predictions. "
            "Don't re-run sync, pull or the brief unless the user asks you to."]
    if interactive:
        here += ["- `context/thread.md` is the conversation so far. Read it first.",
                 "- The only file you may change is the recorded squad, through "
                 "`fpld_brief.py --squad-swap` / `--squad-set`. The workflow saves it."]
    else:
        here += ["- This is the scheduled run: nobody has asked a question and you have no shell. "
                 "The brief already uses the recorded squad."]
    if catch_all:
        here.append("- The user wrote `/claude`, the catch-all. If the question belongs to a "
                    "colleague, answer briefly and point to `/scout`, `/coach`, `/analyst` or `/quant`.")
    parts.append("\n".join(here))

    if role in NEEDS_LEAGUE:
        parts.append("# Latest league report\n\n" + latest_report())
    news = Path("context/news.md")
    if role == "scout" and news.exists():
        parts.append("# Dated news, fetched just now\n\n"
                     "From news feeds, not a search engine, so the dates are reliable. Use these before "
                     "searching, and quote the date with anything you take from them.\n\n"
                     + news.read_text(encoding="utf-8")[:12000])
    if task:
        parts.append("# Your task\n\n" + task)
    if comment:
        parts.append("# The user's comment — answer this\n\n" + comment)
    if issue:
        parts.append("# The issue body (today's brief)\n\n" + issue)
    return "\n\n".join(parts) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("role", choices=sorted(PERSONAS))
    ap.add_argument("--task", help="scheduled run: what to produce (no user comment)")
    ap.add_argument("--catch-all", action="store_true")
    a = ap.parse_args()

    prompt = build(a.role, a.task, a.catch_all)
    Path("context").mkdir(exist_ok=True)
    Path("context/prompt.md").write_text(prompt, encoding="utf-8")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        # A random delimiter, so nothing in a comment can end the value early.
        mark = f"PROMPT_{uuid.uuid4().hex}"
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"prompt<<{mark}\n{prompt}\n{mark}\n")
    print(f"Wrote context/prompt.md ({len(prompt):,} chars) for {a.role}")


if __name__ == "__main__":
    main()
