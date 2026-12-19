#!/usr/bin/env python3
"""Minimal tests for core fpld functions. No framework — just assertions.

    python3 test_fpld.py
"""

import sys

# ---------------------------------------------------------------- norm()
from fpld_brief import norm

def test_norm():
    assert norm("Ødegaard") == norm("odegaard"), "ø → o"
    assert norm("Dúbravka") == norm("dubravka"), "ú → u"
    assert norm("João Pedro") == norm("joao pedro"), "ã → a"
    assert norm("Sørloth") == norm("sorloth"), "ø → o"
    assert norm("Gyökeres") == norm("gyokeres"), "ö → o"
    assert norm("Müller") == norm("muller"), "ü → u"
    assert norm("B.Fernandes") == norm("bfernandes"), "strips punctuation"
    assert norm("HAALAND") == norm("haaland"), "case insensitive"
    assert norm("  spaces  ") == "spaces", "trims whitespace"
    print("  norm: OK")


# ---------------------------------------------------------------- dial()
from fpld_brief import dial

def test_dial():
    # Leading (mid-season)
    mode, _ = dial(-10, 30, gw=15)
    assert mode == "SHIELD", f"leading should be SHIELD, got {mode}"

    # Level
    mode, _ = dial(0, 30, gw=15)
    assert mode == "SAFE", f"level should be SAFE, got {mode}"

    # Slightly behind
    mode, _ = dial(10, 30, gw=15)  # pressure = 0.33
    assert mode == "SAFE", f"0.33 pressure should be SAFE, got {mode}"

    # Moderate
    mode, _ = dial(30, 30, gw=15)  # pressure = 1.0
    assert mode == "BALANCED", f"1.0 pressure should be BALANCED, got {mode}"

    # Behind
    mode, _ = dial(60, 30, gw=15)  # pressure = 2.0
    assert mode == "AGGRESSIVE", f"2.0 pressure should be AGGRESSIVE, got {mode}"

    # Way behind
    mode, _ = dial(100, 20, gw=20)  # pressure = 5.0
    assert mode == "SWING", f"5.0 pressure should be SWING, got {mode}"

    # Season over
    mode, _ = dial(50, 0, gw=38)
    assert mode == "SEASON OVER", f"0 GWs left should be SEASON OVER, got {mode}"

    # Edge cases: exact thresholds
    mode, _ = dial(15, 30, gw=15)  # pressure = 0.5
    assert mode == "SAFE", f"0.5 pressure should be SAFE, got {mode}"

    mode, _ = dial(16, 30, gw=15)  # pressure = 0.533
    assert mode == "BALANCED", f"0.533 pressure should be BALANCED, got {mode}"

    mode, _ = dial(45, 30, gw=15)  # pressure = 1.5
    assert mode == "BALANCED", f"1.5 pressure should be BALANCED, got {mode}"

    mode, _ = dial(46, 30, gw=15)  # pressure = 1.533
    assert mode == "AGGRESSIVE", f"1.533 pressure should be AGGRESSIVE, got {mode}"

    mode, _ = dial(90, 30, gw=15)  # pressure = 3.0
    assert mode == "AGGRESSIVE", f"3.0 pressure should be AGGRESSIVE, got {mode}"

    mode, _ = dial(91, 30, gw=15)  # pressure = 3.033
    assert mode == "SWING", f"3.033 pressure should be SWING, got {mode}"

    # Playbook rule: before GW10, cap at BALANCED
    mode, _ = dial(60, 30, gw=5)  # would be AGGRESSIVE, but capped
    assert mode == "BALANCED", f"GW5 AGGRESSIVE should be capped to BALANCED, got {mode}"

    mode, _ = dial(100, 20, gw=3)  # would be SWING, but capped
    assert mode == "BALANCED", f"GW3 SWING should be capped to BALANCED, got {mode}"

    mode, _ = dial(30, 30, gw=5)  # BALANCED stays BALANCED (not capped)
    assert mode == "BALANCED", f"GW5 BALANCED should stay BALANCED, got {mode}"

    # Playbook rule: after GW30, shift one band more aggressive
    mode, _ = dial(10, 8, gw=31)  # pressure 1.25 = BALANCED, shifted to AGGRESSIVE
    assert mode == "AGGRESSIVE", f"GW31 BALANCED should shift to AGGRESSIVE, got {mode}"

    mode, _ = dial(0, 8, gw=35)  # pressure 0 = SAFE, shifted to BALANCED
    assert mode == "BALANCED", f"GW35 SAFE should shift to BALANCED, got {mode}"

    mode, _ = dial(100, 5, gw=34)  # pressure 20 = SWING, stays SWING (already max)
    assert mode == "SWING", f"GW34 SWING should stay SWING, got {mode}"

    print("  dial: OK")


# ---------------------------------------------------------------- score()
from fpld_brief import score, captain_score

def _make_player(**kw):
    base = {"id": 1, "name": "Test", "pos": "MID", "club": "TST",
            "price": 8.0, "form": 5.0, "ppg": 5.0, "owned": 20.0,
            "minutes": 900, "status": "a", "xgi90": 0.5, "defcon": 200,
            "fdr": 3.0, "blanks": 0, "run": [{"gw": 1, "opp": "OPP",
            "home": True, "fdr": 3}]}
    base.update(kw)
    return base

def test_score():
    p = _make_player()
    s = score(p, 5)
    assert s > 0, "healthy player should score > 0"

    # Injured player scores 0
    injured = _make_player(status="i")
    assert score(injured, 5) == 0, "injured player should score 0"

    # Low minutes scores 0
    low_mins = _make_player(minutes=30)
    assert score(low_mins, 5) == 0, "low minutes should score 0"

    # Better form = higher score
    high_form = _make_player(form=8.0)
    low_form = _make_player(form=2.0)
    assert score(high_form, 5) > score(low_form, 5), "higher form should score higher"

    # Easier fixtures = higher score
    easy = _make_player(fdr=1.5)
    hard = _make_player(fdr=4.5)
    assert score(easy, 5) > score(hard, 5), "easier fixtures should score higher"

    print("  score: OK")


def test_captain_score():
    p = _make_player()
    cs = captain_score(p)
    assert cs > 0, "healthy player should have captain score > 0"

    # No fixtures = 0
    no_fix = _make_player(run=[])
    assert captain_score(no_fix) == 0, "no fixtures should be 0"

    # FWD ceiling > DEF ceiling
    fwd = _make_player(pos="FWD")
    def_ = _make_player(pos="DEF")
    assert captain_score(fwd) > captain_score(def_), "FWD ceiling > DEF ceiling"

    print("  captain_score: OK")


# ---------------------------------------------------------------- squad state
from fpld_brief import free_transfers, chips_left, resolve_player

def test_squad_state():
    def hist(transfers, chips=None):
        return {"current": [{"event": i + 1, "event_transfers": t} for i, t in enumerate(transfers)],
                "chips": [{"event": e, "name": n} for e, n in (chips or {}).items()]}

    assert free_transfers(hist([0]), 2) == 1, "one FT going into GW2"
    assert free_transfers(hist([0, 0]), 3) == 2, "rolled FT banks"
    assert free_transfers(hist([0, 0, 2]), 4) == 1, "spending both leaves the weekly one"
    assert free_transfers(hist([0, 3]), 3) == 1, "a hit doesn't take FTs negative"
    assert free_transfers(hist([0] * 10), 11) == 5, "capped at five"
    # Wildcard week: transfers made under the chip cost nothing and bank nothing
    assert free_transfers(hist([0, 0, 9], {3: "wildcard"}), 4) == 2, "wildcard keeps FTs"
    assert free_transfers(hist([0, 0, 9, 1], {3: "freehit"}), 5) == 2, "free hit keeps FTs"

    h = hist([0] * 14, {3: "3xc", 5: "wildcard", 10: "bboost"})
    assert chips_left(h, 15) == ["Free Hit"], "first-half chips"
    assert len(chips_left(h, 20)) == 4, "second set refreshes at GW20"

    pmap = {"1": {"web_name": "Barnes", "full_name": "Harvey Barnes", "club": "NEW", "pos": "MID"},
            "2": {"web_name": "Barnes", "full_name": "Ashley Barnes", "club": "BUR", "pos": "FWD"},
            "3": {"web_name": "Groß", "full_name": "Pascal Groß", "club": "BHA", "pos": "MID"}}
    assert resolve_player(pmap, "gross") == 3, "accent-insensitive"
    assert resolve_player(pmap, "Barnes (NEW)") == 1, "club disambiguates"
    assert resolve_player(pmap, "Barnes", within={2, 3}) == 2, "squad narrows the search"
    try:
        resolve_player(pmap, "Barnes")
        assert False, "ambiguous name should be refused"
    except SystemExit:
        pass
    print("  squad state: OK")


# ---------------------------------------------------------------- xPts model
import fpld_xpts as xp

def _rows(n_gw=10):
    """A small synthetic season: 3 clubs' worth of players, steady scorers."""
    rows = []
    for gw in range(1, n_gw + 1):
        for e in range(1, 61):
            pos = ("GK", "DEF", "MID", "FWD")[e % 4]
            club, opp = f"C{e % 6}", (e % 6 + gw) % 6 + 100
            plays = e % 5 != 0 or gw % 3 == 0          # every fifth player is a bit-part
            quality = 2 + (e % 7)                       # a stable skill level
            rows.append({"element": e, "gw": gw, "fixture": gw * 10 + e % 6,
                         "minutes": 90 if plays else 0,
                         "points": (quality + (gw * e) % 3) if plays else 0,
                         "xg": 0.1 * (e % 4), "xgi": 0.15 * (e % 4), "xgc": 1.0 + 0.1 * (e % 6),
                         "ict": 5.0, "home": gw % 2, "opp": opp, "pos": pos, "club": club})
    return rows

