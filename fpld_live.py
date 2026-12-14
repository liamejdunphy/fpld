#!/usr/bin/env python3
"""The gameweek in play: your locked team and the league, scored as they stand.

    python3 fpld_live.py            # write live.json
    python3 fpld_live.py --print    # and show it

The brief always looks at the next deadline. Between a deadline and that
gameweek's last match this script covers the one being played: points so far,
who has still to play, substitutions as they would fall now, and the league
table with this week's points added. No model and no agents; about ten
requests. Read-only, like everything else here.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import fpld_brief as B

PAUSE = 0.4
LEAGUE_MAX = 12     # rivals scored; a bigger league shows its top dozen


def stage(fixtures, now, deadline):
    """Where a gameweek is: 'upcoming' before its deadline, 'in_play' until
    every match has reached full time, then 'finished'."""
    if now < deadline:
        return "upcoming"
    if fixtures and all(f.get("finished_provisional") or f.get("finished") for f in fixtures):
        return "finished"
    return "in_play"


def club_state(fixtures):
    """Per club: 'to_play' (a match not started), 'playing', or 'done'. A club
    with no match this gameweek is 'done': its players cannot score."""
    out = {}
    for f in fixtures:
        over = f.get("finished_provisional") or f.get("finished")
        s = "done" if over else "playing" if f.get("started") else "to_play"
        for t in (f["team_h"], f["team_a"]):
            prev = out.get(t)
            # In a double gameweek the least finished match decides.
            order = {"to_play": 0, "playing": 1, "done": 2}
            out[t] = s if prev is None or order[s] < order[prev] else prev
    return out


def score_team(picks, pts, mins, pos, state):
    """A team's points as they stand, by FPL's rules applied early.

    picks are FPL's own (element, position 1-15, multiplier, is_captain,
    is_vice_captain). state(i) is his club's 'to_play', 'playing' or 'done'.
    A starter is out only once his club is done and he has no minutes; the
    first substitute not himself out, who keeps the formation legal, takes his
    place. The vice-captain takes the armband only when the captain is out.
    With Bench Boost (substitutes carrying a multiplier) nobody is replaced.
    Returns {"points", "xi", "bench", "subs", "captain", "left"}."""
    picks = sorted(picks, key=lambda p: p["position"])
    xi = [p["element"] for p in picks if p["position"] <= 11]
    bench = [p["element"] for p in picks if p["position"] > 11]
    out = lambda i: state(i) == "done" and not mins(i)
    boost = any(p["multiplier"] for p in picks if p["position"] > 11)
    subs = []
    if not boost:
        for off in [i for i in xi if out(i)]:
            for on in bench:
                if on in xi or out(on):
                    continue
                trial = [on if i == off else i for i in xi]
                n = {k: sum(pos(i) == k for i in trial) for k in B.XI_MIN}
                if n["GK"] == 1 and all(n[k] >= B.XI_MIN[k] for k in B.XI_MIN):
                    xi = trial
                    subs.append((off, on))
                    break
        bench = [i for i in [p["element"] for p in picks] if i not in xi]
    cap = next((p["element"] for p in picks if p.get("is_captain")), None)
    vice = next((p["element"] for p in picks if p.get("is_vice_captain")), None)
    times = max([p["multiplier"] for p in picks] + [2]) if cap else 1   # 3 with Triple Captain
    band = cap if cap in xi and not out(cap) else vice if vice in xi and not out(vice) else None
    counted = xi + (bench if boost else [])
    points = sum(pts(i) for i in counted) + (pts(band) * (times - 1) if band else 0)
    left = sum(1 for i in counted if state(i) != "done" and not out(i))
    return {"points": points, "xi": xi, "bench": [] if boost else bench, "subs": subs,
            "captain": band, "times": times, "left": left, "boost": boost}


def player_row(i, team, meta, pts, mins, state, pos, fixture_of):
    e = meta[i]
    return {"id": i, "name": e["web_name"], "club": team(i), "pos": pos(i),
            "pts": pts(i), "mins": mins(i), "state": state(i), "fixture": fixture_of(i)}


def build(boot, fixtures, live, my_picks, rivals, cfg, now=None):
    """live.json from already fetched data. rivals: [(entry, name, picks json)]."""
    now = now or datetime.now(timezone.utc)
    ev = next((e for e in boot["events"] if e.get("is_current")), None)
    if not ev:
        return {"status": "none", "written": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    gw = ev["id"]
    fx = [f for f in fixtures if f.get("event") == gw]
    deadline = datetime.fromisoformat(ev["deadline_time"].replace("Z", "+00:00"))
    meta = {e["id"]: e for e in boot["elements"]}
    short = {t["id"]: t["short_name"] for t in boot["teams"]}
    stats = {e["id"]: e["stats"] for e in live.get("elements", [])}
    clubs = club_state(fx)
    pts = lambda i: int(stats.get(i, {}).get("total_points", 0))
    mins = lambda i: int(stats.get(i, {}).get("minutes", 0))
    pos = lambda i: B.POS.get(meta[i]["element_type"]) if i in meta else None
    team = lambda i: short.get(meta[i]["team"], "?")
    state = lambda i: clubs.get(meta[i]["team"], "done")

    def fixture_of(i):
        t, out = meta[i]["team"], []
        for f in fx:
            if t in (f["team_h"], f["team_a"]):
                home = f["team_h"] == t
                out.append(f"{short[f['team_a'] if home else f['team_h']]} ({'H' if home else 'A'})")
        return ", ".join(out) or "No match"

    def side(pk):
        s = score_team(pk["picks"], pts, mins, pos, state)
        h = pk.get("entry_history") or {}
        cost = int(h.get("event_transfers_cost") or 0)
        # FPL's own running total already holds this week's points less the
        # hit, as it last counted them; take those back off to get the total
        # before the gameweek.
        before = int(h.get("total_points") or 0) - int(h.get("points") or 0) + cost
        return s, cost, before

    row = lambda i: player_row(i, team, meta, pts, mins, state, pos, fixture_of)
    out = {"gw": gw, "status": stage(fx, now, deadline), "written": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "deadline": ev["deadline_time"],
           "fixtures": [{"home": short[f["team_h"]], "away": short[f["team_a"]],
                         "home_goals": f.get("team_h_score"), "away_goals": f.get("team_a_score"),
                         "kickoff": f.get("kickoff_time"),
                         "state": "done" if (f.get("finished_provisional") or f.get("finished"))
                         else "playing" if f.get("started") else "to_play"}
                        for f in sorted(fx, key=lambda f: f.get("kickoff_time") or "")]}
    if my_picks:
        s, cost, before = side(my_picks)
        orig = {p["element"]: p for p in my_picks["picks"]}
        out["team"] = {
            "points": s["points"] - cost, "hit": cost, "left": s["left"], "chip": my_picks.get("active_chip"),
            "captain": s["captain"], "times": s["times"],
            "vice": next((p["element"] for p in my_picks["picks"] if p.get("is_vice_captain")), None),
            "picked_captain": next((p["element"] for p in my_picks["picks"] if p.get("is_captain")), None),
            "xi": [row(i) for i in s["xi"]], "bench": [row(i) for i in s["bench"]],
            "subs": [{"off": meta[a]["web_name"], "on": meta[b]["web_name"]} for a, b in s["subs"]],
            "total": before + s["points"] - cost,
        }
        # The pitch reads top to bottom by position, as the brief's does.
        order = {"GK": 0, "DEF": 1, "MID": 2, "FWD": 3}
        out["team"]["xi"].sort(key=lambda p: (order[p["pos"]], orig[p["id"]]["position"]))
    table = []
    for entry, name, pk in rivals:
        s, cost, before = side(pk)
        table.append({"entry": entry, "name": name, "before": before, "gw_points": s["points"] - cost,
                      "hit": cost, "total": before + s["points"] - cost, "left": s["left"],
                      "captain": meta[s["captain"]]["web_name"] if s["captain"] in meta else None,
                      "chip": pk.get("active_chip"), "mine": entry == cfg.get("team_id")})
    table.sort(key=lambda r: -r["total"])
    for n, r in enumerate(table, 1):
        r["rank"] = n
        r["gap"] = r["total"] - table[0]["total"] if n > 1 else (r["total"] - table[1]["total"] if len(table) > 1 else 0)
    out["league"] = table
    return out


def gather(cfg):
    boot = B.get("bootstrap-static/")
    ev = next((e for e in boot["events"] if e.get("is_current")), None)
    if not ev:
        return boot, [], {}, None, []
    gw = ev["id"]
    time.sleep(PAUSE)
    fixtures = B.get(f"fixtures/?event={gw}")
    time.sleep(PAUSE)
    live = B.get(f"event/{gw}/live/")
    time.sleep(PAUSE)
    mine = B.get(f"entry/{cfg['team_id']}/event/{gw}/picks/", optional=True)
    rivals = []
    if cfg.get("league_id"):
        time.sleep(PAUSE)
        lg = B.get(f"leagues-classic/{cfg['league_id']}/standings/", optional=True) or {}
        for r in (lg.get("standings", {}).get("results", []))[:LEAGUE_MAX]:
            if r["entry"] == cfg["team_id"] and mine:
                rivals.append((r["entry"], r.get("entry_name"), mine))
                continue
            time.sleep(PAUSE)
            pk = B.get(f"entry/{r['entry']}/event/{gw}/picks/", optional=True)
            if pk:
                rivals.append((r["entry"], r.get("entry_name"), pk))
    return boot, fixtures, live, mine, rivals


def main():
    ap = argparse.ArgumentParser(description="The gameweek in play, scored as it stands.")
    ap.add_argument("--home", help="data directory (default ~/.fpld or $FPLD_HOME)")
    ap.add_argument("--print", action="store_true", dest="show")
    a = ap.parse_args()
    home = Path(a.home) if a.home else B.HOME
    cfg = json.loads((home / "config.json").read_text())
    out = build(*gather(cfg), cfg)
    path = home / "live.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    # A finished gameweek is written once and then left alone, so the hourly
    # runs between gameweeks commit nothing.
    same = {k: v for k, v in old.items() if k != "written"} == {k: v for k, v in out.items() if k != "written"}
    if not same:
        path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    if a.show:
        t = out.get("team")
        print(f"GW{out.get('gw')} {out['status']}" + ("" if not same else " (unchanged)"))
        if t:
            print(f"  You: {t['points']} points, {t['left']} still to play"
                  + (f", subs {', '.join(s['off'] + ' > ' + s['on'] for s in t['subs'])}" if t["subs"] else ""))
        for r in out.get("league", []):
            print(f"  {r['rank']}. {r['name']:<26} {r['total']:>5}  (+{r['gw_points']}, {r['left']} left)")


if __name__ == "__main__":
    main()
