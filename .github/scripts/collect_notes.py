#!/usr/bin/env python3
"""Save the staff's reports from the brief issues as data for the web app.

The agents answer as comments on the daily brief's GitHub issue. This reads
the newest brief issues, keeps the comments the five staff bots posted, and
writes a short version of each to ~/.fpld/staff_notes.json, newest first:

    [{"who": "coach", "when": "Sat 12 Dec 13:01", "at": "2026-12-12T13:01:50Z",
      "about": "inbox", "text": "My pick: I'm backing the call in full. ...",
      "url": "https://github.com/.../issues/144#issuecomment-...", "issue": 144}]

The web app's Office shows them in the staff inbox with a link to the full
comment. Stdlib only. GITHUB_REPOSITORY names the repo (default: the origin
remote). GH_TOKEN is optional on a public repo.
"""

import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

API = "https://api.github.com"
HOME = Path(os.environ.get("FPLD_HOME", Path.home() / ".fpld"))
OUT = HOME / "staff_notes.json"
ISSUES = 6      # newest brief issues to read
LABELS = {"daily-brief", "deadline-pack"}   # the labels the daily run gives a brief issue
KEEP = 12       # notes kept, newest first
LENGTH = 200    # most characters of each report shown in the inbox
ENOUGH = 90     # stop adding paragraphs once the opening is this long

# The name each agent signs with on its first line, and the word in its bot account's login.
STAFF = {"coach": ("Pep Talk", "coach"), "scout": ("Radar", "radar"), "gaffer": ("Gaffer", "gaffer"),
         "analyst": ("Dossier", "dossier"), "quant": ("Moneyball", "moneyball")}


def gh(path):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "fpld-collect-notes"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    with urllib.request.urlopen(urllib.request.Request(f"{API}/{path}", headers=headers), timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def repo_name():
    if os.environ.get("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    try:
        url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return None
    m = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?$", url)
    return m.group(1) if m else None


def who_wrote(login, body):
    """Which of the five staff a bot comment is from, or None."""
    first = (body or "").lstrip().split("\n", 1)[0]
    for who, (name, word) in STAFF.items():
        if f"**{name}**" in first:
            return who
    for who, (name, word) in STAFF.items():
        if word in (login or "").lower():
            return who
    return None


def plain(text):
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)      # [label](link) -> label
    text = re.sub(r"[*_`]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def summary(body, limit=LENGTH):
    """The opening of a report as plain text: its first paragraph or two, without the signature, headings or tables."""
    body = re.sub(r"<!--.*?-->", "", body or "", flags=re.S)
    parts = []
    for para in re.split(r"\n\s*\n", body):
        lines = [ln for ln in para.strip().split("\n")
                 if ln.strip() and not re.match(r"\s*(>|#|\||---)", ln)]
        para = plain(" ".join(re.sub(r"^\s*[-*]\s+", "", ln) for ln in lines))
        if para:
            parts.append(para)
        if len(" ".join(parts)) >= ENOUGH:
            break
    text = " ".join(parts)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:stop + 1] if stop > limit // 2 else cut.rsplit(" ", 1)[0] + "…"


def note(comment, issue):
    user = comment.get("user") or {}
    # Only the staff's own bot accounts count; anyone can comment on a public repo.
    if user.get("type") != "Bot":
        return None
    body = comment.get("body") or ""
    who = who_wrote(user.get("login"), body)
    first = body.lstrip().split("\n", 1)[0]
    # A failure notice or an automatic price alert is not a report.
    if not who or "didn't produce an answer" in body or "Price Alert" in first:
        return None
    text = summary(body)
    if not text:
        return None
    at = comment["created_at"]
    when = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
    return {"who": who, "when": f"{when:%a} {when.day} {when:%b %H:%M}", "at": at, "about": "inbox",
            "text": text, "url": comment.get("html_url"), "issue": issue}


def collect(repo):
    notes = []
    issues = gh(f"repos/{repo}/issues?state=all&sort=created&direction=desc&per_page=40")
    briefs = [i for i in issues if "pull_request" not in i and LABELS & {l["name"] for l in i.get("labels", [])}]
    for issue in briefs[:ISSUES]:
        if not issue.get("comments"):
            continue
        page = 1
        while True:
            batch = gh(f"repos/{repo}/issues/{issue['number']}/comments?per_page=100&page={page}")
            notes += [n for n in (note(c, issue["number"]) for c in batch) if n]
            if len(batch) < 100:
                break
            page += 1
    notes.sort(key=lambda n: n["at"], reverse=True)
    return notes[:KEEP]


def main():
    repo = repo_name()
    if not repo:
        sys.exit("collect_notes: set GITHUB_REPOSITORY, or run inside a clone with an origin remote")
    notes = collect(repo)
    HOME.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(notes, ensure_ascii=False, indent=1))
    print(f"collect_notes: {len(notes)} staff report(s) saved")


if __name__ == "__main__":
    main()