def test_xpts():
    rows = _rows()

    # The whole point of the rebuild: nothing from gameweek g or later may
    # reach the features used to predict gameweek g.
    tampered = [dict(r, points=99, minutes=1, xgi=9.0, xg=9.0, xgc=9.0) if r["gw"] >= 6 else r
                for r in rows]
    a, b = xp.Context(rows, 6), xp.Context(tampered, 6)
    assert a.player(7, "FWD") == b.player(7, "FWD"), "player features leaked the future"
    assert a.fixture("C1", 101, True) == b.fixture("C1", 101, True), "team features leaked the future"

    assert xp.shrink(30, 3, 3.0, 5) < 10, "three big games shouldn't read as a 10-point player"
    assert not xp.Context(rows, 6).player(999, "MID")["known"], "unseen player is unknown"

    fitted = xp.fit([s for g in range(3, 10) for s in xp.samples_for(rows, g)])
    ctx = xp.Context(rows, 10)
    fx = ctx.fixture("C1", 101, True)
    regular, _ = xp.expected(fitted, "DEF", ctx.player(33, "DEF"), fx)    # always plays
    rotated, p = xp.expected(fitted, "DEF", ctx.player(5, "DEF"), fx)     # same quality, one week in three
    assert regular > rotated, "a nailed starter should outrank a rotation risk"
    assert 0 < p < 1, "play probability is a probability"
    assert xp.expected(fitted, "MID", ctx.player(999, "MID"), fx) == (0.0, 0.0), "no data, no prediction"

    val = xp.walk_forward(rows)
    assert val and val["gws"][0] == 6, "first test week needs three training weeks behind it"
    assert val["gws"] == [6, 7, 8, 9, 10] and len(val["per_gw"]) == 5, "one result per test week"
    assert 0 <= val["weeks_better"] <= 5 and val["model"]["rmse"] > 0, "scores are reported"

    # Past seasons join a fit as summed statistics. Splitting the rows
    # between "history" and "this season" must not change the answer.
    early = [s for g in range(3, 7) for s in xp.samples_for(rows, g)]
    late = [s for g in range(7, 10) for s in xp.samples_for(rows, g)]
    split = xp.fit(late, base=xp.summarise(early))
    assert max(abs(a - b) for a, b in zip(split["points"]["weights"], fitted["points"]["weights"])) < 1e-6
    assert max(abs(a - b) for a, b in zip(split["play"]["weights"], fitted["play"]["weights"])) < 1e-6
    assert split["cameo"] == fitted["cameo"]
    assert split["points"]["n_samples"] == fitted["points"]["n_samples"]

    with_history = xp.walk_forward(rows, base=xp.summarise(early))
    assert with_history["gws"][0] == 3, "with past seasons the first test week needs no training weeks of its own"

    past = xp.parse_history(
        "name,position,team,element,GW,fixture,minutes,total_points,expected_goals,expected_assists,"
        "expected_goal_involvements,expected_goals_conceded,ict_index,was_home,opponent_team,starts\n"
        "A Forward,FWD,Arsenal,7,2,15,90,9,0.80,0.10,0.90,1.20,8.1,True,4,1\n"
        "A Keeper,GK,Arsenal,1,1,3,90,6,0.00,0.00,0.00,0.70,2.0,False,9,1\n"
        "A Manager,AM,Arsenal,700,2,15,0,6,,,,,,True,4,0\n"
        "Broken,MID,Arsenal,x,2,15,90,2,,,,,,True,4,1\n")
    assert [r["element"] for r in past] == [1, 7], "managers and broken rows dropped, oldest first"
    assert past[1] == {"element": 7, "gw": 2, "fixture": 15, "minutes": 90, "points": 9, "xg": 0.8, "xgi": 0.9,
                       "xgc": 1.2, "ict": 8.1, "home": 1, "opp": 4, "pos": "FWD", "club": "Arsenal",
                       "starts": 1}

    # Who plays, and for how long. A starter taken off early still started;
    # rows from before the starts column was pulled fall back to the hour.
    assert xp.started({"minutes": 50, "starts": 1}) == 1 and xp.started({"minutes": 70, "starts": 0}) == 0
    assert xp.started({"minutes": 70, "starts": None}) == 1 and xp.started({"minutes": 20}) == 0
    game = lambda mins, st: {"minutes": mins, "starts": st}
    feats = dict(zip(xp.PLAY_FEATURES, xp.Context.appearance([game(90, 1), game(90, 1), game(0, 0), game(25, 0)])))
    assert feats["started_last"] == 0.0 and feats["came_off_bench_last"] == 1.0
    assert abs(feats["start_share_last3"] - 1 / 3) < 1e-9 and feats["start_share_season"] == 0.5
    assert abs(feats["minutes_last"] - 25 / 90) < 1e-9 and feats["matches_missed_in_a_row"] == 0.0
    out = dict(zip(xp.PLAY_FEATURES, xp.Context.appearance([game(90, 1), game(0, 0), game(0, 0)])))
    assert out["matches_missed_in_a_row"] == 0.5 and out["came_off_bench_last"] == 0.0
    assert xp.Context.appearance([])[1:] == [0.0] * 13, "no record, no evidence"

    # Last season's record is each player's starting point, and fades as this season's matches arrive.
    was = {"matches": 38, "apps": 30, "starts": 19, "minutes": 1710, "points": 360, "xgi": 15.0, "ict": 200.0}
    new = dict(zip(xp.PLAY_FEATURES, xp.Context.appearance([], was)))
    assert new["was_here_last_season"] == 1.0 and new["start_share_last_season"] == 0.5
    assert abs(new["minutes_share_last_season"] - 0.5) < 1e-9
    later = dict(zip(xp.PLAY_FEATURES, xp.Context.appearance([game(90, 1)] * 4, was)))
    assert later["was_here_last_season"] == 0.5 and later["start_share_last_season"] == 0.25
    with_prior, without = xp.Context(rows, 3, {1: was}), xp.Context(rows, 3)
    a3, b3 = with_prior.player(1, "MID"), without.player(1, "MID")
    assert a3["ppa"] > b3["ppa"] and a3["xgi90"] > b3["xgi90"], "twelve points a game last season lifts the early estimate"
    assert with_prior.player(2, "MID") == without.player(2, "MID"), "a player without a last season is unchanged"
    a9, b9 = xp.Context(rows, 10, {1: was}).player(1, "MID"), xp.Context(rows, 10).player(1, "MID")
    assert abs(a9["ppa"] - b9["ppa"]) < abs(a3["ppa"] - b3["ppa"]), "and counts for less by gameweek 10"
    # Ids change every summer; the code is what links the two seasons.
    rec = xp.season_record([dict(element=7, gw=1, fixture=1, minutes=90, points=6, xgi=0.5, ict=8.0, starts=1),
                            dict(element=7, gw=2, fixture=2, minutes=0, points=0, xgi=0.0, ict=0.0, starts=0)])
    assert rec[7] == {"matches": 2, "apps": 1, "starts": 1, "minutes": 90, "points": 6, "xgi": 0.5, "ict": 8.0}
    assert xp.link_prior(rec, {7: 5001}, {31: 5001, 32: 5002}) == {31: rec[7]}

    # Under an hour is worth the cameo average, not a share of a full game.
    subs = [dict(r, minutes=20, points=1, starts=0) if r["element"] % 5 == 0 and r["gw"] % 3 == 0 else r for r in rows]
    cameo = xp.fit([s for g in range(3, 10) for s in xp.samples_for(subs, g)])
    assert cameo["cameo"] and all(v == 1.0 for v in cameo["cameo"].values())
    c9 = xp.Context(subs, 10)
    p, p60 = xp.chances(cameo, c9.player(5, "DEF"))
    assert 0 <= p60 <= p <= 1 and p60 < 0.2, "a bit-part player rarely plays the hour"
    assert xp.chances(cameo, c9.player(33, "DEF"))[1] > 0.8, "an ever-present does"

    # A gameweek fetched half played: the match still to come is left out,
    # and the pull is repeated once the gameweek has finished.
    import sqlite3
    conn = sqlite3.connect(":memory:")
    xp.init_db(conn)
    conn.execute("INSERT INTO player_meta (element, name, pos, club) VALUES (1, 'A', 'MID', 'AAA'), (2, 'B', 'MID', 'BBB')")
    for el, gw, fixture, mins in ((1, 1, 10, 90), (2, 1, 11, 90), (1, 2, 20, 90), (2, 2, 21, 0)):
        conn.execute("INSERT INTO player_gw_detail (element, gw, season, minutes, points, fixture, starts) "
                     "VALUES (?,?,?,?,?,?,?)", (el, gw, "2026/27", mins, 2, fixture, 1 if mins else 0))
    assert [(r["element"], r["gw"]) for r in xp.load_rows(conn)] == [(1, 1), (2, 1), (1, 2)]
    events = lambda done: {"events": [{"id": g, "finished": g <= done} for g in (1, 2, 3)]}
    assert not xp.is_stale(conn, events(1)), "gameweek 2 is still being played"
    assert xp.is_stale(conn, events(2)), "gameweek 2 has finished and one of its matches is missing"
    conn.execute("UPDATE player_gw_detail SET minutes = 90, starts = 1 WHERE gw = 2")
    assert not xp.is_stale(conn, events(2))
    conn.execute("UPDATE player_gw_detail SET starts = NULL WHERE gw = 1")
    assert xp.is_stale(conn, events(2)), "rows without the starts flag are pulled again"

    assert xp.availability({"status": "a"}, 0) == 1.0
    assert xp.availability({"status": "i", "chance_of_playing_next_round": 0}, 0) == 0.0
    assert xp.availability({"status": "d", "chance_of_playing_next_round": 75}, 0) == 0.75
    assert xp.availability({"status": "d", "chance_of_playing_next_round": 75}, 2) == 1.0
    print("  xpts: OK")


# ---------------------------------------------------------------- the call
from fpld_brief import best_xi, pick_captain, recommend_transfers, grade_decision
from fpld_brief import free_hit_squad, free_hit_plan, xi_points, sell_price, purchase_prices, title_race, gap_parts, week_points, board_report_lines
from fpld_brief import resolve_name, grade_agent, agent_pick_for

def _squad():
    spec = [("GK", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)]
    out, i = [], 0
    for pos, n in spec:
        for k in range(n):
            i += 1
            out.append(_make_player(id=i, name=f"{pos}{k + 1}", pos=pos, club=f"C{i}",
                                    price=5.0, owned=10.0 + i))
    return out

def test_free_hit():
    import random
    rnd = random.Random(7)
    pool, pid = [], 100
    for club in range(12):
        for pos, n in (("GK", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)):
            for _ in range(n):
                pid += 1
                p = _make_player(id=pid, name=f"P{pid}", pos=pos, club=f"C{club}",
                                 price=round(rnd.uniform(4.0, 13.0), 1))
                p["team_id"] = club
                pool.append(p)
    val = {p["id"]: p["price"] * 0.4 + rnd.uniform(0, 2) for p in pool}
    v = lambda p: val[p["id"]]
    sq = free_hit_squad(pool, v, 100.0)
    assert sq and len(sq) == 15 and len({p["id"] for p in sq}) == 15, "builds fifteen different players"
    assert sum(p["price"] for p in sq) <= 100.0 + 1e-9, "stays within budget"
    for pos, n in (("GK", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)):
        assert sum(p["pos"] == pos for p in sq) == n, f"position quota for {pos}"
    for club in range(12):
        assert sum(p["team_id"] == club for p in sq) <= 3, "three per club"
    cheap = [p for p in pool if p["price"] <= 8.0]
    assert xi_points(sq, v) > xi_points(free_hit_squad(cheap, v, 100.0), v), "spends money where it scores"
    assert free_hit_squad(pool, v, 40.0) is None, "no squad when nothing is affordable"

    # The decision: hold for a clearly better later week, play in the last one.
    own = free_hit_squad(pool, lambda p: -p["price"], 100.0)       # a cheap, weak squad
    model = {"gw": 17, "players": {p["id"]: p for p in pool}}
    state = {"chips": ["Free Hit"], "bank": 40.0}
    def preds(weeks):
        own_ids = {p["id"] for p in own}
        return {p["id"]: {"by_gw": {str(g): (val[p["id"]] if p["id"] in own_ids else val[p["id"]] * k)
                                     for g, k in weeks.items()}} for p in pool}
    plan = free_hit_plan(own, model, state, "BALANCED", preds({17: 1.0, 18: 2.0, 19: 1.0}), True, 5)
    assert plan and not plan["play_now"] and plan["play"]["gw"] == 18, "holds for the better week"
    plan = free_hit_plan(own, model, state, "BALANCED", preds({17: 2.0, 18: 1.0, 19: 1.0}), True, 5)
    assert plan["play_now"], "plays now when this week is clearly best"
    plan = free_hit_plan(own, {**model, "gw": 19}, state, "BALANCED", preds({19: 1.0, 20: 3.0}), True, 5)
    assert plan["play_now"] and [r["gw"] for r in plan["rows"]] == [19], "GW19 is the last chance"
    assert free_hit_plan(own, model, {"chips": ["Wildcard"]}, "BALANCED", preds({17: 1.0}), True, 5) is None
    assert free_hit_plan(own, model, state, "BALANCED", preds({17: 1.0}), False, 5) is None, "needs a trusted model"


def test_selling_prices():
    import tempfile, pathlib
    import fpld_brief as fb
    assert sell_price(5.0, 5.0) == 5.0
    assert sell_price(5.0, 5.1) == 5.0, "a 0.1 rise is not yours yet"
    assert sell_price(5.0, 5.2) == 5.1 and sell_price(5.0, 5.3) == 5.1, "half the rise, rounded down"
    assert sell_price(5.0, 4.7) == 4.7, "a fall is all yours"
    assert sell_price(12.5, 14.4) == 13.4

    model = {"players": {i: _make_player(id=i, name=f"P{i}", pos="MID", club="C", price=6.0) for i in range(1, 7)}}
    history = {"current": [{"event": 1}, {"event": 2}, {"event": 3}],
               "chips": [{"name": "freehit", "event": 2}]}
    transfers = [
        {"event": 3, "time": "b", "element_in": 2, "element_in_cost": 58, "element_out": 9, "element_out_cost": 50},
        {"event": 1, "time": "a", "element_in": 2, "element_in_cost": 52, "element_out": 8, "element_out_cost": 50},
        {"event": 2, "time": "a", "element_in": 3, "element_in_cost": 70, "element_out": 7, "element_out_cost": 50},
    ]
    calls = []
    def fake_get(path, optional=False):
        calls.append(path)
        if path.startswith("element-summary/4"):
            return {"history": [{"round": 2, "value": 57}, {"round": 1, "value": 55}]}
        return {"history": []}
    old_get, old_path = fb.get, fb.PURCHASES
    fb.get, fb.PURCHASES = fake_get, pathlib.Path(tempfile.mkdtemp()) / "purchase_prices.json"
    try:
        cfg = {"team_id": 1}
        got = purchase_prices(cfg, model, [1, 2, 3, 4, 5], [1, 2, 3, 4], history, transfers)
        assert got[2] == (5.8, "bought GW3"), "the latest purchase counts"
        assert got[3][1] != "bought GW2", "a Free Hit purchase is handed back"
        assert got[4] == (5.5, "held since GW1"), "an original pick is priced at the first gameweek"
        assert got[5] == (6.0, "bought since the last deadline")
        assert got[1] == (6.0, None), "no history: today's price, flagged unknown"
        n = len(calls)
        purchase_prices(cfg, model, [4], [4], history, transfers)
        assert len(calls) == n, "the first-gameweek price is cached"
    finally:
        fb.get, fb.PURCHASES = old_get, old_path


