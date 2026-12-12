#!/usr/bin/env python3
"""Collect the agents' gameweek picks from issue comments.

The coach and manager end a gameweek decision with a hidden line:

    <!-- fpld-pick {"gw": 16, "captain": "Haaland", "vice": "Wirtz",
                    "transfers": [{"out": "N.Jackson", "in": "Calvert-Lewin"}], "chip": null} -->

This reads recent issues, keeps every such line posted by a bot account and
merges them into ~/.fpld/agent_picks.json, so the post-gameweek review can
grade the agents next to the brief's own call and what was actually done.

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
OUT = HOME / "agent_picks.json"
PICK = re.compile(r"<!--\s*fpld-pick\s*(\{.*?\})\s*-->", re.S)
ISSUES = 15     # recent issues to scan; older picks are already in the file


def gh(path):
    req = urllib.request.Request(f"{API}/{path}", headers={
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "fpld-collect-picks",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def parse(body):
    """Every well-formed pick in one comment body."""
    out = []
    for raw in PICK.findall(body or ""):
        try:
            p = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(p, dict) or not isinstance(p.get("gw"), int) or not p.get("captain"):
            continue
        moves = [m for m in (p.get("transfers") or [])
                 if isinstance(m, dict) and m.get("out") and m.get("in")]
        out.append({"gw": p["gw"], "captain": str(p["captain"]),
                    "vice": str(p["vice"]) if p.get("vice") else None,
                    "transfers": [{"out": str(m["out"]), "in": str(m["in"])} for m in moves],
                    "chip": str(p["chip"]) if p.get("chip") else None})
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
                # Only the staff's own bot accounts count; anyone can comment on a public repo.
                if (c.get("user") or {}).get("type") != "Bot":
                    continue
                for i, pick in enumerate(parse(c.get("body"))):
                    found[f"{c['id']}-{i}"] = {**pick, "at": c["created_at"], "agent": c["user"]["login"],
                                               "url": c.get("html_url")}
            if len(batch) < 100:
                break
            page += 1
    return found


def main():
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo or not os.environ.get("GH_TOKEN"):
        sys.exit("collect_picks: GH_TOKEN and GITHUB_REPOSITORY are required")
    try:
        saved = json.loads(OUT.read_text()) if OUT.exists() else {}
    except ValueError:
        saved = {}
    new = collect(repo)
    added = len(set(new) - set(saved))
    saved.update(new)
    HOME.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(saved, ensure_ascii=False, indent=1))
    print(f"collect_picks: {len(saved)} pick(s) on record, {added} new")


if __name__ == "__main__":
    main()
