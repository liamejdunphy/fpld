#!/usr/bin/env python3
"""
fpld_brief.py — a daily Fantasy Premier League briefing.

Reads the public FPL API, diffs against yesterday, and writes a dated
Markdown brief with PROPOSED moves. It never writes anything to FPL:
the API is read-only, so every suggestion needs you to apply it by hand.

Stdlib only. Python 3.9+.

    python3 fpld_brief.py --init          # create config.json
    python3 fpld_brief.py                 # write today's brief
    python3 fpld_brief.py --print         # also dump it to the terminal
"""

import argparse
import json
import os
import ssl
import sys
import urllib.error
import re
import unicodedata
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from statistics import mean

API = "https://fantasy.premierleague.com/api"
HOME = Path(os.environ.get("FPLD_HOME", Path.home() / ".fpld"))
CONFIG = HOME / "config.json"
STATE = HOME / "state.json"
PLAYERS = HOME / "players.json"
OVERRIDE = HOME / "squad_override.json"
DECISIONS = HOME / "decisions.json"
SCORECARD = HOME / "scorecard.json"
PURCHASES = HOME / "purchase_prices.json"
TITLE_LOG = HOME / "title_race.json"
PRICE_LOG = HOME / "price_log.json"
AGENT_PICKS = HOME / "agent_picks.json"
SCOUT_FACTS = HOME / "scout_facts.json"   # what the scout said about who starts, from collect_facts.py
ODDS = HOME / "odds.json"
BRIEFS = HOME / "briefs"
FIXTURES = HOME / "fixtures.md"
UA = "Mozilla/5.0 fpld (personal use)"

DEFAULT_CONFIG = {
    "team_id": 0,
    "league_id": 0,
    "horizon": 5,
    "watchlist": [],
    "_comment": (
        "team_id: from your FPL 'Points' page URL /entry/<ID>/. "
        "league_id: from your mini-league URL /leagues/<ID>/standings/. "
        "horizon: how many gameweeks ahead to score fixtures. "
        "watchlist: player surnames you want tracked even if unowned."
    ),
}

POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
STATUS = {
    "a": None, "d": "Doubtful", "i": "Injured",
    "s": "Suspended", "u": "Unavailable", "n": "Not in squad",
}


# ---------------------------------------------------------------- fetching

def get(path, optional=False):
    url = f"{API}/{path}"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if optional and e.code in (403, 404):
            return None
        raise SystemExit(f"FPL API returned {e.code} for {url}. "
                         f"{'Check your team_id/league_id.' if e.code == 404 else 'Try again shortly.'}")
    except Exception as e:
        if optional:
            return None
        raise SystemExit(f"Couldn't reach the FPL API ({e}). Check your connection.")


# Letters Unicode decomposition won't handle: these are distinct characters,
# not a base letter plus a diacritic, so NFKD drops them entirely.
TRANSLIT = str.maketrans({"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "å": "a", "Å": "a",
                          "ß": "ss", "đ": "d", "Đ": "d", "ł": "l", "Ł": "l",
                          "ı": "i", "ŋ": "n", "þ": "th", "ð": "d"})


