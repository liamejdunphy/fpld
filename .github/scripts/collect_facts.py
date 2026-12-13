#!/usr/bin/env python3
"""Collect the scout's typed facts from issue comments.

The scout ends a report with a hidden line saying how likely each player it
has dated news on is to start:

    <!-- fpld-facts {"gw": 16, "facts": [{"player": "Gvardiol", "start": 0.4, "weeks": 1,
                     "why": "manager said his minutes are being managed",
                     "source": "BBC Sport", "date": "2026-12-11"}]} -->

This reads recent issues, keeps every such line posted by the scout's bot
account and merges them into ~/.fpld/scout_facts.json. The brief checks each
fact (gameweek, player, date, source) and feeds the valid ones into the
model before it makes the call, so the same facts always give the same call.

Stdlib only. Needs GH_TOKEN and GITHUB_REPOSITORY in the env.
"""

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

API = "https://api.github.com"
HOME = Path(os.environ.get("FPLD_HOME", Path.home() / ".fpld"))
OUT = HOME / "scout_facts.json"
FACTS = re.compile(r"<!--\s*fpld-facts\s*(\{.*?\})\s*-->", re.S)
ISSUES = 15     # recent issues to scan; older facts are already in the file
KEEP_GWS = 3    # gameweeks of facts kept on file


def gh(path):
    req = urllib.request.Request(f"{API}/{path}", headers={
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "fpld-collect-facts",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def is_scout(comment):
    """Only the scout's own bot account may state facts; anyone can comment on a public repo."""
    user = comment.get("user") or {}
    if user.get("type") != "Bot":
        return False
    first = (comment.get("body") or "").lstrip().split("\n", 1)[0]
    return "radar" in (user.get("login") or "").lower() or "**Radar**" in first


def parse(body):
    """Every well-formed facts line in one comment body, as {"gw", "facts"}. Values are checked by the brief."""
    out = []
    for raw in FACTS.findall(body or ""):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict) or not isinstance(d.get("gw"), int) or not isinstance(d.get("facts"), list):
            continue
        facts = [f for f in d["facts"] if isinstance(f, dict) and f.get("player")]
        out.append({"gw": d["gw"], "facts": facts})
    return out


def collect(repo):
    found = {}
    issues = gh(f"repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page={ISSUES}")
    for issue in issues:
        if "pull_request" in issue or not issue.get("comments"):
            continue
        page = 1
        while True:
            batch = gh(f"repos/{repo}/issues/{issue['number']}/comments?per_page=100&page={page}")
            for c in batch:
                if not is_scout(c):
                    continue
                for i, block in enumerate(parse(c.get("body"))):
                    found[f"{c['id']}-{i}"] = {**block, "at": c["created_at"], "agent": c["user"]["login"],
                                               "url": c.get("html_url")}
            if len(batch) < 100:
                break
            page += 1
    return found


def main():
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo or not os.environ.get("GH_TOKEN"):
        sys.exit("collect_facts: GH_TOKEN and GITHUB_REPOSITORY are required")
    try:
        saved = json.loads(OUT.read_text()) if OUT.exists() else {}
    except ValueError:
        saved = {}
    new = collect(repo)
    added = len(set(new) - set(saved))
    saved.update(new)
    if saved:
        newest = max(b["gw"] for b in saved.values())
        saved = {k: b for k, b in saved.items() if b["gw"] > newest - KEEP_GWS}
    HOME.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(saved, ensure_ascii=False, indent=1))
    print(f"collect_facts: {len(saved)} set(s) of facts on record, {added} new")


if __name__ == "__main__":
    main()