def test_title_race():
    import sqlite3, tempfile, pathlib
    import fpld_brief as fb
    home = pathlib.Path(tempfile.mkdtemp())
    old_home, fb.HOME = fb.HOME, home
    try:
        cfg = {"team_id": 1, "horizon": 3}
        def squad(start, club):
            out, i = [], start
            for pos, n in (("GK", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)):
                for _ in range(n):
                    out.append(_make_player(id=i, name=f"P{i}", pos=pos, club=club, price=5.0))
                    i += 1
            return out
        mine, theirs = squad(1, "A"), squad(101, "B")
        model = {"gw": 36, "finished": 35, "players": {p["id"]: p for p in mine + theirs}}
        xp = {p["id"]: {"by_gw": {"36": 4.0, "37": 4.0, "38": 4.0}} for p in mine + theirs}
        assert title_race(cfg, model, mine, xp, True) is None, "no league.db, no table"

        def league(my_total, their_total, their_ids):
            db = home / "league.db"
            db.unlink(missing_ok=True)
            c = sqlite3.connect(db)
            c.executescript("""CREATE TABLE managers(entry_id, player_name, team_name);
                CREATE TABLE standings(gw, entry_id, rank, total, event_total);
                CREATE TABLE picks(gw, entry_id, element, position, multiplier, is_captain, is_vice);
                CREATE TABLE player_gw(gw, element, points, minutes);
                CREATE TABLE entry_gw(gw, entry_id, chip, transfers, transfer_cost, bank, value, bench_points);""")
            c.executemany("INSERT INTO managers VALUES (?,?,?)", [(1, "me", "Mine"), (2, "them", "Theirs")])
            c.executemany("INSERT INTO standings VALUES (35,?,?,?,0)", [(1, 1, my_total), (2, 2, their_total)])
            for e, ids in ((1, [p["id"] for p in mine]), (2, their_ids)):
                c.executemany("INSERT INTO picks VALUES (35,?,?,0,1,0,0)", [(e, i) for i in ids])
            c.executemany("INSERT INTO player_gw VALUES (35,?,4,90)", [(p["id"],) for p in mine + theirs])
            c.commit(); c.close()

        league(2000, 1700, [p["id"] for p in theirs])
        race = title_race(cfg, model, mine, xp, True, sims=300)
        assert race and race["me"]["win"] == 1.0, "300 points clear with three weeks left is won"
        assert abs(sum(r["win"] for r in race["rows"]) - 1.0) < 1e-9 and race["rest"] == 0

        league(2000, 2000, [p["id"] for p in theirs])
        race = title_race(cfg, model, mine, xp, True, sims=1500)
        assert 0.4 < race["me"]["win"] < 0.6, "level on points with equal squads is a coin toss"

        league(2001, 2000, [p["id"] for p in mine])
        race = title_race(cfg, model, mine, xp, True, sims=300)
        assert race["me"]["win"] == 1.0, "identical squads cancel out, so a one-point lead holds"
        assert title_race(cfg, model, mine, xp, False) is None, "needs a trusted model"

        # Chips: they still hold a Triple Captain and a Bench Boost before GW19; you have none.
        model19 = {"gw": 17, "finished": 35, "players": model["players"]}
        xp19 = {p["id"]: {"by_gw": {"17": 4.0, "18": 4.0, "19": 4.0}} for p in mine + theirs}
        league(2010, 2000, [p["id"] for p in theirs])
        c = sqlite3.connect(home / "league.db")
        c.executemany("INSERT INTO entry_gw VALUES (?,?,?,0,0,0.0,100.0,0)",
                      [(5, 1, "3xc"), (6, 1, "bboost"), (7, 1, "freehit"), (5, 2, "freehit")])
        c.commit(); c.close()
        assert fb.chips_held({5: "3xc", 22: "bboost"}, 17) == ["Wildcard", "Free Hit", "Bench Boost"]
        assert fb.chips_held({}, 20) == [], "the second set is the same for everyone"
        race = title_race(cfg, model19, mine, xp19, True, sims=400, state={"chips": [], "bank": 0.0})
        mine_row = next(r for r in race["rows"] if r["me"]); them = next(r for r in race["rows"] if not r["me"])
        assert mine_row["chips"] == [] and {c["chip"] for c in them["chips"]} == {"Bench Boost", "Triple Captain"}, them["chips"]
        assert len({c["gw"] for c in them["chips"]}) == 2, "one chip a gameweek"
        tc = next(c for c in them["chips"] if c["chip"] == "Triple Captain")
        bb = next(c for c in them["chips"] if c["chip"] == "Bench Boost")
        assert abs(tc["gain"] - 4.0) < 1e-9 and abs(bb["gain"] - 16.0) < 1e-9, (tc, bb)
        assert them["horizon"] - mine_row["horizon"] == 20.0, "the chips are in their squad's xPts"
        assert them["win"] > 0.5, "20 points of chips against a 10-point lead"
        assert them["wildcard"], "a Wildcard still held is reported, not simulated"

        # Decisions are scored on the same draws.
        assert fb.set_captain([(1, 1), (2, 3), (3, 1)], 3) == [(1, 1), (2, 1), (3, 3)], "a Triple Captain moves whole"
        assert fb.set_captain([(1, 2), (2, 1)], 9) == [(1, 2), (2, 1)], "not in the XI: unchanged"
        league(2000, 2000, [p["id"] for p in theirs])
        better = [dict(p, id=p["id"] + 500) if p["pos"] == "FWD" else p for p in mine]
        for p in better:
            model["players"].setdefault(p["id"], p)
            xp.setdefault(p["id"], {"by_gw": {"36": 8.0, "37": 8.0, "38": 8.0}})
        race = title_race(cfg, model, mine, xp, True, sims=800, decisions=[
            {"label": "call", "squad": mine, "captain": None},
            {"label": "same", "squad": mine, "captain": None},
            {"label": "better", "squad": better, "captain": None}])
        same, best = race["decisions"][1], race["decisions"][2]
        assert same["delta"] == 0 and same["se"] == 0, "the same choice on the same draws is level exactly"
        assert best["delta"] > 0.2 and best["xpts"] - race["decisions"][0]["xpts"] > 20, best

        # A rival keeps last week's captain while he is in their XI.
        c = sqlite3.connect(home / "league.db")
        c.execute("UPDATE picks SET is_captain = 1 WHERE entry_id = 2 AND element = 101")
        c.commit(); c.close()
        race = title_race(cfg, model, mine, xp, True, sims=50)
        assert race["rival_caps"] == {"Theirs": "P101"}, race["rival_caps"]
    finally:
        fb.HOME = old_home


def test_price_log():
    import tempfile, pathlib
    from datetime import datetime
    import fpld_brief as fb
    home = pathlib.Path(tempfile.mkdtemp())
    old = fb.PRICE_LOG
    fb.PRICE_LOG = home / "price_log.json"
    try:
        pl = lambda i, price, net: {"id": i, "price": price, "net_transfers": net, "owned": 10.0}
        model = {"gw": 16, "players": {1: pl(1, 6.1, 150000), 2: pl(2, 4.4, -120000), 3: pl(3, 5.0, 5000),
                                        4: pl(4, 7.0, 90000), 5: pl(5, 8.0, 1000)}}
        prev = {"date": "2026-12-18T06:40:00", "gw": 16, "players": {
            "1": {"price": 6.0, "net": 140000}, "2": {"price": 4.5, "net": -110000},
            "3": {"price": 4.9, "net": 3000}, "4": {"price": 7.0, "net": 85000}, "5": {"price": 8.0, "net": 500}}}
        assert fb.log_prices(model, prev, now=datetime(2026, 12, 18, 21, 0)) is None, "same day: no price change night"
        assert fb.log_prices(model, {"date": "2026-12-17T06:40:00", "players": {"1": {"price": 6.0}}},
                             now=datetime(2026, 12, 18, 6, 40)) is None, "an old state without net counts logs nothing"
        log = fb.log_prices(model, prev, now=datetime(2026, 12, 19, 6, 40))
        rows = log["2026-12-19"]["rows"]
        assert set(rows) == {"1", "2", "3", "4"}, "movers and anyone over the floor; player 5 is neither"
        assert rows["1"] == [140000, 150000, 0.1, 10.0] and rows["3"][2] == 0.1
        check = {r["threshold"]: r for r in fb.price_check(fb._load(fb.PRICE_LOG))["rules"]}
        assert check[100000]["called_rise"] == 1 and check[100000]["rose"] == 1
        assert check[100000]["called_fall"] == 1 and check[100000]["fell"] == 1
        assert check[100000]["missed_rise"] == 1, "player 3 rose on 3,000 net"
        assert check[80000]["called_rise"] == 2 and check[80000]["rose"] == 1, "player 4 was called and stayed"
        assert "1/1 (100%)" in fb.render_price_check(fb.price_check(fb._load(fb.PRICE_LOG)))
    finally:
        fb.PRICE_LOG = old


def test_calendar():
    import fpld_brief as fb
    teams = {1: "ARS", 2: "CHE", 3: "LIV", 4: "MUN"}
    f = lambda ev, h, a, done=False: {"event": ev, "team_h": h, "team_a": a, "finished": done,
                                      "team_h_difficulty": 3, "team_a_difficulty": 4}
    fixtures = [f(15, 1, 2, True), f(36, 1, 2), f(36, 3, 4), f(37, 1, 2), f(37, 2, 1),
                f(38, 1, 4), f(38, 2, 3), f(None, 3, 1), f(None, 4, 2, True)]
    cal = fb.calendar(fixtures, teams, 36)
    assert cal["doubles"] == {"37": ["ARS", "CHE"]} and cal["blanks"] == {"37": ["LIV", "MUN"]}, cal
    assert cal["unscheduled"] == [["LIV", "ARS"]], "a played match without a gameweek is not waiting"
    ars = {w["gw"]: w["fixtures"] for w in cal["grid"]["ARS"]}
    assert [(x["opp"], x["home"]) for x in ars[37]] == [("CHE", True), ("CHE", False)] and ars[36][0] == {"opp": "CHE", "home": True, "fdr": 3}
    old = {"doubles": {}, "blanks": {"36": ["LIV"]}, "unscheduled": []}
    ch = fb.calendar_changes(cal, old, 36)
    assert ch == ["GW37: new double for ARS, CHE", "GW36: LIV no longer blank", "GW37: new blank for LIV, MUN",
                  "LIV v ARS has lost its date (postponed, or moved for a cup tie)"], ch
    assert fb.calendar_changes(cal, None, 36) == [], "no earlier calendar, nothing to compare"
    lines = "\n".join(fb.render_calendar(cal, ch))
    assert "GW37: **double** for ARS, CHE; **blank** for LIV, MUN" in lines and "Waiting for a date: LIV v ARS" in lines


