#!/usr/bin/env python3
"""Write the issue's comment thread to context/thread.md for the agents.

The slash-command workflows only hand the agent the triggering comment and
the issue body, so every reply used to start from scratch. This fetches the
whole thread (and any images attached to it) so the agent can read what has
already been said and what the user has already told it.

Stdlib only. Needs GH_TOKEN, GITHUB_REPOSITORY and ISSUE_NUMBER in the env.
"""

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

API = "https://api.github.com"
OUT = Path("context")
MAX_BOT_CHARS = 3000      # earlier bot replies are context, not the question
MAX_IMAGES = 8
IMG_SRC = re.compile(r'<img[^>]+src="([^"]+)"')


def gh(path):
    req = urllib.request.Request(f"{API}/{path}", headers={
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
        # full+json adds body_html, whose image URLs are pre-signed
        "Accept": "application/vnd.github.full+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "fpld-thread-context",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_comments(repo, number):
    out, page = [], 1
    while True:
        batch = gh(f"repos/{repo}/issues/{number}/comments?per_page=100&page={page}")
        out.extend(batch)
        if len(batch) < 100:
            return out
        page += 1


def download(url, dest):
    """Image URLs from body_html are signed, so no auth header is sent."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "fpld-thread-context"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
            ctype = r.headers.get("Content-Type", "")
        if not data or len(data) > 8_000_000:
            return None
        ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
               "image/webp": ".webp"}.get(ctype.split(";")[0].strip(), ".png")
        dest = dest.with_suffix(ext)
        dest.write_bytes(data)
        return dest
    except Exception as e:  # an unreadable image must not sink the whole run
        print(f"  image download failed: {e}", file=sys.stderr)
        return None


def render(comments):
    """Return markdown for the thread. Downloads images as a side effect."""
    img_dir = OUT / "images"
    lines = ["# Conversation thread", "",
             "Oldest first. The last comment is the one you are answering; "
             "everything above it is what has already been said.", ""]
    n_img = 0
    for i, c in enumerate(comments, 1):
        user = (c.get("user") or {}).get("login", "?")
        is_bot = user.endswith("[bot]")
        body = (c.get("body") or "").strip()
        if is_bot and "Price Alert" in body[:200]:
            lines += [f"## {i}. {user} — {c.get('created_at', '')}", "",
                      "_(automated price alert, omitted)_", ""]
            continue
        if is_bot and len(body) > MAX_BOT_CHARS:
            body = body[:MAX_BOT_CHARS] + "\n\n_(truncated)_"
        lines += [f"## {i}. {user} — {c.get('created_at', '')}", "", body, ""]
        if is_bot:
            continue
        for src in IMG_SRC.findall(c.get("body_html") or ""):
            if n_img >= MAX_IMAGES:
                break
            img_dir.mkdir(parents=True, exist_ok=True)
            saved = download(src.replace("&amp;", "&"), img_dir / f"comment{i}-{n_img + 1}")
            if saved:
                n_img += 1
                lines += [f"_Image attached to this comment saved at `{saved}` — "
                          f"open it with the Read tool._", ""]
            else:
                lines += ["_An image was attached to this comment but could not be "
                          "downloaded. Say so and ask what it shows._", ""]
    return "\n".join(lines)


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    number = os.environ["ISSUE_NUMBER"]
    OUT.mkdir(exist_ok=True)
    comments = fetch_comments(repo, number)
    (OUT / "thread.md").write_text(render(comments), encoding="utf-8")
    print(f"Wrote {OUT / 'thread.md'} ({len(comments)} comments)")


if __name__ == "__main__":
    main()
