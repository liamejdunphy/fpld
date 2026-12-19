#!/usr/bin/env python3
"""Post the agent's final answer on the issue, or say plainly that it failed.

A run that produced nothing used to exit quietly, which looked the same as
the bot ignoring you. Now it leaves a comment with a link to the run and
fails the job. Stdlib only; uses the gh CLI that GitHub runners ship with.

    python3 .github/scripts/post_reply.py <issue-number> <agent-name>
"""

import json
import os
import subprocess
import sys
from pathlib import Path


def final_answer():
    path = Path(os.environ.get("RUNNER_TEMP", "/home/runner/work/_temp")) / "claude-execution-output.json"
    try:
        entries = json.loads(path.read_text())
    except Exception as e:
        return None, f"no execution log ({e})"
    for entry in reversed(entries):
        if entry.get("type") == "result":
            if entry.get("result") and not entry.get("is_error"):
                return entry["result"], None
            # An error's own words ("Invalid API key", "Credit balance is too low") say more than its subtype.
            why = entry.get("result") or (entry.get("errors") or [None])[0] or entry.get("subtype")
            return None, str(why or "the run ended without an answer").strip()[:300]
    return None, "the run ended without an answer"


def main():
    issue, agent = sys.argv[1], sys.argv[2]
    answer, why = final_answer()
    if answer:
        body = answer
    else:
        body = (f"> ⚠️ **{agent}** didn't produce an answer ({why}). "
                f"[Run log]({os.environ.get('RUN_URL', '')}). Ask again, or check the log "
                f"if it keeps happening.")
    Path("comment.md").write_text(body, encoding="utf-8")
    subprocess.run(["gh", "issue", "comment", issue, "--body-file", "comment.md"], check=True)
    sys.exit(0 if answer else 1)


if __name__ == "__main__":
    main()
