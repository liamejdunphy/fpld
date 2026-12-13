#!/usr/bin/env python3
"""Replay the season to test the transfer thresholds.

    python3 fpld_replay.py [--home DIR] [--from-gw 6]
    python3 fpld_replay.py --plan      # the call's one-week rule against the multi-gameweek plan

Takes every squad in your mini-league as it stood the week before the
replay starts, then plays the gameweeks since under the brief's own transfer
rule (`recommend_transfers`) with different bars. Each week the model is
refitted on earlier gameweeks only, exactly as `walk_forward` does, so no
decision sees a result it could not have known. Scores are the best XI by
next-gameweek xPts with the top pick captained, less hits.

It answers two questions: does following the rule beat standing still, and
does the height of the bar matter. Read-only; needs xpts.db and league.db.

--plan compares two ways of choosing this week's transfers under the same
bars: `recommend_transfers` (the call) and the first week of
`plan_transfers` (the plan). It replays your league's squads this season
and, when past seasons have been downloaded (`fpld_xpts.py --train`), ten
made-up squads in each of them: the most-selected legal fifteen and nine
shuffled variants, with each week's real prices.

Limits: prices are today's (past prices aren't stored for earlier weeks),
there are no auto-subs, and near the end of the data the horizon is cut
short because later fixtures haven't been played.
"""

import argparse
import csv
import random
import sqlite3
from collections import defaultdict
from pathlib import Path
from statistics import mean

import fpld_brief as B
import fpld_xpts as X

NEVER = 1e9


def load(home, first):
    conn = sqlite3.connect(home / "xpts.db")
    X.init_db(conn)
    rows = X.load_rows(conn)
    gws = sorted({r["gw"] for r in rows})
    last = max(gws)
    meta = {e: {"id": e, "name": n, "pos": p, "club": c, "price": pr, "status": "a"}
            for e, n, p, c, pr in conn.execute("SELECT element, name, pos, club, price FROM player_meta")}
    by = {g: X.samples_for(rows, g) for g in gws if g >= X.FIRST_TRAIN_GW}
    actual, week = defaultdict(lambda: defaultdict(float)), defaultdict(list)
    for r in rows:
        actual[r["gw"]][r["element"]] += r["points"]
        week[r["gw"]].append(r)
    pred = {}                                   # pred[decision gw][target gw][element]
    for g in range(first, last + 1):
        fitted = X.fit([s for t in range(X.FIRST_TRAIN_GW, g) for s in by[t]])
        ctx = X.Context(rows, g)
        pred[g] = {}
        for h in range(g, min(last, g + 4) + 1):
            d = defaultdict(float)
            for r in week[h]:
                d[r["element"]] += X.expected(fitted, r["pos"], ctx.player(r["element"], r["pos"]),
                                              ctx.fixture(r["club"], r["opp"], r["home"]))[0]
            pred[g][h] = d
    lg = sqlite3.connect(home / "league.db")
    squads = {}
    for e, el in lg.execute("SELECT entry_id, element FROM picks WHERE gw = ?", (first - 1,)):
        if el in meta:
            squads.setdefault(e, []).append(el)
    return meta, pred, actual, {e: s for e, s in squads.items() if len(s) == 15}, last


def replay(meta, pred, actual, squads, first, last, bars, mode, moves_log=None):
    """[(points, transfers, hits)] per squad."""
    out = []
    for ids in squads.values():
        sq, ft, bank, total, made, hit_count = [meta[i] for i in ids], 1, 0.0, 0, 0, 0
        for g in range(first, last + 1):
            xp = lambda p, g=g: sum(pred[g][h].get(p["id"], 0.0) for h in pred[g])
            nxt = lambda p, g=g: pred[g][g].get(p["id"], 0.0)
            tr = B.recommend_transfers(sq, {"players": meta}, {"free_transfers": ft, "bank": bank},
                                       mode, xp, True, 5, bars)
            hits = sum(m["hit"] for m in tr["moves"])
            for m in tr["moves"]:
                if moves_log is not None:
                    moves_log.append((m["gain"], xp(m["in"]) - xp(m["out"]),
                                      sum(actual[h][m["in"]["id"]] - actual[h][m["out"]["id"]] for h in pred[g])))
            if tr["moves"]:
                bank = tr["moves"][-1]["bank_after"]
            sq = tr["squad_after"]
            ft = min(5, ft - (len(tr["moves"]) - hits) + 1)
            made += len(tr["moves"])
            hit_count += hits
            xi, _ = B.best_xi(sq, nxt)
            total += sum(actual[g][p["id"]] for p in xi) + actual[g][max(xi, key=nxt)["id"]] - 4 * hits
        out.append((total, made, hit_count))
    return out


