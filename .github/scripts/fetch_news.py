#!/usr/bin/env python3
"""Fetch dated football news for the scout, without a search engine.

The scout's web search in the GitHub runner has returned only pages from
earlier seasons. RSS feeds carry a publication date on every item, so
this script reads a few, keeps what is recent and relevant, and writes
context/news.md for the prompt builder to include.

An item is kept if it is under four days old and either names a player
in the squad or the brief's call, or comes from a Premier League feed and
reads like team news (injury, ruled out, press conference and so on). Never fatal: a feed that fails is
listed as failed and the scout carries on.

Run from the repository root. Reads data/brief.json. Stdlib only.
"""

import json
import re
import ssl
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path

sys.path.insert(0, ".")
from fpld_brief import norm

FEEDS = [
    ("BBC Sport, Premier League", "https://feeds.bbci.co.uk/sport/football/premier-league/rss.xml"),
    ("BBC Sport, football", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
    ("The Guardian, Premier League", "https://www.theguardian.com/football/premierleague/rss"),
]
MAX_AGE = timedelta(days=4)
MAX_ITEMS = 40
TEAM_NEWS = re.compile(
    r"injur|ruled out|doubt|fitness|team news|press conference|suspen|sidelined|hamstring|"
    r"knock|scan|return|line-?up|miss(es)? |out for|set to start|rested|rotat", re.I)
UA = "Mozilla/5.0 fpld (personal use)"


def parse_feed(xml_text, source):
    """Items of an RSS feed as dicts: title, text, link, when (UTC or None)."""
    items = []
    for it in ET.fromstring(xml_text).iter("item"):
        get = lambda tag: (it.findtext(tag) or "").strip()
        try:
            when = parsedate_to_datetime(get("pubDate"))
            when = when.astimezone(timezone.utc) if when.tzinfo else when.replace(tzinfo=timezone.utc)
        except Exception:
            when = None
        text = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", get("description")))).strip()
        items.append({"source": source, "title": unescape(get("title")), "text": text[:400],
                      "link": get("link"), "when": when})
    return items


def names_to_watch(brief):
    """Normalised surnames of the squad and the players in the call."""
    names = [p["name"] for p in brief.get("squad") or []]
    rec = brief.get("recommendation") or {}
    for move in rec.get("transfers") or []:
        names += [move["in"]["name"], move["out"]["name"]]
    out = set()
    for n in names:
        k = norm(n.split(".")[-1])   # "B.Fernandes" -> "fernandes"
        if len(k) > 3:
            out.add(k)
    return out


def select(items, names, now):
    """Recent items worth the scout's attention, newest first, no repeats.
    Each gains `players`: the watched names it mentions."""
    seen, keep = set(), []
    for it in items:
        if it["when"] is None or not timedelta(0) <= now - it["when"] <= MAX_AGE:
            continue
        key = norm(it["title"])
        if key in seen:
            continue
        seen.add(key)
        body = norm(f"{it['title']} {it['text']}")
        players = sorted(n for n in names if re.search(rf"\b{re.escape(n)}\b", body))
        league = "Premier League" in it["source"]
        if players or (league and TEAM_NEWS.search(f"{it['title']} {it['text']}")):
            keep.append(dict(it, players=players))
    keep.sort(key=lambda it: (not it["players"], -it["when"].timestamp()))
    return keep[:MAX_ITEMS]


def render(items, failed, now):
    L = [f"Fetched {now:%A %-d %B %Y, %H:%M} UTC from news feeds. Every item carries its publication "
         "date; nothing here is older than four days.", ""]
    if failed:
        L += ["Feeds that could not be read: " + "; ".join(failed) + ".", ""]
    if not items:
        L += ["No recent item mentions your players or reads like team news."]
    for it in items:
        tag = f" **[{', '.join(it['players'])}]**" if it["players"] else ""
        L.append(f"- {it['when']:%a %-d %b %H:%M} · {it['source']}{tag}: **{it['title']}** {it['text']} ({it['link']})")
    return "\n".join(L) + "\n"


def main():
    now = datetime.now(timezone.utc)
    try:
        brief = json.loads(Path("data/brief.json").read_text(encoding="utf-8"))
    except Exception:
        brief = {}
    items, failed = [], []
    for source, url in FEEDS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30, context=ssl.create_default_context()) as r:
                got = parse_feed(r.read().decode("utf-8", errors="replace"), source)
            items += got
            print(f"  {source}: {len(got)} items")
        except Exception as e:
            failed.append(f"{source} ({type(e).__name__})")
            print(f"  {source}: failed ({type(e).__name__}: {e})")
    kept = select(items, names_to_watch(brief), now)
    Path("context").mkdir(exist_ok=True)
    Path("context/news.md").write_text(render(kept, failed, now), encoding="utf-8")
    print(f"Wrote context/news.md: {len(kept)} of {len(items)} items kept, "
          f"{sum(1 for it in kept if it['players'])} naming your players")


if __name__ == "__main__":
    main()