def norm(s):
    """Strip accents, punctuation and case so 'Dúbravka' matches 'Dubravka'
    and 'Ødegaard' matches 'Odegaard'."""
    s = str(s).translate(TRANSLIT)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def num(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- player map

def save_player_map(boot):
    """Write a local name→id map from bootstrap data. Called on every run."""
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    entries = {}
    for e in boot["elements"]:
        pid = e["id"]
        web = e.get("web_name", "")
        full = f"{e.get('first_name', '')} {e.get('second_name', '')}".strip()
        entries[str(pid)] = {
            "web_name": web,
            "full_name": full,
            "club": teams.get(e["team"], "?"),
            "pos": POS.get(e.get("element_type"), "?"),
            "price": num(e.get("now_cost")) / 10,
            # FPL's key for the player's photo; the web app's portraits use it.
            "code": e.get("code"),
        }
    prev_count = 0
    if PLAYERS.exists():
        try:
            prev_count = len(json.loads(PLAYERS.read_text()))
        except Exception:
            pass
    PLAYERS.write_text(json.dumps(entries, ensure_ascii=False, indent=1))
    new_count = len(entries)
    added = new_count - prev_count if prev_count else 0
    return added


def load_player_map():
    """Load the local name map. Returns None if it doesn't exist yet."""
    if not PLAYERS.exists():
        return None
    try:
        return json.loads(PLAYERS.read_text())
    except Exception:
        return None


def find_in_map(pmap, query):
    """Search the local player map by name. Returns list of matches."""
    k = norm(query)
    hits = []
    for pid, info in pmap.items():
        if k in norm(info["web_name"]) or k in norm(info["full_name"]):
            hits.append({**info, "id": int(pid)})
    return sorted(hits, key=lambda x: -x["price"])


# ---------------------------------------------------------------- model

def build(boot, fixtures, horizon):
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    events = boot.get("events", [])

    nxt = next((e for e in events if e.get("is_next")), None)
    cur = next((e for e in events if e.get("is_current")), None)
    upcoming = nxt["id"] if nxt else (cur["id"] + 1 if cur else 1)
    deadline = nxt.get("deadline_time") if nxt else None

    # Fixture difficulty per club over the horizon.
    window = range(upcoming, upcoming + horizon)
    runs = {tid: [] for tid in teams}
    for f in fixtures:
        ev = f.get("event")
        if ev not in window:
            continue
        h, a = f.get("team_h"), f.get("team_a")
        if h in runs:
            runs[h].append({"gw": ev, "opp": teams.get(a, "?"), "home": True, "fdr": f.get("team_h_difficulty", 3)})
        if a in runs:
            runs[a].append({"gw": ev, "opp": teams.get(h, "?"), "home": False, "fdr": f.get("team_a_difficulty", 3)})
    for tid in runs:
        runs[tid].sort(key=lambda x: x["gw"])

    # Detect double and blank gameweeks per team in the horizon window.
    doubles = {}  # {gw: [short_name, ...]}
    blanks_by_gw = {}  # {gw: [short_name, ...]}
    for gw in window:
        for tid, short in teams.items():
            count = sum(1 for x in runs[tid] if x["gw"] == gw)
            if count >= 2:
                doubles.setdefault(gw, []).append(short)
            elif count == 0:
                blanks_by_gw.setdefault(gw, []).append(short)

    cal = calendar(fixtures, teams, upcoming)

    players = {}
    for e in boot["elements"]:
        tid = e["team"]
        run = runs.get(tid, [])
        fdrs = [x["fdr"] for x in run]
        players[e["id"]] = {
            "id": e["id"],
            "name": e.get("web_name", "?"),
            "full": f"{e.get('first_name','')} {e.get('second_name','')}".strip(),
            "pos": POS.get(e.get("element_type"), "?"),
            "club": teams.get(tid, "?"),
            "team_id": tid,
            "price": num(e.get("now_cost")) / 10,
            "points": num(e.get("total_points")),
            "form": num(e.get("form")),
            "ppg": num(e.get("points_per_game")),
            "owned": num(e.get("selected_by_percent")),
            "minutes": num(e.get("minutes")),
            "status": e.get("status", "a"),
            "news": (e.get("news") or "").strip(),
            "news_added": e.get("news_added"),
            "chance": e.get("chance_of_playing_next_round"),
            "xgi90": num(e.get("expected_goal_involvements_per_90")),
            "defcon": num(e.get("defensive_contribution")),
            "duty": {k: e.get(f) for k, f in (("pens", "penalties_order"), ("free kicks", "direct_freekicks_order"),
                                              ("corners", "corners_and_indirect_freekicks_order")) if e.get(f)},
            "net_transfers": num(e.get("transfers_in_event")) - num(e.get("transfers_out_event")),
            "run": run,
            "fdr": mean(fdrs) if fdrs else 3.0,
            "blanks": max(0, horizon - len(run)),
        }
    return {"teams": teams, "players": players, "gw": upcoming, "deadline": deadline,
            "finished": cur["id"] if cur else 0,
            "doubles": doubles, "blanks_by_gw": blanks_by_gw, "calendar": cal}


CAL_GRID = 10   # gameweeks shown fixture by fixture in the app


def calendar(fixtures, teams, upcoming):
    """Blank and double gameweeks for the rest of the season, from FPL's own
    fixture list. A club with no match in a gameweek blanks, one with two
    doubles; a match with no gameweek (postponed, or moved for a cup tie) is
    listed as waiting for a date, because it will make a double somewhere.
    Keys are gameweeks as strings, as they come back from JSON. The next
    CAL_GRID gameweeks are also kept fixture by fixture for the app."""
    weeks = list(range(upcoming, 39))
    count = {short: {g: 0 for g in weeks} for short in teams.values()}
    grid = {short: {g: [] for g in weeks[:CAL_GRID]} for short in teams.values()}
    unscheduled = []
    for f in fixtures:
        ev, h, a = f.get("event"), f.get("team_h"), f.get("team_a")
        if h not in teams or a not in teams:
            continue
        if ev is None:
            if not f.get("finished"):
                unscheduled.append([teams[h], teams[a]])
            continue
        if ev < upcoming or ev > 38:
            continue
        for tid, opp, home, fdr in ((h, a, True, f.get("team_h_difficulty", 3)),
                                    (a, h, False, f.get("team_a_difficulty", 3))):
            count[teams[tid]][ev] += 1
            if ev in grid[teams[tid]]:
                grid[teams[tid]][ev].append({"opp": teams[opp], "home": home, "fdr": fdr})
    doubles = {str(g): sorted(c for c in count if count[c][g] >= 2) for g in weeks}
    blanks = {str(g): sorted(c for c in count if count[c][g] == 0) for g in weeks}
    return {"from": upcoming,
            "doubles": {g: c for g, c in doubles.items() if c},
            "blanks": {g: c for g, c in blanks.items() if c},
            "unscheduled": sorted(unscheduled),
            "grid": {club: [{"gw": g, "fixtures": fx} for g, fx in sorted(by.items())]
                     for club, by in sorted(grid.items())}}


def calendar_changes(cal, old, gw):
    """What moved in the calendar since the last brief, in words."""
    if not cal or old is None:
        return []
    out = []
    for kind, word, gone_word in (("doubles", "double", "no longer play twice"),
                                  ("blanks", "blank", "no longer blank")):
        now_k, old_k = cal.get(kind, {}), old.get(kind, {})
        for g in sorted(set(now_k) | set(old_k), key=int):
            if int(g) < gw:
                continue
            new = sorted(set(now_k.get(g, [])) - set(old_k.get(g, [])))
            gone = sorted(set(old_k.get(g, [])) - set(now_k.get(g, [])))
            if new:
                out.append(f"GW{g}: new {word} for {', '.join(new)}")
            if gone:
                out.append(f"GW{g}: {', '.join(gone)} {gone_word}")
    lost = {tuple(x) for x in cal.get("unscheduled", [])} - {tuple(x) for x in old.get("unscheduled", [])}
    for h, a in sorted(lost):
        out.append(f"{h} v {a} has lost its date (postponed, or moved for a cup tie)")
    return out


def render_calendar(cal, changes, last=38):
    if not cal:
        return []
    L = ["## Blank and double gameweeks", ""]
    if changes:
        L += ["**Changed since the last brief:** " + "; ".join(changes) + ".", ""]
    weeks = sorted(set(cal["doubles"]) | set(cal["blanks"]), key=int)
    for g in weeks:
        parts = []
        if g in cal["doubles"]:
            parts.append(f"**double** for {', '.join(cal['doubles'][g])}")
        if g in cal["blanks"]:
            parts.append(f"**blank** for {', '.join(cal['blanks'][g])}")
        L.append(f"- GW{g}: " + "; ".join(parts))
    if cal["unscheduled"]:
        L.append("- Waiting for a date: " + ", ".join(f"{h} v {a}" for h, a in cal["unscheduled"])
                 + ". Each will make a double for both clubs when FPL places it.")
    if not weeks and not cal["unscheduled"]:
        L.append(f"_None from GW{cal['from']} to GW{last}: every club plays once a gameweek and every match has a "
                 f"date. Fixtures move when cup ties clash; a change shows here the morning after FPL makes it._")
    L.append("")
    return L


POS_QUOTA = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
CHIP_NAMES = {"wildcard": "Wildcard", "freehit": "Free Hit",
              "bboost": "Bench Boost", "3xc": "Triple Captain"}


def load_override(gw):
    """The squad you (or an agent) recorded for the upcoming gameweek.

    The public API only shows a gameweek's picks after its deadline, so
    transfers made during the week are invisible to it. The override fills
    that gap and expires by itself: it is tied to one gameweek and ignored
    once that deadline has passed and the API has caught up."""
    if not OVERRIDE.exists():
        return None
    try:
        ov = json.loads(OVERRIDE.read_text())
    except Exception:
        return None
    if ov.get("gw") != gw or not ov.get("players"):
        return None
    return ov


def squad_ids(cfg, model):
    """Best available view of your 15 as element ids.
    Returns (ids, source, api_ids) — api_ids is what the last scored
    gameweek's picks said, for working out how many moves the override made."""
    tid, gw = cfg["team_id"], model["gw"]
    api_ids, api_gw = [], None
    for g in (gw - 1, gw - 2):
        if g < 1:
            break
        picks = get(f"entry/{tid}/event/{g}/picks/", optional=True)
        if picks and picks.get("picks"):
            api_ids, api_gw = [p["element"] for p in picks["picks"]], g
            break

    ov = load_override(gw)
    if ov and all(i in model["players"] for i in ov["players"]):
        when = str(ov.get("updated", ""))[:10]
        return list(ov["players"]), f"squad_override.json (recorded {when} for GW{gw})", api_ids

    if api_ids:
        # Transfers already confirmed for the upcoming gameweek, when the API
        # exposes them (it usually doesn't until the deadline).
        pending = 0
        ids = list(api_ids)
        for t in get(f"entry/{tid}/transfers/", optional=True) or []:
            if t.get("event") == gw and t.get("element_out") in ids:
                ids[ids.index(t["element_out"])] = t["element_in"]
                pending += 1
        src = f"API (GW{api_gw} picks)"
        if pending:
            src += f" + {pending} transfer(s) made since"
        else:
            src += (" — transfers made since that deadline are not visible; "
                    "record them with --squad-swap")
        return ids, src, api_ids
    return [], "unknown", []


def free_transfers(history, upcoming):
    """Free transfers available for the upcoming gameweek, replayed from the
    entry history. One banked per gameweek, capped at five; a Wildcard or
    Free Hit week neither spends nor banks any."""
    chips = {c.get("event"): c.get("name") for c in history.get("chips", [])}
    ft = 1
    for h in sorted(history.get("current", []), key=lambda x: x.get("event", 0)):
        ev = h.get("event", 0)
        if ev >= upcoming:
            break
        if ev <= 1 or chips.get(ev) in ("wildcard", "freehit"):
            continue
        ft = min(5, max(0, ft - int(num(h.get("event_transfers")))) + 1)
    return ft


def chips_left(history, upcoming):
    """Chips still unused in the current half (first set dies at GW19)."""
    lo, hi = (1, 19) if upcoming <= 19 else (20, 38)
    used = {c.get("name") for c in history.get("chips", [])
            if lo <= (c.get("event") or 0) <= hi}
    return [label for key, label in CHIP_NAMES.items() if key not in used]


def sell_price(bought, now):
    """FPL's rule: you keep half of any rise, rounded down to £0.1m, and
    take all of any fall."""
    b, n = round(bought * 10), round(now * 10)
    return (b + (n - b) // 2) / 10 if n > b else n / 10


def sell(p):
    """What selling this player raises: his selling price when it is known
    (your own players), otherwise his current price."""
    return p.get("sell", p["price"])


def purchase_prices(cfg, model, ids, api_ids, history, transfers):
    """What you paid for each of your 15, from public data.

    A player you bought is priced by his latest transfer in (Free Hit weeks
    are skipped: that squad is handed back). A player you have held since
    your first gameweek is priced at his value that week, read once from
    his match history and cached. One who is in the recorded squad but in
    neither place was bought since the last deadline, so today's price is
    what you paid. Returns {id: (bought, how)}; how is None when unknown."""
    free_hit = {c.get("event") for c in (history or {}).get("chips", []) if c.get("name") == "freehit"}
    bought = {}
    for t in sorted(transfers or [], key=lambda t: (t.get("event") or 0, str(t.get("time", "")))):
        if t.get("event") in free_hit or t.get("element_in_cost") is None:
            continue
        bought[t["element_in"]] = (t["element_in_cost"] / 10, f"bought GW{t.get('event')}")
    events = [c.get("event") for c in (history or {}).get("current", []) if c.get("event")]
    first = min(events) if events else 1
    cache = _load(PURCHASES)
    if cache.get("team_id") != cfg["team_id"] or cache.get("first_gw") != first:
        cache = {"team_id": cfg["team_id"], "first_gw": first, "prices": {}}
    out, changed = {}, False
    for i in ids:
        p = model["players"].get(i)
        if not p:
            continue
        if i in bought:
            out[i] = bought[i]
        elif api_ids and i not in api_ids:
            out[i] = (p["price"], "bought since the last deadline")
        else:
            if str(i) not in cache["prices"]:
                summary = get(f"element-summary/{i}/", optional=True) or {}
                rows = [h for h in summary.get("history", []) if h.get("value")]
                at = [h for h in rows if h.get("round") == first] or sorted(rows, key=lambda h: h.get("round", 99))[:1]
                if at:
                    cache["prices"][str(i)] = at[0]["value"] / 10
                    changed = True
            start = cache["prices"].get(str(i))
            out[i] = (start, f"held since GW{first}") if start is not None else (p["price"], None)
    if changed:
        PURCHASES.write_text(json.dumps(cache, indent=1))
    return out


def squad_state(cfg, model, ids, api_ids):
    """Free transfers, bank and chips — the facts every transfer decision
    needs and the brief never used to state. The override wins where it
    says something; the rest is derived from the public entry history."""
    gw = model["gw"]
    state = {"free_transfers": None, "ft_source": None, "bank": None,
             "bank_source": None, "chips": None}
    history = get(f"entry/{cfg['team_id']}/history/", optional=True)
    made = len(set(ids) - set(api_ids)) if api_ids else 0
    if history:
        state["free_transfers"] = max(0, free_transfers(history, gw) - made)
        state["ft_source"] = ("transfer history" + (f", less {made} already made" if made else ""))
        cur = sorted(history.get("current", []), key=lambda x: x.get("event", 0))
        if cur and not made:
            state["bank"] = num(cur[-1].get("bank")) / 10
            state["bank_source"] = f"at the GW{cur[-1].get('event')} deadline"
        state["chips"] = chips_left(history, gw)

    # Selling prices, so every budget below is what the app would give you.
    transfers = get(f"entry/{cfg['team_id']}/transfers/", optional=True) or []
    unknown = 0
    for i, (paid, how) in purchase_prices(cfg, model, ids, api_ids, history, transfers).items():
        p = model["players"][i]
        p["bought"], p["sell"] = paid, sell_price(paid, p["price"])
        unknown += how is None
    mine = [model["players"][i] for i in ids if i in model["players"]]
    state["squad_sell"] = round(sum(sell(p) for p in mine), 1)
    state["squad_now"] = round(sum(p["price"] for p in mine), 1)
    state["sell_unknown"] = unknown
    if made and state["bank"] is None and history:
        # Transfers the API already shows for this gameweek say what they cost.
        pending = [t for t in transfers if t.get("event") == gw]
        cur = sorted(history.get("current", []), key=lambda x: x.get("event", 0))
        if cur and len(pending) == made and all(t.get("element_out_cost") is not None for t in pending):
            spent = sum(t["element_in_cost"] - t["element_out_cost"] for t in pending)
            state["bank"] = (num(cur[-1].get("bank")) - spent) / 10
            state["bank_source"] = f"GW{cur[-1].get('event')} bank less {made} transfer(s) made since"
    ov = load_override(gw)
    if ov:
        if ov.get("free_transfers") is not None:
            state["free_transfers"], state["ft_source"] = ov["free_transfers"], "as recorded"
        if ov.get("bank") is not None:
            state["bank"], state["bank_source"] = ov["bank"], "as recorded"
    return state


def squad_of(cfg, model):
    """Your 15. Override, then API, then config fallback.
    Returns (squad, source, api_ids)."""
    ids, source, api_ids = squad_ids(cfg, model)
    if ids:
        return [model["players"][i] for i in ids if i in model["players"]], source, api_ids

    names = cfg.get("squad_fallback") or []
    if names:
        out, missed = [], []
        by_web = {norm(p["name"]): p for p in model["players"].values()}
        by_full = {norm(p["full"]): p for p in model["players"].values()}
        for raw in names:
            k = norm(raw)
            m = by_web.get(k) or by_full.get(k)
            if not m:  # then try surname / substring
                hits = [p for p in model["players"].values()
                        if k and (k in norm(p["full"]) or norm(p["name"]) in k)]
                m = hits[0] if len(hits) == 1 else None
            if m:
                out.append(m)
            else:
                # Suggest closest matches from the player map
                suggestions = ""
                pmap = load_player_map()
                if pmap:
                    words = norm(raw).split()
                    candidates = [info["web_name"] for info in pmap.values()
                                  if any(w in norm(info["web_name"]) or w in norm(info["full_name"])
                                         for w in words)][:3]
                    if candidates:
                        suggestions = f" Did you mean: {', '.join(candidates)}?"
                missed.append(f"{raw}{suggestions}")
        if missed:
            raise SystemExit(
                f"squad_fallback: couldn't match {len(missed)} name(s):\n"
                + "\n".join(f"  - {m}" for m in missed)
                + "\nUse --find <name> to check FPL's spelling, then fix config.json."
            )
        if out:
            return out, f"config.json fallback ({len(out)}/{len(names)} matched)", []
    return [], "unknown", []


def score(p, horizon):
    """Transparent heuristic for TRANSFERS. Value-weighted, so premiums score low
    by design — never use this to pick a captain."""
    if p["status"] != "a" or p["minutes"] < 60:
        return 0.0
    fixture = (5 - p["fdr"]) / 4                      # 0..1, easier is higher
    form = min(p["form"] / 8, 1.0)                    # 8.0 form treated as ceiling
    value = min(p["ppg"] / max(p["price"], 0.1) / 0.9, 1.0)
    threat = min(p["xgi90"] / 0.8, 1.0) if p["pos"] in ("MID", "FWD") else min(p["defcon"] / 250, 1.0)
    played = 1.0 - (p["blanks"] / max(horizon, 1))
    return round(100 * played * (0.32 * form + 0.28 * fixture + 0.22 * value + 0.18 * threat), 1)


CEILING = {"FWD": 1.0, "MID": 0.95, "DEF": 0.60, "GK": 0.35}


def captain_score(p):
    """Captaincy is about ceiling, not efficiency. Price is deliberately absent:
    you are doubling points, not buying them."""
    if p["status"] != "a" or not p["run"]:
        return 0.0
    first = p["run"][0]
    fixture = (5 - first["fdr"]) / 4
    home = 1.0 if first["home"] else 0.88
    threat = (min(p["xgi90"] / 0.9, 1.0) if p["pos"] in ("MID", "FWD")
              else min(p["defcon"] / 300, 1.0) * 0.5)
    form = min(p["form"] / 8, 1.0)
    return round(100 * CEILING.get(p["pos"], 0.5) * home *
                 (0.45 * threat + 0.35 * fixture + 0.20 * form), 1)


# ---------------------------------------------------------------- diffing

XPTS_NOTE = ""   # why the xPts model is, or isn't, trusted — shown in the brief
XPTS_DISPERSION = 3.0   # variance of a real score ≈ this × its prediction; measured in validation


def load_xpts():
    """Load xPts predictions if available.
    Returns (predictions_dict, mature_bool).  When the model is immature
    (trained mostly on historical averages, not real per-GW data),
    mature=False and the caller should fall back to the heuristic."""
    global XPTS_NOTE, XPTS_DISPERSION
    xpts_file = HOME / "xpts_predictions.json"
    if not xpts_file.exists():
        return None, False
    try:
        raw = json.loads(xpts_file.read_text())
        maturity = raw.pop("_maturity", None) or {}
        # Only a model that has beaten the naive baseline out of sample is
        # trusted. Files from before that check existed carry no validation
        # and are treated as reference only.
        mature = bool(maturity.get("mature")) and bool(maturity.get("validation"))
        XPTS_NOTE = maturity.get("reason") or "no out-of-sample validation on record"
        XPTS_DISPERSION = (maturity.get("validation") or {}).get("dispersion") or XPTS_DISPERSION
        # Convert string keys to int
        data = {int(k): v for k, v in raw.items() if not k.startswith("_")}
        apply_facts(data, FACTS["valid"])
        return data, mature
    except Exception:
        return None, False


# ---------------------------------------------------------------- scout's facts
#
# The scout states what it found as numbers, not verdicts: the chance a
# player starts, with a dated source. Valid facts replace the model's own
# chance that he plays, and the call is computed from the result. The same
# facts therefore always give the same call, and each one is on record.

FACTS = {"valid": [], "ignored": [], "applied": []}   # set once per run by load_facts()
FACT_MAX_AGE = 7      # days: older news says nothing about this gameweek
FACT_MIN_BASE = 0.05  # below this the model gives him no chance, so there is nothing to scale


def check_fact(f, gw, today, resolve):
    """(clean fact, None) or (None, why it is ignored)."""
    name = str(f.get("player") or "").strip()
    pid = resolve(name)
    if not pid:
        return None, f"{name or 'unnamed'}: no FPL player matches that name"
    try:
        start = float(f.get("start"))
    except (TypeError, ValueError):
        return None, f"{name}: no chance of starting given"
    if not 0.0 <= start <= 1.0:
        return None, f"{name}: chance of starting must be between 0 and 1"
    source = str(f.get("source") or "").strip()
    if not source:
        return None, f"{name}: no source"
    try:
        day = datetime.strptime(str(f.get("date"))[:10], "%Y-%m-%d").date()
    except ValueError:
        return None, f"{name}: no date on the source"
    age = (today - day).days
    if age < -1:
        return None, f"{name}: source is dated in the future ({day})"
    if age > FACT_MAX_AGE:
        return None, f"{name}: source is {age} days old"
    try:
        weeks = int(f.get("weeks") or 1)
    except (TypeError, ValueError):
        weeks = 1
    return {"id": pid, "player": name, "start": round(start, 2), "weeks": max(1, min(weeks, 5)),
            "gw": gw, "why": str(f.get("why") or "").strip()[:200], "source": source[:120],
            "date": str(day)}, None


def load_facts(gw, resolve, today=None):
    """Read scout_facts.json and keep the newest valid fact per player for
    this gameweek. Fills FACTS; load_xpts() then applies them."""
    FACTS.update(valid=[], ignored=[], applied=[])
    blocks = _load(SCOUT_FACTS)
    if not isinstance(blocks, dict):
        return FACTS
    today = today or datetime.now(timezone.utc).date()
    newest = {}
    for block in sorted(blocks.values(), key=lambda b: b.get("at") or ""):
        if block.get("gw") != gw:
            continue
        for raw in block.get("facts") or []:
            fact, why = check_fact(raw, gw, today, resolve)
            if fact:
                fact["at"], fact["url"] = block.get("at"), block.get("url")
                newest[fact["id"]] = fact          # a later report replaces an earlier one
            else:
                FACTS["ignored"].append(why)
    FACTS["valid"] = list(newest.values())
    return FACTS


def apply_facts(xpts_data, facts):
    """Scale each player's predictions by the scout's chance of starting
    over the model's own chance that he starts (plays an hour; older
    prediction files only have the chance that he plays at all), for the
    gameweeks the fact covers. Changes xpts_data in place and records what
    changed."""
    applied = []
    for f in facts:
        pred = xpts_data.get(f["id"])
        if not pred:
            continue
        has_start = pred.get("p_start") is not None
        base = (pred["p_start"] if has_start else pred.get("p_play")) or 0.0
        row = {**f, "model": base, "before": pred.get("xpts", 0.0)}
        if base < FACT_MIN_BASE:
            row.update(after=row["before"], skipped="the model already gives him no chance of playing")
            applied.append(row)
            continue
        scale = f["start"] / base
        by_gw = pred.get("by_gw") or {}
        gws = [str(g) for g in range(f["gw"], f["gw"] + f["weeks"])]
        drop = sum(by_gw.get(g, 0.0) * (1.0 - scale) for g in gws)
        for g in gws:
            if g in by_gw:
                by_gw[g] = round(by_gw[g] * scale, 2)
        eo = 1.0 - pred.get("league_eo", 0.0) / 200.0
        pred["xpts"] = round(pred.get("xpts", 0.0) * scale, 2)
        pred["xpts_horizon"] = round(max(0.0, pred.get("xpts_horizon", 0.0) - drop), 2)
        if has_start:
            pred["p_start"] = f["start"]
            pred["p_play"] = round(min(1.0, max(f["start"], (pred.get("p_play") or 0.0) * scale)), 2)
        else:
            pred["p_play"] = f["start"]
        if "diff_xpts" in pred:
            pred["diff_xpts"] = round(pred["xpts"] * eo, 2)
            pred["diff_xpts_horizon"] = round(pred["xpts_horizon"] * eo, 2)
        row["after"] = pred["xpts"]
        applied.append(row)
    FACTS["applied"] = applied
    return applied


def render_facts(facts=None):
    facts = facts or FACTS
    if not facts["applied"] and not facts["ignored"]:
        return []
    L = ["## Scout's facts", "",
         "_What the scout reported about who starts, with a dated source. Each valid fact replaces the "
         "model's own chance that the player plays, and the call above is computed from the result._", ""]
    if facts["applied"]:
        L += ["| Player | Starts | Model had | Next GW xPts | Weeks | Source | Why |", "|---|---|---|---|---|---|---|"]
        for r in facts["applied"]:
            change = (f"{r['before']:.1f} → {r['after']:.1f}" if not r.get("skipped")
                      else f"unchanged: {r['skipped']}")
            L.append(f"| {r['player']} | {r['start'] * 100:.0f}% | {r['model'] * 100:.0f}% | {change} | "
                     f"{r['weeks']} | {r['source']}, {r['date']} | {r['why'] or '—'} |")
        L.append("")
    for why in facts["ignored"]:
        L.append(f"- Ignored — {why}")
    if facts["ignored"]:
        L.append("")
    return L


def facts_json(facts=None):
    facts = facts or FACTS
    return {"applied": facts["applied"], "ignored": facts["ignored"]}


def diff(model, prev):
    old = prev.get("players", {}) if prev else {}
    price, flags, cleared = [], [], []
    for pid, p in model["players"].items():
        o = old.get(str(pid))
        if not o:
            continue
        if abs(p["price"] - o.get("price", p["price"])) > 0.001:
            price.append((p, p["price"] - o["price"]))
        if p["status"] != o.get("status", "a"):
            (cleared if p["status"] == "a" else flags).append(p)
    changes = calendar_changes(model.get("calendar"), prev.get("calendar") if prev else None, model["gw"])
    return {"price": price, "flags": flags, "cleared": cleared, "calendar": changes}


# ------------------------------------------------------------ price changes

PRICE_FLOOR = 20000             # net transfers worth logging; prices rarely move below this
PRICE_RULES = (50000, 80000, 100000, 150000)   # 100k is the brief's, 80k the evening alert's


def log_prices(model, prev, now=None):
    """Each morning, record what the net transfers said at the last brief and
    whether the price then moved, so the brief's rise and fall guesses can be
    checked before anything relies on them (--price-check).

    FPL changes prices overnight, so only a pair of snapshots on different
    days is logged; a same-day rerun is not. Rows: {id: [net at the last
    snapshot, net now, change in price, % owned]} for players over
    PRICE_FLOOR either way or whose price moved. The net count is FPL's
    transfers in less out this gameweek, which restarts at each deadline:
    a pair spanning one is marked, and its first count is still the one
    taken before the night's changes."""
    if not prev or "date" not in prev:
        return None
    try:
        then = datetime.fromisoformat(prev["date"])
    except ValueError:
        return None
    now = now or datetime.now()
    if now.date() <= then.date():
        return None
    rows = {}
    for pid, p in model["players"].items():
        o = (prev.get("players") or {}).get(str(pid))
        if not o or "net" not in o:
            continue
        moved = round(p["price"] - o.get("price", p["price"]), 1)
        if abs(o["net"]) >= PRICE_FLOOR or moved:
            rows[str(pid)] = [o["net"], p["net_transfers"], moved, p["owned"]]
    if not rows:
        return None
    log = _load(PRICE_LOG)
    log[now.strftime("%Y-%m-%d")] = {"since": prev["date"], "gw": model["gw"],
                                    "deadline_between": prev.get("gw", model["gw"]) != model["gw"],
                                    "rows": rows}
    PRICE_LOG.write_text(json.dumps(log, separators=(",", ":")))
    return log


def price_check(log):
    """How well "net transfers over a threshold means a change tonight" has
    done: for each threshold, the rises and falls it called, how many came,
    and the changes it missed."""
    days = log or {}
    out = []
    for t in PRICE_RULES:
        r = {"threshold": t, "called_rise": 0, "rose": 0, "called_fall": 0, "fell": 0,
             "missed_rise": 0, "missed_fall": 0}
        for e in days.values():
            for net, _, moved, _ in e["rows"].values():
                if net >= t:
                    r["called_rise"] += 1
                    r["rose"] += moved > 0
                elif net <= -t:
                    r["called_fall"] += 1
                    r["fell"] += moved < 0
                else:
                    r["missed_rise"] += moved > 0
                    r["missed_fall"] += moved < 0
        out.append(r)
    return {"days": len(days), "rules": out}


def render_price_check(check):
    if not check["days"]:
        return "No price log yet. Each morning's brief adds a night."
    pct = lambda a, b: f"{a}/{b} ({a / b * 100:.0f}%)" if b else "0/0"
    L = [f"Price guesses over {check['days']} night{'s' if check['days'] != 1 else ''} "
         "(net transfers this gameweek at the last brief against the next morning's price):", "",
         "| Net transfers at least | Called rise, rose | Rises missed | Called fall, fell | Falls missed |",
         "|---|---|---|---|---|"]
    for r in check["rules"]:
        L.append(f"| {r['threshold']:,} | {pct(r['rose'], r['called_rise'])} | {r['missed_rise']} | "
                 f"{pct(r['fell'], r['called_fall'])} | {r['missed_fall']} |")
    return "\n".join(L)


def dial(behind, left, gw=1):
    if left <= 0:
        return "SEASON OVER", "No gameweeks remain."
    if behind < 0:
        return "SHIELD", "You lead. Mirror the chasers, match their captain, avoid unique picks."
    p = behind / left
    if p <= 0.5:
        mode, gloss = "SAFE", "Template core, template captain, no hits."
    elif p <= 1.5:
        mode, gloss = "BALANCED", "One calculated differential. Template captain unless the gap is tiny."
    elif p <= 3:
        mode, gloss = "AGGRESSIVE", "Two or three sub-10% picks. Off-template captain when close."
    else:
        mode, gloss = "SWING", "Contrarian captain, low ownership, chips on maximum-variance weeks."
    # Playbook rule: before GW10, cap at BALANCED (early gaps are noise)
    RANK = ["SAFE", "BALANCED", "AGGRESSIVE", "SWING"]
    if gw < 10 and mode in ("AGGRESSIVE", "SWING"):
        mode = "BALANCED"
        gloss += " (capped — before GW10, early gaps are noise.)"
    # Playbook rule: after GW30, shift one band more aggressive
    if gw > 30 and RANK.index(mode) < len(RANK) - 1:
        mode = RANK[RANK.index(mode) + 1]
        gloss += " (shifted aggressive — fewer GWs left for variance to work.)"
    return mode, gloss


# ---------------------------------------------------------------- the week's call

def make_scorers(mode, xpts_data, using_xpts, H):
    """Value functions for the horizon and for the next gameweek, bent by
    the risk dial: AGGRESSIVE/SWING favour low league EO, SHIELD favours
    high. Returns (xp, xp_next, label, use_diff, use_shield, has_diff)."""
    has_diff = using_xpts and any(
        "diff_xpts_horizon" in v for v in xpts_data.values() if isinstance(v, dict))
    use_diff = has_diff and mode in ("AGGRESSIVE", "SWING")
    use_shield = has_diff and mode == "SHIELD"

    if not using_xpts:
        return (lambda p: score(p, H)), captain_score, "score", False, False, False

    def value(key, diff_key):
        def f(p):
            pred = xpts_data.get(p["id"])
            if not pred:
                return 0.0
            if use_diff:
                return pred.get(diff_key, pred[key])
            if use_shield:   # high-EO picks are worth more to a leader
                return pred[key] * (1.0 + pred.get("league_eo", 0.0) / 200.0)
            return pred[key]
        return f
    return (value("xpts_horizon", "diff_xpts_horizon"), value("xpts", "diff_xpts"),
            "xPts", use_diff, use_shield, has_diff)


XI_MIN = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}
XI_MAX = {"GK": 1, "DEF": 5, "MID": 5, "FWD": 3}


def best_xi(squad, value):
    """Highest-valued legal XI. Returns (xi, bench); the bench is ordered
    as FPL wants it: outfield substitutes best first, spare keeper last."""
    ranked = sorted(squad, key=lambda p: -value(p))
    xi, count = [], {k: 0 for k in XI_MIN}
    for pos, need in XI_MIN.items():                 # formation minimums first
        for p in [q for q in ranked if q["pos"] == pos][:need]:
            xi.append(p)
            count[pos] += 1
    for p in ranked:                                 # then the best of the rest
        if len(xi) == 11:
            break
        if p not in xi and count[p["pos"]] < XI_MAX[p["pos"]]:
            xi.append(p)
            count[p["pos"]] += 1
    bench = [p for p in ranked if p not in xi]
    bench.sort(key=lambda p: p["pos"] == "GK")       # stable: keeper to the back
    order = ["GK", "DEF", "MID", "FWD"]
    xi.sort(key=lambda p: (order.index(p["pos"]), -value(p)))
    return xi, bench


def league_captains(team_id):
    """{element: number of rivals who captained him last gameweek}."""
    db = HOME / "league.db"
    if not db.exists():
        return {}
    try:
        import sqlite3
        conn = sqlite3.connect(db)
        gw = conn.execute("SELECT MAX(gw) FROM picks").fetchone()[0]
        rows = conn.execute("SELECT element, COUNT(*) FROM picks WHERE gw = ? AND is_captain = 1 "
                            "AND entry_id != ? GROUP BY element", (gw, team_id)).fetchall()
        conn.close()
        return dict(rows)
    except Exception:
        return {}


CLOSE = 0.5   # playbook: "within ~0.5 xPts" is close enough to call a tie


def pick_captain(candidates, mode, value, rival_caps, using_xpts):
    """Apply the playbook's dial to the armband. Returns (captain, vice, why).

    template = the player most of your rivals captain. SHIELD and SAFE take
    him. BALANCED takes the highest xPts. AGGRESSIVE goes off-template when
    it costs under half a point. SWING goes contrarian within 1.5."""
    if not candidates:
        return None, None, "no available players"
    ranked = sorted(candidates, key=lambda p: -value(p))
    top = ranked[0]
    capped = [p for p in candidates if rival_caps.get(p["id"])]
    template = (max(capped, key=lambda p: (rival_caps[p["id"]], value(p))) if capped
                else max(candidates, key=lambda p: (p["owned"], value(p))))
    unit = "xPts" if using_xpts else "ceiling score"
    n = rival_caps.get(template["id"], 0)
    who = (f"{n} rival{'s' if n != 1 else ''} captained him last week" if n
           else f"the most-owned option at {template['owned']:.0f}%")
    gap = value(top) - value(template)

    def others():
        return [p for p in ranked if p["id"] != template["id"]]

    if mode in ("SHIELD", "SAFE") or mode is None:
        pick = template
        why = f"{mode or 'No league data'}: template captain — {who}."
        if top["id"] != template["id"] and using_xpts and gap > CLOSE:
            why += (f" The model rates {top['name']} {gap:.1f} {unit} higher; the mode says "
                    f"don't take that bet.")
    elif mode == "BALANCED":
        pick = top
        why = (f"BALANCED: highest {unit}" +
               (f", and also the template ({who})." if top["id"] == template["id"]
                else f". {template['name']} is the template ({who}) and rates {gap:.1f} lower."))
    else:  # AGGRESSIVE / SWING
        limit = CLOSE if mode == "AGGRESSIVE" else 1.5
        alts = [p for p in others() if not using_xpts or value(template) - value(p) <= limit]
        if alts:
            pick = alts[0]
            why = (f"{mode}: off-template. {template['name']} is the template ({who}); "
                   f"{pick['name']} is within {limit} {unit} and gains ground if he hauls.")
        else:
            pick = template
            why = (f"{mode}: no alternative is within {limit} {unit} of {template['name']}, "
                   f"so the armband stays on the template.")
    vice = next((p for p in ranked if p["id"] != pick["id"]), None)
    return pick, vice, why


# xPts a move must add to the best XI over the horizon before it is made:
# with one free transfer, with two or three, with four or five, and for a
# -4 hit. These are the playbook's rules; change the two together.
TRANSFER_BARS = {"one": 2.0, "few": 1.0, "many": 0.3, "hit": 6.0}


def recommend_transfers(squad, model, state, mode, xp, using_xpts, H, bars=None):
    """The transfer call for this week, or the case for rolling.

    A move is judged by what it adds to your best XI over the horizon, so
    upgrading a fourth substitute scores next to nothing. Thresholds follow
    the playbook: one free transfer is worth keeping unless the gain is
    real, rolling past three rarely is, and a hit must clear its 4 points
    with room to spare and only in AGGRESSIVE or SWING."""
    if not using_xpts:
        return {"moves": [], "note": "No validated xPts model, so no automatic transfer call. "
                                     "The options below are ranked by the heuristic."}
    ft = (state or {}).get("free_transfers")
    bank = (state or {}).get("bank")
    ft_known = ft is not None
    ft = 1 if ft is None else ft
    bars = bars or TRANSFER_BARS

    def worth(sq):
        xi, bench = best_xi(sq, xp)
        return sum(xp(p) for p in xi) + 0.15 * sum(xp(p) for p in bench)

    pool = [p for p in model["players"].values() if p["status"] == "a"]
    by_pos = {pos: sorted([p for p in pool if p["pos"] == pos], key=lambda p: -xp(p))[:40]
              for pos in POS_QUOTA}

    moves, sq, money, notes, options = [], list(squad), bank or 0.0, [], []
    for n in range(2):                         # at most two moves a week
        opts = move_options(sq, money, by_pos, worth)
        if n == 0:
            options = opts
        m = opts[0] if opts else None
        if not m:
            break
        free = n < ft
        if free:
            need = bars["one"] if ft == 1 else bars["few"] if ft <= 3 else bars["many"]
        elif mode in ("AGGRESSIVE", "SWING"):
            need = bars["hit"]                  # the 4-point hit plus a margin for noise
        else:
            if n == 0:
                notes.append(f"No free transfer and {mode or 'this mode'} rules out hits. Best "
                             f"move would be {m['out']['name']} → {m['in']['name']} "
                             f"({m['gain']:+.1f}), not worth −4.")
            break
        if m["gain"] < need:
            if n == 0:
                why = ("rolling gives you two next week" if ft == 1 else
                       "nothing clears the bar" if free else "it doesn't cover the hit")
                notes.append(f"Roll. The best move is {m['out']['name']} → {m['in']['name']} "
                             f"({m['gain']:+.1f} xPts to your best XI over {H} gameweeks); "
                             f"the bar with {ft} free transfer{'s' if ft != 1 else ''} is "
                             f"{need:+.1f}, and {why}.")
            break
        money += sell(m["out"]) - m["in"]["price"]
        sq = [m["in"] if p["id"] == m["out"]["id"] else p for p in sq]
        moves.append({**m, "hit": not free, "bank_after": round(money, 1)})
    if not ft_known:
        notes.append("Free transfers are unknown, so this assumes one. Check before acting.")
    if bank is None:
        notes.append("Bank is unknown, so targets are limited to the outgoing player's price.")
    if ft >= 4 and not moves:
        notes.append("You are at or near the five-transfer cap; a rolled transfer is wasted at five.")
    return {"moves": moves, "note": " ".join(notes), "squad_after": sq, "options": options}


def move_options(sq, money, by_pos, worth):
    """Every legal single swap for a squad and what it adds, best first.
    Equal gains keep the order they were found in, so the first is the move
    recommend_transfers() has always taken."""
    base, owned = worth(sq), {p["id"] for p in sq}
    clubs = {}
    for p in sq:
        clubs[p["club"]] = clubs.get(p["club"], 0) + 1
    out_list = []
    for out in sq:
        for cand in by_pos[out["pos"]]:
            if cand["id"] in owned or cand["price"] > sell(out) + money + 1e-9:
                continue
            if cand["club"] != out["club"] and clubs.get(cand["club"], 0) >= 3:
                continue
            gain = worth([cand if p["id"] == out["id"] else p for p in sq]) - base
            out_list.append({"out": out, "in": cand, "gain": gain})
    out_list.sort(key=lambda m: -m["gain"])
    return out_list


def recommend(cfg, model, squad, state, mode, xpts_data, using_xpts):
    """One computed call per gameweek: transfers (or roll), XI, bench, captain.
    The agents explain and challenge this; they don't start from nothing."""
    H = cfg["horizon"]
    xp, xp_next, label, _, _, _ = make_scorers(mode, xpts_data, using_xpts, H)
    plain_next = (lambda p: (xpts_data.get(p["id"]) or {}).get("xpts", 0.0)) if using_xpts else captain_score
    tr = recommend_transfers(squad, model, state, mode, xp, using_xpts, H)
    after = tr.pop("squad_after", squad)
    options = tr.pop("options", [])
    xi, bench = best_xi(after, plain_next)
    rivals = league_captains(cfg["team_id"])
    cap, vice, why = pick_captain([p for p in xi if p["status"] == "a" and p["run"]],
                                  mode, plain_next, rivals, using_xpts)
    current = None
    if tr["moves"]:              # the same choices for the squad as it stands, before the transfer
        xi0, bench0 = best_xi(squad, plain_next)
        cap0, vice0, _ = pick_captain([p for p in xi0 if p["status"] == "a" and p["run"]],
                                      mode, plain_next, rivals, using_xpts)
        current = {"xi": xi0, "bench": bench0, "captain": cap0, "vice": vice0}
    return {"gw": model["gw"], "mode": mode, "using_xpts": using_xpts,
            "transfers": tr["moves"], "transfer_note": tr["note"],
            "xi": xi, "bench": bench, "captain": cap, "vice": vice, "captain_why": why,
            "current": current, "value_next": plain_next, "squad_after": after,
            "move_options": options, "rival_caps": rivals}


def rec_json(rec):
    """The call as plain data, for brief.json and the decision log."""
    if not rec:
        return None
    slim = lambda p: {"id": p["id"], "name": p["name"]} if p else None
    return {"gw": rec["gw"], "mode": rec["mode"], "using_xpts": rec["using_xpts"],
            "captain": slim(rec["captain"]), "vice": slim(rec["vice"]),
            "captain_why": rec["captain_why"],
            "xi": [slim(p) for p in rec["xi"]], "bench": [slim(p) for p in rec["bench"]],
            "transfers": [{"out": slim(m["out"]), "in": slim(m["in"]),
                           "gain": round(m["gain"], 2), "hit": m["hit"]} for m in rec["transfers"]],
            "transfer_note": rec["transfer_note"],
            # Your squad as it stands, when the call includes a transfer you have not made yet.
            "current": ({"xi": [slim(p) for p in cur["xi"]], "bench": [slim(p) for p in cur["bench"]],
                         "captain": slim(cur["captain"]), "vice": slim(cur["vice"])}
                        if (cur := rec.get("current")) else None)}


def render_call(rec, H):
    gw = rec["gw"]
    v = rec["value_next"]
    unit = "xPts" if rec["using_xpts"] else "score"
    L = [f"## The call, GW{gw}", "",
         "_Computed from the risk dial, your free transfers and the model. Nothing is applied._", ""]
    if rec["transfers"]:
        for m in rec["transfers"]:
            cost = " for a −4 hit" if m["hit"] else ""
            L.append(f"- **Transfer{cost}: {m['out']['name']} → {m['in']['name']}** "
                     f"({m['in']['club']}, £{m['in']['price']:.1f}m) — {m['gain']:+.1f} xPts to your "
                     f"best XI over {H} gameweeks, bank after £{m['bank_after']:.1f}m")
        if rec["transfer_note"]:
            L.append(f"- {rec['transfer_note']}")
    else:
        L.append(f"- **Transfer:** {rec['transfer_note'] or 'none'}")
    if rec["captain"]:
        vice = f", vice **{rec['vice']['name']}**" if rec["vice"] else ""
        L.append(f"- **Captain: {rec['captain']['name']}**{vice} — {rec['captain_why']}")
    rows = {}
    for p in rec["xi"]:
        rows.setdefault(p["pos"], []).append(f"{p['name']} {v(p):.1f}")
    shape = "-".join(str(len(rows.get(pos, []))) for pos in ("DEF", "MID", "FWD"))
    L.append(f"- **XI ({shape}), next-gameweek {unit} after each name:** "
             + " | ".join(", ".join(rows.get(pos, [])) for pos in ("GK", "DEF", "MID", "FWD")))
    L.append("- **Bench, in order:** "
             + ", ".join(f"{i}. {p['name']} {v(p):.1f}" for i, p in enumerate(rec["bench"], 1)))
    fh = rec.get("free_hit")
    if fh:
        L.append(f"- **Free Hit: {'play it this week' if fh['play_now'] else 'hold for GW%d' % fh['play']['gw']}** — "
                 f"{fh['why']} Squad below.")
    L.append("")
    return L


# ---------------------------------------------------------------- Free Hit planner

FORMATIONS = [(3, 4, 3), (3, 5, 2), (4, 4, 2), (4, 3, 3), (4, 5, 1), (5, 3, 2), (5, 4, 1), (5, 2, 3)]


def xi_points(squad, value):
    """Expected points of a squad's best XI with its best player captained."""
    xi, _ = best_xi(squad, value)
    vals = [value(p) for p in xi]
    return sum(vals) + (max(vals) if vals else 0.0)


def free_hit_squad(pool, value, budget):
    """A legal 15 (2/5/5/3, three per club, within budget) built to score in
    one gameweek: eleven starters and the cheapest bench that fits.

    Starters are chosen for each formation by value less a price penalty,
    the penalty is raised until the squad is affordable, and the best
    result is then improved one swap at a time. It is a search, not a proof
    of the optimum, but it leaves little on the table."""
    by_pos = {pos: [p for p in pool if p["pos"] == pos] for pos in POS_QUOTA}
    if any(len(by_pos[pos]) < n for pos, n in POS_QUOTA.items()):
        return None
    cheap = {pos: sorted(ps, key=lambda p: (p["price"], -value(p))) for pos, ps in by_pos.items()}

    def assemble(shape, lam):
        need = dict(zip(("DEF", "MID", "FWD"), shape), GK=1)
        clubs, squad, have = {}, [], {pos: 0 for pos in POS_QUOTA}
        for p in sorted(pool, key=lambda p: -(value(p) - lam * p["price"])):
            if have[p["pos"]] < need[p["pos"]] and clubs.get(p["team_id"], 0) < 3:
                squad.append(p)
                have[p["pos"]] += 1
                clubs[p["team_id"]] = clubs.get(p["team_id"], 0) + 1
        if len(squad) < 11:
            return None
        for pos, quota in POS_QUOTA.items():          # cheapest legal bench
            for p in cheap[pos]:
                if have[pos] == quota:
                    break
                if p not in squad and clubs.get(p["team_id"], 0) < 3:
                    squad.append(p)
                    have[pos] += 1
                    clubs[p["team_id"]] = clubs.get(p["team_id"], 0) + 1
        return squad if len(squad) == 15 else None

    cost = lambda sq: sum(p["price"] for p in sq)
    best, best_pts = None, float("-inf")
    for shape in FORMATIONS:
        for step in range(0, 41):
            sq = assemble(shape, step * 0.05)
            if sq and cost(sq) <= budget + 1e-9:
                pts = xi_points(sq, value)
                if pts > best_pts:
                    best, best_pts = sq, pts
                break                                  # a higher penalty only buys less
    if not best:
        return None

    improved = True
    while improved:                                    # single swaps with the money left over
        improved = False
        for out in list(best):
            spare = budget - cost(best) + out["price"]
            clubs = {}
            for p in best:
                if p is not out:
                    clubs[p["team_id"]] = clubs.get(p["team_id"], 0) + 1
            for cand in by_pos[out["pos"]]:
                if (cand in best or cand["price"] > spare + 1e-9 or value(cand) <= value(out)
                        or clubs.get(cand["team_id"], 0) >= 3):
                    continue
                trial = [cand if p is out else p for p in best]
                pts = xi_points(trial, value)
                if pts > best_pts + 1e-9:
                    best, best_pts, improved = trial, pts, True
                    break
            if improved:
                break
    return best


def squad_budget(squad, state):
    """What the whole squad sells for, plus the bank."""
    return sum(sell(p) for p in squad) + ((state or {}).get("bank") or 0.0)


def gw_value(xpts_data, g):
    """Value function: a player's xPts in gameweek g alone."""
    return lambda p: ((xpts_data.get(p["id"]) or {}).get("by_gw") or {}).get(str(g), 0.0)


def free_hit_row(squad, model, state, mode, xpts_data, g):
    """The best one-week squad the budget buys for gameweek g, against
    your own best XI that week. The dial bends which squad is built
    (chasers want low league EO, leaders high); both are scored plainly."""
    swing, shield = mode in ("AGGRESSIVE", "SWING"), mode == "SHIELD"
    v = gw_value(xpts_data, g)

    def bent(p):
        eo = (xpts_data.get(p["id"]) or {}).get("league_eo", 0.0)
        return v(p) * ((1 - eo / 200) if swing else (1 + eo / 200) if shield else 1.0)

    pool = [p for p in model["players"].values() if p["pos"] in POS_QUOTA]
    sq = free_hit_squad(pool, bent, squad_budget(squad, state))
    if not sq:
        return None
    xi, bench = best_xi(sq, v)
    own, fh = xi_points(squad, v), xi_points(sq, v)
    return {"gw": g, "own": own, "fh": fh, "gain": fh - own, "xi": xi, "bench": bench,
            "captain": max(xi, key=v), "cost": sum(p["price"] for p in sq), "value": v}


def free_hit_plan(squad, model, state, mode, xpts_data, using_xpts, H):
    """Which remaining gameweek the Free Hit is worth most in.

    For each gameweek before the chip expires, compare the best squad the
    budget can buy for that week alone with your own best XI. Play it now
    only when this week clearly beats the weeks still to come, or when it
    is the last chance (the playbook: use it rather than lose it)."""
    if not using_xpts or not squad or "Free Hit" not in ((state or {}).get("chips") or []):
        return None
    gw = model["gw"]
    last = 19 if gw <= 19 else 38
    have = {int(g) for v in xpts_data.values() if isinstance(v, dict) for g in v.get("by_gw", {})}
    weeks = [g for g in range(gw, min(last, gw + H - 1) + 1) if g in have]
    if not weeks:
        return None
    rows = [r for r in (free_hit_row(squad, model, state, mode, xpts_data, g) for g in weeks) if r]
    if not rows:
        return None
    now, later = rows[0], rows[1:]
    if now["gw"] != gw:
        now, later = None, rows
    best_later = max(later, key=lambda r: r["gain"]) if later else None
    if now and not best_later:
        play, why = now, f"GW{now['gw']} is the last gameweek it can be played. Use it or lose it."
    elif now and now["gain"] > best_later["gain"] + CLOSE:
        play, why = now, (f"this week is worth {now['gain']:+.1f} xPts, clearly more than any later week "
                          f"(next best GW{best_later['gw']} at {best_later['gain']:+.1f}).")
    else:
        play = best_later
        why = (f"GW{play['gw']} looks best at {play['gain']:+.1f} xPts"
               + (f" against {now['gain']:+.1f} this week" if now else "")
               + ". Later weeks are less certain, so this is re-checked every day.")
    return {"rows": rows, "play": play, "play_now": play["gw"] == gw, "why": why,
            "exact": (state or {}).get("sell_unknown") == 0 and (state or {}).get("bank") is not None,
            "budget": squad_budget(squad, state), "last": last, "mode": mode}


def render_free_hit(plan):
    play = plan["play"]
    L = ["## Free Hit planner", "",
         f"_Best squad £{plan['budget']:.1f}m can buy for one gameweek, against your own best XI. "
         f"Captain counted double on both sides. The chip expires after GW{plan['last']}._", "",
         "| GW | Your XI | Free Hit XI | Gain |", "|---|---|---|---|"]
    for r in plan["rows"]:
        mark = " ◀" if r is play else ""
        L.append(f"| {r['gw']} | {r['own']:.1f} | {r['fh']:.1f} | {r['gain']:+.1f}{mark} |")
    verdict = "Play it this week" if plan["play_now"] else f"Hold it for GW{play['gw']}"
    L += ["", f"**{verdict}:** {plan['why']}", ""]
    v, rows = play["value"], {}
    for p in play["xi"]:
        cap = " (C)" if p is play["captain"] else ""
        rows.setdefault(p["pos"], []).append(f"{p['name']}{cap} {p['club']} £{p['price']:.1f}m {v(p):.1f}")
    shape = "-".join(str(len(rows.get(pos, []))) for pos in ("DEF", "MID", "FWD"))
    L.append(f"**GW{play['gw']} Free Hit squad ({shape}, £{play['cost']:.1f}m):**")
    L += [f"- {pos}: " + ", ".join(rows.get(pos, [])) for pos in ("GK", "DEF", "MID", "FWD")]
    L.append("- Bench: " + ", ".join(f"{p['name']} £{p['price']:.1f}m" for p in play["bench"]))
    L += ["", "_The budget uses current prices; selling prices are a little lower once players have "
              "risen, so check the total in the FPL app. On a Free Hit week make no other transfer._", ""]
    if plan.get("exact"):
        L[-2] = "_The budget is your selling prices plus bank. On a Free Hit week make no other transfer._"
    if plan["mode"] in ("AGGRESSIVE", "SWING", "SHIELD"):
        lean = "low" if plan["mode"] != "SHIELD" else "high"
        L[-1:-1] = [f"_{plan['mode']} mode: the squad leans towards {lean} league ownership._"]
    return L


def free_hit_json(plan):
    if not plan:
        return None
    slim = lambda p: {"id": p["id"], "name": p["name"]}
    play = plan["play"]
    return {"play_gw": play["gw"], "play_now": plan["play_now"], "why": plan["why"],
            "weeks": [{"gw": r["gw"], "own": round(r["own"], 1), "free_hit": round(r["fh"], 1),
                       "gain": round(r["gain"], 1)} for r in plan["rows"]],
            "xi": [slim(p) for p in play["xi"]], "bench": [slim(p) for p in play["bench"]],
            "captain": slim(play["captain"]), "cost": round(play["cost"], 1)}


# ---------------------------------------------------------------- transfer plan and chips

PLAN_BEAM = 24       # plans kept alive from one gameweek to the next
PLAN_OPENINGS = 4    # single moves considered for each of them each week
BENCH_WEIGHT = 0.15  # a substitute's xPts count this much, as in recommend_transfers()


def week_score(sq, val):
    """(best XI's xPts with the best player captained, outfield bench xPts,
    spare keeper's xPts) for one gameweek. val is {player id: xPts}. A squad's 5 DEF, 5 MID and 3 FWD
    are also the most an XI may field, so after the formation minimums the
    other four places simply go to the best outfield players left."""
    by = {"GK": [], "DEF": [], "MID": [], "FWD": []}
    for p in sq:
        by[p["pos"]].append(val.get(p["id"], 0.0))
    for vs in by.values():
        vs.sort(reverse=True)
    xi = by["GK"][:1] + by["DEF"][:3] + by["MID"][:2] + by["FWD"][:1]
    rest = sorted(by["DEF"][3:] + by["MID"][2:] + by["FWD"][1:], reverse=True)
    xi += rest[:4]
    return sum(xi) + (max(xi) if xi else 0.0), sum(rest[4:]), sum(by["GK"][1:])


def plan_weeks(model, xpts_data, H, last=38):
    """Gameweeks the model has predictions for, from the next one."""
    have = {int(g) for v in xpts_data.values() if isinstance(v, dict) for g in v.get("by_gw", {})}
    return [g for g in range(model["gw"], min(last, model["gw"] + H - 1) + 1) if g in have]


def plan_transfers(squad, model, state, mode, xpts_data, using_xpts, H, bars=None):
    """Transfers planned together over the gameweeks the model can see.

    recommend_transfers() judges this week's best move on its own. This
    searches whole sequences: which move in which week, when to roll, so
    that two transfers next week can be worth more than one now. Each week
    is scored as it would be played (that week's best XI, captain doubled,
    a little for the bench), less 4 for a hit. A move is made only if its
    gain over the rest of the plan clears the bar the call uses
    (TRANSFER_BARS by free transfers in hand, the hit bar for a hit), so a
    plan never makes a move the playbook would turn down, and late weeks
    rarely move because little of the plan is left to gain in. Hits only
    in AGGRESSIVE or SWING. At most two moves a week.

    It is a beam search: the same inputs always give the same plan, and it
    finds a good plan, not a proven best one. Plain xPts throughout."""
    if not using_xpts or not squad:
        return None
    weeks = plan_weeks(model, xpts_data, H)
    if not weeks:
        return None
    bars = bars or TRANSFER_BARS
    ft0 = (state or {}).get("free_transfers")
    ft0 = 1 if ft0 is None else max(0, min(5, ft0))
    hits_ok = mode in ("AGGRESSIVE", "SWING")
    carry = bars["few"]      # a free transfer still in hand at the end is worth about one clear move
    vals = {g: {pid: (v.get("by_gw") or {}).get(str(g), 0.0)
                for pid, v in xpts_data.items() if isinstance(v, dict)} for g in weeks}

    def adj(sq, g):
        pts, bench, _ = week_score(sq, vals[g])   # the spare keeper almost never plays: no weight
        return pts + BENCH_WEIGHT * bench

    def rest_of(sq, i):
        return sum(adj(sq, g) for g in weeks[i:])

    total = {p["id"]: sum(vals[g].get(p["id"], 0.0) for g in weeks) for p in model["players"].values()}
    pool = {pos: sorted([p for p in model["players"].values() if p["pos"] == pos and p["status"] == "a"],
                        key=lambda p: -total[p["id"]])[:25] for pos in POS_QUOTA}

    def singles(sq, money, i, keep):
        """The best few one-for-one swaps for the rest of the plan."""
        base, owned, clubs = rest_of(sq, i), {p["id"] for p in sq}, {}
        for p in sq:
            clubs[p["club"]] = clubs.get(p["club"], 0) + 1
        later = lambda p: sum(vals[g].get(p["id"], 0.0) for g in weeks[i:])
        found = []
        for out in sq:
            spend, was = sell(out) + money + 1e-9, later(out)
            for cand in pool[out["pos"]]:
                if cand["id"] in owned or cand["price"] > spend or later(cand) <= was:
                    continue
                if cand["club"] != out["club"] and clubs.get(cand["club"], 0) >= 3:
                    continue
                gain = rest_of([cand if p is out else p for p in sq], i) - base
                if gain > 0:
                    found.append((gain, out, cand))
        found.sort(key=lambda t: (-t[0], t[1]["id"], t[2]["id"]))
        return found[:keep]

    def apply(sq, money, out, cand):
        bought = dict(cand)
        bought.pop("sell", None)          # bought today, so it sells at today's price
        return [bought if p is out else p for p in sq], money + sell(out) - cand["price"]

    def options(sq, money, ft, i):
        """Every action worth considering this week: roll, one move, two."""
        acts = [[]]
        if ft < 1 and not hits_ok:
            return acts
        first = singles(sq, money, i, PLAN_OPENINGS)
        acts += [[m] for m in first]
        if ft >= 2 or hits_ok:
            for m in first[:3]:
                sq2, money2 = apply(sq, money, m[1], m[2])
                for m2 in singles(sq2, money2, i, 2):
                    if m2[1]["id"] != m[2]["id"]:      # don't sell the player just bought
                        acts.append([m, m2])
        return acts

    start = {"squad": list(squad), "bank": (state or {}).get("bank") or 0.0, "ft": ft0,
             "score": 0.0, "points": 0.0, "hits": 0, "steps": []}
    beam = [start]
    for i, g in enumerate(weeks):
        nxt = []
        for st in beam:
            for act in options(st["squad"], st["bank"], st["ft"], i):
                sq, money, moves, ok = st["squad"], st["bank"], [], True
                for n, (gain, out, cand) in enumerate(act):
                    free = n < st["ft"]
                    need = ((bars["one"] if st["ft"] == 1 else bars["few"] if st["ft"] <= 3
                             else bars["many"]) if free else bars["hit"])
                    ok = ok and gain >= need
                    sq, money = apply(sq, money, out, cand)
                    moves.append({"out": out, "in": cand, "gain": gain, "hit": not free,
                                  "bank_after": round(money, 1)})
                if not ok:                      # a move below its bar: the playbook says no
                    continue
                hits = max(0, len(act) - st["ft"])
                pts = week_score(sq, vals[g])[0]
                nxt.append({"squad": sq, "bank": money,
                            "ft": min(5, st["ft"] - min(len(act), st["ft"]) + 1),
                            "score": st["score"] + adj(sq, g) - 4 * hits,
                            "points": st["points"] + pts - 4 * hits, "hits": st["hits"] + hits,
                            "steps": st["steps"] + [{"gw": g, "ft": st["ft"], "moves": moves,
                                                     "points": pts, "squad": sq}]})
        for st in nxt:
            st["rank"] = st["score"] + rest_of(st["squad"], i + 1) + carry * st["ft"]
        nxt.sort(key=lambda st: (-st["rank"], sum(len(x["moves"]) for x in st["steps"])))
        beam, seen = [], set()
        for st in nxt:                          # one plan per distinct squad and transfer count
            key = (frozenset(p["id"] for p in st["squad"]), st["ft"],
                   tuple(sorted((m["out"]["id"], m["in"]["id"]) for m in st["steps"][0]["moves"])))
            if key not in seen:
                seen.add(key)
                beam.append(st)
            if len(beam) == PLAN_BEAM * 3:
                break
        # Keep the best few, and never lose the best plan that opens differently or the one that
        # has not moved yet: waiting only looks good once the move it waited for is made.
        best_open = {}
        for st in beam:
            best_open.setdefault(key_open(st), st)
        idle = [st for st in nxt if not any(x["moves"] for x in st["steps"])][:1]
        beam = sorted({id(st): st for st in beam[:PLAN_BEAM] + list(best_open.values())[:3] + idle}.values(),
                      key=lambda st: -st["rank"])

    best = beam[0]
    roll = sum(week_score(squad, vals[g])[0] for g in weeks)
    alt = next((st for st in beam[1:] if key_open(st) != key_open(best)), None)

    def finish(st):
        return {"weeks": weeks, "steps": st["steps"], "points": st["points"], "roll_points": roll,
                "gain": st["points"] - roll, "hits": st["hits"], "ft_start": ft0,
                "moves": sum(len(x["moves"]) for x in st["steps"]),
                "squads": {x["gw"]: x["squad"] for x in st["steps"]}}
    out = finish(best)
    out["alt"] = finish(alt) if alt else None
    out["mode"], out["ft_known"] = mode, (state or {}).get("free_transfers") is not None
    return out


def key_open(st):
    """What a plan does in its first gameweek."""
    return tuple(sorted((m["out"]["id"], m["in"]["id"]) for m in st["steps"][0]["moves"]))


def plan_summary(plan):
    if not plan["moves"]:
        return f"No move clears its bar in GW{plan['weeks'][0]}–{plan['weeks'][-1]}: roll."
    hit = f", {plan['hits']} hit{'s' if plan['hits'] != 1 else ''} (−{4 * plan['hits']})" if plan["hits"] else ""
    return (f"{plan['moves']} transfer{'s' if plan['moves'] != 1 else ''} over GW{plan['weeks'][0]}–"
            f"{plan['weeks'][-1]}{hit}: {plan['gain']:+.1f} xPts against making none")


def render_plan(plan, rec=None):
    w = plan["weeks"]
    L = [f"## Transfer plan, GW{w[0]}–{w[-1]}", "",
         "_Transfers planned together over the gameweeks the model can see, each week scored on its "
         "own best XI with the captain doubled. A move must clear the same bar as the call. "
         "It is recomputed every day; only the first week is a decision._", "",
         "| GW | Free transfers | Move | Your XI xPts |", "|---|---|---|---|"]
    for x in plan["steps"]:
        mv = "; ".join(f"{m['out']['name']} → {m['in']['name']} ({m['in']['club']}, £{m['in']['price']:.1f}m, "
                       f"{m['gain']:+.1f}{', −4 hit' if m['hit'] else ''})" for m in x["moves"]) or "Roll"
        L.append(f"| {x['gw']} | {x['ft']} | {mv} | {x['points']:.1f} |")
    L += ["", f"**{plan_summary(plan)}** ({plan['points']:.1f} against {plan['roll_points']:.1f})."]
    if plan.get("alt"):
        a = plan["alt"]
        first = "; ".join(f"{m['out']['name']} → {m['in']['name']}" for m in a["steps"][0]["moves"]) or "rolling"
        L.append(f"Next best opening: {first} in GW{w[0]}, {a['gain']:+.1f} over the plan.")
    if rec is not None:
        call = sorted((m["out"]["id"], m["in"]["id"]) for m in rec["transfers"])
        mine = sorted((m["out"]["id"], m["in"]["id"]) for m in plan["steps"][0]["moves"])
        if call != mine:
            L.append("The plan's first week differs from the call above. The call judges one move over "
                     "the whole horizon with a fixed XI; the plan times moves week by week. Replayed over "
                     "this season and three past ones the two scored the same, so either is sound. The "
                     "call is the one that is graded.")
    if not plan["ft_known"]:
        L.append("Free transfers are unknown, so this assumes one.")
    L.append("")
    return L


def plan_json(plan):
    """The plan in the shape brief.json has always used for `plans`."""
    if not plan:
        return {}
    def one(pl):
        moves = [{"gw": x["gw"],
                  "out": {k: m["out"][k] for k in ("id", "name", "pos", "club", "price")},
                  "in": {k: m["in"][k] for k in ("id", "name", "pos", "club", "price", "owned")},
                  "gain": round(m["gain"], 1), "is_hit": m["hit"],
                  "reason": f"{m['gain']:+.1f} xPts over the rest of the plan"}
                 for x in pl["steps"] for m in x["moves"]]
        seq = [{"gw": x["gw"], "ft_avail": x["ft"], "used": len(x["moves"]), "rolled": not x["moves"],
                "hits": sum(m["hit"] for m in x["moves"]), "xi_xpts": round(x["points"], 1)}
               for x in pl["steps"]]
        return {"moves": moves, "ft_sequence": seq, "summary": plan_summary(pl),
                "gain": round(pl["gain"], 1), "points": round(pl["points"], 1),
                "roll_points": round(pl["roll_points"], 1)}
    out = {"plan": one(plan)}
    if plan.get("alt"):
        out["alternative"] = one(plan["alt"])
    return out


CHIPS = ("Wildcard", "Free Hit", "Bench Boost", "Triple Captain")


def chip_plan(squad, model, state, mode, xpts_data, using_xpts, H, plan=None, free_hit=None):
    """What each unused chip is worth in each gameweek the model can see,
    and which week to play it.

    Triple Captain adds your best player's xPts again. Bench Boost adds the
    bench's. Free Hit is the best one-week squad against your own XI.
    Wildcard is the best squad the budget buys for the rest of the visible
    weeks against the transfer plan's squads, so it only counts gain inside
    those weeks and understates a wildcard's real worth.

    A chip that expires inside the visible weeks is given the week where
    it is worth most (one chip a gameweek), with this week needing to beat
    a later one by more than CLOSE, as in the Free Hit planner. A chip with
    gameweeks left beyond what the model sees is held, because the weeks
    it is meant for may not be in view yet. A double gameweek (Bench Boost,
    Triple Captain) or a blank (Free Hit) in view is pointed out as the
    playbook's use for it, and left to the manager to decide."""
    chips = [c for c in CHIPS if c in ((state or {}).get("chips") or [])]
    if not using_xpts or not squad or not chips:
        return None
    gw = model["gw"]
    last = 19 if gw <= 19 else 38
    weeks = plan_weeks(model, xpts_data, H, last)
    if not weeks:
        return None
    vals = {g: {pid: (v.get("by_gw") or {}).get(str(g), 0.0)
                for pid, v in xpts_data.items() if isinstance(v, dict)} for g in weeks}
    squads = {g: ((plan or {}).get("squads") or {}).get(g, squad) for g in weeks}
    fh_rows = {r["gw"]: r for r in ((free_hit or {}).get("rows") or [])}
    doubles, blanks = model.get("doubles", {}), model.get("blanks_by_gw", {})
    gains = {c: {} for c in chips}
    wildcard = {}
    for i, g in enumerate(weeks):
        sq = squads[g]
        _, bench, keeper = week_score(sq, vals[g])
        xi, _ = best_xi(sq, gw_value(xpts_data, g))
        if "Triple Captain" in gains:
            gains["Triple Captain"][g] = max((vals[g].get(p["id"], 0.0) for p in xi), default=0.0)
        if "Bench Boost" in gains:
            gains["Bench Boost"][g] = bench + keeper
        if "Free Hit" in gains:
            row = fh_rows.get(g) or free_hit_row(squad, model, state, mode, xpts_data, g)
            if row:
                gains["Free Hit"][g] = row["gain"]
        if "Wildcard" in gains:
            rest = weeks[i:]
            value = lambda p: sum(vals[w].get(p["id"], 0.0) for w in rest)
            pool = [p for p in model["players"].values() if p["pos"] in POS_QUOTA and p["status"] == "a"]
            wc = free_hit_squad(pool, value, squad_budget(squad, state))
            if wc:
                gains["Wildcard"][g] = (sum(week_score(wc, vals[w])[0] for w in rest)
                                        - sum(week_score(squads[w], vals[w])[0] for w in rest))
                wildcard[g] = wc
    gains = {c: v for c, v in gains.items() if v}
    if not gains:
        return None

    beyond = last - weeks[-1]                      # gameweeks left that the model can't see
    special = {"Bench Boost": doubles, "Triple Captain": doubles, "Free Hit": blanks}
    special = {c: {int(g): clubs for g, clubs in d.items() if clubs} for c, d in special.items()}
    cal = model.get("calendar") or {}
    later = {c: next(((int(g), clubs) for g, clubs in sorted(cal.get(k, {}).items(), key=lambda x: int(x[0]))
                      if weeks[-1] < int(g) <= last), None)
             for c, k in (("Bench Boost", "doubles"), ("Triple Captain", "doubles"), ("Free Hit", "blanks"))}
    cands = {}
    for c, by in gains.items():
        cands[c] = list(by) if beyond <= 0 else []     # use it or lose it; otherwise hold
    names = [c for c in gains if cands[c]]

    def search(k, used):
        if k == len(names):
            return 0.0, {}
        c, best = names[k], (float("-inf"), {})
        for g in cands[c] + [None]:                # None: more chips than weeks, this one is lost
            if g is not None and g in used:
                continue
            score = -1000.0 if g is None else gains[c][g] - (CLOSE if g == gw else 0.0)   # use it or lose it
            sub, picks = search(k + 1, used | {g} if g is not None else used)
            if score + sub > best[0] + 1e-9:
                best = (score + sub, {**picks, c: g})
        return best
    _, picks = search(0, frozenset())

    rows = []
    for c, by in gains.items():
        g = picks.get(c)
        top = max(by, key=by.get)
        flagged = [w for w in by if special.get(c, {}).get(w)] if beyond > 0 else []
        look = max(flagged, key=by.get) if flagged else None
        if g is not None:
            why = (f"GW{last} is the last gameweek it can be played." if len(cands[c]) == 1 and beyond <= 0
                   else f"worth most in GW{g} ({by[g]:+.1f} xPts)"
                        + f" of the gameweeks left before it expires after GW{last}.")
        elif look:
            kind = "blank" if c == "Free Hit" else "double"
            why = (f"GW{look} is a {kind} gameweek for {', '.join(special[c][look])}, the playbook's use "
                   f"for this chip, and it is worth {by[look]:+.1f} there. {beyond} more gameweek"
                   f"{'s' if beyond != 1 else ''} follow that the model cannot see yet, so whether a "
                   f"better one is coming is a judgement.")
        elif beyond > 0:
            why = (f"{beyond} more gameweek{'s' if beyond != 1 else ''} before it expires that the model "
                   f"cannot see yet, and no {'blank' if c == 'Free Hit' else 'double'} in view. "
                   f"Best visible week is GW{top} at {by[top]:+.1f}."
                   if c != "Wildcard" else
                   f"{beyond} more gameweek{'s' if beyond != 1 else ''} to use it. Played in GW{top} it "
                   f"adds {by[top]:+.1f} inside the visible weeks alone; whether that is the fixture "
                   f"swing to spend it on is a judgement.")
        else:
            why = "More chips than gameweeks left: the others are worth more."
        if g is None and later.get(c):
            lg, clubs = later[c]
            why += (f" The fixture list has a {'blank' if c == 'Free Hit' else 'double'} for "
                    f"{', '.join(clubs)} in GW{lg}, beyond the weeks the model sees.")
        rows.append({"chip": c, "gains": by, "play": g, "play_now": g == gw, "consider": look, "why": why})
    return {"weeks": weeks, "rows": rows, "last": last, "beyond": beyond,
            "wildcard": wildcard.get(picks.get("Wildcard")), "new_set": 20 if gw <= 19 else None}


def render_chips(cp):
    w = cp["weeks"]
    L = ["## Chip planner", "",
         f"_What each unused chip adds in xPts in each gameweek the model can see. This set expires "
         f"after GW{cp['last']}; one chip a gameweek._", "",
         "| Chip | " + " | ".join(f"GW{g}" for g in w) + " | Verdict |",
         "|---|" + "---|" * (len(w) + 1)]
    for r in cp["rows"]:
        cells = " | ".join((f"{r['gains'][g]:+.1f}" + (" ◀" if g == r["play"] else "")) if g in r["gains"] else "–"
                           for g in w)
        verdict = ("**Play it this week**" if r["play_now"] else f"Hold for GW{r['play']}" if r["play"]
                   else f"Hold; consider GW{r['consider']}" if r["consider"] else "Hold")
        L.append(f"| {r['chip']} | {cells} | {verdict} |")
    L.append("")
    L += [f"- **{r['chip']}:** {r['why'][0].upper() + r['why'][1:]}" for r in cp["rows"]]
    if cp.get("wildcard"):
        by = {}
        for p in cp["wildcard"]:
            by.setdefault(p["pos"], []).append(f"{p['name']} {p['club']} £{p['price']:.1f}m")
        L += ["", "**Wildcard squad:** " + " | ".join(", ".join(by.get(pos, [])) for pos in ("GK", "DEF", "MID", "FWD"))]
    if cp.get("new_set"):
        L += ["", f"_A new set of all four chips arrives at GW{cp['new_set']}._"]
    L += ["", "_Wildcard counts only the gain inside the visible weeks. The dial is not applied here: "
              "in SWING the playbook wants chips on high-variance weeks, in SHIELD where the chasers play theirs._", ""]
    return L


def chips_json(cp):
    if not cp:
        return None
    return {"weeks": cp["weeks"], "expires_after": cp["last"], "new_set": cp.get("new_set"),
            "chips": [{"chip": r["chip"], "play_gw": r["play"], "play_now": r["play_now"],
                       "consider_gw": r["consider"], "why": r["why"],
                       "gains": {str(g): round(v, 1) for g, v in r["gains"].items()}} for r in cp["rows"]],
            "wildcard_squad": [{"id": p["id"], "name": p["name"]} for p in (cp.get("wildcard") or [])]}


# ---------------------------------------------------------------- title race

SIMS = 4000
SHRINK_GWS = 10   # a manager's season form counts fully only after many more weeks than this


def league_state(team_id):
    """Totals, weekly scores and latest squads for the mini-league, from league.db."""
    db = HOME / "league.db"
    if not db.exists():
        return None
    try:
        import sqlite3
        conn = sqlite3.connect(db)
        gw = conn.execute("SELECT MAX(gw) FROM standings").fetchone()[0]
        names = dict(conn.execute("SELECT entry_id, team_name FROM managers"))
        totals = dict(conn.execute("SELECT entry_id, total FROM standings WHERE gw = ?", (gw,)))
        # Weekly scores are rebuilt from picks and player points less hits:
        # the standings table's own weekly column is whatever it was at sync time.
        weekly = {}
        for e, g, pts in conn.execute(
                "SELECT p.entry_id, p.gw, SUM(p.multiplier * g.points) FROM picks p "
                "JOIN player_gw g ON g.gw = p.gw AND g.element = p.element "
                "WHERE p.gw <= ? GROUP BY p.entry_id, p.gw", (gw,)):
            weekly.setdefault(e, {})[g] = pts or 0
        for e, g, cost in conn.execute("SELECT entry_id, gw, transfer_cost FROM entry_gw"):
            if g in weekly.get(e, {}):
                weekly[e][g] -= cost or 0
        chips, money = {}, {}
        for e, g, ch in conn.execute("SELECT entry_id, gw, chip FROM entry_gw WHERE chip IS NOT NULL"):
            chips.setdefault(e, {})[g] = ch
        # Squad value at today's prices plus the bank: a little more than the
        # squad sells for, because selling price is not public for rivals.
        for e, v, b in conn.execute("SELECT entry_id, value, bank FROM entry_gw "
                                    "WHERE gw = (SELECT MAX(gw) FROM entry_gw)"):
            money[e] = (v or 0.0) + (b or 0.0)
        pgw = conn.execute("SELECT MAX(gw) FROM picks").fetchone()[0]
        squads = {}
        for e, el in conn.execute("SELECT entry_id, element FROM picks WHERE gw = ?", (pgw,)):
            squads.setdefault(e, []).append(el)
        caps = dict(conn.execute("SELECT entry_id, element FROM picks WHERE gw = ? AND is_captain = 1", (pgw,)))
        conn.close()
    except Exception:
        return None
    if not gw or len(totals) < 2 or team_id not in totals:
        return None
    return {"gw": gw, "names": names, "totals": totals, "weekly": weekly, "squads": squads,
            "chips": chips, "money": money, "caps": caps}


def set_captain(line, pid):
    """Move the armband in a line-up [(player id, weight)] to pid, keeping
    its weight (3 in a Triple Captain week). Unchanged if pid is not in it."""
    top = max((w for _, w in line), default=1)
    if top < 2 or not any(i == pid and w >= 1 for i, w in line):
        return line
    return [(i, top if i == pid else (1 if w == top else w)) for i, w in line]


RACE_CHIPS = ("Free Hit", "Bench Boost", "Triple Captain")


def chips_held(used, gw):
    """The first-set chips a manager has not played. {gw: FPL's chip key}
    in, labels out. Empty from GW20: everyone gets the same second set then,
    so it adds nothing to one side over another on average."""
    if gw > 19:
        return []
    spent = {CHIP_NAMES.get(ch) for g, ch in (used or {}).items() if 1 <= g <= 19}
    return [c for c in CHIPS if c not in spent]


def race_chips(sq, held, weeks, vals, pool, budget):
    """When one manager plays each chip they hold, and what it changes.

    Triple Captain counts the captain three times; Bench Boost counts the
    bench; Free Hit fields the best one-week squad the budget buys. Chips go
    one a gameweek to the weeks in view up to GW19 where they add most
    together, played even when weak because the set expires. Returns
    {gw: (chip, gain, lineup or None)}; the line-up is [(player id, weight)]."""
    in_view = [g for g in weeks if g <= 19]
    held = [c for c in held if c in RACE_CHIPS]
    if not in_view or not held:
        return {}
    opts = {}
    for g in in_view:
        v = lambda p, g=g: vals[g].get(p["id"], 0.0)
        xi, _ = best_xi(sq, v)
        cap = max(xi, key=v)
        own = sum(v(p) for p in xi) + v(cap)
        line = [(p["id"], 2 if p is cap else 1) for p in xi]
        if "Triple Captain" in held:
            opts[("Triple Captain", g)] = (v(cap), [(i, 3 if i == cap["id"] else w) for i, w in line])
        if "Bench Boost" in held:
            bench = [p for p in sq if p not in xi]
            opts[("Bench Boost", g)] = (sum(v(p) for p in bench), line + [(p["id"], 1) for p in bench])
        if "Free Hit" in held and pool and budget:
            fh = free_hit_squad(pool, v, budget)
            if fh:
                fxi, _ = best_xi(fh, v)
                fcap = max(fxi, key=v)
                opts[("Free Hit", g)] = (sum(v(p) for p in fxi) + v(fcap) - own,
                                         [(p["id"], 2 if p is fcap else 1) for p in fxi])
    held = [c for c in held if any(k[0] == c for k in opts)]

    def search(k, used):
        if k == len(held):
            return 0.0, {}
        best = (float("-inf"), {})
        for g in in_view + [None]:            # None: more chips than weeks
            if g is not None and (g in used or (held[k], g) not in opts):
                continue
            here = -1000.0 if g is None else opts[(held[k], g)][0]
            sub, plan = search(k + 1, used | {g} if g is not None else used)
            if here + sub > best[0] + 1e-9:
                best = (here + sub, {**plan, held[k]: g})
        return best
    _, plan = search(0, frozenset())
    return {g: (c, opts[(c, g)][0], opts[(c, g)][1]) for c, g in plan.items() if g is not None}


def title_race(cfg, model, squad, xpts_data, using_xpts, sims=SIMS, seed=None, state=None,
               decisions=None):
    """Chance of each manager finishing first, by simulating the rest of the season.

    The weeks the model can see are played out player by player, so two
    managers who own the same player rise and fall together and only the
    differences between squads move the table. Each manager fields the best
    XI of their last known squad with the top pick captained. Weeks beyond
    the horizon can't be predicted from squads that will have changed, so
    each manager's edge there is their season form against the league
    average, shrunk towards zero, with the week-to-week spread the league
    has actually shown.

    First-set chips still held (Free Hit, Bench Boost, Triple Captain) are
    played by everyone in their best weeks in view, before GW19: see
    race_chips(). Wildcards are not, because their worth is in transfers,
    which are not modelled for anyone; nor is the second set from GW20,
    which every manager gets alike.

    Each rival captains whoever they captained last gameweek while he is in
    their XI (in this league that named the rivals' next captain 56 times
    in 70 over GW2-15), else their top pick.

    decisions: [{"label", "kind", "squad", "captain": player id or None}].
    Each is your squad and this week's captain under one choice; every
    simulated season is played once and scored for all of them with the
    same draws, so the differences in title chance come from the decision,
    not from luck. Results in race["decisions"], with each one's difference
    from the first and its standard error."""
    if not using_xpts or not squad:
        return None
    lg = league_state(cfg["team_id"])
    if not lg:
        return None
    import random
    me, gw = cfg["team_id"], model["gw"]
    left = 38 - model["finished"]
    weeks = [g for g in range(gw, min(38, gw + cfg["horizon"] - 1) + 1)
             if any(str(g) in (v.get("by_gw") or {}) for v in xpts_data.values() if isinstance(v, dict))]
    if not weeks or left <= 0:
        return None
    rest = max(0, left - len(weeks))
    squads = {e: [model["players"][i] for i in ids if i in model["players"]]
              for e, ids in lg["squads"].items()}
    squads[me] = squad
    entries = [e for e in lg["totals"] if len(squads.get(e, [])) >= 11]
    if me not in entries or len(entries) < 2:
        return None

    # Line-ups for the weeks in view: {week: {entry: [(player id, weight)]}}
    vals = {g: {pid: ((v.get("by_gw") or {}).get(str(g), 0.0))
                for pid, v in xpts_data.items() if isinstance(v, dict)} for g in weeks}
    pool = [p for p in model["players"].values() if p["pos"] in POS_QUOTA and p.get("status") == "a"]

    def lines_for(sq, held, budget, captain=None, first_week_only=False):
        """{week: [(player id, weight)]} with chips played, and the chip plan."""
        out = {}
        for g in weeks:
            v = lambda p, g=g: vals[g].get(p["id"], 0.0)
            xi, _ = best_xi(sq, v)
            cap = max(xi, key=v)
            out[g] = [(p["id"], 2 if p is cap else 1) for p in xi]
        plays = race_chips(sq, held, weeks, vals, pool, budget)
        for g, (_, _, line) in plays.items():
            out[g] = line
        if captain is not None:
            for g in weeks[:1] if first_week_only else weeks:
                if vals[g].get(captain, 0.0) > 0:
                    out[g] = set_captain(out[g], captain)
        return {g: [(pid, w) for pid, w in line if vals[g].get(pid, 0.0) > 0]
                for g, line in out.items()}, plays

    # Line-ups for the weeks in view, with the chips each side still holds
    # played in their best weeks: {week: {entry: [(player id, weight)]}}
    my_held = (state or {}).get("chips")
    my_held = (list(my_held) if my_held is not None and model["gw"] <= 19
               else chips_held(lg["chips"].get(me), model["gw"]))
    my_budget = squad_budget(squad, state) if state else lg["money"].get(me)
    lineups, means, chip_plays = {g: {} for g in weeks}, {}, {}
    for e in entries:
        if e == me:
            lines, chip_plays[e] = lines_for(squad, my_held, my_budget)
        else:
            lines, chip_plays[e] = lines_for(squads[e], chips_held(lg["chips"].get(e), model["gw"]),
                                             lg["money"].get(e), captain=lg.get("caps", {}).get(e))
        for g in weeks:
            lineups[g][e] = lines[g]
    alts = [lines_for(d["squad"], my_held, my_budget, d.get("captain"), first_week_only=True)[0]
            for d in decisions or []]
    for g in weeks:
        means[g] = {pid: vals[g].get(pid, 0.0)
                    for line in list(lineups[g].values()) + [a[g] for a in alts] for pid, _ in line}
    order_ids = {g: sorted(pid for pid, mu in means[g].items() if mu > 0) for g in weeks}

    # Beyond the horizon: season form relative to the league, shrunk, plus its spread.
    played = sorted({g for e in entries for g in lg["weekly"].get(e, {})})
    rel = {e: [] for e in entries}
    for g in played:
        scores = [lg["weekly"][e][g] for e in entries if g in lg["weekly"].get(e, {})]
        if len(scores) == len(entries):
            avg = mean(scores)
            for e in entries:
                rel[e].append(lg["weekly"][e][g] - avg)
    n = len(next(iter(rel.values())))
    form = {e: mean(rel[e]) if rel[e] else 0.0 for e in entries}
    devs = [d - form[e] for e in entries for d in rel[e]]
    spread = (sum(d * d for d in devs) / (len(devs) - len(entries))) ** 0.5 if len(devs) > len(entries) else 11.0
    # How much of a lead is skill: the spread between managers beyond what
    # luck alone would produce, never more generous than n / (n + SHRINK_GWS).
    noise = spread ** 2 / max(n, 1)
    between = sum(f * f for f in form.values()) / max(len(entries) - 1, 1)
    keep = min(max(between - noise, 0.0) / between if between else 0.0, n / (n + SHRINK_GWS))
    edge = {e: form[e] * keep for e in entries}
    typical = mean(s for e in entries for s in lg["weekly"].get(e, {}).values()) if n else 50.0

    rng = random.Random(seed if seed is not None else gw * 100003 + lg["gw"])
    k = XPTS_DISPERSION
    wins = {e: 0 for e in entries}
    top2 = {e: 0 for e in entries}
    finals = {e: [] for e in entries}
    gaps = []
    rivals = [e for e in entries if e != me]
    alt_wins = [0] * len(alts)
    alt_diff = [[0, 0] for _ in alts]          # sum and sum of squares of (win - first's win)
    for _ in range(sims):
        tot = {e: float(lg["totals"][e]) for e in entries}
        mine = [float(lg["totals"][me])] * len(alts)
        for g in weeks:
            draw = {pid: rng.gammavariate(means[g][pid] / k, k) for pid in order_ids[g]}
            for e in entries:
                tot[e] += sum(w * draw.get(pid, 0.0) for pid, w in lineups[g][e])
            for i, a in enumerate(alts):
                mine[i] += sum(w * draw.get(pid, 0.0) for pid, w in a[g])
        if rest:
            for e in entries:
                late = rng.gauss((typical + edge[e]) * rest, spread * rest ** 0.5)
                tot[e] += late
                if e == me:
                    mine = [m + late for m in mine]
        if alts:
            best_rival = max(tot[e] for e in rivals)
            won = [m > best_rival for m in mine]
            for i, w in enumerate(won):
                alt_wins[i] += w
                d = w - won[0]
                alt_diff[i][0] += d
                alt_diff[i][1] += d * d
        order = sorted(entries, key=lambda e: -tot[e])
        wins[order[0]] += 1
        for e in order[:2]:
            top2[e] += 1
        for e in entries:
            finals[e].append(tot[e])
        gaps.append(tot[me] - max(tot[e] for e in entries if e != me))
    gaps.sort()
    horizon_pts = {e: sum(w * means[g][pid] for g in weeks for pid, w in lineups[g][e]) for e in entries}
    rows = [{"entry": e, "name": lg["names"].get(e, str(e)), "me": e == me, "total": lg["totals"][e],
             "win": wins[e] / sims, "top2": top2[e] / sims, "final": mean(finals[e]),
             "horizon": horizon_pts[e], "edge": edge[e],
             "chips": [{"chip": c, "gw": g, "gain": gain} for g, (c, gain, _) in sorted(chip_plays[e].items())],
             "wildcard": "Wildcard" in chips_held(lg["chips"].get(e), model["gw"])} for e in entries]
    rows.sort(key=lambda r: (-r["win"], -r["total"]))
    names = {p["id"]: p["name"] for p in model["players"].values()}
    rival_caps = {lg["names"].get(e, str(e)): names.get(c, str(c))
                  for e, c in lg.get("caps", {}).items() if e in rivals}
    decided = []
    for d, a, wn, (s1, s2) in zip(decisions or [], alts, alt_wins, alt_diff):
        dm = s1 / sims
        se = (max(s2 / sims - dm * dm, 0.0) / sims) ** 0.5
        decided.append({"label": d["label"], "kind": d.get("kind", ""), "win": wn / sims,
                        "delta": dm, "se": se,
                        "xpts": sum(w * means[g][pid] for g in weeks for pid, w in a[g])})
    return {"rows": rows, "me": next(r for r in rows if r["me"]), "weeks": weeks, "rest": rest,
            "gap_lo": gaps[int(0.1 * sims)], "gap_mid": gaps[sims // 2], "gap_hi": gaps[int(0.9 * sims)],
            "spread": spread, "keep": keep, "sims": sims, "as_of": lg["gw"],
            "decisions": decided, "rival_caps": rival_caps}


RACE_MOVES = 3      # other transfers put to the title race besides the call's
RACE_CAPTAINS = 4   # other captains put to it


def race_decisions(rec, squad):
    """The choices the title race scores this week: the call first, then
    rolling (or the best move, if the call is to roll), the next-best single
    transfers, and other captains for the call's XI. Each keeps the call's
    captain where he is still in the squad, so a row differs from the call
    in one thing."""
    if not rec or not rec.get("captain"):
        return []
    after, cap = rec.get("squad_after") or squad, rec["captain"]["id"]
    swap = lambda sq, m: [m["in"] if p["id"] == m["out"]["id"] else p for p in sq]
    keep_cap = lambda sq: cap if any(p["id"] == cap for p in sq) else None
    moves = rec.get("transfers") or []
    label = ("The call: " + ", ".join(f"{m['out']['name']} → {m['in']['name']}" for m in moves)
             if moves else "The call: roll") + f", captain {rec['captain']['name']}"
    out = [{"label": label, "kind": "call", "squad": after, "captain": cap}]
    if moves:
        cur = rec.get("current") or {}
        c0 = (cur.get("captain") or {}).get("id")
        out.append({"label": "Roll", "kind": "transfer", "squad": squad, "captain": c0 or keep_cap(squad)})
    first = moves[0] if moves else None
    seen, n = set(), 0
    for m in rec.get("move_options") or []:
        if n >= RACE_MOVES:
            break
        if first and m["in"]["id"] == first["in"]["id"] and m["out"]["id"] == first["out"]["id"]:
            continue
        if m["in"]["id"] in seen:
            continue
        seen.add(m["in"]["id"])
        n += 1
        sq = swap(squad, m)
        out.append({"label": f"{m['out']['name']} → {m['in']['name']} instead", "kind": "transfer",
                    "squad": sq, "captain": keep_cap(sq)})
    v = rec["value_next"]
    xi = [p for p in rec["xi"] if p["status"] == "a" and p["run"] and p["id"] != cap]
    picks = sorted(xi, key=lambda p: -v(p))[:RACE_CAPTAINS]
    rivals = rec.get("rival_caps") or {}
    for p in xi:                    # the rivals' favourite, if he is in your XI and not already there
        if rivals.get(p["id"]) and p not in picks and rivals[p["id"]] == max(rivals.values()):
            picks.append(p)
    for p in picks:
        out.append({"label": f"Captain {p['name']} instead", "kind": "captain", "squad": after, "captain": p["id"]})
    return out


def render_title_race(race):
    me = race["me"]
    wk = race["weeks"]
    span = f"GW{wk[0]}–{wk[-1]}" if len(wk) > 1 else f"GW{wk[0]}"
    L = ["## Title race", "",
         f"**You win the league in {me['win'] * 100:.0f}% of {race['sims']:,} simulated seasons** "
         f"(top two in {me['top2'] * 100:.0f}%). Final margin over the best rival: "
         f"{race['gap_mid']:+.0f} in the middle case, {race['gap_lo']:+.0f} to {race['gap_hi']:+.0f} "
         f"in four seasons out of five.", "",
         f"| Team | Now | Win | Top 2 | Projected | Squad xPts {span} | Chips to play | Form vs league |",
         "|---|---|---|---|---|---|---|---|"]
    short = {"Free Hit": "FH", "Bench Boost": "BB", "Triple Captain": "TC"}
    for r in race["rows"]:
        name = f"**{r['name']}**" if r["me"] else r["name"]
        ch = r.get("chips") or []
        chips = (", ".join(f"{short[c['chip']]} GW{c['gw']}" for c in ch)
                 + f" ({sum(c['gain'] for c in ch):+.1f})") if ch else "none"
        L.append(f"| {name} | {r['total']} | {r['win'] * 100:.0f}% | {r['top2'] * 100:.0f}% | "
                 f"{r['final']:.0f} | {r['horizon']:.0f} | {chips} | {r['edge']:+.1f}/GW |")
    L += ["", f"_Standings after GW{race['as_of']}. {span} are simulated player by player from xPts, so shared "
              f"players cancel out; the other {race['rest']} gameweeks use each manager's season form against "
              f"the league, of which {race['keep'] * 100:.0f}% is assumed to last. First-set chips still held are played in "
              f"their best week in view before GW19, and their xPts are in the squad column; Wildcards, the second "
              f"set from GW20 and future transfers are not modelled, and the percentages move a few points from day to day._", ""]
    L += render_race_decisions(race)
    return L


def render_race_decisions(race):
    ds = race.get("decisions") or []
    if len(ds) < 2:
        return []
    wk = race["weeks"]
    span = f"GW{wk[0]}–{wk[-1]}" if len(wk) > 1 else f"GW{wk[0]}"
    base = ds[0]
    L = ["### Title chance by decision", "",
         f"Each row plays the same {race['sims']:,} seasons with one choice changed from the call. "
         f"A captain counts for GW{wk[0]} only; a transfer counts for every simulated week.", "",
         f"| Decision | Win | Against the call | Your xPts {span} |", "|---|---|---|---|"]
    for d in ds:
        if d is base:
            vs = "—"
        elif abs(d["delta"]) < 2 * d["se"] or abs(d["delta"]) < 0.0005:
            vs = f"level ({d['delta'] * 100:+.1f})"
        else:
            vs = f"{d['delta'] * 100:+.1f} points"
        name = f"**{d['label']}**" if d is base else d["label"]
        L.append(f"| {name} | {d['win'] * 100:.1f}% | {vs} | {d['xpts'] - base['xpts']:+.1f} |"
                 if d is not base else f"| {name} | {d['win'] * 100:.1f}% | {vs} | {d['xpts']:.1f} |")
    caps = race.get("rival_caps") or {}
    if caps:
        L += ["", "_Rivals are assumed to captain last week's captain: "
                  + ", ".join(f"{t} {c}" for t, c in caps.items()) + "._"]
    L += [f"_Win chances are in percentage points; \"level\" means the difference is inside two standard "
          f"errors of the paired draws. The xPts column is the change from the call's total. "
          f"This informs; the call is still made by the dial and the transfer bars._", ""]
    return L


def title_race_json(race):
    if not race:
        return None
    return {"win": round(race["me"]["win"], 3), "top2": round(race["me"]["top2"], 3),
            "margin": {"p10": round(race["gap_lo"]), "p50": round(race["gap_mid"]), "p90": round(race["gap_hi"])},
            "as_of_gw": race["as_of"], "simulated_gws": race["weeks"], "sims": race["sims"],
            "table": [{"entry": r["entry"], "name": r["name"], "total": r["total"],
                       "win": round(r["win"], 3), "top2": round(r["top2"], 3),
                       "projected": round(r["final"]), "edge_per_gw": round(r["edge"], 1),
                       "chips": [{"chip": c["chip"], "gw": c["gw"], "gain": round(c["gain"], 1)} for c in r.get("chips") or []],
                       "wildcard": r.get("wildcard", False)} for r in race["rows"]],
            "rival_captains": race.get("rival_caps") or {},
            "decisions": [{"label": d["label"], "kind": d["kind"], "win": round(d["win"], 4),
                           "vs_call": round(d["delta"], 4), "se": round(d["se"], 4),
                           "xpts": round(d["xpts"], 1)} for d in race.get("decisions") or []]}


# ---------------------------------------------------------------- output

# ------------------------------------------------- bookmakers and set pieces

def load_odds(gw):
    """odds.json from fpld_odds.py, if it is for this gameweek."""
    try:
        data = json.loads(ODDS.read_text())
    except Exception:
        return {}
    return data if data.get("gw") == gw else {}


def duty_str(p):
    """'pens 1, corners 2': where FPL lists him in his club's set-piece order."""
    return ", ".join(f"{k} {v}" for k, v in p.get("duty", {}).items())


def outside_view(p, gw, odds):
    """What the bookmakers say about one player's next match: his side's
    expected goals, its clean-sheet chance and his own chance of scoring.
    None for anything not priced. A double gameweek shows the first match."""
    fx = next((x for x in p.get("run", []) if x["gw"] == gw), None)
    out = {"goals": None, "cs": None, "score": None}
    if fx:
        key = f"{p['club']}-{fx['opp']}" if fx["home"] else f"{fx['opp']}-{p['club']}"
        m = odds.get("matches", {}).get(key)
        if m:
            side = "home" if fx["home"] else "away"
            out["goals"], out["cs"] = m[f"{side}_goals"], m[f"{side}_cs"]
    s = odds.get("scorers", {}).get(str(p["id"]))
    if s:
        out["score"] = s["p"]
    return out


def render_outside(model, squad, odds):
    """Bookmakers' view of the gameweek and set-piece duty in your squad.
    Information for the reader and the agents; the call does not use it."""
    gw = model["gw"]
    matches, scorers = odds.get("matches", {}), odds.get("scorers", {})
    takers = [p for p in squad if p.get("duty")]
    if not matches and not scorers and not takers:
        return []
    L = [f"## Bookmakers and set pieces, GW{gw}", "",
         "_For information: the call above does not use these. Match odds are from football-data.co.uk; "
         "in testing they forecast clean sheets better than the model's own fixture terms._", ""]
    if matches:
        L += ["| Match | Expected goals | Clean sheet, home | Clean sheet, away |", "|---|---|---|---|"]
        for m in matches.values():
            L.append(f"| {m['home']} v {m['away']} | {m['home_goals']:.1f} – {m['away_goals']:.1f} | "
                     f"{m['home_cs']:.0%} | {m['away_cs']:.0%} |")
        L.append("")
    if squad:
        pct = lambda v: f"{v:.0%}" if v is not None else "–"
        L += ["| Your player | Pos | Team goals | Clean sheet | To score | Set pieces |", "|---|---|---|---|---|---|"]
        for p in sorted(squad, key=lambda x: (["GK", "DEF", "MID", "FWD"].index(x["pos"]), -x["price"])):
            v = outside_view(p, gw, odds)
            goals = f"{v['goals']:.1f}" if v["goals"] is not None else "–"
            L.append(f"| {p['name']} | {p['pos']} | {goals} | {pct(v['cs'])} | {pct(v['score'])} | "
                     f"{duty_str(p) or '–'} |")
        L.append("")
    if scorers:
        mine = {p["id"] for p in squad}
        top = sorted(((v["p"], model["players"][int(k)]) for k, v in scorers.items()
                      if int(k) in model["players"]), key=lambda x: -x[0])[:8]
        L += ["**Most likely to score:** " + ", ".join(
            f"{p['name']} {pr:.0%}{' (yours)' if p['id'] in mine else ''}" for pr, p in top), "",
              "_Scoring chances are the bookmakers' prices with their margin left in, so they run high. "
              "Use them to rank players, not as true probabilities._", ""]
    else:
        L += ["_Goalscorer odds: none for this gameweek yet. They are fetched within four days of a "
              "deadline, and need the ODDS_API_KEY secret._", ""]
    return L


def outside_json(model, squad, odds):
    gw = model["gw"]
    players = []
    for p in squad:
        v = outside_view(p, gw, odds)
        players.append({"id": p["id"], "name": p["name"], "team_goals": v["goals"],
                        "clean_sheet": v["cs"], "to_score": v["score"], "set_pieces": p.get("duty", {})})
    top = sorted(((v["p"], int(k)) for k, v in odds.get("scorers", {}).items()
                  if int(k) in model["players"]), reverse=True)[:15]
    return {"matches": list(odds.get("matches", {}).values()), "squad": players,
            "top_scorers": [{"id": i, "name": model["players"][i]["name"],
                             "club": model["players"][i]["club"], "to_score": pr} for pr, i in top],
            "matches_pulled": odds.get("matches_pulled"), "scorers_pulled": odds.get("scorers_pulled")}


# ---------------------------------------------------- availability, minutes

def recent_minutes(ids, n=6):
    """{element id: minutes in each of his club's last n matches, oldest
    first} from xpts.db. Empty when the database isn't there."""
    db = HOME / "xpts.db"
    if not db.exists() or not ids:
        return {}
    import sqlite3
    out = {}
    try:
        conn = sqlite3.connect(db)
        marks = ",".join("?" * len(ids))
        rows = conn.execute(
            f"SELECT element, gw, minutes FROM player_gw_detail "
            f"WHERE season = (SELECT MAX(season) FROM player_gw_detail) AND element IN ({marks}) "
            f"AND (gw, fixture) IN (SELECT gw, fixture FROM player_gw_detail "
            f"WHERE season = (SELECT MAX(season) FROM player_gw_detail) "
            f"GROUP BY gw, fixture HAVING MAX(minutes) >= 90) "   # matches still to come hold zeros
            f"ORDER BY gw, fixture", list(ids)).fetchall()
        conn.close()
    except Exception:
        return {}
    for element, _, minutes in rows:
        out.setdefault(element, []).append(int(minutes or 0))
    return {k: v[-n:] for k, v in out.items()}


def news_date(p):
    try:
        return datetime.fromisoformat(p["news_added"].replace("Z", "+00:00")).strftime("%-d %b")
    except Exception:
        return ""


def availability(model, squad, xpts_data, extra_ids=()):
    """What is known today about who will play, without a web search:
    FPL's status and news for your players and for every flagged player,
    each of your players' minutes in recent matches, and the model's
    chance that he plays at all."""
    ids = [p["id"] for p in squad] + [i for i in extra_ids if i in model["players"]]
    mins = recent_minutes(ids)

    def row(p):
        m = mins.get(p["id"], [])
        pred = (xpts_data or {}).get(p["id"]) or {}
        return {"id": p["id"], "name": p["name"], "club": p["club"], "pos": p["pos"],
                "status": STATUS.get(p["status"], "Available") if p["status"] != "a" else "Available",
                "chance": p.get("chance"), "news": p.get("news", ""), "news_date": news_date(p),
                "minutes": m, "starts": sum(1 for x in m if x >= 60), "matches": len(m),
                "p_play": pred.get("p_play")}
    mine = {p["id"] for p in squad}
    flagged = [row(p) for p in model["players"].values()
               if p["id"] not in mine and (p["status"] != "a" or p.get("news"))]
    owned = {p["id"]: p["owned"] for p in model["players"].values()}
    flagged.sort(key=lambda r: -owned.get(r["id"], 0))
    return {"squad": [row(p) for p in squad],
            "others": [row(model["players"][i]) for i in extra_ids
                       if i in model["players"] and i not in mine],
            "flagged": flagged}


def render_availability(av, show_flagged=12):
    if not av or not av["squad"]:
        return []

    def line(r):
        if r["status"] != "Available" or r["news"]:
            ch = f", {r['chance']}% chance" if r["chance"] is not None else ""
            when = f" ({r['news_date']})" if r["news_date"] else ""
            fpl = f"{r['status']}{ch}: {r['news'] or 'no detail'}{when}"
        else:
            fpl = "No flag"
        mins = " ".join(str(x) for x in r["minutes"]) or "–"
        starts = f"{r['starts']} of {r['matches']}" if r["matches"] else "–"
        play = f"{r['p_play']:.0%}" if r["p_play"] is not None else "–"
        return f"| {r['name']} ({r['club']}) | {fpl} | {mins} | {starts} | {play} |"
    L = ["## Availability and minutes", "",
         "_FPL's own flags and news, read today, and minutes in each player's recent matches (oldest first). "
         "A start is 60 minutes or more. \"Plays\" is the model's chance he gets on the pitch at all, "
         "which is not the chance he starts._", "",
         "| Player | FPL status | Minutes, recent matches | Starts | Plays |", "|---|---|---|---|---|"]
    L += [line(r) for r in av["squad"]]
    if av["others"]:
        L += ["", "Players in the call and the top options:", "",
              "| Player | FPL status | Minutes, recent matches | Starts | Plays |", "|---|---|---|---|---|"]
        L += [line(r) for r in av["others"]]
    # A second keeper who never plays is by design, not a risk worth naming.
    risky = [r for r in av["squad"] if r["matches"] >= 4 and r["starts"] <= r["matches"] / 2
             and not (r["pos"] == "GK" and r["starts"] == 0)]
    if risky:
        L += ["", "**Minutes risk in your squad:** " + ", ".join(
            f"{r['name']} ({r['starts']} starts in {r['matches']})" for r in risky) + "."]
    if av["flagged"]:
        L += ["", f"**Flagged elsewhere, most-owned first** ({len(av['flagged'])} in all; "
                  "the full list is in `brief.json` under `availability.flagged`):", ""]
        for r in av["flagged"][:show_flagged]:
            ch = f", {r['chance']}% chance" if r["chance"] is not None else ""
            when = f" ({r['news_date']})" if r["news_date"] else ""
            L.append(f"- {r['name']} ({r['club']}): {r['status']}{ch}. {r['news'] or 'No detail.'}{when}")
    L.append("")
    return L


def run_str(p, n=5):
    if not p["run"]:
        return "no fixtures in window"
    return " ".join(f"{x['opp'].upper() if x['home'] else x['opp'].lower()}({x['fdr']})" for x in p["run"][:n])


def brief(cfg, model, squad, source, d, standings, state=None, rec=None):
    gw, H = model["gw"], cfg["horizon"]
    L = [f"# fpld — {datetime.now().strftime('%A %-d %B %Y')}", ""]

    if model["deadline"]:
        try:
            dl = datetime.fromisoformat(model["deadline"].replace("Z", "+00:00"))
            hrs = (dl - datetime.now(timezone.utc)).total_seconds() / 3600
            L += [f"**GW{gw} deadline** {dl.astimezone().strftime('%a %-d %b, %H:%M')} "
                  f"— {'PASSED' if hrs < 0 else f'{hrs:.0f}h away'}", ""]
        except Exception:
            pass

    # Risk dial
    mode = None
    if standings:
        me = next((r for r in standings if r["entry"] == cfg["team_id"]), None)
        top = standings[0] if standings else None
        if me and top:
            behind = top["total"] - me["total"]
            left = 38 - model["finished"]
            mode, gloss = dial(behind, left, gw=model["gw"])
            L += ["## Where you stand", "",
                  f"- Mini-league: **{me['rank']} of {len(standings)}**, {behind} behind {top['entry_name']}",
                  f"- Gameweeks left: {left}",
                  f"- **Mode: {mode}** — {gloss}", ""]

    if rec and rec.get("title_race"):
        L += render_title_race(rec["title_race"])

    # Squad state — what every transfer decision depends on
    if state and squad:
        L += ["## Squad state", ""]
        ft = state.get("free_transfers")
        if ft is not None:
            L.append(f"- Free transfers: **{ft}** ({state['ft_source']})")
        else:
            L.append("- Free transfers: unknown — check the app before acting on any proposal")
        if state.get("bank") is not None:
            L.append(f"- Bank: £{state['bank']:.1f}m ({state['bank_source']})")
        else:
            L.append("- Bank: unknown since your last transfers — record it with `--squad-swap ... --bank`")
        if state.get("squad_sell") is not None:
            gap = state["squad_now"] - state["squad_sell"]
            note = (f"; {state['sell_unknown']} purchase price(s) unknown, taken at today's price"
                    if state.get("sell_unknown") else "")
            L.append(f"- Squad sells for **£{state['squad_sell']:.1f}m** (£{state['squad_now']:.1f}m at today's "
                     f"prices, £{gap:.1f}m of rises you can't cash{note})")
            if state.get("bank") is not None:
                L.append(f"- To spend on a new 15: **£{state['squad_sell'] + state['bank']:.1f}m**")
        if state.get("chips") is not None:
            chips = ", ".join(state["chips"]) or "none"
            expiry = (" — unused first-set chips are lost after the GW19 deadline"
                      if gw <= 19 and state["chips"] else "")
            L.append(f"- Chips left this half: {chips}{expiry}")
        L.append("")

    # Alerts — the reason this runs daily
    L += ["## Overnight changes", ""]
    owned = {p["id"] for p in squad}
    watch = {w.lower() for w in cfg.get("watchlist", [])}

    def mine(p):
        return p["id"] in owned or p["name"].lower() in watch

    def tag(p):
        if p["id"] in owned:
            return " *(squad)*"
        if p["name"].lower() in watch:
            return " *(watchlist)*"
        return ""

    # Your squad and watchlist flags — always show these
    hit = False
    for p in d["flags"]:
        if mine(p):
            hit = True
            ch = f" ({p['chance']}% chance)" if p["chance"] is not None else ""
            L.append(f"- 🔴 **{p['name']}** ({p['club']}) — {STATUS.get(p['status'], p['status'])}{ch}. "
                     f"{p['news'] or 'No detail given.'}")
    for p in d["cleared"]:
        if mine(p):
            hit = True
            L.append(f"- 🟢 **{p['name']}** ({p['club']}) is available again.")
    for p, delta in d["price"]:
        if mine(p):
            hit = True
            L.append(f"- {'📈' if delta > 0 else '📉'} **{p['name']}** {delta:+.1f} to £{p['price']:.1f}m")
    if not hit:
        L.append("- Nothing changed for your squad or watchlist.")

    # Biggest price movers league-wide — surface value you weren't looking for
    top_risers = sorted([p for p, delta in d["price"] if delta > 0 and not mine(p)],
                        key=lambda x: x["price"], reverse=True)[:5]
    top_fallers = sorted([p for p, delta in d["price"] if delta < 0 and not mine(p)],
                         key=lambda x: x["price"], reverse=True)[:5]
    if top_risers or top_fallers:
        L.append("")
        L.append("**Biggest movers league-wide** (outside your squad and watchlist):")
        for p in top_risers:
            L.append(f"- 📈 {p['name']} ({p['club']}, {p['pos']}, £{p['price']:.1f}m, {p['owned']:.1f}% owned)")
        for p in top_fallers:
            L.append(f"- 📉 {p['name']} ({p['club']}, {p['pos']}, £{p['price']:.1f}m, {p['owned']:.1f}% owned)")
    L.append("")

    # Blank and double gameweeks for the rest of the season, and what moved overnight
    L += render_calendar(model.get("calendar"), d.get("calendar"))

    # Price pressure on your own players
    risky = sorted([p for p in squad if p["net_transfers"] < -60000], key=lambda x: x["net_transfers"])[:3]
    if risky:
        L += ["**Under selling pressure** (rough — FPL's real formula is private):", ""]
        L += [f"- {p['name']}: {p['net_transfers']:+,.0f} net transfers this gameweek" for p in risky]
        L.append("")

    # Price change alerts — flag ANY player likely to rise/fall tonight
    RISE_THRESHOLD = 100000   # net transfers suggesting an imminent rise
    FALL_THRESHOLD = -100000  # net transfers suggesting an imminent fall
    risers = sorted([p for p in model["players"].values()
                     if p["net_transfers"] >= RISE_THRESHOLD],
                    key=lambda x: -x["net_transfers"])[:10]
    fallers = sorted([p for p in model["players"].values()
                      if p["net_transfers"] <= FALL_THRESHOLD],
                     key=lambda x: x["net_transfers"])[:10]
    if risers or fallers:
        L += ["## Price watch", "",
              "_Players likely to change price tonight (net transfer proxy). "
              "Squad and watchlist players highlighted._", ""]
        for p in risers:
            L.append(f"- 📈 **{p['name']}** ({p['club']}, {p['pos']}, £{p['price']:.1f}m, "
                     f"{p['owned']:.1f}% owned) — {p['net_transfers']:+,.0f} net transfers, "
                     f"likely to **rise**{tag(p)}")
        for p in fallers:
            L.append(f"- 📉 **{p['name']}** ({p['club']}, {p['pos']}, £{p['price']:.1f}m, "
                     f"{p['owned']:.1f}% owned) — {p['net_transfers']:+,.0f} net transfers, "
                     f"likely to **fall**{tag(p)}")
        L.append("")

    # Squad over the horizon
    L += [f"## Your squad, next {H} gameweeks", "",
          f"_Source: {source}. Uppercase = home, lowercase = away, (n) = difficulty._", "",
          "| Player | Pos | £ now | Paid | Sells | Form | Next fixtures | Avg FDR |", "|---|---|---|---|---|---|---|---|"]
    # Build sets of clubs with doubles/blanks for squad annotation
    dgw_clubs = set()
    for clubs in model.get("doubles", {}).values():
        dgw_clubs.update(clubs)
    blank_clubs = set()
    for clubs in model.get("blanks_by_gw", {}).values():
        blank_clubs.update(clubs)

    for p in sorted(squad, key=lambda x: (["GK", "DEF", "MID", "FWD"].index(x["pos"]), -x["price"])):
        flag = " ⚠️" if p["status"] != "a" else ""
        fixtures = run_str(p, H)
        if p["club"] in dgw_clubs:
            fixtures += " (DGW)"
        if p["club"] in blank_clubs:
            fixtures += " ⚠️ BLANK"
        paid = f"{p['bought']:.1f}" if "bought" in p else "?"
        L.append(f"| {p['name']}{flag} | {p['pos']} | {p['price']:.1f} | {paid} | {sell(p):.1f} | {p['form']:.1f} | "
                 f"{fixtures} | {p['fdr']:.1f} |")
    L.append("")

    # Proposals
    xpts_data, xpts_mature = load_xpts()
    using_xpts = xpts_data is not None and xpts_mature
    xpts_available = xpts_data is not None  # immature model exists but not primary

    xp, xp_next, scoring_label, use_diff, use_shield, has_diff = make_scorers(
        mode, xpts_data, using_xpts, H)

    if rec and squad and not (squad and all(p["form"] == 0 for p in squad)):
        L += render_call(rec, H)
        L += render_facts()
        if rec.get("plan"):
            L += render_plan(rec["plan"], rec)
        if rec.get("chips"):
            L += render_chips(rec["chips"])
        if rec.get("free_hit"):
            L += render_free_hit(rec["free_hit"])

    L += render_availability(model.get("availability"))
    L += render_outside(model, squad, model.get("odds") or {})

    L += ["## Transfer options — nothing is applied", ""]
    if using_xpts:
        if use_diff:
            L.append("_Ranked by differential xPts — low league EO, high ceiling._")
        elif use_shield:
            L.append("_Ranked by template xPts — high league EO, protect your lead._")
        else:
            L.append(f"_Ranked by xPts over the next {H} gameweeks; the bracket is the gain "
                     f"over the player replaced. A hit costs 4._")
        L.append("")
    elif xpts_available:
        L.append("_Ranked by heuristic. xPts shown for reference only (model not validated)._")
        L.append("")
    preseason = squad and all(p["form"] == 0 for p in squad)
    if preseason:
        L += ["_No gameweek has been scored, so form is zero across the board and the "
              "transfer scoring has nothing real to work with. Proposals resume once "
              "GW1 is in — anything suggested now would be noise._", ""]
    weakest = [] if preseason else sorted(
        [p for p in squad if p["minutes"] > 0 or p["status"] != "a"],
        key=lambda x: (x["status"] == "a", xp(x)))[:3]
    pool = sorted(model["players"].values(), key=lambda x: -xp(x))
    # The same shortlists as data, for brief.json and the web app.
    shortlists = model["shortlists"] = []

    if not weakest and not preseason:
        L.append("_No squad data yet — seed `squad_fallback` in config.json, or wait for GW1 to finish._")
    for w in weakest:
        bank = (state or {}).get("bank")
        budget = sell(w) + (bank if bank is not None else 0.3)
        opts = [p for p in pool if p["pos"] == w["pos"] and p["id"] not in owned
                and p["price"] <= budget and p["club"] != w["club"]
                and xp(p) > xp(w)][:3]
        ref_xpts_w = ""
        if xpts_available and not using_xpts:
            pred = xpts_data.get(w["id"])
            if pred:
                ref_xpts_w = f", xPts {pred['xpts_horizon']:.1f}*"
        L.append(f"**Consider replacing {w['name']}** ({w['pos']}, £{w['price']:.1f}m, "
                 f"{scoring_label} {xp(w):.1f}{ref_xpts_w}, FDR {w['fdr']:.1f})")
        if w["status"] != "a":
            L.append(f"- Flagged: {w['news'] or STATUS.get(w['status'])}")
        def short(p):
            return {"id": p["id"], "name": p["name"], "pos": p["pos"], "club": p["club"],
                    "price": p["price"], "owned": p["owned"], "form": p["form"],
                    "score": round(xp(p), 2),
                    "fixtures": [{"gw": f["gw"], "opp": f["opp"], "home": f["home"],
                                  "fdr": f["fdr"]} for f in p["run"][:H]]}
        shortlists.append({
            "out": dict(short(w), sell=sell(w), status=w["status"],
                        news=w["news"] or (STATUS.get(w["status"]) if w["status"] != "a" else "")),
            "budget": round(budget, 1), "ranked_by": scoring_label,
            "options": [dict(short(o), gain=round(xp(o) - xp(w), 2)) for o in opts]})
        if not opts:
            L.append(f"- No affordable {w['pos']} rates higher. Hold.")
        for o in opts:
            ref_xpts_o = ""
            if xpts_available and not using_xpts:
                pred = xpts_data.get(o["id"])
                if pred:
                    ref_xpts_o = f", xPts {pred['xpts_horizon']:.1f}*"
            eo_str = ""
            if has_diff:
                pred = xpts_data.get(o["id"])
                if pred and "league_eo" in pred:
                    eo_str = f", league EO {pred['league_eo']:.0f}%"
            L.append(f"- → **{o['name']}** ({o['club']}, £{o['price']:.1f}m, {o['owned']:.1f}% owned{eo_str}) "
                     f"{scoring_label} {xp(o):.1f} ({xp(o) - xp(w):+.1f}){ref_xpts_o}, "
                     f"form {o['form']:.1f}, fixtures {run_str(o, H)}")
        L.append("")

    # Captaincy
    L += [f"## Captain shortlist, GW{gw}", ""]
    caps = sorted([p for p in squad if p["status"] == "a"], key=lambda x: -xp_next(x))[:4]
    for c in caps:
        first = c["run"][0] if c["run"] else None
        where = f"{'vs' if first['home'] else 'at'} {first['opp']} (FDR {first['fdr']})" if first else "no fixture"
        xpts_str = f"xPts {xp_next(c):.2f}" if using_xpts else f"ceiling {captain_score(c)}"
        eo_cap = ""
        if has_diff:
            pred = xpts_data.get(c["id"])
            if pred and "league_eo" in pred:
                eo_cap = f", league EO {pred['league_eo']:.0f}%"
        L.append(f"- **{c['name']}** — {where}, {xpts_str}, "
                 f"xGI/90 {c['xgi90']:.2f}, {c['owned']:.1f}% owned{eo_cap}")
    L += ["", "---", ""]
    if using_xpts:
        L.append("_Proposals and captaincy ranked by xPts = chance he plays an hour × expected points "
                 f"if he does, plus a little for a cameo. Checked out of sample: {XPTS_NOTE}. Weekly points are mostly "
                 "noise, so read small gaps between players as a tie._")
    elif xpts_available:
        L.append("_Proposals ranked by heuristic (form 32%, fixtures 28%, value 22%, threat 18%). "
                 f"The xPts model is **not trusted yet**: {XPTS_NOTE}. It takes over once it "
                 "beats the naive baseline out of sample._")
    else:
        L.append("_Transfer scores weight form 32%, fixtures 28%, points per million 22%, "
                 "threat 18%. Captaincy ranked by ceiling. Run `python3 fpld_xpts.py --pull --train` "
                 "to switch to ML-based xPts._")
    return "\n".join(L)


# ---------------------------------------------------------------- scorecard

def _load(path):
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except Exception:
        return {}


def log_decision(rec, squad, source):
    """Remember what the brief called for this gameweek. Rewritten on every
    run until the deadline, so the last one before it is what gets graded."""
    if not rec:
        return
    log = _load(DECISIONS)
    log[str(rec["gw"])] = {**rec_json(rec), "date": datetime.now().strftime("%Y-%m-%d"),
                           "squad": [p["id"] for p in squad], "squad_source": source}
    DECISIONS.write_text(json.dumps(log, ensure_ascii=False, indent=1))


def call_team(dec, pts, mins, pos):
    """What the brief's whole call would have scored: its squad after its
    transfers, its XI, bench order, captain and vice, played by FPL's own
    rules. A starter who did not play is replaced by the first substitute
    who did and keeps the formation legal; the vice-captain takes the
    armband when the captain did not play; a hit costs 4. Returns
    {"pts", "subs", "captain"} or None when the call has no XI on record."""
    xi = [p["id"] for p in dec.get("xi", [])]
    bench = [p["id"] for p in dec.get("bench", [])]
    if len(xi) != 11 or not all(pos(i) for i in xi + bench):
        return None
    subs = []
    for out in [i for i in xi if not mins(i)]:
        for sub in bench:
            if sub in xi or not mins(sub):
                continue
            trial = [sub if i == out else i for i in xi]
            n = {k: sum(pos(i) == k for i in trial) for k in XI_MIN}
            if n["GK"] == 1 and all(n[k] >= XI_MIN[k] for k in XI_MIN):
                xi = trial
                subs.append((out, sub))
                break
    cap, vice = (dec.get("captain") or {}).get("id"), (dec.get("vice") or {}).get("id")
    band = cap if cap in xi and mins(cap) else vice if vice in xi and mins(vice) else None
    hits = sum(1 for m in dec.get("transfers", []) if m.get("hit"))
    return {"pts": sum(pts(i) for i in xi) + (pts(band) if band else 0) - 4 * hits,
            "subs": subs, "captain": band}


def grade_decision(dec, picks, entry_history, pts, mins=None, pos=None, chip=None):
    """Score one gameweek's call against what you did. Pure function of its
    inputs so it can be tested without the API."""
    final = {p["element"] for p in picks}
    cap = next((p["element"] for p in picks if p.get("is_captain")), None)
    out = {"mode": dec.get("mode"), "using_xpts": dec.get("using_xpts")}

    rec_cap = (dec.get("captain") or {}).get("id")
    if rec_cap and cap:
        out["captain"] = {"brief": rec_cap, "brief_pts": pts(rec_cap),
                          "yours": cap, "your_pts": pts(cap), "same": rec_cap == cap}

    # The XI can only be compared when the brief was looking at the squad
    # you ended up with.
    rec_xi = [p["id"] for p in dec.get("xi", [])]
    rec_15 = set(rec_xi) | {p["id"] for p in dec.get("bench", [])}
    if rec_xi and rec_15 == final and rec_cap:
        yours = sum(pts(p["element"]) * p.get("multiplier", 0) for p in picks)
        out["xi"] = {"brief_pts": sum(pts(i) for i in rec_xi) + pts(rec_cap), "your_pts": yours}

    moves = []
    for m in dec.get("transfers", []):
        i, o = m["in"]["id"], m["out"]["id"]
        moves.append({"out": o, "in": i, "hit": m.get("hit", False),
                      "followed": i in final and o not in final,
                      "delta": pts(i) - pts(o) - (4 if m.get("hit") else 0)})
    out["transfers"] = moves
    out["rolled"] = not moves
    out["hits_taken"] = int(num(entry_history.get("event_transfers_cost")))
    # The whole call against your whole week. Only fair when the call started from the squad you
    # had (so the only differences are decisions) and you played no chip.
    team = call_team(dec, pts, mins, pos) if mins and pos else None
    if team:
        made = {m["out"]["id"] for m in dec.get("transfers", [])}
        base = (rec_15 - {m["in"]["id"] for m in dec.get("transfers", [])}) | made
        # FPL adds its own substitutions a day or so after the last match. Until
        # then its figure for you has none while the call's has, so your picks
        # are scored the same way as the call. A chip week keeps FPL's figure.
        yours = int(num(entry_history.get("points")))
        order = sorted(picks, key=lambda p: p.get("position", 0))
        if not chip and len(order) == 15 and all("position" in p for p in order):
            mine = call_team({"xi": [{"id": p["element"]} for p in order[:11]],
                              "bench": [{"id": p["element"]} for p in order[11:]],
                              "captain": {"id": cap},
                              "vice": {"id": next((p["element"] for p in order if p.get("is_vice_captain")), None)}},
                             pts, mins, pos)
            yours = mine["pts"] if mine else yours
        out["team"] = {"brief_pts": team["pts"],
                       "your_pts": yours - out["hits_taken"],
                       "subs": len(team["subs"]), "chip": chip,
                       "same_start": set(dec.get("squad") or base) == base}
    return out


def agent_pick_for(gw, deadline=None):
    """The staff's last recorded pick for a gameweek before its deadline
    (collected from issue comments by .github/scripts/collect_picks.py)."""
    picks = [p for p in _load(AGENT_PICKS).values()
             if p.get("gw") == gw and p.get("at") and (not deadline or p["at"] < deadline)]
    return max(picks, key=lambda p: p["at"]) if picks else None


def resolve_name(raw, elements, teams, prefer=()):
    """Element id for a name as an agent wrote it ("Barnes" or "Barnes (NEW)"),
    or None when it matches nobody or can't be told apart."""
    m = re.match(r"\s*(.*?)\s*(?:\(([A-Za-z]{2,4})\))?\s*$", raw or "")
    k, club = norm(m.group(1)), (m.group(2) or "").upper()
    if not k:
        return None
    full = lambda e: norm(f"{e.get('first_name', '')} {e.get('second_name', '')}")
    hits = [e for e in elements.values() if norm(e.get("web_name", "")) == k] \
        or [e for e in elements.values() if k in full(e)]
    if club:
        hits = [e for e in hits if teams.get(e.get("team")) == club]
    if len(hits) > 1:
        hits = [e for e in hits if e["id"] in prefer] or hits
    return hits[0]["id"] if len(hits) == 1 else None


def grade_agent(pick, dec, final, pts, resolve):
    """Score an agent's recorded pick the same way as the brief's call."""
    cap = resolve(pick.get("captain"))
    brief_cap = (dec.get("captain") or {}).get("id")
    out = {"agent": pick.get("agent"), "at": pick.get("at"), "chip": pick.get("chip"),
           "captain": cap, "captain_pts": pts(cap) if cap else None,
           "overruled_captain": bool(cap and brief_cap and cap != brief_cap),
           "unmatched": [] if cap else [pick.get("captain")]}
    moves = []
    for m in pick.get("transfers", []):
        o, i = resolve(m.get("out")), resolve(m.get("in"))
        if o and i:
            moves.append({"out": o, "in": i, "delta": pts(i) - pts(o),
                          "followed": i in final and o not in final})
        else:
            out["unmatched"].append(f"{m.get('out')} → {m.get('in')}")
    brief_moves = {(m["out"]["id"], m["in"]["id"]) for m in dec.get("transfers", [])}
    out["transfers"] = moves
    out["overruled_transfers"] = {(m["out"], m["in"]) for m in moves} != brief_moves
    return out


def scorecard_lines(gw, picks, entry_history, pts, name, agent_pick=None, resolve=None, made=(),
                    mins=None, pos=None, chip=None):
    """Grade this gameweek's call, save it, and report the season so far."""
    dec = _load(DECISIONS).get(str(gw))
    if not dec:
        return []
    card = _load(SCORECARD)
    card[str(gw)] = g = grade_decision(dec, picks, entry_history, pts, mins, pos, chip)
    final = {p["element"] for p in picks}
    if agent_pick and resolve:
        g["coach"] = grade_agent(agent_pick, dec, final, pts, resolve)
    g["your_moves"] = {"n": len(made), "delta": sum(pts(i) - pts(o) for o, i in made) - g["hits_taken"]}
    SCORECARD.write_text(json.dumps(card, indent=1))

    L = ["### How the brief's call did" + (", and the staff's" if g.get("coach") else ""), ""]
    t = g.get("team")
    if t:
        diff = t["brief_pts"] - t["your_pts"]
        L.append(f"- **Whole week: the brief's call would have scored {t['brief_pts']}, you scored "
                 f"{t['your_pts']}** ({'following it was worth %+d' % diff if diff else 'level'}). "
                 f"Its transfers, XI, bench order and captain, with auto-subs"
                 + (f" ({t['subs']} made)" if t["subs"] else "") + " and hits."
                 + (f" You played {CHIP_NAMES.get(t['chip'], t['chip'])}, so the two are not like for like."
                    if t.get("chip") else "")
                 + ("" if t.get("same_start") else " The call was looking at a different squad from the one "
                    "you started the week with, so part of the difference is not a decision."))
    c = g.get("captain")
    if c:
        if c["same"]:
            L.append(f"- Captain: you and the brief both had {name(c['yours'])} ({c['your_pts']}pts).")
        else:
            L.append(f"- Captain: brief said {name(c['brief'])} ({c['brief_pts']}pts), you went "
                     f"{name(c['yours'])} ({c['your_pts']}pts) — "
                     f"{2 * (c['your_pts'] - c['brief_pts']):+d} to you.")
    x = g.get("xi")
    if x and not t:
        L.append(f"- XI: the brief's eleven and captain would have scored {x['brief_pts']}, "
                 f"yours scored {x['your_pts']} (the brief's figure has no auto-subs).")
    for m in g["transfers"]:
        did = "you made it" if m["followed"] else "you didn't make it"
        L.append(f"- Transfer: brief said {name(m['out'])} → {name(m['in'])}; {did}. "
                 f"This week it was worth {m['delta']:+d}.")
    if g["rolled"]:
        L.append("- Transfer: brief said roll."
                 + (f" You took a {g['hits_taken']}pt hit." if g["hits_taken"] else ""))
    k = g.get("coach")
    if k:
        who = k.get("agent") or "the coach"
        if k["captain"]:
            brief_pts = c["brief_pts"] if c else None
            verdict = ("agreed with the brief" if not k["overruled_captain"] or brief_pts is None
                       else f"overruled the brief, {2 * (k['captain_pts'] - brief_pts):+d}")
            L.append(f"- Staff ({who}): captain {name(k['captain'])} ({k['captain_pts']}pts) — {verdict}.")
        if k["transfers"]:
            for m in k["transfers"]:
                L.append(f"- Staff transfer: {name(m['out'])} → {name(m['in'])}, worth {m['delta']:+d} "
                         f"this week before any hit; {'you made it' if m['followed'] else 'you did not make it'}.")
        elif not any("→" in str(u) for u in k["unmatched"]):
            L.append("- Staff transfer: roll.")
        if k["unmatched"]:
            L.append(f"- Staff pick not graded, name not recognised: {', '.join(str(u) for u in k['unmatched'])}.")
    if g["your_moves"]["n"]:
        L.append(f"- Your {g['your_moves']['n']} transfer(s) were worth {g['your_moves']['delta']:+d} "
                 f"this week after hits.")

    # Season to date
    weeks = [card[k] for k in sorted(card, key=int)]
    caps = [w["captain"] for w in weeks if w.get("captain")]
    xis = [w["xi"] for w in weeks if w.get("xi")]
    trs = [m for w in weeks for m in w.get("transfers", [])]
    if len(weeks) > 1:
        L += ["", f"**Season scorecard ({len(weeks)} gameweeks graded)**", ""]
        fair = [w["team"] for w in weeks if w.get("team") and not w["team"].get("chip")
                and w["team"].get("same_start")]
        if fair:
            xis = []            # the whole-week figure replaces the XI-only one
            ahead = sum(w["brief_pts"] > w["your_pts"] for w in fair)
            L.append(f"- Whole weeks, no chip played: the brief's call {sum(w['brief_pts'] for w in fair)}, "
                     f"you {sum(w['your_pts'] for w in fair)} over {len(fair)} week{'s' if len(fair) != 1 else ''} "
                     f"({sum(w['brief_pts'] - w['your_pts'] for w in fair):+d} for following it; "
                     f"the call ahead in {ahead}).")
        if caps:
            L.append(f"- Captain points (before doubling): brief {sum(c['brief_pts'] for c in caps)}, "
                     f"you {sum(c['your_pts'] for c in caps)}; "
                     f"same pick in {sum(c['same'] for c in caps)} of {len(caps)} weeks.")
        if xis:
            L.append(f"- XI on the same squad: brief {sum(x['brief_pts'] for x in xis)}, "
                     f"you {sum(x['your_pts'] for x in xis)} over {len(xis)} weeks.")
        if trs:
            L.append(f"- Recommended transfers: {len(trs)}, worth {sum(m['delta'] for m in trs):+d} "
                     f"in their first week; you made {sum(m['followed'] for m in trs)}.")
        mine = [w["your_moves"] for w in weeks if w.get("your_moves")]
        if any(m["n"] for m in mine):
            L.append(f"- Your transfers: {sum(m['n'] for m in mine)}, worth "
                     f"{sum(m['delta'] for m in mine):+d} in their first week after hits.")
        staff = [w for w in weeks if (w.get("coach") or {}).get("captain") and w.get("captain")]
        if staff:
            over = [w for w in staff if w["coach"]["overruled_captain"]]
            L.append(f"- Staff captain over {len(staff)} graded week(s): staff "
                     f"{sum(w['coach']['captain_pts'] for w in staff)}, brief "
                     f"{sum(w['captain']['brief_pts'] for w in staff)}, you "
                     f"{sum(w['captain']['your_pts'] for w in staff)}.")
            if over:
                L.append(f"- When the staff overruled the brief's captain ({len(over)} week(s)): staff "
                         f"{sum(w['coach']['captain_pts'] for w in over)}, brief "
                         f"{sum(w['captain']['brief_pts'] for w in over)}.")
        smoves = [m for w in weeks for m in (w.get("coach") or {}).get("transfers", [])]
        if smoves:
            L.append(f"- Staff transfers: {len(smoves)}, worth {sum(m['delta'] for m in smoves):+d} "
                     f"in their first week before hits.")
    L.append("")
    return L


def model_check_lines(maturity=None):
    """Is the model honest? What it said against what happened, out of
    sample, from the walk-forward validation saved with the predictions."""
    if maturity is None:
        maturity = _load(HOME / "xpts_predictions.json").get("_maturity") or {}
    val = maturity.get("validation") or {}
    cal = val.get("calibration") or {}
    hour, points = cal.get("hour") or [], cal.get("points") or []
    if not hour and not points:
        return []
    gws = val.get("gws") or []
    span = f"GW{gws[0]}–{gws[-1]}" if gws else "this season"
    L = ["### Is the model honest?", ""]
    edges = [b["lo"] for b in hour]
    if hour:
        L += ["| Chance of an hour | Model said | Happened | Times |", "|---|---|---|---|"]
        for b in hour:
            hi = min([e for e in edges if e > b["lo"]] + [1.0])
            L.append(f"| {b['lo'] * 100:.0f}–{hi * 100:.0f}% | {b['said'] * 100:.0f}% | {b['did'] * 100:.0f}% | {b['n']} |")
        L.append("")
    if points:
        L += ["| xPts | Model said | Scored | Times |", "|---|---|---|---|"]
        for b in points:
            band = f"{b['lo']:.0f}+" if b is points[-1] else f"{b['lo']:.0f}–{b['lo'] + 1:.0f}"
            L.append(f"| {band} | {b['said']:.1f} | {b['did']:.1f} | {b['n']} |")
        L.append("")
    worst = max((b for b in hour if b["n"] >= 30), key=lambda b: abs(b["said"] - b["did"]), default=None)
    L += [f"_Out of sample over {span}: each prediction used earlier gameweeks only. The two middle columns "
          f"should match."
          + (f" Widest gap in playing time: {abs(worst['said'] - worst['did']) * 100:.0f} percentage points."
             if worst else "") + "_", ""]
    return L


# ---------------------------------------------------------------- post-GW review

def review(cfg, boot, fixtures):
    """Generate a post-GW review comparing what happened vs what was planned."""
    events = boot.get("events", [])
    cur = next((e for e in events if e.get("is_current")), None)
    if not cur:
        return None
    gw_fixtures = [f for f in fixtures if f.get("event") == cur["id"]]
    if not gw_fixtures or not all(f.get("finished_provisional") for f in gw_fixtures):
        return None  # this gameweek's matches haven't all been played yet

    gw = cur["id"]
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}

    # Load the previous brief.json to see what was planned
    brief_file = HOME / "brief.json"
    prev_brief = None
    if brief_file.exists():
        try:
            prev_brief = json.loads(brief_file.read_text())
        except Exception:
            pass

    # Fetch scored picks for this GW
    tid = cfg["team_id"]
    picks_data = get(f"entry/{tid}/event/{gw}/picks/", optional=True)
    if not picks_data:
        return None

    picks = picks_data.get("picks", [])
    entry_history = picks_data.get("entry_history", {})
    points = entry_history.get("points", 0)
    bench_pts = entry_history.get("points_on_bench", 0)
    transfers_cost = entry_history.get("event_transfers_cost", 0)
    transfers_made = entry_history.get("event_transfers", 0)

    # Map element IDs to player data from bootstrap
    elements = {e["id"]: e for e in boot["elements"]}

    # Build scored squad
    captain_id = next((p["element"] for p in picks if p["is_captain"]), None)
    vice_id = next((p["element"] for p in picks if p["is_vice_captain"]), None)
    starters = [p for p in picks if p["position"] <= 11]
    bench = [p for p in picks if p["position"] > 11]

    def player_gw_points(element_id):
        el = elements.get(element_id)
        if not el:
            return 0
        return int(num(el.get("event_points", 0)))

    captain_pts = player_gw_points(captain_id) * 2 if captain_id else 0
    vice_pts = player_gw_points(vice_id) * 2 if vice_id else 0
    captain_el = elements.get(captain_id, {})
    vice_el = elements.get(vice_id, {})

    L = [f"## GW{gw} board report", ""]
    L.append(f"**{points} pts** (bench {bench_pts}, hits {transfers_cost})")
    L.append("")
    L += board_report_lines(cfg, gw)
    L += ["### Your decisions", ""]

    # Captain review
    L.append(f"**Captain:** {captain_el.get('web_name', '?')} — "
             f"{player_gw_points(captain_id)}pts (x2 = {captain_pts}pts)")
    if vice_id:
        L.append(f"**Vice:** {vice_el.get('web_name', '?')} — "
                 f"{player_gw_points(vice_id)}pts")

    # Best captain among squad
    # A keeper is never a real captaincy option, so don't count him as a miss.
    squad_pts = [(p["element"], player_gw_points(p["element"])) for p in picks
                 if elements.get(p["element"], {}).get("element_type") != 1]
    best_cap = max(squad_pts, key=lambda x: x[1])
    best_el = elements.get(best_cap[0], {})
    if best_cap[0] != captain_id and best_cap[1] > player_gw_points(captain_id):
        L.append(f"**Best captain would have been:** {best_el.get('web_name', '?')} "
                 f"({best_cap[1]}pts, +{best_cap[1] * 2 - captain_pts}pts swing)")
    else:
        L.append("**Captain call: nailed it.**")
    L.append("")

    # Bench review
    if bench_pts > 0:
        L.append(f"**Bench leak:** {bench_pts}pts left on the bench")
        for p in bench:
            pts = player_gw_points(p["element"])
            if pts > 0:
                el = elements.get(p["element"], {})
                L.append(f"- {el.get('web_name', '?')}: {pts}pts (bench {p['position'] - 11})")
        L.append("")

    # Transfers review
    gw_transfers = []
    if transfers_made > 0:
        transfers_data = get(f"entry/{tid}/transfers/", optional=True) or []
        gw_transfers = [t for t in transfers_data if t.get("event") == gw]
        if gw_transfers:
            L.append(f"**Transfers:** {transfers_made} made"
                     + (f" ({transfers_cost}pt hit)" if transfers_cost else " (free)"))
            for t in gw_transfers:
                in_el = elements.get(t["element_in"], {})
                out_el = elements.get(t["element_out"], {})
                in_pts = player_gw_points(t["element_in"])
                out_pts = player_gw_points(t["element_out"])
                delta = in_pts - out_pts
                L.append(f"- {out_el.get('web_name', '?')} ({out_pts}pts) → "
                         f"{in_el.get('web_name', '?')} ({in_pts}pts) "
                         f"{'📈' if delta > 0 else '📉' if delta < 0 else '➡️'} {delta:+d}pts")
            L.append("")

    # Grade the brief's own call for this gameweek and keep the running score.
    squad_now = {p["element"] for p in picks}
    live = get(f"event/{gw}/live/", optional=True) or {}       # who actually played, for auto-subs
    live_mins = {e["id"]: int(num((e.get("stats") or {}).get("minutes"))) for e in live.get("elements", [])}
    L += scorecard_lines(gw, picks, entry_history, player_gw_points,
                         lambda i: elements.get(i, {}).get("web_name", "?"),
                         agent_pick=agent_pick_for(gw, cur.get("deadline_time")),
                         resolve=lambda raw: resolve_name(raw, elements, teams, squad_now),
                         made=[(t["element_out"], t["element_in"]) for t in gw_transfers],
                         mins=(lambda i: live_mins.get(i, 0)) if live_mins else None,
                         pos=lambda i: POS.get(elements.get(i, {}).get("element_type")),
                         chip=picks_data.get("active_chip"))
    L += model_check_lines()

    return "\n".join(L)


# ---------------------------------------------------------------- board report

def log_title_race(race):
    """Keep the title chance as it stood after each gameweek, so the board
    report can say which way it moved."""
    if not race:
        return
    log = _load(TITLE_LOG)
    log[str(race["as_of"])] = {"win": round(race["me"]["win"], 3), "top2": round(race["me"]["top2"], 3),
                               "date": datetime.now().strftime("%Y-%m-%d")}
    TITLE_LOG.write_text(json.dumps(log, indent=1))


def league_weeks(upto):
    """Every manager's gameweeks from league.db, split into the parts a score
    is made of: {entry: {gw: {"xi": {element: points}, "captain": bonus,
    "hits": cost, "bench": points left}}}, plus team and player names."""
    db = HOME / "league.db"
    if not db.exists():
        return None
    try:
        import sqlite3
        conn = sqlite3.connect(db)
        teams = dict(conn.execute("SELECT entry_id, team_name FROM managers"))
        names = dict(conn.execute("SELECT element, name FROM players"))
        weeks = {}
        for e, g, el, mult, pts in conn.execute(
                "SELECT p.entry_id, p.gw, p.element, p.multiplier, COALESCE(g.points, 0) FROM picks p "
                "LEFT JOIN player_gw g ON g.gw = p.gw AND g.element = p.element WHERE p.gw <= ?", (upto,)):
            w = weeks.setdefault(e, {}).setdefault(g, {"xi": {}, "captain": 0, "hits": 0, "bench": 0})
            if mult and mult > 0:
                w["xi"][el] = pts
                w["captain"] += (mult - 1) * pts
            else:
                w["bench"] += pts
        for e, g, cost in conn.execute("SELECT entry_id, gw, transfer_cost FROM entry_gw WHERE gw <= ?", (upto,)):
            if g in weeks.get(e, {}):
                weeks[e][g]["hits"] = cost or 0
        conn.close()
    except Exception:
        return None
    return {"weeks": weeks, "teams": teams, "names": names}


def week_points(w):
    return sum(w["xi"].values()) + w["captain"] - w["hits"]


def gap_parts(mine, theirs):
    """Why two managers' scores differ over the gameweeks both played:
    players only one of them fielded, the captain's extra points, and hits.
    The three parts add up to the gap exactly."""
    parts = {"players": 0, "captain": 0, "hits": 0}
    swing = {}
    for g in sorted(set(mine) & set(theirs)):
        a, b = mine[g], theirs[g]
        for el, pts in a["xi"].items():
            if el not in b["xi"]:
                parts["players"] += pts
                swing[el] = swing.get(el, 0) + pts
        for el, pts in b["xi"].items():
            if el not in a["xi"]:
                parts["players"] -= pts
                swing[el] = swing.get(el, 0) - pts
        parts["captain"] += a["captain"] - b["captain"]
        parts["hits"] -= a["hits"] - b["hits"]
    return parts, swing


def board_report_lines(cfg, gw):
    """The league's week, why you trail or lead, and where the title chance went."""
    data = league_weeks(gw)
    me = cfg["team_id"]
    if not data or gw not in data["weeks"].get(me, {}):
        return []
    weeks, teams, names = data["weeks"], data["teams"], data["names"]
    entries = [e for e in weeks if gw in weeks[e]]
    if len(entries) < 2:
        return []
    total = lambda e, upto: sum(week_points(w) for g, w in weeks[e].items() if g <= upto)
    now = sorted(entries, key=lambda e: -total(e, gw))
    before = sorted(entries, key=lambda e: -total(e, gw - 1))
    L = [f"### The league after GW{gw}", "", "| | Team | GW | Total | Gap to top |", "|---|---|---|---|---|"]
    top = total(now[0], gw)
    for i, e in enumerate(now, 1):
        move = before.index(e) + 1 - i
        arrow = f" ▲{move}" if move > 0 else f" ▼{-move}" if move < 0 else ""
        name = f"**{teams.get(e, e)}**" if e == me else teams.get(e, e)
        L.append(f"| {i}{arrow} | {name} | {week_points(weeks[e][gw])} | {total(e, gw)} | "
                 f"{total(e, gw) - top or '—'} |")
    L.append("")

    rival = now[0] if now[0] != me else now[1]
    label = "lead over" if now[0] == me else "gap to"
    wk, wk_swing = gap_parts({gw: weeks[me][gw]}, {gw: weeks[rival][gw]})
    season, swing = gap_parts(weeks[me], weeks[rival])
    L += [f"### Your {label} {teams.get(rival, rival)}: {sum(season.values()):+d}", "",
          "| Where it came from | This week | Season |", "|---|---|---|"]
    for key, text in (("players", "Players only one of you fielded"), ("captain", "Captaincy"), ("hits", "Hits")):
        L.append(f"| {text} | {wk[key]:+d} | {season[key]:+d} |")
    L.append(f"| **Total** | **{sum(wk.values()):+d}** | **{sum(season.values()):+d}** |")
    L.append("")

    def movers(sw, n):
        ranked = sorted(sw.items(), key=lambda x: -x[1])
        fmt = lambda xs: ", ".join(f"{names.get(el, el)} {pts:+d}" for el, pts in xs if pts) or "none"
        return fmt([x for x in ranked if x[1] > 0][:n]), fmt([x for x in reversed(ranked) if x[1] < 0][:n])
    for title, sw in ((f"GW{gw}", wk_swing), ("Season", swing)):
        won, lost = movers(sw, 3)
        L.append(f"- **{title}:** for you — {won}; against you — {lost}")
    b_me = sum(w["bench"] for w in weeks[me].values())
    b_them = sum(w["bench"] for w in weeks[rival].values())
    L += [f"- **Bench:** you left {weeks[me][gw]['bench']} on the bench this week and {b_me} all season; "
          f"{teams.get(rival, rival)} {weeks[rival][gw]['bench']} and {b_them}",
          "", "_A plus is points in your favour. A player counts for you when he was in your XI and not "
              "theirs, against you the other way round; points you both had cancel out._", ""]

    log = _load(TITLE_LOG)
    cur, prev = log.get(str(gw)), log.get(str(gw - 1))
    if cur:
        was = f", from {prev['win'] * 100:.0f}% a week ago" if prev else ""
        L += [f"**Title chance: {cur['win'] * 100:.0f}%**{was} (top two {cur['top2'] * 100:.0f}%).", ""]
    return L


# ---------------------------------------------------------------- price alert

def price_alert(cfg, model):
    """Check price-change pressure for squad, watchlist, and global movers.
    Returns markdown alert text, or None if nothing to report."""
    # Thresholds: lower than the daily brief's to catch earlier movement
    ALERT_RISE = 80000
    ALERT_FALL = -80000
    # Global movers need a higher bar — only the biggest swings
    GLOBAL_RISE = 150000
    GLOBAL_FALL = -150000

    squad_data = None
    try:
        ids, _, _ = squad_ids(cfg, model)
        squad_data = set(ids) or None
    except Exception:
        pass

    watch = {norm(w) for w in cfg.get("watchlist", [])}
    squad_alerts = []
    global_alerts = []

    for p in model["players"].values():
        net = p["net_transfers"]
        is_squad = squad_data and p["id"] in squad_data
        is_watch = any(w in norm(p["name"]) for w in watch)

        direction = "rise" if net > 0 else "fall"
        emoji = "📈" if net > 0 else "📉"

        if is_squad or is_watch:
            if net >= ALERT_RISE or net <= ALERT_FALL:
                tag = "squad" if is_squad else "watchlist"
                squad_alerts.append((abs(net),
                    f"- {emoji} **{p['name']}** ({p['club']}, £{p['price']:.1f}m) — "
                    f"{net:+,.0f} net transfers, likely to **{direction}** *({tag})*"))
        else:
            if net >= GLOBAL_RISE or net <= GLOBAL_FALL:
                # Flag reason hint from player status
                hint = ""
                if p["status"] != "a":
                    hint = f" — {STATUS.get(p['status'], p['status'])}"
                    if p.get("news"):
                        hint = f" — {p['news']}"
                global_alerts.append((abs(net),
                    f"- {emoji} **{p['name']}** ({p['club']}, {p['pos']}, £{p['price']:.1f}m, "
                    f"{p['owned']:.1f}% owned) — {net:+,.0f} net transfers{hint}"))

    if not squad_alerts and not global_alerts:
        return None

    L = ["## Price Alert", ""]

    if squad_alerts:
        squad_alerts.sort(reverse=True)
        L.append("**Your squad and watchlist** — act before ~02:30 UTC if needed:")
        L.append("")
        L.extend(line for _, line in squad_alerts)
        L.append("")

    if global_alerts:
        global_alerts.sort(reverse=True)
        L.append("**Biggest global movers** — large swings suggest news (injury, "
                 "press conference, or a bandwagon forming):")
        L.append("")
        L.extend(line for _, line in global_alerts[:8])
        L.append("")

    return "\n".join(L)


# ---------------------------------------------------------------- recorded squad

def resolve_player(pmap, raw, within=None):
    """Match a typed name to one player id using the offline player map.
    'Name (CLUB)' disambiguates. `within` restricts the search to a set of
    ids (used for the outgoing side of a swap). Exits with the candidates
    when the name is missing or ambiguous — a wrong guess is worse."""
    m = re.match(r"^(.*?)\s*\(([A-Za-z]{3})\)\s*$", raw.strip())
    name, club = (m.group(1), m.group(2).upper()) if m else (raw.strip(), None)
    k = norm(name)
    cands = {int(i): v for i, v in pmap.items()
             if (within is None or int(i) in within) and (club is None or v["club"] == club)}
    for test in (lambda v: norm(v["web_name"]) == k,
                 lambda v: norm(v["full_name"]) == k,
                 lambda v: k and (k in norm(v["web_name"]) or k in norm(v["full_name"]))):
        hits = [i for i, v in cands.items() if test(v)]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            opts = ", ".join(f"{pmap[str(i)]['web_name']} ({pmap[str(i)]['club']})" for i in hits[:8])
            raise SystemExit(f"'{raw}' is ambiguous: {opts}. Write it as 'Name (CLUB)'.")
    where = " in your squad" if within is not None else ""
    raise SystemExit(f"No player matching '{raw}'{where}. Try --find {name.split()[-1] if name else ''}.")


def squad_command(a):
    """Record, show or clear the squad for the upcoming gameweek. Works
    offline from players.json and brief.json, so agents can run it against
    the repo's data/ directory without touching the FPL API."""
    if a.squad_clear:
        if OVERRIDE.exists():
            OVERRIDE.unlink()
        print("Recorded squad cleared.")
        return

    pmap = load_player_map()
    if not pmap:
        raise SystemExit(f"No player map at {PLAYERS}. Run the brief once first.")

    def describe(ov):
        by_pos = {}
        for i in ov["players"]:
            v = pmap.get(str(i), {})
            by_pos.setdefault(v.get("pos", "?"), []).append(
                f"{v.get('web_name', i)} ({v.get('club', '?')})")
        lines = [f"Recorded squad for GW{ov['gw']} (updated {ov.get('updated', '?')}):"]
        lines += [f"  {pos}: {', '.join(by_pos.get(pos, []))}" for pos in POS_QUOTA]
        ft, bank = ov.get("free_transfers"), ov.get("bank")
        lines.append(f"  Free transfers: {'not recorded' if ft is None else ft}"
                     f" · Bank: {'not recorded' if bank is None else f'£{bank:.1f}m'}")
        if ov.get("note"):
            lines.append(f"  Note: {ov['note']}")
        return "\n".join(lines)

    existing = None
    if OVERRIDE.exists():
        try:
            existing = json.loads(OVERRIDE.read_text())
        except Exception:
            existing = None

    if a.squad_show:
        print(describe(existing) if existing else "No squad recorded.")
        return

    # Which gameweek is this for, and what was the squad before the change?
    bj = None
    if (HOME / "brief.json").exists():
        try:
            bj = json.loads((HOME / "brief.json").read_text())
        except Exception:
            bj = None
    gw = a.gw
    if gw is None and bj and bj.get("gw"):
        gw = bj["gw"]
        try:  # brief.json written before a deadline that has since passed
            dl = datetime.fromisoformat(bj["deadline"].replace("Z", "+00:00"))
            if dl < datetime.now(timezone.utc):
                gw += 1
        except Exception:
            pass
    if gw is None:
        raise SystemExit("Can't tell which gameweek this is for — pass --gw N.")

    if a.squad_set:
        ids = [resolve_player(pmap, n.strip()) for n in a.squad_set.split(",") if n.strip()]
    else:
        if existing and existing.get("gw") == gw:
            ids = list(existing["players"])
        elif bj and bj.get("squad"):
            ids = [p["id"] for p in bj["squad"]]
        else:
            raise SystemExit("No base squad to swap from — use --squad-set with all 15 names.")
        for swap in a.squad_swap:
            if ">" not in swap:
                raise SystemExit(f"Write swaps as 'Out>In', got '{swap}'.")
            out_raw, in_raw = swap.split(">", 1)
            out_id = resolve_player(pmap, out_raw.strip(), within=set(ids))
            in_id = resolve_player(pmap, in_raw.strip())
            if in_id in ids:
                raise SystemExit(f"{pmap[str(in_id)]['web_name']} is already in the squad.")
            ids[ids.index(out_id)] = in_id

    # A squad FPL would reject is a typo, not a squad.
    problems = []
    if len(ids) != 15 or len(set(ids)) != 15:
        problems.append(f"need 15 different players, got {len(set(ids))}")
    counts, clubs = {}, {}
    for i in ids:
        v = pmap[str(i)]
        counts[v["pos"]] = counts.get(v["pos"], 0) + 1
        clubs[v["club"]] = clubs.get(v["club"], 0) + 1
    for pos, want in POS_QUOTA.items():
        if counts.get(pos, 0) != want:
            problems.append(f"{counts.get(pos, 0)} {pos} (need {want})")
    problems += [f"{n} players from {c} (max 3)" for c, n in clubs.items() if n > 3]
    if problems:
        raise SystemExit("That isn't a legal squad: " + "; ".join(problems) + ". Nothing saved.")

    same_gw = existing if existing and existing.get("gw") == gw else {}
    ov = {
        "gw": gw,
        "players": ids,
        "names": [pmap[str(i)]["web_name"] for i in ids],
        "free_transfers": a.ft if a.ft is not None else same_gw.get("free_transfers"),
        "bank": a.bank if a.bank is not None else same_gw.get("bank"),
        "note": a.note if a.note is not None else same_gw.get("note"),
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
    }
    OVERRIDE.write_text(json.dumps(ov, ensure_ascii=False, indent=1))
    print(describe(ov))
    print(f"\nSaved to {OVERRIDE}. The next brief will use it until the GW{gw} deadline.")


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Daily FPL brief.")
    ap.add_argument("--init", action="store_true", help="write a starter config.json")
    ap.add_argument("--print", dest="show", action="store_true", help="print the brief")
    ap.add_argument("--find", metavar="NAME", help="look up how FPL spells a player")
    ap.add_argument("--json", action="store_true", help="write structured brief.json for the agents")
    ap.add_argument("--fixtures", action="store_true", help="full-season fixture difficulty grid")
    ap.add_argument("--review", action="store_true", help="post-GW review: captain, bench, transfers")
    ap.add_argument("--price-alert", action="store_true", help="evening price-change alert")
    ap.add_argument("--price-check", action="store_true", help="how the net-transfer price guesses have done")
    ap.add_argument("--recall", action="store_true",
                    help="recompute the call from the scout's facts without rewriting today's brief")
    ap.add_argument("--home", help="override the data directory")
    ap.add_argument("--squad-set", metavar="NAMES",
                    help="record your current 15 as a comma-separated list of names")
    ap.add_argument("--squad-swap", metavar="OUT>IN", action="append",
                    help="record a transfer you have made (repeatable)")
    ap.add_argument("--squad-show", action="store_true", help="show the recorded squad")
    ap.add_argument("--squad-clear", action="store_true", help="forget the recorded squad")
    ap.add_argument("--ft", type=int, help="free transfers left now (with --squad-set/--squad-swap)")
    ap.add_argument("--bank", type=float, help="money in the bank now, £m")
    ap.add_argument("--gw", type=int, help="gameweek the recorded squad is for (default: next deadline)")
    ap.add_argument("--note", help="free-text note stored with the recorded squad")
    a = ap.parse_args()

    global HOME, CONFIG, STATE, PLAYERS, BRIEFS, FIXTURES, OVERRIDE, DECISIONS, SCORECARD, PURCHASES, TITLE_LOG, PRICE_LOG, AGENT_PICKS, ODDS, SCOUT_FACTS
    if a.home:
        HOME = Path(a.home); CONFIG = HOME / "config.json"; STATE = HOME / "state.json"
        PLAYERS = HOME / "players.json"; BRIEFS = HOME / "briefs"; FIXTURES = HOME / "fixtures.md"
        OVERRIDE = HOME / "squad_override.json"
        DECISIONS = HOME / "decisions.json"; SCORECARD = HOME / "scorecard.json"
        PURCHASES = HOME / "purchase_prices.json"; TITLE_LOG = HOME / "title_race.json"
        PRICE_LOG = HOME / "price_log.json"
        AGENT_PICKS = HOME / "agent_picks.json"; ODDS = HOME / "odds.json"
        SCOUT_FACTS = HOME / "scout_facts.json"
    HOME.mkdir(parents=True, exist_ok=True)
    BRIEFS.mkdir(exist_ok=True)
    if a.price_check:
        print(render_price_check(price_check(_load(PRICE_LOG))))
        return

    if a.squad_set or a.squad_swap or a.squad_show or a.squad_clear:
        squad_command(a)
        return

    if a.find:
        # Try local map first, fall back to live API
        pmap = load_player_map()
        if pmap:
            hits = find_in_map(pmap, a.find)
            if not hits:
                print(f"Nothing matching '{a.find}' in local player map ({len(pmap)} players).")
            for h in hits[:12]:
                print(f'  "{h["web_name"]}"  —  {h["full_name"]} '
                      f'({h["club"]}, £{h["price"]:.1f}m)')
            if hits:
                print(f"\n  ({len(pmap)} players in local map. Run the brief to refresh.)")
        else:
            print("No local player map yet — fetching from FPL API...")
            boot = get("bootstrap-static/")
            save_player_map(boot)
            teams = {t["id"]: t["short_name"] for t in boot["teams"]}
            k = norm(a.find)
            hits = [e for e in boot["elements"]
                    if k in norm(e.get("web_name", "")) or k in norm(
                        f"{e.get('first_name','')} {e.get('second_name','')}")]
            if not hits:
                print(f"Nothing matching '{a.find}'.")
            for e in sorted(hits, key=lambda x: -num(x.get("now_cost")))[:12]:
                print(f'  "{e["web_name"]}"  —  {e.get("first_name","")} {e.get("second_name","")} '
                      f'({teams.get(e["team"],"?")}, £{num(e.get("now_cost"))/10:.1f}m)')
            print(f"\n  Player map saved. Future --find will use it offline.")
        return

    if a.fixtures:
        boot = get("bootstrap-static/")
        fixtures = get("fixtures/")
        teams = {t["id"]: t["short_name"] for t in boot["teams"]}
        events = boot.get("events", [])
        nxt = next((e for e in events if e.get("is_next")), None)
        cur = next((e for e in events if e.get("is_current")), None)
        upcoming = nxt["id"] if nxt else (cur["id"] + 1 if cur else 1)

        # Build fixture map: team_id -> {gw: [fixture_strings]}
        team_fixtures = {tid: {gw: [] for gw in range(1, 39)} for tid in teams}
        team_fdrs = {tid: {gw: [] for gw in range(1, 39)} for tid in teams}
        for f in fixtures:
            ev = f.get("event")
            if ev is None or ev < 1 or ev > 38:
                continue
            h, a_team = f.get("team_h"), f.get("team_a")
            if h in teams:
                opp = teams.get(a_team, "?")
                fdr = f.get("team_h_difficulty", 3)
                team_fixtures[h][ev].append(f"{opp.upper()}({fdr})")
                team_fdrs[h][ev].append(fdr)
            if a_team in teams:
                opp = teams.get(h, "?")
                fdr = f.get("team_a_difficulty", 3)
                team_fixtures[a_team][ev].append(f"{opp.lower()}({fdr})")
                team_fdrs[a_team][ev].append(fdr)

        # Sort teams alphabetically by short_name
        sorted_teams = sorted(teams.items(), key=lambda x: x[1])

        # Build Markdown table
        header = "| Team | " + " | ".join(str(gw) for gw in range(1, 39)) + " |"
        sep = "|---|" + "|".join("---" for _ in range(1, 39)) + "|"
        rows = [header, sep]
        for tid, short in sorted_teams:
            cells = []
            for gw in range(1, 39):
                fx = team_fixtures[tid][gw]
                cells.append(", ".join(fx) if fx else "-")
            rows.append(f"| {short} | " + " | ".join(cells) + " |")

        # Best runs summary
        window = range(upcoming, min(upcoming + 10, 39))
        avg_fdrs = []
        for tid, short in sorted_teams:
            fdrs = []
            for gw in window:
                fdrs.extend(team_fdrs[tid][gw])
            avg = mean(fdrs) if fdrs else 3.0
            avg_fdrs.append((short, avg))
        best5 = sorted(avg_fdrs, key=lambda x: x[1])[:5]

        lines = ["# Fixture Difficulty Grid", ""]
        lines.extend(rows)
        lines += ["", f"## Best runs (next 10 GWs)", "",
                  f"_From GW{upcoming} to GW{min(upcoming + 9, 38)}, lowest average FDR:_", ""]
        for rank, (short, avg) in enumerate(best5, 1):
            lines.append(f"{rank}. **{short}** — avg FDR {avg:.2f}")

        text = "\n".join(lines)
        FIXTURES.write_text(text)
        print(text)
        print(f"\nSaved to {FIXTURES}")
        return

    if a.init or not CONFIG.exists():
        if not CONFIG.exists():
            CONFIG.write_text(json.dumps(DEFAULT_CONFIG, indent=2))
        print(f"Config at {CONFIG} — add your team_id and league_id, then run again.")
        return

    cfg = {**DEFAULT_CONFIG, **json.loads(CONFIG.read_text())}
    if not cfg.get("team_id"):
        raise SystemExit(f"Set team_id in {CONFIG} first.")

    boot = get("bootstrap-static/")
    added = save_player_map(boot)
    if added > 0:
        print(f"Player map updated: {added} new player(s) added to FPL.")
    fixtures = get("fixtures/")
    model = build(boot, fixtures, cfg["horizon"])

    # Standalone price alert mode
    if a.price_alert:
        alert = price_alert(cfg, model)
        if alert:
            alert_file = HOME / "price-alert.md"
            alert_file.write_text(alert)
            print(alert)
            print(f"\nWrote {alert_file}")
        else:
            print("No squad or watchlist players near a price change tonight.")
        return

    # Post-GW review (can run standalone or alongside the brief)
    if a.review:
        rev = review(cfg, boot, fixtures)
        if rev:
            review_file = HOME / "review-latest.md"
            review_file.write_text(rev)
            print(rev)
            print(f"\nWrote {review_file}")
        else:
            print("No scored GW to review yet.")
        if not a.show and not a.json:
            return  # standalone review mode

    squad, source, api_ids = squad_of(cfg, model)
    state = squad_state(cfg, model, [p["id"] for p in squad], api_ids) if squad else None

    standings = []
    if cfg.get("league_id"):
        lg = get(f"leagues-classic/{cfg['league_id']}/standings/", optional=True)
        if lg:
            standings = lg.get("standings", {}).get("results", [])

    prev = json.loads(STATE.read_text()) if STATE.exists() else None
    d = diff(model, prev)

    # One dial reading and one computed call, shared by the brief, brief.json
    # and the decision log.
    elements = {e["id"]: e for e in boot["elements"]}
    team_short = {t["id"]: t["short_name"] for t in boot["teams"]}
    mine = {p["id"] for p in squad or []}
    load_facts(model["gw"], lambda raw: resolve_name(raw, elements, team_short, prefer=mine))
    xpts_data, xpts_mature = load_xpts()
    using_xpts = xpts_data is not None and xpts_mature
    if a.recall and not any(not r.get("skipped") for r in FACTS["applied"]):
        print("No valid scout facts for this gameweek: the call stands.")
        return
    mode = None
    me = next((r for r in standings if r.get("entry") == cfg["team_id"]), None)
    if me and standings:
        mode, _ = dial(standings[0]["total"] - me["total"], 38 - model["finished"], gw=model["gw"])
    rec = recommend(cfg, model, squad, state, mode, xpts_data, using_xpts) if squad else None
    if rec:
        rec["free_hit"] = free_hit_plan(squad, model, state, mode, xpts_data, using_xpts, cfg["horizon"])
        rec["plan"] = plan_transfers(squad, model, state, mode, xpts_data, using_xpts, cfg["horizon"])
        rec["chips"] = chip_plan(squad, model, state, mode, xpts_data, using_xpts, cfg["horizon"],
                                 rec["plan"], rec["free_hit"])
        rec["title_race"] = title_race(cfg, model, squad, xpts_data, using_xpts, state=state,
                                       decisions=race_decisions(rec, squad))
        log_title_race(rec["title_race"])

    model["odds"] = load_odds(model["gw"])
    if squad:
        extra = []
        if rec:
            extra = [m["in"]["id"] for m in rec.get("transfers") or []]
        model["availability"] = availability(model, squad, xpts_data, [i for i in extra if i])
    log_decision(rec, squad, source)
    if a.recall:
        # The scout reported after today's brief was written. Leave the brief
        # and the price baseline alone; write only the call as it now stands.
        lines = render_call(rec, cfg["horizon"]) if rec else []
        if lines:
            lines[0] = f"## The call, GW{model['gw']}, after the scout's facts"
        if a.json and squad:
            # brief() builds the transfer shortlists that brief.json carries; without
            # this the recall's brief.json went out with none. Its text is not kept.
            brief(cfg, model, squad, source, d, standings, state, rec)
        text = "\n".join(lines + render_facts())
        out = HOME / "call-after-facts.md"
        out.write_text(text)
        print(f"Wrote {out}")
        if a.show:
            print("\n" + text)
    else:
        text = brief(cfg, model, squad, source, d, standings, state, rec)
        out = BRIEFS / f"{datetime.now():%Y-%m-%d}.md"
        out.write_text(text)

        log_prices(model, prev)
        STATE.write_text(json.dumps({
            "date": datetime.now().isoformat(), "gw": model["gw"],
            "calendar": {k: (model.get("calendar") or {}).get(k, {} if k != "unscheduled" else [])
                         for k in ("doubles", "blanks", "unscheduled")},
            "players": {str(k): {"price": v["price"], "status": v["status"], "net": v["net_transfers"]}
                        for k, v in model["players"].items()},
        }))

        print(f"Wrote {out}")
        if a.show:
            print("\n" + text)

    if a.json:
        xpts_data, xpts_mature = load_xpts()
        H = cfg["horizon"]
        gw = model["gw"]

        def player_json(p):
            entry = {"id": p["id"], "name": p["name"], "pos": p["pos"],
                     "club": p["club"], "price": p["price"], "sell": sell(p), "bought": p.get("bought"), "form": p["form"],
                     "ppg": p["ppg"], "xgi90": p["xgi90"], "owned": p["owned"],
                     "status": p["status"], "fdr": p["fdr"],
                     "fixtures": [{"gw": f["gw"], "opp": f["opp"], "home": f["home"],
                                   "fdr": f["fdr"]} for f in p["run"][:H]],
                     "score": score(p, H), "captain_score": captain_score(p)}
            if xpts_data:
                pred = xpts_data.get(p["id"])
                if pred:
                    entry["xpts"] = pred.get("xpts", 0)
                    entry["xpts_horizon"] = pred.get("xpts_horizon", 0)
            return entry

        # Risk dial
        behind, left = 0, 38 - gw + 1
        me = next((s for s in standings if s.get("entry") == cfg["team_id"]), None)
        leader = standings[0] if standings else None
        if me and leader:
            behind = leader.get("total", 0) - me.get("total", 0)
        mode, gloss = dial(behind, left, gw=gw)

        # Captain shortlist
        def cap_rank(p):
            pred = (xpts_data or {}).get(p["id"]) if xpts_mature else None
            return pred["xpts"] if pred else captain_score(p)
        caps = sorted([p for p in squad if p["status"] == "a"], key=cap_rank, reverse=True)[:4]

        plans = plan_json(rec.get("plan")) if rec else {}

        brief_json = {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "written": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "gw": gw,
            "deadline": model.get("deadline", ""),
            "dial": {"mode": mode, "behind": behind, "left": left, "gloss": gloss},
            "xpts_mature": xpts_mature,
            "squad_source": source,
            "squad_state": state,
            "recommendation": rec_json(rec),
            "free_hit": free_hit_json(rec.get("free_hit")) if rec else None,
            "title_race": title_race_json(rec.get("title_race")) if rec else None,
            "outside": outside_json(model, squad, model.get("odds") or {}),
            "availability": model.get("availability"),
            "facts": facts_json(),
            "squad": [player_json(p) for p in squad],
            "captain_shortlist": [player_json(c) for c in caps],
            "plans": plans,
            "chips": chips_json(rec.get("chips")) if rec else None,
            "shortlists": model.get("shortlists", []),
            "calendar": dict(model.get("calendar") or {}, changes=d.get("calendar", [])),
            # Players the call brings in: its XI can name them before they are in the squad.
            "incoming": [player_json(m["in"]) for m in (rec or {}).get("transfers", [])],
            # Everyone worth speculating on, with what the model expects each gameweek,
            # so the app can show the numbers for a "what if" before the staff answer.
            "all_players": {str(p["id"]): dict(
                                {"name": p["name"], "pos": p["pos"], "club": p["club"], "price": p["price"],
                                 "score": score(p, H), "owned": p["owned"], "status": p["status"],
                                 "fixtures": [[f["gw"], f["opp"], f["home"], f["fdr"]] for f in p["run"][:H]]},
                                **({"xpts": {g: round(v, 2) for g, v in
                                             ((xpts_data.get(p["id"]) or {}).get("by_gw") or {}).items()}}
                                   if xpts_data else {}))
                            for p in model["players"].values()
                            if p["id"] in mine or (p["status"] in ("a", "d") and p["minutes"] >= 60)},
        }

        json_out = HOME / "brief.json"
        json_out.write_text(json.dumps(brief_json, indent=1))
        print(f"Wrote {json_out}")


if __name__ == "__main__":
    main()
