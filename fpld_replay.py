#!/usr/bin/env python3
"""Replay the season to test the transfer thresholds.

    python3 fpld_replay.py [--home DIR] [--from-gw 6]

Takes every squad in your mini-league as it stood the week before the
replay starts, then plays the gameweeks since under the brief's own transfer
rule (`recommend_transfers`) with different bars. Each week the model is
refitted on earlier gameweeks only, exactly as `walk_forward` does, so no
decision sees a result it could not have known. Scores are the best XI by
next-gameweek xPts with the top pick captained, less hits.

It answers two questions: does following the rule beat standing still, and
does the height of the bar matter. Read-only; needs xpts.db and league.db.

Limits: prices are today's (past prices aren't stored for earlier weeks),
there are no auto-subs, and near the end of the data the horizon is cut
short because later fixtures haven't been played.
"""

import argparse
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--home", help="data directory (default ~/.fpld or $FPLD_HOME)")
    ap.add_argument("--from-gw", type=int, default=6, help="first gameweek replayed (default 6)")
    a = ap.parse_args()
    home = Path(a.home) if a.home else X.HOME
    first = a.from_gw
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
