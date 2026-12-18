#!/usr/bin/env python3
"""Deadline safety net: is the team FPL will play this gameweek safe to leave?

The public API shows a gameweek's picks only after its deadline, and your
pending changes need a login, which this project never asks for. So the
check works from what can be seen: the line-up you had at the last deadline
(FPL carries it forward if you change nothing), with any transfer recorded in
squad_override.json put in the sold player's place, as FPL does. It holds that
team against today's injury flags, fixtures and the model's chance of
starting, and against the brief's call.

    python3 fpld_check.py            # print the check, write check.json / check.md
    python3 fpld_check.py --quiet    # write the files only

check.md is written only when something needs doing; the daily workflow posts
it on the brief issue in the run before each deadline. Read-only. Stdlib only.
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone

import fpld_brief as fb

POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
STATUS = {"i": "injured", "s": "suspended", "u": "unavailable", "n": "not in the league"}
DOUBT = 75          # FPL's chance of playing at or below this is a doubt
START_RISK = 0.5    # the model's chance of starting below this is a rotation risk


def apply_transfers(picks, override, pos_of):
    """Put each recorded incoming player into a sold player's slot (same
    position). Returns (lineup, sold_picks, unmatched_incoming)."""
    lineup = [dict(p) for p in picks]
    if not override or not override.get("players"):
        return lineup, [], []
    keep = set(override["players"])
    have = {p["element"] for p in lineup}
    incoming = [e for e in override["players"] if e not in have]
    sold = [dict(p) for p in lineup if p["element"] not in keep]
    unmatched = []
    for e in incoming:
        slot = next((p for p in lineup if p["element"] not in keep and pos_of(p["element"]) == pos_of(e)), None)
        if slot is None:
            unmatched.append(e)
            continue
        slot["element"] = e
        slot["is_captain"] = slot["is_vice_captain"] = False
        slot["incoming"] = True
    return lineup, sold, unmatched


def check(lineup, sold, elements, playing, p_start, call, override_gw_ok):
    """Things to fix or look at, most urgent first.

    lineup: picks dicts (element, position 1-15, is_captain, is_vice_captain).
    sold: picks that were sold since the last deadline.
    elements: id -> bootstrap element. playing: team ids with a match this
    gameweek. p_start: id -> the model's chance he starts (or {}).
    call: brief.json's recommendation (or {}). override_gw_ok: whether a
    transfer recorded for this gameweek exists.

    Returns a list of {"level": "fix" | "check" | "note", "text": str}."""
    items = []
    name = lambda e: elements.get(e, {}).get("web_name", f"#{e}")
    xi = [p for p in lineup if p["position"] <= 11]
    bench = sorted((p for p in lineup if p["position"] > 11), key=lambda p: p["position"])

    def problem(e):
        """(level, why) for a player who may not play, or None."""
        el = elements.get(e) or {}
        if el and el.get("team") not in playing:
            return "fix", "has no match this gameweek"
        st = el.get("status", "a")
        chance = el.get("chance_of_playing_next_round")
        news = (el.get("news") or "").strip()
        tail = f" ({news})" if news else ""
        if st in STATUS or chance == 0:
            return "fix", f"is {STATUS.get(st, 'ruled out')}{tail}"
        if st == "d" or (chance is not None and chance <= DOUBT):
            return "check", f"is a doubt, {chance if chance is not None else '?'}% to play{tail}"
        ps = p_start.get(e)
        if ps is not None and ps < START_RISK:
            return "check", f"may not start: the model gives him {ps:.0%}"
        return None

    for s in sold:
        if s.get("is_captain"):
            items.append({"level": "fix", "text": f"Your captain {name(s['element'])} has been sold. Set a new captain."})
        elif s.get("is_vice_captain"):
            items.append({"level": "check", "text": f"Your vice-captain {name(s['element'])} has been sold. Set a new vice."})

    for p in sorted(lineup, key=lambda p: (not p.get("is_captain"), not p.get("is_vice_captain"), p["position"])):
        role = "captain" if p.get("is_captain") else "vice-captain" if p.get("is_vice_captain") else None
        if p["position"] > 11 and not role:
            continue
        hit = problem(p["element"])
        if not hit:
            continue
        level, why = hit
        who = f"Your {role} {name(p['element'])}" if role else f"{name(p['element'])} ({POS.get(elements.get(p['element'], {}).get('element_type'), '')}, starting)"
        if role == "vice-captain" and level == "fix":
            level = "check"
        items.append({"level": level, "text": f"{who} {why}."})

    # Bench: the first outfield substitute is the one that matters.
    if any(problem(p["element"]) for p in xi):
        first = next((p for p in bench if elements.get(p["element"], {}).get("element_type") != 1), None)
        if first and problem(first["element"]):
            items.append({"level": "check", "text": f"Your first substitute {name(first['element'])} {problem(first['element'])[1]}, "
                                                    f"so an auto-sub may not save you."})

    for e in [p["element"] for p in lineup if p.get("incoming")]:
        if not any(p["element"] == e and p["position"] <= 11 for p in lineup):
            items.append({"level": "note", "text": f"{name(e)} came in on the bench, in the slot of the player sold. Move him if he should start."})

    # Against the call.
    cap = (call.get("current") or {}).get("captain") or call.get("captain")
    mine = next((p["element"] for p in lineup if p.get("is_captain")), None)
    if cap and mine and cap.get("id") != mine:
        items.append({"level": "note", "text": f"The call captains {cap['name']}; you have {name(mine)}."})
    if (call.get("transfers") or []) and not override_gw_ok:
        t = call["transfers"][0]
        items.append({"level": "note", "text": f"The call's transfer, {t['out']['name']} → {t['in']['name']}, isn't recorded. "
                                               f"If you made it, reply /done on the brief issue."})
    want = {x["id"] for x in ((call.get("current") or {}).get("xi") or [])}
    if want:
        have = {p["element"] for p in xi}
        benched = [e for e in want - have if e in {p["element"] for p in lineup}]
        if benched:
            items.append({"level": "note", "text": "With the squad you have, the call would start "
                                                   + ", ".join(sorted(name(e) for e in benched)) + "."})

    order = {"fix": 0, "check": 1, "note": 2}
    return sorted(items, key=lambda i: order[i["level"]])


def render(items, gw, deadline, source):
    mark = {"fix": "🔴 **Fix**", "check": "🟠 **Check**", "note": "⚪ Note"}
    lines = [f"## Deadline check, GW{gw}", ""]
    when = deadline.strftime("%a %d %b %H:%M UTC") if deadline else "the deadline"
    lines.append(f"Before {when}. Team checked: {source}. FPL doesn't show changes you made since the last "
                 f"deadline without a login, so if you've already fixed something here, ignore it.")
    lines.append("")
    if not any(i["level"] != "note" for i in items):
        lines.append("Nothing in your XI or armbands needs fixing.")
    for i in items:
        lines.append(f"- {mark[i['level']]}: {i['text']}")
    return "\n".join(lines) + "\n"


def gather():
    cfg = json.loads((fb.HOME / "config.json").read_text())
    boot = fb.get("bootstrap-static/")
    time.sleep(0.4)
    nxt = next((e for e in boot["events"] if e.get("is_next")), None)
    if not nxt:
        return None
    gw = nxt["id"]
    deadline = datetime.fromisoformat(nxt["deadline_time"].replace("Z", "+00:00"))
    fixtures = fb.get(f"fixtures/?event={gw}") or []
    time.sleep(0.4)
    tid = cfg["team_id"]
    picks = None
    for g in (gw - 1, gw - 2):
        if g < 1:
            break
        got = fb.get(f"entry/{tid}/event/{g}/picks/", optional=True)
        time.sleep(0.4)
        if got and got.get("picks"):
            picks, last = got["picks"], g
            break
    return {"boot": boot, "gw": gw, "deadline": deadline, "fixtures": fixtures,
            "picks": picks, "picks_gw": last if picks else None}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--home", help="data directory (default ~/.fpld or $FPLD_HOME)")
    a = ap.parse_args()
    if a.home:
        import os
        os.environ["FPLD_HOME"] = a.home
        import importlib
        importlib.reload(fb)

    g = gather()
    if not g or not g["picks"]:
        print("No upcoming gameweek or no picks yet: nothing to check.")
        return 0
    elements = {e["id"]: e for e in g["boot"]["elements"]}
    playing = {f["team_h"] for f in g["fixtures"]} | {f["team_a"] for f in g["fixtures"]}
    override = fb.load_override(g["gw"])
    pos_of = lambda e: elements.get(e, {}).get("element_type")
    lineup, sold, unmatched = apply_transfers(g["picks"], override, pos_of)
    preds = fb._load(fb.HOME / "xpts_predictions.json")
    p_start = {int(k): v.get("p_start") for k, v in preds.items() if not k.startswith("_") and v.get("p_start") is not None}
    brief = fb._load(fb.HOME / "brief.json")
    call = brief.get("recommendation") or {} if brief.get("gw") == g["gw"] else {}
    items = check(lineup, sold, elements, playing, p_start, call, bool(override))
    for e in unmatched:
        items.insert(0, {"level": "check", "text": f"Couldn't place {elements.get(e, {}).get('web_name', e)} in the line-up; check your team."})

    source = f"your GW{g['picks_gw']} line-up" + (" with the transfers recorded for this week" if override else "")
    md = render(items, g["gw"], g["deadline"], source)
    urgent = [i for i in items if i["level"] in ("fix", "check")]
    out = {"gw": g["gw"], "deadline": g["deadline"].isoformat(), "checked": datetime.now(timezone.utc).isoformat(timespec="minutes"),
           "source": source, "items": items, "urgent": len(urgent)}
    (fb.HOME / "check.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    path = fb.HOME / "check.md"
    if urgent:
        path.write_text(md)
    elif path.exists():
        path.unlink()
    if not a.quiet:
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