def predictions(rows, first):
    """(pred[decision gw][target gw][element], actual[gw][element], last gw),
    each decision week fitted on the gameweeks before it only."""
    gws = sorted({r["gw"] for r in rows})
    last = max(gws)
    by = {g: X.samples_for(rows, g) for g in gws if g >= X.FIRST_TRAIN_GW}
    actual, week = defaultdict(lambda: defaultdict(float)), defaultdict(list)
    for r in rows:
        actual[r["gw"]][r["element"]] += r["points"]
        week[r["gw"]].append(r)
    pred = {}
    for g in range(first, last + 1):
        fitted = X.fit([s for t in range(X.FIRST_TRAIN_GW, g) for s in by.get(t, [])])
        ctx = X.Context(rows, g)
        pred[g] = {}
        for h in range(g, min(last, g + 4) + 1):
            d = defaultdict(float)
            for r in week[h]:
                d[r["element"]] += X.expected(fitted, r["pos"], ctx.player(r["element"], r["pos"]),
                                              ctx.fixture(r["club"], r["opp"], r["home"]))[0]
            pred[g][h] = d
    return pred, actual, last


def season_prices(path, first):
    """From a past season's file: {gw: {element: player}} with that week's
    price (a player with no match that week keeps his last one), and each
    player's ownership going into the first replayed gameweek."""
    seen, picked, weeks = {}, {}, defaultdict(dict)
    with open(path, encoding="utf-8", errors="replace") as f:
        for q in csv.DictReader(f):
            try:
                e, g = int(q["element"]), int(float(q["GW"]))
                p = {"id": e, "name": q["name"], "pos": q["position"], "club": q["team"],
                     "price": int(q["value"]) / 10, "status": "a"}
            except (KeyError, TypeError, ValueError):
                continue
            if p["pos"] not in B.POS_QUOTA:
                continue
            weeks[g][e] = p
            if g == first - 1:
                picked[e] = int(q.get("selected") or 0)
    meta = {}
    for g in range(1, max(weeks) + 1):
        seen.update(weeks.get(g, {}))
        meta[g] = dict(seen)
    return meta, picked


def made_up_squads(players, picked, n, seed):
    """n legal squads under £100m: the most-selected fifteen, then variants
    with the order shuffled among well-owned players. [(ids, bank)]."""
    floor = {"GK": 4.0, "DEF": 4.0, "MID": 4.5, "FWD": 4.5}
    ranked = sorted((p for p in players.values() if picked.get(p["id"])), key=lambda p: -picked[p["id"]])
    rnd, out = random.Random(seed), []
    for k in range(n):
        order = list(ranked) if k == 0 else sorted(
            ranked[:120], key=lambda p: -picked[p["id"]] * rnd.uniform(0.2, 1.0))
        have, clubs, sq, spent = {pos: 0 for pos in B.POS_QUOTA}, {}, [], 0.0
        for p in order + ranked:
            if len(sq) == 15:
                break
            if p in sq or have[p["pos"]] == B.POS_QUOTA[p["pos"]] or clubs.get(p["club"], 0) == 3:
                continue
            need = sum(floor[pos] * (B.POS_QUOTA[pos] - have[pos]) for pos in have) - floor[p["pos"]]
            if spent + p["price"] + need > 100.0 + 1e-9:
                continue
            sq.append(p)
            have[p["pos"]] += 1
            clubs[p["club"]] = clubs.get(p["club"], 0) + 1
            spent += p["price"]
        if len(sq) == 15:
            out.append(([p["id"] for p in sq], round(100.0 - spent, 1)))
    return out