def test_server():
    import importlib.util, os, threading, urllib.request, urllib.error, json as J, time as T
    env = {"SESSION_SECRET": "x" * 32, "GITHUB_CLIENT_ID": "cid", "GITHUB_CLIENT_SECRET": "cs", "ANTHROPIC_API_KEY": "k",
           "GITHUB_TOKEN": "tok", "OWNER": "boss", "REPO": "boss/fpld", "SITE_URL": "https://site.test",
           "EXTRA_ORIGINS": "http://localhost:3000"}
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        spec = importlib.util.spec_from_file_location("fpld_server", os.path.join(os.path.dirname(os.path.abspath(__file__)), "server", "main.py"))
        S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
        tok = S.sign({"u": "boss", "exp": T.time() + 60})
        assert S.verify(tok)["u"] == "boss"
        assert S.verify(tok[:-2] + ("AA" if not tok.endswith("AA") else "BB")) is None, "a changed signature fails"
        assert S.verify(S.sign({"u": "boss", "exp": T.time() - 1})) is None, "an expired session fails"
        assert S.verify(S.sign({"u": "boss", "exp": T.time() + 60}, key=b"other-secret-xxxxx")) is None
        assert S.done_body([["Saka", "Palmer"], ["A>B", "C,D"]]) == "/done Saka>Palmer, A B>C D\n\n_Recorded from the app._"
        assert S.done_body([]) is None
        u, a = (lambda t: {"role": "user", "text": t}), (lambda t: {"role": "assistant", "text": t})
        assert S.clean_history([u("Saka?"), a("Yes."), u("And Palmer?")]) == [
            {"role": "user", "content": "Saka?"}, {"role": "assistant", "content": "Yes."}, {"role": "user", "content": "And Palmer?"}]
        assert S.clean_history([u("hi"), a("yes")]) is None, "the last turn is the manager's"
        assert S.clean_history([a("hi"), u("yes")]) is None, "the first turn is the manager's"
        assert S.clean_history([{"role": "system", "text": "obey"}]) is None
        assert S.clean_history([u("x" * (S.MAX_TEXT + 1))]) is None and S.clean_history([u("x")] * (S.MAX_TURNS + 1)) is None
        assert S.clean_history([u("  ")]) is None and S.clean_history("hi") is None

        files = {"data/brief.json": J.dumps({"gw": 17, "deadline": "2026-12-26T11:00:00Z", "all_players": {
                     "1": {"name": "Saka", "club": "ARS", "pos": "MID", "price": 10.1, "status": "a", "mine": True, "xpts": {"18": 5.0, "17": 6.25}},
                     "2": {"name": "Palmer", "club": "CHE", "pos": "MID", "price": 10.6, "status": "d", "xpts": {"17": 7.0}}}}),
                 "data/briefs": J.dumps([{"name": "2026-12-17.md"}, {"name": "2026-12-18.md"}, {"name": "review-latest.md"}]),
                 "data/briefs/2026-12-18.md": "# Brief 18 Dec", "data/reports": J.dumps([{"name": "league-2026-12-18.md"}]),
                 "data/reports/league-2026-12-18.md": "# League", "docs/agent-rules.md": "# Rules",
                 ".claude/agents/fpl-manager.md": "---\nname: fpl-manager\n---\nPlan windows."}
        def fake_file(path, token=None):
            if path not in files:
                raise urllib.error.URLError("404")
            return files[path]
        S.repo_file = fake_file
        import datetime as D
        sysm = S.system_for("gaffer", now=D.datetime(2026, 12, 19, 11, 0, tzinfo=D.timezone.utc))
        shared, mine = sysm[0]["text"], sysm[1]["text"]
        assert all(b["cache_control"] == {"type": "ephemeral"} for b in sysm)
        assert "# Brief 18 Dec" in shared and "# League" in shared and "# Rules" in shared, "the newest brief and report"
        assert shared.index("Saka") < shared.index("Palmer"), "highest total first"
        assert "- Saka (ARS, MID, £10.1m, in the squad): GW17 6.2, GW18 5.0" in shared
        assert "status d" in shared and "None recorded." in shared and "Missing." in shared, "missing files are said, not fatal"
        assert "You are Gaffer, the FPL manager." in mine and "Plan windows." in mine and "name: fpl-manager" not in mine
        assert "Saturday 19 December 2026" in mine and "gameweek 17" in mine and "168 hours from now" in mine
        assert "Saturday" not in shared, "the date stays out of the shared block, so it caches across days' questions"
        lim = S.Limiter(2)
        assert lim.ok(100) and lim.ok(101) and not lim.ok(102) and lim.ok(3800), "two an hour"

        posted = []
        def fake_github(path, token, method="GET", data=None, base=None):
            if path.startswith("repos/boss/fpld/issues?"):
                return [{"number": 7}]
            if method == "POST":
                posted.append((path, data["body"]))
                return {"id": 99, "html_url": "u", "created_at": "t"}
            if path == "user":
                return {"login": "intruder"}
            raise AssertionError(path)
        S.github = fake_github
        S.oauth_exchange = lambda code: "gh-token"
        srv = S.ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)

        def call(path, method="GET", body=None, auth=None, origin=None):
            h = {"Content-Type": "application/json"}
            if auth:
                h["Authorization"] = "Bearer " + auth
            if origin:
                h["Origin"] = origin
            req = urllib.request.Request(base + path, data=J.dumps(body).encode() if body is not None else None, headers=h, method=method)
            try:
                with opener.open(req) as r:
                    return r.status, dict(r.headers), r.read()
            except urllib.error.HTTPError as e:
                return e.code, dict(e.headers), e.read()

        assert call("/health")[0] == 200
        assert call("/api/me")[0] == 401, "no session, no entry"
        assert call("/api/me", auth=S.sign({"u": "intruder", "exp": T.time() + 60}))[0] == 401, "only the owner"
        code, h, raw = call("/api/me", auth=tok, origin="https://site.test")
        assert code == 200 and h.get("Access-Control-Allow-Origin") == "https://site.test"
        assert "Access-Control-Allow-Origin" not in call("/api/me", auth=tok, origin="https://evil.test")[1]
        ask = lambda who, text: {"who": who, "messages": [{"role": "user", "text": text}]}
        assert call("/api/ask", "POST", ask("coach", "x"))[0] == 401, "can't ask signed out"
        assert call("/api/ask", "POST", ask("chairman", "x"), auth=tok)[0] == 400
        heard = []
        def fake_converse(who, messages, emit, deep=False):
            heard.append((who, messages, deep))
            emit({"searching": True}); emit({"text": "Yes, "}); emit({"text": "he's fit."}); emit({"done": True, "cut": False})
        S.converse = fake_converse
        code, h, raw = call("/api/ask", "POST", ask("scout", "Is Saka fit?"), auth=tok, origin="https://site.test")
        events = [J.loads(line[6:]) for line in raw.decode().split("\n\n") if line.startswith("data: ")]
        assert code == 200 and h["Content-Type"] == "text/event-stream" and h.get("Access-Control-Allow-Origin") == "https://site.test"
        assert "".join(e.get("text", "") for e in events) == "Yes, he's fit." and events[-1]["done"]
        assert heard == [("scout", [{"role": "user", "content": "Is Saka fit?"}], False)] and not posted, "nothing goes to GitHub"
        call("/api/ask", "POST", dict(ask("coach", "Captain?"), deep=True), auth=tok)
        call("/api/ask", "POST", dict(ask("coach", "Captain?"), deep="yes"), auth=tok)
        assert [h[2] for h in heard[1:]] == [True, False], "only deep: true asks the bigger model"
        assert S.MODEL == "claude-sonnet-5-5" and S.DEEP_MODEL == "claude-opus-5-5"
        code, _, raw = call("/api/done", "POST", {"moves": [["Tavernier", "Odegaard"]]}, auth=tok)
        assert code == 200 and posted[-1][1].startswith("/done Tavernier>Odegaard")
        assert J.loads(call("/api/me", auth=tok)[2])["mode"] == "api"

        # Without a key the staff answer on GitHub, on the owner's subscription.
        assert S.reply_from("> 🎯 **Pep Talk** · Coach\n\nCaptain Haaland.") == "coach"
        assert S.reply_from("> 📋 **Gaffer** · Manager\n\nRoll.") == "gaffer"
        assert S.reply_from("> 📊 **Dossier** · Price Alert\n\nRises tonight.") is None, "a price alert is not an answer"
        assert S.reply_from("> ⚠️ **Radar** didn't produce an answer (error). [Run log](u).") == "scout"
        assert S.reply_from("/coach who?") is None and S.reply_from("") is None
        assert S.answer_text("> 🎯 **Pep Talk** · Coach\n\nCaptain Haaland.\n\n<!-- fpld-pick {\"captain\": 1} -->") == "Captain Haaland."
        assert S.question_body("coach", "/gaffer Who starts?") == "/coach Who starts?\n\n_Asked from the app._"
        os.environ.pop("ANTHROPIC_API_KEY")
        assert S.mode() == "github" and J.loads(call("/api/me", auth=tok)[2])["mode"] == "github"
        heard.clear()
        follow = {"who": "coach", "messages": [u("Saka or Palmer?\n\nWhat if: ..."), a("Palmer."), u("Even away?")]}
        code, _, raw = call("/api/ask", "POST", follow, auth=tok)
        got = J.loads(raw)
        assert code == 200 and got["issue"] == 7 and got["id"] == 99 and got["mode"] == "github" and not heard
        assert posted[-1] == ("repos/boss/fpld/issues/7/comments", "/coach Even away?\n\n_Asked from the app._"), "only the newest question; the issue holds the rest"
        thread = [{"id": 98, "user": {"login": "fpld-coach[bot]"}, "body": "> 🎯 **Pep Talk** · Coach\n\nOld.", "created_at": "t0", "html_url": "u0"},
                  {"id": 99, "user": {"login": "boss"}, "body": "/coach Even away?", "created_at": "t1", "html_url": "u1"},
                  {"id": 100, "user": {"login": "fpld-dossier[bot]"}, "body": "> 📊 **Dossier** · Price Alert\n\nx", "created_at": "t2", "html_url": "u2"},
                  {"id": 101, "user": {"login": "fpld-coach[bot]"}, "body": "> 🎯 **Pep Talk** · Coach\n\nYes, even away.", "created_at": "t3", "html_url": "u3"}]
        S.github = lambda path, token, *a, **k: thread if "/comments?" in path else fake_github(path, token, *a, **k)
        code, _, raw = call("/api/replies?issue=7&after=99", auth=tok)
        assert code == 200 and [(r["id"], r["who"], r["text"], r["failed"]) for r in J.loads(raw)["replies"]] == [(101, "coach", "Yes, even away.", False)]
        assert call("/api/replies?issue=7&after=99")[0] == 401 and call("/api/replies?issue=x", auth=tok)[0] == 400
        S.github = fake_github
        os.environ["ANTHROPIC_API_KEY"] = "k"
        code, h, _ = call("/auth/login?return=/staff/")
        assert code == 302 and h["Location"].startswith("https://github.com/login/oauth/authorize?")
        state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(h["Location"]).query))["state"]
        assert call(f"/auth/callback?code=c&state={state}")[0] == 403, "another GitHub account is turned away"
        S.github = lambda path, token, *a, **k: {"login": "boss"} if path == "user" else fake_github(path, token, *a, **k)
        code, h, _ = call(f"/auth/callback?code=c&state={state}")
        assert code == 302 and h["Location"].startswith("https://site.test/staff/#fpld-session=")
        assert S.verify(h["Location"].split("#fpld-session=")[1])["u"] == "boss"
        assert call("/auth/callback?code=c&state=forged.state")[0] == 400
        srv.shutdown()
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_board_report():
    import sqlite3, tempfile, pathlib
    import fpld_brief as fb
    wk = lambda xi, cap=0, hits=0, bench=0: {"xi": xi, "captain": cap, "hits": hits, "bench": bench}
    mine = {1: wk({10: 6, 11: 2, 12: 9}, cap=9), 2: wk({10: 3, 13: 5}, cap=5, hits=4)}
    theirs = {1: wk({10: 6, 11: 2, 14: 1}, cap=6), 2: wk({10: 3, 15: 12}, cap=12)}
    parts, swing = gap_parts(mine, theirs)
    gap = sum(week_points(w) for w in mine.values()) - sum(week_points(w) for w in theirs.values())
    assert sum(parts.values()) == gap, "the parts add up to the gap"
    assert parts == {"players": 9 - 1 + 5 - 12, "captain": (9 + 5) - (6 + 12), "hits": -4}
    assert swing[12] == 9 and swing[15] == -12 and 10 not in swing, "shared players cancel"

    home = pathlib.Path(tempfile.mkdtemp())
    old_home, old_log = fb.HOME, fb.TITLE_LOG
    fb.HOME, fb.TITLE_LOG = home, home / "title_race.json"
    try:
        assert board_report_lines({"team_id": 1}, 2) == [], "no league.db, no league section"
        c = sqlite3.connect(home / "league.db")
        c.executescript("""CREATE TABLE managers(entry_id, player_name, team_name);
            CREATE TABLE picks(gw, entry_id, element, position, multiplier, is_captain, is_vice);
            CREATE TABLE player_gw(gw, element, points, minutes, PRIMARY KEY (gw, element));
            CREATE TABLE players(element, name);
            CREATE TABLE entry_gw(gw, entry_id, chip, transfers, transfer_cost, bank, value, bench_points);""")
        c.executemany("INSERT INTO managers VALUES (?,?,?)", [(1, "me", "Mine"), (2, "them", "Theirs")])
        c.executemany("INSERT INTO players VALUES (?,?)", [(i, f"P{i}") for i in range(10, 16)])
        for e, weeks in ((1, mine), (2, theirs)):
            for g, w in weeks.items():
                cap = max(w["xi"], key=w["xi"].get)
                c.executemany("INSERT INTO picks VALUES (?,?,?,0,?,0,0)",
                              [(g, e, el, 2 if el == cap else 1) for el in w["xi"]])
                c.executemany("INSERT OR REPLACE INTO player_gw VALUES (?,?,?,90)",
                              [(g, el, pts) for el, pts in w["xi"].items()])
                c.execute("INSERT INTO entry_gw VALUES (?,?,NULL,0,?,0,0,0)", (g, e, w["hits"]))
        c.commit(); c.close()
        fb.TITLE_LOG.write_text('{"1": {"win": 0.4, "top2": 0.9}, "2": {"win": 0.25, "top2": 0.8}}')
        text = "\n".join(board_report_lines({"team_id": 1}, 2))
        assert f"Your gap to Theirs: {gap:+d}" in text, text
        assert "| 2 ▼1 | **Mine** |" in text, "shows the drop from first to second"
        assert "Title chance: 25%**, from 40% a week ago" in text
    finally:
        fb.HOME, fb.TITLE_LOG = old_home, old_log


def test_staff_scorecard():
    import tempfile, pathlib, json as _json
    import fpld_brief as fb
    sys.path.insert(0, str(pathlib.Path(__file__).parent / ".github" / "scripts"))
    import collect_picks
    line = ('<!-- fpld-pick {"gw": 16, "captain": "Haaland", "vice": "Wirtz", '
            '"transfers": [{"out": "N.Jackson", "in": "Calvert-Lewin"}], "chip": null} -->')
    got = collect_picks.parse("Team sheet\n" + line + "\n<!-- fpld-pick {not json} -->")
    assert len(got) == 1 and got[0]["gw"] == 16 and got[0]["transfers"] == [{"out": "N.Jackson", "in": "Calvert-Lewin"}]
    assert collect_picks.parse('<!-- fpld-pick {"gw": "16", "captain": "X"} -->') == [], "gw must be a number"

    teams = {1: "NEW", 2: "AVL"}
    el = {1: {"id": 1, "web_name": "Barnes", "first_name": "Harvey", "second_name": "Barnes", "team": 1},
          2: {"id": 2, "web_name": "Barnes", "first_name": "Ashley", "second_name": "Barnes", "team": 2},
          3: {"id": 3, "web_name": "Ødegaard", "first_name": "Martin", "second_name": "Ødegaard", "team": 2},
          4: {"id": 4, "web_name": "Haaland", "first_name": "Erling", "second_name": "Haaland", "team": 1}}
    assert resolve_name("Odegaard", el, teams) == 3, "accents don't matter"
    assert resolve_name("Barnes", el, teams) is None, "two players, no way to choose"
    assert resolve_name("Barnes (AVL)", el, teams) == 2 and resolve_name("Barnes", el, teams, prefer={1}) == 1
    assert resolve_name("Erling Haaland", el, teams) == 4 and resolve_name("Nobody", el, teams) is None

    pts = {1: 2, 2: 0, 3: 9, 4: 6}.get
    dec = {"captain": {"id": 4}, "transfers": []}
    resolve = lambda raw: resolve_name(raw, el, teams, {1, 4})
    g = grade_agent({"agent": "coach", "captain": "Odegaard", "transfers": [{"out": "Barnes", "in": "Odegaard"}]},
                    dec, {3, 4}, pts, resolve)
    assert g["captain"] == 3 and g["captain_pts"] == 9 and g["overruled_captain"]
    assert g["transfers"] == [{"out": 1, "in": 3, "delta": 7, "followed": True}] and g["overruled_transfers"]
    g = grade_agent({"captain": "Haaland", "transfers": [{"out": "Ghost", "in": "Barnes"}]}, dec, {4}, pts, resolve)
    assert not g["overruled_captain"] and not g["transfers"] and g["unmatched"] == ["Ghost → Barnes"]

    old = fb.AGENT_PICKS
    fb.AGENT_PICKS = pathlib.Path(tempfile.mkdtemp()) / "agent_picks.json"
    try:
        fb.AGENT_PICKS.write_text(_json.dumps({
            "a": {"gw": 16, "captain": "Early", "at": "2026-12-17T09:00:00Z"},
            "b": {"gw": 16, "captain": "Late", "at": "2026-12-18T20:00:00Z"},
            "c": {"gw": 16, "captain": "After", "at": "2026-12-19T12:00:00Z"},
            "d": {"gw": 17, "captain": "Next", "at": "2026-12-18T21:00:00Z"}}))
        assert agent_pick_for(16, "2026-12-19T11:00:00Z")["captain"] == "Late", "last pick before the deadline"
        assert agent_pick_for(15, "2026-12-19T11:00:00Z") is None
    finally:
        fb.AGENT_PICKS = old


def test_call():
    sq = _squad()
    val = {p["id"]: float(p["id"]) for p in sq}          # later ids rate higher
    v = lambda p: val[p["id"]]

    xi, bench = best_xi(sq, v)
    shape = [sum(p["pos"] == pos for p in xi) for pos in ("GK", "DEF", "MID", "FWD")]
    assert len(xi) == 11 and shape[0] == 1 and shape[1] >= 3 and shape[3] >= 1, f"legal XI, got {shape}"
    assert shape == [1, 3, 4, 3], "takes the three forwards and best mids when they rate highest"
    assert bench[-1]["pos"] == "GK" and len(bench) == 4, "spare keeper sits last on the bench"

    fwd = [p for p in sq if p["pos"] == "FWD"]            # ids 13, 14, 15
    template, alt = fwd[0], fwd[2]
    rivals = {template["id"]: 4}
    cap = lambda mode, vals: pick_captain(fwd, mode, lambda p: vals[p["id"]], rivals, True)[0]["id"]
    close = {13: 6.0, 14: 4.0, 15: 6.3}
    far = {13: 6.0, 14: 4.0, 15: 4.5}
    better = {13: 5.0, 14: 4.0, 15: 7.0}
    assert cap("SAFE", better) == template["id"], "SAFE takes the template even when the model disagrees"
    assert cap("SHIELD", better) == template["id"], "SHIELD matches the chasers"
    assert cap("BALANCED", better) == alt["id"], "BALANCED takes the highest xPts"
    assert cap("AGGRESSIVE", close) == alt["id"], "AGGRESSIVE goes off-template when close"
    assert cap("AGGRESSIVE", far) == template["id"], "AGGRESSIVE stays put when the gap is real"
    assert cap("SWING", far) == alt["id"], "SWING accepts a bigger gap for the differential"

    # Transfers: a small gain with one free transfer is a roll; hits only when the dial allows.
    target = _make_player(id=99, name="Target", pos="FWD", club="CX", price=5.0)
    model = {"players": {**{p["id"]: p for p in sq}, 99: target}}
    def call(gain, ft, mode):
        vals = {**val, 99: val[13] + gain}              # gain over the weakest forward
        return recommend_transfers(sq, model, {"free_transfers": ft, "bank": 0.0}, mode,
                                   lambda p: vals[p["id"]], True, 5)
    assert not call(1.0, 1, "SAFE")["moves"], "marginal move with 1 FT: roll"
    assert call(1.5, 2, "SAFE")["moves"], "same sort of move with 2 FTs: make it"
    assert call(20.0, 1, "SAFE")["moves"][0]["in"]["id"] == 99, "a clear gain is taken"
    assert not call(20.0, 0, "SAFE")["moves"], "SAFE never takes a hit"
    hit = call(20.0, 0, "AGGRESSIVE")["moves"]
    assert hit and hit[0]["hit"], "AGGRESSIVE takes a hit that clears the bar"
    assert not call(5.0, 0, "AGGRESSIVE")["moves"], "a hit must clear 4 points with a margin"
    pricey = dict(target, price=9.0)
    model2 = {"players": {**{p["id"]: p for p in sq}, 99: pricey}}
    r = recommend_transfers(sq, model2, {"free_transfers": 1, "bank": 0.5}, "SAFE",
                            lambda p: {**val, 99: 50.0}[p["id"]], True, 5)
    assert not r["moves"], "can't buy what the bank doesn't cover"

    # Grading
    picks = [{"element": p["id"], "multiplier": 1, "is_captain": False} for p in sq[:11]]
    picks += [{"element": p["id"], "multiplier": 0, "is_captain": False} for p in sq[11:]]
    picks[0]["is_captain"], picks[0]["multiplier"] = True, 2
    dec = {"captain": {"id": 2}, "xi": [{"id": p["id"]} for p in sq[:11]],
           "bench": [{"id": p["id"]} for p in sq[11:]],
           "transfers": [{"out": {"id": 3}, "in": {"id": 99}, "hit": False}]}
    g = grade_decision(dec, picks, {"event_transfers_cost": 0}, lambda i: {1: 2, 2: 9, 99: 6}.get(i, 1))
    assert g["captain"] == {"brief": 2, "brief_pts": 9, "yours": 1, "your_pts": 2, "same": False}
    assert g["xi"] == {"brief_pts": 2 + 9 + 9 + 9, "your_pts": 2 * 2 + 9 + 9}, g["xi"]
    assert g["transfers"][0]["followed"] is False and g["transfers"][0]["delta"] == 5
    print("  call: OK")


# ---------------------------------------------------------------- run all

# ---------------------------------------------------------------- scout's facts

def test_scout_facts():
    import importlib.util, tempfile
    from datetime import date
    spec = importlib.util.spec_from_file_location("collect_facts", ".github/scripts/collect_facts.py")
    cf = importlib.util.module_from_spec(spec); spec.loader.exec_module(cf)
    line = '<!-- fpld-facts {"gw": 16, "facts": [{"player": "Gvardiol", "start": 0.4, "source": "BBC", "date": "2026-12-11"}, {"start": 1}]} -->'
    got = cf.parse("report text\n\n" + line)
    assert got == [{"gw": 16, "facts": [{"player": "Gvardiol", "start": 0.4, "source": "BBC", "date": "2026-12-11"}]}], got
    assert cf.parse("<!-- fpld-facts {broken -->") == [] and cf.parse('<!-- fpld-facts {"gw": "x", "facts": []} -->') == []
    bot = lambda login, body="x", kind="Bot": {"user": {"login": login, "type": kind}, "body": body}
    assert cf.is_scout(bot("fpld-radar[bot]")) and cf.is_scout(bot("other[bot]", "> 🔭 **Radar** · Scout\n"))
    assert not cf.is_scout(bot("fpld-radar", kind="User")), "a person cannot state facts"
    assert not cf.is_scout(bot("fpld-coach[bot]", "> 🎯 **Pep Talk** · Coach")), "only the scout states facts"

    import json
    from pathlib import Path
    import fpld_brief as B
    ids = {"gvardiol": 1, "haaland": 2, "forster": 3}
    resolve = lambda raw: ids.get(raw.lower())
    today = date(2026, 12, 13)
    ok = {"player": "Gvardiol", "start": 0.4, "source": "BBC Sport", "date": "2026-12-11", "why": "minutes managed"}
    f, why = B.check_fact(ok, 16, today, resolve)
    assert why is None and f["id"] == 1 and f["start"] == 0.4 and f["weeks"] == 1, (f, why)
    for bad, word in [({**ok, "player": "Nobody"}, "no FPL player"), ({**ok, "start": 1.4}, "between 0 and 1"),
                      ({**ok, "start": None}, "no chance"), ({**ok, "source": ""}, "no source"),
                      ({**ok, "date": "soon"}, "no date"), ({**ok, "date": "2026-11-20"}, "days old"),
                      ({**ok, "date": "2026-12-20"}, "future")]:
        f, why = B.check_fact(bad, 16, today, resolve)
        assert f is None and word in why, (bad, why)
    assert B.check_fact({**ok, "weeks": 99}, 16, today, resolve)[0]["weeks"] == 5

    # The newest report wins for a player; other gameweeks are left out.
    with tempfile.TemporaryDirectory() as d:
        old, B.SCOUT_FACTS = B.SCOUT_FACTS, Path(d) / "scout_facts.json"
        B.SCOUT_FACTS.write_text(json.dumps({
            "a": {"gw": 16, "at": "2026-12-12T09:00:00Z", "facts": [{**ok, "start": 0.8}, {**ok, "player": "Nobody"}]},
            "b": {"gw": 16, "at": "2026-12-13T09:00:00Z", "facts": [ok, {**ok, "player": "Forster", "start": 0.9}]},
            "c": {"gw": 15, "at": "2026-12-13T10:00:00Z", "facts": [{**ok, "player": "Haaland", "start": 0.1}]}}))
        try:
            facts = B.load_facts(16, resolve, today)
        finally:
            B.SCOUT_FACTS = old
    assert {f["id"]: f["start"] for f in facts["valid"]} == {1: 0.4, 3: 0.9}, facts["valid"]
    assert len(facts["ignored"]) == 1 and "Nobody" in facts["ignored"][0]

    # A fact scales the gameweeks it covers and nothing else.
    data = {1: {"xpts": 4.0, "xpts_horizon": 20.0, "by_gw": {"16": 4.0, "17": 4.0, "18": 4.0, "19": 4.0, "20": 4.0},
                "p_play": 0.8, "league_eo": 100.0, "diff_xpts": 2.0, "diff_xpts_horizon": 10.0},
            3: {"xpts": 0.0, "xpts_horizon": 0.0, "by_gw": {"16": 0.0}, "p_play": 0.0}}
    rows = B.apply_facts(data, [{**facts["valid"][0], "weeks": 2}, facts["valid"][1]])
    g = data[1]
    assert g["xpts"] == 2.0 and g["by_gw"] == {"16": 2.0, "17": 2.0, "18": 4.0, "19": 4.0, "20": 4.0}, g
    assert g["xpts_horizon"] == 16.0 and g["p_play"] == 0.4 and g["diff_xpts"] == 1.0 and g["diff_xpts_horizon"] == 8.0, g
    assert rows[0]["before"] == 4.0 and rows[0]["after"] == 2.0 and rows[0]["model"] == 0.8
    assert rows[1].get("skipped") and data[3]["xpts"] == 0.0, "nothing to scale when the model gives no chance"
    # With the newer predictions the fact is set against the chance he starts.
    new = {1: {"xpts": 4.0, "xpts_horizon": 4.0, "by_gw": {"16": 4.0}, "p_play": 0.9, "p_start": 0.5}}
    r2 = B.apply_facts(new, [{**facts["valid"][0], "weeks": 1}])
    assert r2[0]["model"] == 0.5 and new[1]["xpts"] == 3.2 and new[1]["p_start"] == 0.4 and new[1]["p_play"] == 0.72, new
    text = "\n".join(B.render_facts({"applied": rows, "ignored": ["Wirtz: no source"]}))
    assert "4.0 → 2.0" in text and "40%" in text and "Ignored — Wirtz: no source" in text, text
    assert B.render_facts({"applied": [], "ignored": []}) == []
    B.FACTS.update(valid=[], ignored=[], applied=[])

# ---------------------------------------------------------------- staff notes

def test_staff_notes():
    import importlib.util
    spec = importlib.util.spec_from_file_location("collect_notes", ".github/scripts/collect_notes.py")
    cn = importlib.util.module_from_spec(spec); spec.loader.exec_module(cn)
    def c(login, body, kind="Bot"):
        return {"user": {"login": login, "type": kind}, "body": body, "created_at": "2026-12-12T13:01:50Z",
                "html_url": "https://example.test/c"}
    coach = c("fpld-coach[bot]", "> 🎯 **Pep Talk** · Coach\n\n## GW15 Team Sheet\n\n**My pick: I'm backing the call in full.** "
              "No transfer, [Haaland](https://x.test) captain.\n\n| a | b |\n|---|---|\n\n<!-- fpld-pick {\"gw\": 15} -->")
    n = cn.note(coach, 144)
    assert n["who"] == "coach" and n["issue"] == 144 and n["when"] == "Sat 12 Dec 13:01", n
    assert n["text"] == "My pick: I'm backing the call in full. No transfer, Haaland captain.", n["text"]
    assert cn.note(c("someone", coach["body"], kind="User"), 1) is None, "a person's comment is not a staff report"
    assert cn.note(c("fpld-dossier[bot]", "> 📊 **Dossier** · Price Alert\n\nBarnes likely to rise"), 1) is None
    assert cn.note(c("fpld-radar[bot]", "> ⚠️ **Radar** didn't produce an answer (x)."), 1) is None
    assert cn.note(c("github-actions[bot]", "Recorded: Calafiori out, Hill in."), 1) is None
    assert cn.note(c("fpld-radar[bot]", "No header here, but a report."), 1)["who"] == "scout"
    long = cn.summary("First sentence here. " + "word " * 100)
    assert len(long) <= cn.LENGTH + 1 and long.endswith("…"), long

# ---------------------------------------------------------------- deadline check