def play(meta_at, pred, actual, starts, first, last, policy, mode, bars=None):
    """Play every squad through the gameweeks under one way of choosing
    transfers: "never", "call" or "plan". [(points, transfers, hits)]."""
    out = []
    for ids, bank in starts:
        ft, total, made, hit_count = 1, 0, 0, 0
        for g in range(first, last + 1):
            meta = meta_at(g)
            sq = [meta[i] for i in ids]
            state = {"free_transfers": ft, "bank": bank}
            nxt = lambda p, g=g: pred[g][g].get(p["id"], 0.0)
            moves = []
            if policy == "call":
                xp = lambda p, g=g: sum(pred[g][h].get(p["id"], 0.0) for h in pred[g])
                moves = B.recommend_transfers(sq, {"players": meta}, state, mode, xp, True, 5, bars)["moves"]
            elif policy == "plan":
                xd = {i: {"by_gw": {str(h): pred[g][h].get(i, 0.0) for h in pred[g]}} for i in meta}
                pl = B.plan_transfers(sq, {"gw": g, "players": meta}, state, mode, xd, True, 5, bars)
                moves = pl["steps"][0]["moves"] if pl else []
            for m in moves:
                ids = [m["in"]["id"] if i == m["out"]["id"] else i for i in ids]
                bank = m["bank_after"]
            hits = sum(m["hit"] for m in moves)
            ft = min(5, ft - (len(moves) - hits) + 1)
            made += len(moves)
            hit_count += hits
            xi, _ = B.best_xi([meta[i] for i in ids], nxt)
            total += sum(actual[g][p["id"]] for p in xi) + actual[g][max(xi, key=nxt)["id"]] - 4 * hits
        out.append((total, made, hit_count))
    return out