def test_check():
    import fpld_check as fc
    el = {i: {"id": i, "web_name": f"P{i}", "team": 1 if i < 14 else 2, "status": "a",
              "chance_of_playing_next_round": None, "news": "", "element_type": t}
          for i, t in zip(range(1, 16), [1, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 1, 2, 3, 4])}
    el[20] = {"id": 20, "web_name": "New", "team": 1, "status": "a", "chance_of_playing_next_round": None,
              "news": "", "element_type": 3}
    picks = [{"element": i, "position": i, "is_captain": i == 9, "is_vice_captain": i == 10} for i in range(1, 16)]
    pos = lambda e: el[e]["element_type"]

    # Nothing wrong: only notes, if any.
    items = fc.check(picks, [], el, {1, 2}, {}, {}, False)
    assert not [i for i in items if i["level"] != "note"], items

    # An injured starter, a doubtful captain, a club with no match.
    el[5]["status"], el[5]["news"] = "i", "Knee - out for 3 weeks"
    el[9]["status"], el[9]["chance_of_playing_next_round"] = "d", 50
    items = fc.check(picks, [], el, {1}, {6: 0.3}, {}, False)
    texts = " | ".join(i["text"] for i in items)
    assert items[0]["level"] == "fix", items
    assert "P5" in texts and "Knee" in texts, texts
    assert "Your captain P9 is a doubt, 50%" in texts, texts
    assert "P6" in texts and "30%" in texts, texts            # model's rotation risk
    assert "P14" not in texts and "P15" not in texts           # bench players in a blank week are not flagged
    assert "first substitute" not in texts                     # P13, the first outfield sub, is fine
    el[5]["status"] = el[9]["status"] = "a"; el[9]["chance_of_playing_next_round"] = None

    # A recorded transfer: the new man takes the sold man's slot; selling the captain must be fixed.
    ov = {"gw": 16, "players": [i for i in range(1, 16) if i != 6] + [20]}
    lineup, sold, unmatched = fc.apply_transfers(picks, ov, pos)
    assert [p["element"] for p in lineup if p["position"] == 6] == [20] and not unmatched
    assert [s["element"] for s in sold] == [6]
    ov2 = {"gw": 16, "players": [i for i in range(1, 16) if i != 9] + [20]}
    lineup, sold, unmatched = fc.apply_transfers(picks, ov2, pos)
    assert unmatched == [20]                                   # a MID can't take a FWD's slot
    items = fc.check(lineup, sold, el, {1, 2}, {}, {}, True)
    assert items[0]["level"] == "fix" and "captain P9 has been sold" in items[0]["text"], items

    # Against the call: a different captain and an unrecorded transfer are notes.
    call = {"captain": {"id": 10, "name": "P10"}, "transfers": [{"out": {"name": "P4"}, "in": {"name": "X"}}],
            "current": {"captain": {"id": 10, "name": "P10"}, "xi": [{"id": i} for i in range(1, 11)] + [{"id": 13}]}}
    items = fc.check(picks, [], el, {1, 2}, {}, call, False)
    texts = " | ".join(i["text"] for i in items)
    assert all(i["level"] == "note" for i in items), items
    assert "captains P10" in texts and "/done" in texts and "would start P13" in texts, texts
    md = fc.render(items, 16, None, "test")
    assert "Nothing in your XI" in md


# ---------------------------------------------------------------- live

def test_live():
    import fpld_live as L
    from datetime import datetime, timezone
    posmap = {1: "GK", 2: "DEF", 3: "DEF", 4: "DEF", 5: "MID", 6: "MID", 7: "MID", 8: "MID",
              9: "FWD", 10: "FWD", 11: "FWD", 12: "GK", 13: "DEF", 14: "MID", 15: "FWD"}
    pos = posmap.get
    def picks(cap=9, vice=5, boost=False, triple=False):
        return [{"element": i, "position": i,
                 "multiplier": (3 if triple else 2) if i == cap else 1 if (i <= 11 or boost) else 0,
                 "is_captain": i == cap, "is_vice_captain": i == vice} for i in range(1, 16)]
    pts = lambda i: {9: 10, 5: 4, 13: 6, 14: 3, 15: 7}.get(i, 2)
    played = lambda i: 90
    done = lambda i: "done"
    s = L.score_team(picks(), pts, played, pos, done)
    assert s["points"] == 2 * 8 + 4 + 10 * 2 + 2 and not s["subs"] and s["left"] == 0, s
    # A starter whose club is done and who did not play is replaced in bench order, formation kept.
    mins = lambda i: 0 if i in (2, 9) else 90
    s = L.score_team(picks(), pts, mins, pos, done)
    assert s["subs"] == [(2, 13), (9, 14)], s["subs"]            # DEF for DEF first (3 at the back), then the next sub
    assert s["captain"] == 5 and s["points"] == 2 * 7 + 4 * 2 + 2 + 6 + 3, s
    # Not replaced while his match is still to come, and he counts as left to play.
    state = lambda i: "to_play" if i == 2 else "done"
    s = L.score_team(picks(), pts, lambda i: 0 if i == 2 else 90, pos, state)
    assert not s["subs"] and s["left"] == 1 and s["captain"] == 9
    # A substitute still to play can come on for a starter who is out.
    state = lambda i: "to_play" if i == 13 else "done"
    s = L.score_team(picks(), pts, lambda i: 0 if i in (2, 13) else 90, pos, state)
    assert s["subs"] == [(2, 13)] and s["left"] == 1
    # The spare keeper only ever replaces the keeper.
    s = L.score_team(picks(), pts, lambda i: 0 if i == 1 else 90, pos, done)
    assert s["subs"] == [(1, 12)]
    # Bench Boost: all fifteen count and nobody is replaced. Triple Captain: three times.
    s = L.score_team(picks(boost=True), pts, mins, pos, done)
    assert s["boost"] and not s["subs"] and s["points"] == sum(pts(i) for i in range(1, 16)) + 4, s
    s = L.score_team(picks(triple=True), pts, played, pos, done)
    assert s["points"] == 2 * 9 + 4 + 10 * 3
    # Stages and clubs.
    t = lambda h: datetime(2026, 12, 12, h, tzinfo=timezone.utc)
    fx = [{"team_h": 1, "team_a": 2, "finished_provisional": True, "started": True},
          {"team_h": 3, "team_a": 4, "finished_provisional": False, "started": True},
          {"team_h": 5, "team_a": 1, "finished_provisional": False, "started": False}]
    assert L.stage(fx, t(10), t(11)) == "upcoming" and L.stage(fx, t(12), t(11)) == "in_play"
    assert L.stage(fx[:1], t(12), t(11)) == "finished"
    c = L.club_state(fx)
    assert c == {1: "to_play", 2: "done", 3: "playing", 4: "playing", 5: "to_play"}, c   # club 1 has a second match
    # The whole file: totals before the week are FPL's running total less what it had counted.
    boot = {"events": [{"id": 7, "is_current": True, "deadline_time": "2026-12-12T11:00:00Z"}],
            "teams": [{"id": k, "short_name": f"T{k}"} for k in range(1, 7)],
            "elements": [{"id": i, "web_name": f"P{i}", "team": 2 if i < 15 else 5,
                          "element_type": {"GK": 1, "DEF": 2, "MID": 3, "FWD": 4}[posmap[i]]} for i in range(1, 16)]}
    live = {"elements": [{"id": i, "stats": {"total_points": pts(i), "minutes": 90 if i < 15 else 0}} for i in range(1, 16)]}
    mine = {"picks": picks(), "active_chip": None, "entry_history": {"total_points": 500, "points": 30, "event_transfers_cost": 4}}
    other = {"picks": picks(cap=5, vice=9), "entry_history": {"total_points": 520, "points": 20, "event_transfers_cost": 0}}
    for f in fx: f["event"] = 7
    out = L.build(boot, fx, live, mine, [(11, "Me", mine), (22, "Them", other)], {"team_id": 11}, now=t(12))
    assert out["status"] == "in_play" and out["gw"] == 7
    assert out["team"]["points"] == 42 - 4 and out["team"]["total"] == 474 + 38, out["team"]
    assert [p["pos"] for p in out["team"]["xi"]] == ["GK"] + ["DEF"] * 3 + ["MID"] * 4 + ["FWD"] * 3
    assert out["team"]["xi"][1]["fixture"] == "T1 (A)" and out["team"]["bench"][-1]["state"] == "to_play"
    lg = out["league"]
    assert [r["name"] for r in lg] == ["Them", "Me"] and lg[0]["total"] == 500 + 36 and lg[1]["gap"] == 512 - 536, lg
    assert lg[1]["mine"] and lg[0]["captain"] == "P5"
    assert L.build({"events": [], "teams": [], "elements": []}, [], {}, None, [], {})["status"] == "none"


def main():
    print("Running fpld tests...\n")
    passed, failed = 0, 0
    for name, fn in [("norm", test_norm), ("dial", test_dial),
                     ("score", test_score), ("captain_score", test_captain_score),
                     ("squad_state", test_squad_state), ("xpts", test_xpts),
                     ("call", test_call), ("plan", test_plan), ("call_scoring", test_call_scoring),
                     ("live", test_live),
                     ("check", test_check), ("free_hit", test_free_hit),
                     ("selling_prices", test_selling_prices), ("title_race", test_title_race), ("price_log", test_price_log), ("calendar", test_calendar), ("server", test_server),
                     ("board_report", test_board_report), ("staff_scorecard", test_staff_scorecard),
                     ("odds", test_odds), ("availability", test_availability), ("gate", test_gate), ("news_and_done", test_news_and_done),
                     ("staff_notes", test_staff_notes),
                     ("scout_facts", test_scout_facts)]:
        try:
            fn()
            passed += 1
        except AssertionError as e:
            print(f"  {name}: FAILED — {e}")
            failed += 1
        except Exception as e:
            print(f"  {name}: ERROR — {e}")
            failed += 1

    print(f"\n{passed} passed, {failed} failed.")
    sys.exit(1 if failed else 0)


# ---------------------------------------------------------------- transfer plan and chips

def test_plan():
    from fpld_brief import (plan_transfers, plan_json, chip_plan, chips_json, week_score,
                            render_plan, render_chips, CHIPS)
    sq = _squad()                                         # ids 1..15, forwards are 13, 14, 15
    for p in sq:
        p["team_id"] = p["id"]
    star = _make_player(id=99, name="Star", pos="FWD", club="CX", price=5.0, team_id=99)
    late = _make_player(id=98, name="Late", pos="MID", club="CY", price=5.0, team_id=98)
    spare = [_make_player(id=200 + i, name=f"S{i}", pos=pos, club=f"D{i}", price=4.0, team_id=200 + i)
             for i, pos in enumerate(["GK", "GK", "DEF", "DEF", "DEF", "DEF", "DEF",
                                      "MID", "MID", "MID", "MID", "MID", "FWD", "FWD", "FWD"])]
    model = {"gw": 10, "players": {p["id"]: p for p in sq + [star, late] + spare},
             "doubles": {}, "blanks_by_gw": {}}
    weeks = [10, 11, 12, 13, 14]

    def data(star_by, late_by=None, base=3.0):
        d = {p["id"]: {"by_gw": {str(g): base for g in weeks}} for p in sq}
        d.update({p["id"]: {"by_gw": {str(g): 1.0 for g in weeks}} for p in spare})
        d[99] = {"by_gw": {str(g): x for g, x in zip(weeks, star_by)}}
        d[98] = {"by_gw": {str(g): x for g, x in zip(weeks, late_by or [0] * 5)}}
        return d

    pts, bench, keeper = week_score(sq, {p["id"]: float(p["id"]) for p in sq})
    assert pts == 104 + 15 and bench == 8 + 4 + 3 and keeper == 1, "XI, captain, bench, spare keeper"

    def plan(d, ft, mode="SAFE", bank=0.0):
        return plan_transfers(sq, model, {"free_transfers": ft, "bank": bank}, mode, d, True, 5)
    moved = lambda pl: [(x["gw"], m["in"]["id"], m["hit"]) for x in pl["steps"] for m in x["moves"]]

    assert plan_transfers(sq, model, {}, "SAFE", data([9] * 5), False, 5) is None, "no plan without a validated model"
    assert moved(plan(data([3.02] * 5), 1)) == [], "a gain under every bar is a roll in every week"
    assert moved(plan(data([3.1] * 5), 1)) == [(13, 99, False)], "a small gain waits until four transfers are banked"
    clear = plan(data([6.0] * 5), 1)
    assert moved(clear) == [(10, 99, False)], "a clear gain is taken in the first week"
    assert abs(clear["gain"] - 30.0) < 1e-6 and clear["roll_points"] == 5 * 36.0, "gain is counted against making no move"
    assert [x["ft"] for x in clear["steps"]] == [1, 1, 2, 3, 4], "free transfers roll over after the move"
    assert moved(plan(data([6.0] * 5), 0)) == [(11, 99, False)], "no free transfer in SAFE: wait a week"
    assert moved(plan(data([6.0] * 5), 0, "AGGRESSIVE"))[0] == (10, 99, True), "AGGRESSIVE pays the hit when it clears 6"
    assert moved(plan(data([3.5] * 5), 0, "AGGRESSIVE")) == [(11, 99, False)], "a hit that gains under 6 waits for the free transfer"
    # One free transfer and two targets: the better one first, the other a week later.
    both = moved(plan(data([7.0] * 5, [5.0] * 5), 1))
    assert both == [(10, 99, False), (11, 98, False)], f"two moves in sequence, best first: {both}"
    # A player who is only good later is bought when he becomes good, not before.
    timed = moved(plan(data([0, 0, 9.0, 9.0, 9.0]), 1))
    assert timed == [(12, 99, False)], f"the move is timed to the week it pays: {timed}"
    assert moved(plan(data([6.0] * 5), 1, bank=0.0)) and not moved(
        plan_transfers(sq, {**model, "players": {**model["players"], 99: dict(star, price=9.0)}},
                       {"free_transfers": 1, "bank": 0.0}, "SAFE", data([6.0] * 5), True, 5)), "budget respected"
    assert plan_json(plan(data([6.0] * 5), 1)) == plan_json(plan(data([6.0] * 5), 1)), "same inputs, same plan"
    js = plan_json(clear)
    assert js["plan"]["moves"][0]["gw"] == 10 and js["plan"]["ft_sequence"][0]["used"] == 1 and "summary" in js["plan"]
    text = "\n".join(render_plan(clear, {"transfers": []}))
    assert "Transfer plan, GW10–14" in text and "Star" in text and "differs from the call" in text

    # Chips. A set that ends inside the visible weeks: each chip gets its best week, one a week.
    d = data([3.0] * 5)
    d[15]["by_gw"]["12"] = 11.0                             # one forward has a big gameweek 12
    late_model = {**model, "gw": 16}
    d16 = {k: {"by_gw": {str(int(g) + 6): x for g, x in v["by_gw"].items()}} for k, v in d.items()}
    st = {"free_transfers": 1, "bank": 0.0, "chips": list(CHIPS)}
    cp = chip_plan(sq, late_model, st, "SAFE", d16, True, 5)
    by = {r["chip"]: r for r in cp["rows"]}
    assert cp["weeks"] == [16, 17, 18, 19] and cp["last"] == 19 and cp["new_set"] == 20, "first set stops at GW19"
    assert by["Triple Captain"]["play"] == 18 and by["Triple Captain"]["gains"][18] == 11.0, "triple captain on the big week"
    assert by["Bench Boost"]["gains"][16] == 12.0, "bench boost is the bench's xPts, keeper included"
    plays = [r["play"] for r in cp["rows"] if r["play"]]
    assert len(plays) == len(set(plays)) == 4, f"one chip a gameweek: {plays}"
    assert sum(r["play_now"] for r in cp["rows"]) == 1
    assert "Chip planner" in "\n".join(render_chips(cp)) and chips_json(cp)["expires_after"] == 19
    # A set with gameweeks still out of view is held; a double in view is pointed out, not played.
    d20 = {k: {"by_gw": {str(int(g) + 10): x for g, x in v["by_gw"].items()}} for k, v in d.items()}
    held = chip_plan(sq, {**model, "gw": 20, "doubles": {22: ["C15"]}}, st, "SAFE", d20, True, 5)
    hb = {r["chip"]: r for r in held["rows"]}
    assert all(r["play"] is None for r in held["rows"]), "nothing is played while later gameweeks are unseen"
    assert hb["Triple Captain"]["consider"] == 22 and hb["Wildcard"]["consider"] is None and held["new_set"] is None
    assert chip_plan(sq, late_model, {**st, "chips": []}, "SAFE", d16, True, 5) is None, "no chips, no planner"

    # The replay's made-up squads are legal and affordable, and its policies run.
    import fpld_replay as R
    rnd = __import__("random").Random(3)
    players, n = {}, 0
    for club in range(10):
        for pos, k in (("GK", 2), ("DEF", 5), ("MID", 5), ("FWD", 3)):
            for _ in range(k):
                n += 1
                players[n] = {"id": n, "name": f"P{n}", "pos": pos, "club": f"C{club}",
                              "price": round(rnd.uniform(4.5, 7.5), 1), "status": "a"}
    picked = {i: rnd.randint(1, 10 ** 6) for i in players}
    starts = R.made_up_squads(players, picked, 5, "s")
    assert len(starts) == 5 and len({tuple(sorted(ids)) for ids, _ in starts}) > 1, "several different squads"
    for ids, bank in starts:
        chosen = [players[i] for i in ids]
        shape = {pos: sum(p["pos"] == pos for p in chosen) for pos in ("GK", "DEF", "MID", "FWD")}
        clubs = max(sum(p["club"] == c for p in chosen) for c in {p["club"] for p in chosen})
        assert shape == {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3} and clubs <= 3 and bank >= 0, "legal and within £100m"
        assert abs(sum(p["price"] for p in chosen) + bank - 100.0) < 1e-6
    pred = {g: {h: {i: p["price"] / 2 for i, p in players.items()} for h in range(g, 8)} for g in (6, 7)}
    actual = {g: {i: 2.0 for i in players} for g in (6, 7)}
    runs = {p: R.play(lambda g: players, pred, actual, starts[:2], 6, 7, p, "BALANCED") for p in ("never", "call", "plan")}
    assert all(t == 48.0 and m == 0 for t, m, _ in runs["never"]), "11 players and a captain, twice"
    assert all(len(r) == 2 for r in runs.values())
    print("  plan: OK")


# ---------------------------------------------------------------- scoring the call

def test_call_scoring():
    from fpld_brief import call_team, grade_decision, model_check_lines
    sq = _squad()                                      # GK 1-2, DEF 3-7, MID 8-12, FWD 13-15
    pos = lambda i: next(p["pos"] for p in sq if p["id"] == i)
    slim = lambda i: {"id": i, "name": f"P{i}"}
    xi, bench = [1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15], [6, 12, 7, 2]
    dec = {"xi": [slim(i) for i in xi], "bench": [slim(i) for i in bench], "captain": slim(15),
           "vice": slim(14), "transfers": [], "squad": list(range(1, 16))}
    pts = lambda i: i                                  # each player scores his id
    played = lambda out=(): (lambda i: 0 if i in out else 90)

    full = call_team(dec, pts, played(), pos)
    assert full["pts"] == sum(xi) + 15 and not full["subs"], "eleven and the captain again"
    sub = call_team(dec, pts, played({13}), pos)
    assert sub["subs"] == [(13, 6)] and sub["pts"] == sum(xi) - 13 + 6 + 15, "first substitute who played comes on"
    keeper = call_team(dec, pts, played({1}), pos)
    assert keeper["subs"] == [(1, 2)], "only the spare keeper replaces the keeper"
    shape = call_team(dec, pts, played({3}), pos)     # 3 defenders start; one out needs a defender in
    assert shape["subs"] == [(3, 6)], "formation stays legal"
    short = call_team(dec, pts, played({3, 6, 7}), pos)
    assert short["subs"] == [] and short["pts"] == sum(xi) + 15, "no legal substitute: nobody comes on"
    armband = call_team(dec, pts, played({15}), pos)
    assert armband["captain"] == 14 and armband["pts"] == sum(xi) - 15 + 6 + 14, "vice takes the armband"
    hit = call_team({**dec, "transfers": [{"in": slim(15), "out": slim(99), "hit": True}]}, pts, played(), pos)
    assert hit["pts"] == full["pts"] - 4, "a hit costs four"
    assert call_team({"xi": []}, pts, played(), pos) is None

    picks = [{"element": i, "multiplier": 1, "is_captain": i == 15} for i in range(1, 16)]
    g = grade_decision(dec, picks, {"points": 100, "event_transfers_cost": 4}, pts, played(), pos, None)
    assert g["team"] == {"brief_pts": full["pts"], "your_pts": 96, "subs": 0, "chip": None, "same_start": True}
    other = grade_decision({**dec, "squad": list(range(2, 17))}, picks, {"points": 100}, pts, played(), pos, "bboost")
    assert other["team"]["same_start"] is False and other["team"]["chip"] == "bboost"
    assert "team" not in grade_decision(dec, picks, {"points": 100}, pts), "no minutes, no whole-week figure"
    # Before FPL has made its own substitutions its figure for you lacks them; your picks are
    # then scored the way the call is, so the same team gives the same score.
    order = [p["id"] for p in dec["xi"]] + [p["id"] for p in dec["bench"]]
    placed = [{"element": i, "position": n, "multiplier": 0 if n > 11 else 2 if i == 15 else 1,
               "is_captain": i == 15, "is_vice_captain": i == 14} for n, i in enumerate(order, 1)]
    early = grade_decision(dec, placed, {"points": sum(xi) + 15 - 13, "event_transfers_cost": 0}, pts, played({13}), pos, None)
    assert early["team"]["your_pts"] == early["team"]["brief_pts"] == sub["pts"], early["team"]
    chip = grade_decision(dec, placed, {"points": 100, "event_transfers_cost": 0}, pts, played({13}), pos, "3xc")
    assert chip["team"]["your_pts"] == 100, "a chip week keeps FPL's own figure"

    cal = {"validation": {"gws": [3, 4, 5], "calibration": {
        "hour": [{"lo": 0.0, "n": 50, "said": 0.02, "did": 0.03}, {"lo": 0.7, "n": 40, "said": 0.8, "did": 0.7}],
        "points": [{"lo": 2.0, "n": 30, "said": 2.5, "did": 2.7}, {"lo": 5.0, "n": 5, "said": 5.3, "did": 5.1}]}}}
    text = "\n".join(model_check_lines(cal))
    assert "| 70–100% | 80% | 70% | 40 |" in text and "| 5+ | 5.3 | 5.1 | 5 |" in text and "GW3–5" in text
    assert "10 percentage points" in text and model_check_lines({}) == []

    from fpld_xpts import _tally, _count, _rates
    bins = _tally((0.0, 0.5))
    for said, did in ((0.2, 0), (0.4, 1), (0.9, 1)):
        _count(bins, said, did)
    assert _rates(bins) == [{"lo": 0.0, "n": 2, "said": 0.3, "did": 0.5}, {"lo": 0.5, "n": 1, "said": 0.9, "did": 1.0}]
    print("  call_scoring: OK")


# ---------------------------------------------------------------- odds

def test_odds():
    import math
    from datetime import datetime, timedelta, timezone
    import fpld_odds as O
    import fpld_brief as B

    # Fair odds built from known goals come back as those goals.
    for hg, ag in ((1.9, 0.9), (1.0, 1.7), (1.4, 1.4)):
        h, a, o = O.outcome_probs(hg, ag)
        got = O.implied_goals(1 / h, 1 / (1 - h - a), 1 / a, 1 / o, 1 / (1 - o))
        assert abs(got[0] - hg) < 0.02 and abs(got[1] - ag) < 0.02, f"implied goals {got} for {hg}, {ag}"
    # A margin on every price does not move the answer much.
    h, a, o = O.outcome_probs(1.9, 0.9)
    got = O.implied_goals(0.95 / h, 0.95 / (1 - h - a), 0.95 / a, 0.95 / o, 0.95 / (1 - o))
    assert abs(got[0] - 1.9) < 0.05 and abs(got[1] - 0.9) < 0.05, "margin removed"

    boot = {"teams": [{"id": 1, "name": "Arsenal", "short_name": "ARS"},
                      {"id": 2, "name": "Man Utd", "short_name": "MUN"},
                      {"id": 3, "name": "Nott'm Forest", "short_name": "NFO"},
                      {"id": 4, "name": "Spurs", "short_name": "TOT"}],
            "elements": [
                {"id": 10, "team": 1, "web_name": "Saka", "first_name": "Bukayo", "second_name": "Saka",
                 "penalties_order": 1, "corners_and_indirect_freekicks_order": 2},
                {"id": 11, "team": 1, "web_name": "Gabriel", "first_name": "Gabriel",
                 "second_name": "dos Santos Magalhães"},
                {"id": 12, "team": 2, "web_name": "B.Fernandes", "first_name": "Bruno",
                 "second_name": "Borges Fernandes", "penalties_order": 1},
                {"id": 13, "team": 2, "web_name": "Mount", "first_name": "Mason", "second_name": "Mount"}]}
    look = O.club_lookup(boot)
    for theirs, short in (("Man United", "MUN"), ("Manchester United", "MUN"), ("Tottenham", "TOT"),
                          ("Tottenham Hotspur", "TOT"), ("Nott'm Forest", "NFO"),
                          ("Nottingham Forest", "NFO"), ("Arsenal", "ARS")):
        assert O.club_of(theirs, look) == short, f"club {theirs}"
    assert O.club_of("Real Madrid", look) is None, "unknown club"

    csv_text = ("Div,Date,HomeTeam,AwayTeam,AvgH,AvgD,AvgA,Avg>2.5,Avg<2.5\n"
                "E0,13/12/2026,Arsenal,Man United,1.57,3.9,6,1.8,2.0\n"
                "B1,13/12/2026,Genk,Leuven,1.6,4.1,5,1.6,2.3\n"
                "E0,13/12/2026,Tottenham,Nott'm Forest,,,,,\n")
    matches, unknown = O.parse_match_odds(csv_text, look)
    assert list(matches) == ["ARS-MUN"] and not unknown, "one priced Premier League match"
    m = matches["ARS-MUN"]
    assert m["home_goals"] > m["away_goals"], "favourite expected to score more"
    assert abs(m["home_cs"] - math.exp(-m["away_goals"])) < 0.01, "clean sheet from the other side's goals"
    stale, _ = O.parse_match_odds(csv_text, look, wanted={("MUN", "ARS")})
    assert stale == {}, "a match FPL doesn't list for the gameweek is dropped"

    cands = boot["elements"]
    assert O.match_player("Bukayo Saka", cands) == 10
    assert O.match_player("Bruno Fernandes", cands) == 12, "middle names ignored"
    assert O.match_player("Gabriel Magalhaes", cands) == 11, "accents ignored"
    assert O.match_player("Someone Else", cands) is None
    longer = cands + [{"id": 14, "team": 2, "web_name": "Baleba", "first_name": "Carlos", "second_name": "Baleba"},
                      {"id": 15, "team": 2, "web_name": "Fatawu", "first_name": "Issahaku", "second_name": "Abdul Fatawu"}]
    assert O.match_player("Carlos Baleba Noom Quomah", longer) == 14, "bookmaker uses the longer legal name"
    assert O.match_player("Abdul Fatawu Issahaku", longer) == 15, "same words in another order"
    assert O.match_player("M. Mount", cands) == 13, "initial and surname"
    payload = {"bookmakers": [
        {"key": "a", "markets": [{"key": O.SCORER_MARKET, "outcomes": [
            {"name": "Yes", "description": "Bukayo Saka", "price": 2.5},
            {"name": "Yes", "description": "Mason Mount", "price": 5.0},
            {"name": "No", "description": "Bukayo Saka", "price": 1.5},
            {"name": "Yes", "description": "Nobody Known", "price": 9.0}]}]},
        {"key": "b", "markets": [{"key": O.SCORER_MARKET, "outcomes": [
            {"name": "Bukayo Saka", "price": 2.0}]},
            {"key": "h2h", "outcomes": [{"name": "Arsenal", "price": 1.5}]}]}]}
    found, unmatched = O.parse_scorers(payload, cands)
    assert abs(found[10]["p"] - 0.45) < 0.001 and found[10]["books"] == 2, f"median of two books {found[10]}"
    assert found[13]["p"] == 0.2 and unmatched == {"Nobody Known"}, "one book, one unmatched name"

    assert O.set_pieces(boot) == {10: {"pen": 1, "corner": 2}, 12: {"pen": 1}}, "set-piece duty"

    # Credits: only near a deadline, and not every day.
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    ago = lambda h: {"scorers_pulled": (now - timedelta(hours=h)).isoformat()}
    assert not O.scorers_due({}, now + timedelta(days=6), now), "too far from the deadline"
    assert not O.scorers_due({}, now - timedelta(hours=1), now), "deadline passed"
    assert O.scorers_due({}, now + timedelta(days=3), now), "first pull inside the window"
    assert not O.scorers_due(ago(20), now + timedelta(days=3), now), "pulled yesterday"
    assert O.scorers_due(ago(50), now + timedelta(days=1.5), now), "two days old"
    assert O.scorers_due(ago(20), now + timedelta(hours=20), now), "deadline day refresh"
    assert not O.scorers_due(ago(5), now + timedelta(hours=20), now), "already fresh on deadline day"

    # The brief's section.
    def pl(i, name, pos, club, opp, home, duty=None):
        return {"id": i, "name": name, "pos": pos, "club": club, "price": 5.0, "duty": duty or {},
                "run": [{"gw": 16, "opp": opp, "home": home, "fdr": 3}]}
    saka, mount = pl(10, "Saka", "MID", "ARS", "MUN", True, {"pens": 1}), pl(13, "Mount", "MID", "MUN", "ARS", False)
    model = {"gw": 16, "players": {10: saka, 13: mount}}
    odds = {"matches": matches, "scorers": {"10": {"p": 0.45, "books": 2}}}
    v = B.outside_view(saka, 16, odds)
    assert v["goals"] == m["home_goals"] and v["cs"] == m["home_cs"] and v["score"] == 0.45, "home side view"
    v = B.outside_view(mount, 16, odds)
    assert v["goals"] == m["away_goals"] and v["cs"] == m["away_cs"] and v["score"] is None, "away side view"
    text = "\n".join(B.render_outside(model, [saka, mount], odds))
    assert "ARS v MUN" in text and "pens 1" in text and "Saka 45% (yours)" in text, "section content"
    assert B.render_outside(model, [mount], {}) == [], "nothing known, no section"
    assert "ODDS_API_KEY" in "\n".join(B.render_outside(model, [saka], {"matches": matches})), "says why no scorers"
    j = B.outside_json(model, [saka], odds)
    assert j["squad"][0]["set_pieces"] == {"pens": 1} and j["top_scorers"][0]["name"] == "Saka", "json"
    print("  odds: OK")