def compare_plan(home, first):
    """The call's rule against the plan's first week, squad by squad."""
    beds = []
    conn = sqlite3.connect(home / "xpts.db")
    X.init_db(conn)
    rows = X.load_rows(conn)
    if rows and (home / "league.db").exists():
        meta = {e: {"id": e, "name": n, "pos": p, "club": c, "price": pr, "status": "a"}
                for e, n, p, c, pr in conn.execute("SELECT element, name, pos, club, price FROM player_meta")}
        squads = {}
        for e, el in sqlite3.connect(home / "league.db").execute(
                "SELECT entry_id, element FROM picks WHERE gw = ?", (first - 1,)):
            if el in meta:
                squads.setdefault(e, []).append(el)
        starts = [(s, 0.0) for s in squads.values() if len(s) == 15]
        if starts:
            beds.append(("This season, your league's squads (today's prices)", rows, lambda g: meta, starts))
    for season in X.HISTORY_SEASONS:
        path = home / "history" / f"{season}.csv"
        if path.exists():
            meta_by, picked = season_prices(path, first)
            starts = made_up_squads(meta_by.get(first - 1, {}), picked, 10, season)
            if starts:
                beds.append((f"{season}, ten made-up squads (each week's prices)",
                             X.parse_history(path.read_text(encoding="utf-8", errors="replace")),
                             lambda g, m=meta_by: m[g], starts))
    if not beds:
        raise SystemExit("Nothing to replay: need league picks or downloaded past seasons.")
    overall = {}
    for mode, label in (("BALANCED", "Free transfers only"), ("AGGRESSIVE", "Hits allowed")):
        print(f"\n{label} ({mode}). Points a squad over the replay; plan minus call squad by squad.")
        for name, rows, meta_at, starts in beds:
            pred, actual, last = predictions(rows, first)
            res = {p: play(meta_at, pred, actual, starts, first, last, p, mode) for p in ("never", "call", "plan")}
            d = [x[0] - y[0] for x, y in zip(res["plan"], res["call"])]
            overall.setdefault(mode, []).extend(x / (last - first + 1) for x in d)
            print(f"  {name}, GW{first}–{last}, {len(starts)} squads")
            for p in ("never", "call", "plan"):
                print(f"    {p:<6} {mean(t for t, _, _ in res[p]):7.1f} points, "
                      f"{mean(m for _, m, _ in res[p]):4.1f} moves, {mean(h for _, _, h in res[p]):3.1f} hits")
            print(f"    plan minus call {mean(d):+.1f} a squad ({mean(d) / (last - first + 1):+.2f} a gameweek), "
                  f"plan ahead in {sum(x > 0 for x in d)}, behind in {sum(x < 0 for x in d)} of {len(d)}")
        d = overall[mode]
        sd = (sum((x - mean(d)) ** 2 for x in d) / max(1, len(d) - 1)) ** 0.5
        print(f"  All {len(d)} squads: plan minus call {mean(d):+.2f} points a gameweek "
              f"(± {2 * sd / len(d) ** 0.5:.2f}, two standard errors)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--home", help="data directory (default ~/.fpld or $FPLD_HOME)")
    ap.add_argument("--from-gw", type=int, default=6, help="first gameweek replayed (default 6)")
    ap.add_argument("--plan", action="store_true", help="compare the call with the multi-gameweek plan")
    a = ap.parse_args()
    home = Path(a.home) if a.home else X.HOME
    first = a.from_gw
    if a.plan:
        return compare_plan(home, first)
    meta, pred, actual, squads, last = load(home, first)
    if not squads or first > last:
        raise SystemExit("Nothing to replay: need league picks for the gameweek before --from-gw.")
    run = lambda bars, mode="BALANCED", log=None: replay(meta, pred, actual, squads, first, last, bars, mode, log)
    cur = B.TRANSFER_BARS
    print(f"Replaying GW{first}–{last} for {len(squads)} squads (each from its GW{first - 1} squad)\n")

    still = run({"one": NEVER, "few": NEVER, "many": NEVER, "hit": NEVER})
    print(f"Never transfer: {mean(t for t, _, _ in still):.1f} points a squad\n")
    print("Free transfers only. Bar with one free transfer / with two or three:")
    for one, few in [(0, 0), (1, 0.5), (cur["one"], cur["few"]), (3, 1.5), (4, 2), (6, 3), (8, 4)]:
        r = run({"one": one, "few": few, "many": min(few, cur["many"]), "hit": NEVER})
        d = [x[0] - y[0] for x, y in zip(r, still)]
        tag = "  <- current" if (one, few) == (cur["one"], cur["few"]) else ""
        print(f"  {one:>3} / {few:<3}  {mean(t for t, _, _ in r):6.1f}  {mean(d):+6.1f} vs never, "
              f"better in {sum(x > 0 for x in d)} of {len(d)} squads, "
              f"{mean(m for _, m, _ in r):.1f} moves{tag}")

    free = run({**cur, "hit": NEVER})
    print("\nHits allowed (AGGRESSIVE), free-transfer bars as now. Bar for a -4:")
    for hit in [2, 4, 6, 8, 10]:
        r = run({**cur, "hit": hit}, "AGGRESSIVE")
        d = [x[0] - y[0] for x, y in zip(r, free)]
        tag = "  <- current" if hit == cur["hit"] else ""
        print(f"  {hit:>3}  {mean(d):+6.1f} vs no hits, better in {sum(x > 0 for x in d)} and worse in "
              f"{sum(x < 0 for x in d)} of {len(d)} squads, {mean(h for _, _, h in r):.1f} hits{tag}")

    log = []
    run({"one": 0, "few": 0, "many": 0, "hit": NEVER}, log=log)
    print(f"\nDid the moves deliver? {len(log)} moves, by the gain the rule saw (to the best XI):")
    for lo, hi in [(0, 2), (2, 4), (4, 6), (6, 99)]:
        b = [m for m in log if lo <= m[0] < hi]
        if b:
            print(f"  {lo}–{hi if hi < 99 else '+'}: {len(b):>2} moves, player in minus player out "
                  f"predicted {mean(m[1] for m in b):+.1f}, scored {mean(m[2] for m in b):+.1f}, "
                  f"{100 * mean(m[2] > 0 for m in b):.0f}% came out ahead")


if __name__ == "__main__":
    main()