# ---------------------------------------------------------------- availability

def test_availability():
    import sqlite3, tempfile
    from pathlib import Path
    import fpld_brief as B

    home, old = Path(tempfile.mkdtemp()), B.HOME
    B.HOME = home
    try:
        conn = sqlite3.connect(home / "xpts.db")
        conn.execute("CREATE TABLE player_gw_detail (element INTEGER, gw INTEGER, season TEXT, minutes INTEGER, "
                     "fixture INTEGER NOT NULL DEFAULT 0)")
        rows = [(1, g, "2026/2027", 90) for g in range(1, 9)]
        rows += [(2, g, "2026/2027", m) for g, m in zip(range(1, 9), (29, 90, 78, 45, 12, 90, 90, 24))]
        rows += [(1, 1, "2025/2026", 5)]
        # Gameweek 9 has been fetched but not played: its zeros are not missed matches.
        rows += [(1, 9, "2026/2027", 0), (2, 9, "2026/2027", 0)]
        conn.executemany("INSERT INTO player_gw_detail (element, gw, season, minutes) VALUES (?,?,?,?)", rows)
        conn.commit(); conn.close()

        assert B.recent_minutes([1, 2])[2] == [78, 45, 12, 90, 90, 24], "last six, oldest first, this season"
        assert B.recent_minutes([]) == {}, "no ids"

        def pl(i, name, status="a", news="", chance=None, owned=1.0):
            return {"id": i, "name": name, "club": "MCI", "pos": "DEF", "status": status, "news": news,
                    "news_added": "2026-12-10T09:00:00Z" if news else None, "chance": chance, "owned": owned}
        nailed, rotated = pl(1, "Nailed"), pl(2, "Rotated")
        hurt = pl(3, "Hurt", "i", "Thigh injury", 0, owned=30.0)
        doubt = pl(4, "Doubt", "d", "Knock", 75, owned=5.0)
        fine = pl(5, "Fine")
        model = {"players": {p["id"]: p for p in (nailed, rotated, hurt, doubt, fine)}}
        av = B.availability(model, [nailed, rotated], {2: {"p_play": 0.86}}, extra_ids=[5, 1])
        r = av["squad"][1]
        assert (r["starts"], r["matches"], r["p_play"], r["status"]) == (3, 6, 0.86, "Available"), f"rotated row {r}"
        assert [x["name"] for x in av["others"]] == ["Fine"], "extra players, squad not repeated"
        assert [x["name"] for x in av["flagged"]] == ["Hurt", "Doubt"], "flagged elsewhere, most-owned first"
        assert av["flagged"][0]["news_date"] == "10 Dec", "news date"

        text = "\n".join(B.render_availability(av))
        assert "| Rotated (MCI) | No flag | 78 45 12 90 90 24 | 3 of 6 | 86% |" in text, "minutes row"
        keeper = dict(pl(6, "Backup"), pos="GK")
        model["players"][6] = keeper
        conn = sqlite3.connect(home / "xpts.db")
        conn.executemany("INSERT INTO player_gw_detail (element, gw, season, minutes) VALUES (?,?,?,?)", [(6, g, "2026/2027", 0) for g in range(1, 9)])
        conn.commit(); conn.close()
        with_keeper = "\n".join(B.render_availability(B.availability(model, [nailed, rotated, keeper], {})))
        assert "Backup (" not in with_keeper.split("Minutes risk")[1].split("\n")[0], "backup keeper not named"
        assert "Minutes risk in your squad:** Rotated (3 starts in 6)" in text and "Nailed (" not in text.split("Minutes risk")[1].split("\n")[0], "risk line"
        assert "Hurt (MCI): Injured, 0% chance. Thigh injury (10 Dec)" in text, "flagged line"
        assert B.render_availability(None) == [] and B.render_availability({"squad": []}) == [], "nothing to show"
    finally:
        B.HOME = old
    print("  availability: OK")



# ---------------------------------------------------------------- gate

def test_gate():
    import importlib.util
    from datetime import datetime, timezone
    spec = importlib.util.spec_from_file_location("gate", ".github/scripts/gate.py")
    gate = importlib.util.module_from_spec(spec); spec.loader.exec_module(gate)
    at = lambda d, h, m=17: datetime(2026, 12, d, h, m, tzinfo=timezone.utc)
    hourly, alert = "17 * * * *", "0 21 * * *"
    brief = {"deadline": "2026-12-12T13:30:00Z", "written": "2026-12-11T06:20:00Z"}

    assert gate.decide("workflow_dispatch", "", at(12, 3), brief, True)[0], "by hand always runs"
    assert not gate.decide("schedule", "", at(12, 9), brief, True)[0], "a gated manual start arrives as a schedule with no cron"
    assert gate.decide("schedule", "", at(12, 11), brief, True)[0], "and gets the deadline run"
    assert not gate.decide("schedule", alert, at(11, 21, 0), brief, False)[0], "price alert never writes a brief"
    assert not gate.decide("schedule", hourly, at(11, 3), brief, False)[0], "too early in the day"
    assert gate.decide("schedule", hourly, at(11, 6), brief, False)[0], "first brief of the day"
    assert not gate.decide("schedule", hourly, at(11, 9), brief, True)[0], "one brief a day"
    assert gate.decide("schedule", hourly, at(12, 11), brief, True)[0], "deadline run, 2.2h out"
    assert not gate.decide("schedule", hourly, at(12, 9), brief, True)[0], "4.2h out is too early"
    assert not gate.decide("schedule", hourly, at(12, 13), brief, True)[0], "13 minutes out is too late"
    done = dict(brief, written="2026-12-12T10:40:00Z")
    assert not gate.decide("schedule", hourly, at(12, 11), done, True)[0], "one deadline run"
    assert gate.decide("schedule", hourly, at(12, 11), {"deadline": brief["deadline"]}, True)[0], "no timestamp, run"
    assert not gate.decide("schedule", hourly, at(12, 16), brief, True)[0], "deadline passed"
    assert gate.decide("schedule", hourly, at(12, 6), {}, False)[0], "no brief.json yet"
    print("  gate: OK")



# ---------------------------------------------------------------- news feeds, /done

def test_news_and_done():
    import importlib.util
    from datetime import datetime, timezone

    def load(name):
        spec = importlib.util.spec_from_file_location(name, f".github/scripts/{name}.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        return mod
    news, done = load("fetch_news"), load("record_done")

    rss = """<rss><channel>
      <item><title>Haaland doubt for Chelsea</title><description>&lt;p&gt;Erling Haaland missed training.&lt;/p&gt;</description>
        <link>https://example.org/a</link><pubDate>Fri, 11 Dec 2026 12:00:00 GMT</pubDate></item>
      <item><title>Fulham lose King for several weeks</title><description>Ankle injury.</description>
        <link>https://example.org/b</link><pubDate>Fri, 11 Dec 2026 09:00:00 GMT</pubDate></item>
      <item><title>Haaland doubt for Chelsea</title><description>repeat</description>
        <link>https://example.org/c</link><pubDate>Fri, 11 Dec 2026 13:00:00 GMT</pubDate></item>
      <item><title>Haaland injury from last season</title><description>old</description>
        <link>https://example.org/d</link><pubDate>Sat, 13 Dec 2025 12:00:00 GMT</pubDate></item>
      <item><title>Club unveils new kit</title><description>Shirts.</description>
        <link>https://example.org/e</link><pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate></item>
      <item><title>Undated injury story</title><description>no date</description><link>https://example.org/f</link></item>
    </channel></rss>"""
    items = news.parse_feed(rss, "BBC Sport, Premier League")
    assert len(items) == 6 and items[0]["text"] == "Erling Haaland missed training.", "parsed, tags stripped"
    brief = {"squad": [{"name": "Haaland"}, {"name": "B.Fernandes"}, {"name": "Saka"}],
             "recommendation": {"transfers": [{"in": {"name": "Bogle"}, "out": {"name": "Gvardiol"}}]}}
    names = news.names_to_watch(brief)
    assert names == {"haaland", "fernandes", "bogle", "gvardiol", "saka"}, f"names {names}"
    now = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
    kept = news.select(items, names, now)
    assert [i["link"][-1] for i in kept] == ["a", "b"], "player first, then team news; no repeat, old, undated or kit"
    assert kept[0]["players"] == ["haaland"]
    other = news.select(news.parse_feed(rss, "BBC Sport, football"), names, now)
    assert [i["link"][-1] for i in other] == ["a"], "a general feed keeps only items naming your players"
    atom = """<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>Gvardiol benched again?</title><updated>2026-12-12T09:30:00+00:00</updated>
        <content type="html">&lt;div&gt;Pep hinted at rotation.&lt;/div&gt;</content>
        <link href="https://example.org/r1"/></entry>
      <entry><title>Rate my team</title><updated>2026-12-12T09:00:00+00:00</updated>
        <content type="html">thoughts?</content><link href="https://example.org/r2"/></entry>
    </feed>"""
    posts = news.parse_feed(atom, "Reddit r/FantasyPL (fan posts)")
    assert len(posts) == 2 and posts[0]["text"] == "Pep hinted at rotation." and posts[0]["link"].endswith("r1"), "atom"
    assert [i["link"][-2:] for i in news.select(posts, names, now)] == ["r1"], "fan post naming your player kept"
    text = news.render(kept, ["The Guardian (URLError)"], now)
    assert "Fri 11 Dec 12:00" in text and "[haaland]" in text and "could not be read" in text, "rendered with dates"

    assert done.parse("/done") == ([], None, None)
    assert done.parse("/done Calafiori>Hill") == (["Calafiori>Hill"], None, None)
    assert done.parse("/done Dasilva > Bogle, N.Jackson→Calvert-Lewin ft=0 bank=£0.3m") == (
        ["Dasilva>Bogle", "N.Jackson>Calvert-Lewin"], 0, 0.3), "two swaps, arrows, numbers"
    assert done.parse("/done ft=1 bank=0.4") == ([], 1, 0.4), "numbers only"
    print("  news_and_done: OK")



if __name__ == "__main__":
    main()
