#!/usr/bin/env python3
"""
fpld_xpts.py — expected points model for FPL.

Pulls per-gameweek data from the FPL API and predicts expected points as

    xPts = P(plays 60+) x E[points | 60+] + P(cameo) x E[points | cameo]

The two chances are linear models of recent starts, minutes and absences.
E[points | 60+] is a ridge regression pooled across positions; a cameo is
worth its position's average. Every feature is
computed only from gameweeks before the one being predicted, and the model
is scored walk-forward against a naive baseline before anything trusts it.
Pure Python, stdlib only.

    python3 fpld_xpts.py --pull          # fetch per-gameweek data (~5 min)
    python3 fpld_xpts.py --train         # fit and validate
    python3 fpld_xpts.py --predict       # predict next GW for all players
    python3 fpld_xpts.py --predict --league  # add league-differential xPts
    python3 fpld_xpts.py --backtest      # score the model over past seasons (~15 s)

Designed to be called by fpld_brief.py and fpld_league.py, or standalone.
"""

import argparse
import csv
import io
import json
import math
import os
import sqlite3
import ssl
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean

API = "https://fantasy.premierleague.com/api"
HOME = Path(os.environ.get("FPLD_HOME", Path.home() / ".fpld"))
DB = HOME / "xpts.db"
MODEL = HOME / "xpts_model.json"
UA = "Mozilla/5.0 fpld (personal use)"
PAUSE = 0.4
MODEL_VERSION = 6

# Past seasons, one row per player per fixture, from Vaastav Anand's public
# FPL dataset (MIT licence). They are downloaded when the model is trained
# and kept in HISTORY; nothing from them is committed here.
HISTORY_URL = "https://raw.githubusercontent.com/vaastav/Fantasy-Premier-League/master/data"
HISTORY_SEASONS = ("2023-24", "2024-25", "2025-26")
PRIOR_SEASON = "2022-23"      # only read for what its players did the year before 2023-24
HISTORY = HOME / "history"

POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS player_history (
  element INTEGER, season TEXT, minutes INTEGER, points INTEGER,
  goals INTEGER, assists INTEGER, clean_sheets INTEGER, bonus INTEGER,
  starts INTEGER, games INTEGER,
  PRIMARY KEY (element, season));
CREATE TABLE IF NOT EXISTS player_gw_detail (
  element INTEGER, gw INTEGER, season TEXT,
  minutes INTEGER, points INTEGER,
  goals INTEGER, assists INTEGER, clean_sheets INTEGER, bonus INTEGER,
  saves INTEGER, goals_conceded INTEGER,
  influence REAL, creativity REAL, threat REAL, ict REAL,
  expected_goals REAL, expected_assists REAL, expected_goal_involvements REAL,
  expected_goals_conceded REAL,
  was_home INTEGER, opponent INTEGER, difficulty INTEGER,
  fixture INTEGER NOT NULL DEFAULT 0, starts INTEGER, value REAL,
  PRIMARY KEY (element, season, gw, fixture));
CREATE TABLE IF NOT EXISTS player_meta (
  element INTEGER PRIMARY KEY, name TEXT, pos TEXT, club TEXT,
  price REAL, form REAL, ppg REAL, minutes INTEGER, status TEXT,
  xgi90 REAL, selected REAL,
  last_pulled TEXT);
CREATE TABLE IF NOT EXISTS player_code (element INTEGER PRIMARY KEY, code INTEGER);
CREATE INDEX IF NOT EXISTS ix_pgd_season ON player_gw_detail(season);
CREATE INDEX IF NOT EXISTS ix_pgd_element ON player_gw_detail(element);
"""

GW_COLS = ("element, gw, season, minutes, points, goals, assists, clean_sheets, bonus, "
           "saves, goals_conceded, influence, creativity, threat, ict, expected_goals, "
           "expected_assists, expected_goal_involvements, expected_goals_conceded, "
           "was_home, opponent, difficulty")


def init_db(conn):
    """Create tables, migrating the per-gameweek table if it predates the
    fixture column. The old key was (element, gw, season), so the second
    match of a double gameweek overwrote the first."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(player_gw_detail)")]
    if cols and "fixture" not in cols:
        conn.executescript("""
            DROP INDEX IF EXISTS ix_pgd_season;
            DROP INDEX IF EXISTS ix_pgd_element;
            ALTER TABLE player_gw_detail RENAME TO player_gw_detail_v1;""")
        conn.executescript(SCHEMA)
        conn.execute(f"INSERT INTO player_gw_detail ({GW_COLS}) "
                     f"SELECT {GW_COLS} FROM player_gw_detail_v1")
        conn.execute("DROP TABLE player_gw_detail_v1")
        conn.commit()
    else:
        conn.executescript(SCHEMA)


# ---------------------------------------------------------------- fetch

def get(path, optional=False):
    url = f"{API}/{path}"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30, context=ssl.create_default_context()) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (403, 404) and optional:
                return None
            if e.code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            raise SystemExit(f"FPL API {e.code} on {url}")
        except Exception:
            if attempt == 2:
                if optional:
                    return None
                raise SystemExit(f"Couldn't reach {url}")
            time.sleep(2)
    return None


def num(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


# ---------------------------------------------------------------- data pull

def pull(conn, boot, full=False, verbose=True):
    """Fetch element-summary for each player. Full pull on first run,
    incremental (only players not pulled today) on subsequent runs."""
    elements = boot["elements"]
    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    today = datetime.now().strftime("%Y-%m-%d")

    # Determine current season tag
    events = boot.get("events", [])
    first_event = events[0] if events else {}
    season_start = first_event.get("deadline_time", "")[:4] or str(datetime.now().year)
    season = f"{season_start}/{int(season_start) + 1}"

    # Update player metadata (preserve last_pulled date)
    for e in elements:
        conn.execute("""INSERT INTO player_meta
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(element) DO UPDATE SET
              name=excluded.name, pos=excluded.pos, club=excluded.club,
              price=excluded.price, form=excluded.form, ppg=excluded.ppg,
              minutes=excluded.minutes, status=excluded.status,
              xgi90=excluded.xgi90, selected=excluded.selected""",
            (e["id"], e.get("web_name", "?"), POS.get(e.get("element_type"), "?"),
             teams.get(e["team"], "?"), num(e.get("now_cost")) / 10,
             num(e.get("form")), num(e.get("points_per_game")),
             int(num(e.get("minutes"))), e.get("status", "a"),
             num(e.get("expected_goal_involvements_per_90")),
             num(e.get("selected_by_percent")), None))
    conn.commit()

    # Determine which players need fetching
    if full:
        todo = [e["id"] for e in elements]
    else:
        already = {r[0] for r in conn.execute(
            "SELECT element FROM player_meta WHERE last_pulled = ?", (today,))}
        todo = [e["id"] for e in elements if e["id"] not in already]

    if not todo:
        if verbose:
            print("All players already pulled today.")
        return

    if verbose:
        print(f"Fetching element-summary for {len(todo)} players "
              f"(~{len(todo) * PAUSE / 60:.0f} min)…")

    for i, eid in enumerate(todo, 1):
        d = get(f"element-summary/{eid}/", optional=True)
        time.sleep(PAUSE)
        if not d:
            continue

        # Past seasons
        for s in d.get("history_past", []):
            conn.execute("""INSERT OR REPLACE INTO player_history
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (eid, s.get("season_name", "?"),
                 int(num(s.get("minutes"))), int(num(s.get("total_points"))),
                 int(num(s.get("goals_scored"))), int(num(s.get("assists"))),
                 int(num(s.get("clean_sheets"))), int(num(s.get("bonus"))),
                 int(num(s.get("starts"))),
                 int(num(s.get("starts")) + num(s.get("sub_appearances", 0)))))

        # Current season, one row per fixture played. The API returns the
        # whole season each time, so replace this player's rows outright.
        if d.get("history"):
            conn.execute("DELETE FROM player_gw_detail WHERE element = ? AND season = ?",
                         (eid, season))
        for h in d.get("history", []):
            conn.execute(f"""INSERT OR REPLACE INTO player_gw_detail
                ({GW_COLS}, fixture, starts, value)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (eid, h.get("round", 0), season,
                 int(num(h.get("minutes"))), int(num(h.get("total_points"))),
                 int(num(h.get("goals_scored"))), int(num(h.get("assists"))),
                 int(num(h.get("clean_sheets"))), int(num(h.get("bonus"))),
                 int(num(h.get("saves"))), int(num(h.get("goals_conceded"))),
                 num(h.get("influence")), num(h.get("creativity")),
                 num(h.get("threat")), num(h.get("ict_index")),
                 num(h.get("expected_goals")), num(h.get("expected_assists")),
                 num(h.get("expected_goal_involvements")),
                 num(h.get("expected_goals_conceded")),
                 1 if h.get("was_home") else 0,
                 h.get("opponent_team", 0), h.get("difficulty", 3),
                 int(num(h.get("fixture"))), int(num(h.get("starts"))),
                 num(h.get("value")) / 10 if h.get("value") is not None else None))

        conn.execute("UPDATE player_meta SET last_pulled = ? WHERE element = ?",
                     (today, eid))

        if verbose and i % 50 == 0:
            print(f"  {i}/{len(todo)} ({100 * i / len(todo):.0f}%)")

        if i % 100 == 0:
            conn.commit()

    conn.commit()
    if verbose:
        total = conn.execute("SELECT COUNT(*) FROM player_gw_detail").fetchone()[0]
        seasons = conn.execute("SELECT COUNT(DISTINCT season) FROM player_gw_detail").fetchone()[0]
        print(f"Done. {total} player-gameweek records across {seasons} season(s).")


# A match that has kicked off and finished has someone on 90 minutes. Rows
# for a match still to come hold zeros, which would read as every player in
# it having missed a game, so they are left out wherever minutes are read.
PLAYED = ("(gw, fixture) IN (SELECT gw, fixture FROM player_gw_detail "
          "WHERE season = (SELECT MAX(season) FROM player_gw_detail) "
          "GROUP BY gw, fixture HAVING MAX(minutes) >= 90)")


def is_stale(conn, boot):
    """True when a gameweek has finished that the database hasn't got in
    full, or when its rows predate the starts column the model now reads."""
    done = [e["id"] for e in boot.get("events", []) if e.get("finished")]
    have, no_starts = conn.execute(
        "SELECT MAX(gw), SUM(starts IS NULL) FROM player_gw_detail WHERE season = "
        "(SELECT MAX(season) FROM player_gw_detail)").fetchone()
    if not done:
        return False
    # A pull made in the middle of a gameweek leaves its later matches empty.
    unplayed = conn.execute(
        "SELECT COUNT(*) FROM player_gw_detail WHERE season = (SELECT MAX(season) FROM player_gw_detail) "
        f"AND gw <= ? AND NOT {PLAYED}", (max(done),)).fetchone()[0]
    return have is None or max(done) > have or bool(no_starts) or bool(unplayed)


# ---------------------------------------------------------------- data as of a gameweek

def load_rows(conn):
    """Every player-fixture row of the latest season, oldest first, for
    matches that have been played (see PLAYED)."""
    cur = conn.execute("""
        SELECT d.element, d.gw, d.fixture, d.minutes, d.points,
               d.expected_goals, d.expected_goal_involvements,
               d.expected_goals_conceded, d.ict, d.was_home, d.opponent,
               m.pos, m.club, d.starts
        FROM player_gw_detail d JOIN player_meta m ON d.element = m.element
        WHERE d.season = (SELECT MAX(season) FROM player_gw_detail)
          AND (d.gw, d.fixture) IN (SELECT gw, fixture FROM player_gw_detail
                                    WHERE season = (SELECT MAX(season) FROM player_gw_detail)
                                    GROUP BY gw, fixture HAVING MAX(minutes) >= 90)
        ORDER BY d.gw, d.fixture""")
    keys = ("element", "gw", "fixture", "minutes", "points", "xg", "xgi", "xgc",
            "ict", "home", "opp", "pos", "club", "starts")
    return [dict(zip(keys, r)) for r in cur]


def started(r):
    """Was he in the starting eleven? Rows pulled before the starts column
    was filled fall back to an hour on the pitch."""
    s = r.get("starts")
    return (1 if r["minutes"] >= 60 else 0) if s is None else (1 if s else 0)


def parse_history(text):
    """One past season's merged_gw.csv as rows shaped like load_rows().
    Clubs are named as the file names them; that is enough, because a
    Context never compares a club's name with an opponent's id."""
    rows = []
    for q in csv.DictReader(io.StringIO(text)):
        if q.get("position") not in POS.values():      # assistant managers, 2024-25
            continue
        try:
            rows.append({"element": int(q["element"]), "gw": int(float(q["GW"])),
                         "fixture": int(q["fixture"]), "minutes": int(q["minutes"]),
                         "points": int(q["total_points"]), "xg": num(q.get("expected_goals")),
                         "xgi": num(q.get("expected_goal_involvements")),
                         "xgc": num(q.get("expected_goals_conceded")), "ict": num(q.get("ict_index")),
                         "home": 1 if q.get("was_home") == "True" else 0,
                         "opp": int(q["opponent_team"]), "pos": q["position"], "club": q["team"],
                         "starts": int(num(q["starts"])) if q.get("starts") not in (None, "") else None})
        except (KeyError, TypeError, ValueError):
            continue
    rows.sort(key=lambda r: (r["gw"], r["fixture"]))
    return rows


def pull_history(verbose=True):
    """Download any past season not yet in HISTORY. A finished season never
    changes, so each file is fetched once. A failure is not fatal: the
    model then trains on this season alone, as it did before."""
    HISTORY.mkdir(parents=True, exist_ok=True)
    wanted = [(s, f"{s}.csv", "gws/merged_gw.csv") for s in ((PRIOR_SEASON,) + tuple(HISTORY_SEASONS) if HISTORY_SEASONS else ())]
    # players_raw.csv gives each season's ids their permanent code, which is
    # how a player is followed from one season to the next.
    wanted += [(s, f"{s}-players.csv", "players_raw.csv") for s, _, _ in list(wanted)]
    for season, name, remote in wanted:
        path = HISTORY / name
        if path.exists() and path.stat().st_size > 100000:
            continue
        req = urllib.request.Request(f"{HISTORY_URL}/{season}/{remote}", headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r:
                body = r.read()
            tmp = path.with_suffix(".part")
            tmp.write_bytes(body)
            tmp.replace(path)
            if verbose:
                print(f"  Past season {season}: downloaded {remote} ({len(body) // 1024} KB).")
        except Exception as e:
            if verbose:
                print(f"  Past season {season}: {remote} not available ({type(e).__name__}); training without it.")


def load_history():
    """{season: rows} for every past season already downloaded."""
    out = {}
    for season in HISTORY_SEASONS:
        path = HISTORY / f"{season}.csv"
        if path.exists():
            rows = parse_history(path.read_text(encoding="utf-8", errors="replace"))
            if rows:
                out[season] = rows
    return out


def season_samples(rows, prior=None):
    """{gw: samples} for one season. Features only ever come from earlier
    weeks of that same season, and from `prior` (that season's players the
    year before, see load_priors()): player ids are reused between seasons."""
    return {g: samples_for(rows, g, prior) for g in sorted({r["gw"] for r in rows}) if g >= FIRST_TRAIN_GW}


def history_base(history=None, verbose=False, priors=None):
    """What past seasons contribute to a fit, summed once (see fit()), or
    None when no past season has been downloaded."""
    history = load_history() if history is None else history
    if not history:
        return None
    base = None
    priors = load_priors() if priors is None else priors
    for season, rows in history.items():
        part = summarise([s for samples in season_samples(rows, priors.get(season)).values() for s in samples])
        base = part if base is None else add_summaries(base, part)
    base["seasons"] = sorted(history)
    if verbose:
        print(f"  Past seasons in the fit: {', '.join(base['seasons'])} "
              f"({int(base['play'][0])} player-matches).")
    return base


def shrink(total, n, prior, k):
    """Mean of n observations pulled towards a prior worth k observations.
    Stops three good games from looking like a season of them."""
    return (total + k * prior) / (n + k)


def _season_rows(season):
    path = HISTORY / f"{season}.csv"
    return parse_history(path.read_text(encoding="utf-8", errors="replace")) if path.exists() else []


def load_codes(season):
    """{element: code} for a past season: FPL renumbers players every
    summer, but a player's code never changes."""
    path = HISTORY / f"{season}-players.csv"
    out = {}
    if path.exists():
        for q in csv.DictReader(io.StringIO(path.read_text(encoding="utf-8", errors="replace"))):
            try:
                out[int(q["id"])] = int(q["code"])
            except (KeyError, TypeError, ValueError):
                continue
    return out


def season_record(rows):
    """What each player did over a whole season, for use as next season's
    starting point: {element: {matches, apps, starts, minutes, points, xgi, ict}}."""
    out = {}
    for r in rows:
        t = out.setdefault(r["element"], {"matches": 0, "apps": 0, "starts": 0, "minutes": 0,
                                          "points": 0, "xgi": 0.0, "ict": 0.0})
        t["matches"] += 1
        if r["minutes"] > 0:
            t["apps"] += 1
            t["starts"] += started(r)
            t["minutes"] += r["minutes"]
            t["points"] += r["points"]
            t["xgi"] += r["xgi"] or 0.0
            t["ict"] += r["ict"] or 0.0
    return out


def link_prior(record, codes_then, codes_now):
    """Last season's records keyed by this season's ids. Players who were
    not in the league last season are simply absent."""
    by_code = {codes_then[e]: rec for e, rec in record.items() if e in codes_then}
    return {e: by_code[c] for e, c in codes_now.items() if c in by_code}


def load_priors():
    """{season: {element: last season's record}} for each downloaded season."""
    seasons = (PRIOR_SEASON,) + tuple(HISTORY_SEASONS)
    out = {}
    for before, season in zip(seasons, seasons[1:]):
        then, now = load_codes(before), load_codes(season)
        rows = _season_rows(before)
        if rows and then and now:
            out[season] = link_prior(season_record(rows), then, now)
    return out


def save_codes(conn, boot):
    """Keep each player's permanent code beside this season's id, so his
    last season can be found without asking FPL again."""
    conn.executemany("INSERT OR REPLACE INTO player_code VALUES (?,?)",
                     [(e["id"], e["code"]) for e in boot.get("elements", []) if e.get("code")])
    conn.commit()


def current_prior(conn):
    """{element: last season's record} for this season's players, from the
    newest downloaded season. Empty when that season or the codes are missing,
    and then every player starts from his position's average as before."""
    if not HISTORY_SEASONS:
        return {}
    try:
        now = dict(conn.execute("SELECT element, code FROM player_code"))
    except sqlite3.OperationalError:
        return {}
    then, rows = load_codes(HISTORY_SEASONS[-1]), _season_rows(HISTORY_SEASONS[-1])
    return link_prior(season_record(rows), then, now) if now and then and rows else {}


PRIOR_FADE = 4.0      # matches after which last season counts for half in the chance of playing


class Context:
    """Everything that was knowable before gameweek `gw` kicked off.

    The old model trained each past gameweek on today's season totals, so
    the answer was baked into the question. Building features through this
    class, which only ever sees earlier rows, is what prevents that."""

    def __init__(self, rows, gw, prior=None):
        past = [r for r in rows if r["gw"] < gw]
        self.gw = gw
        self.prior_record = prior or {}     # {element: season_record() of his season before}
        self.history = defaultdict(list)
        for r in past:
            self.history[r["element"]].append(r)

        # Team strength from expected goals. A club's xG is the sum of its
        # players'; its xG conceded is what a 90-minute player was on for.
        # Opponents are only known by id here, so their numbers are read off
        # the clubs that faced them.
        match = defaultdict(lambda: [0.0, 0.0])
        for r in past:
            m = match[(r["club"], r["gw"], r["opp"])]
            m[0] += r["xg"] or 0.0
            m[1] = max(m[1], r["xgc"] or 0.0)
        att, dfn, opp_att, opp_def = (defaultdict(list) for _ in range(4))
        for (club, _, opp), (xg, xgc) in match.items():
            att[club].append(xg)
            dfn[club].append(xgc)
            opp_def[opp].append(xg)
            opp_att[opp].append(xgc)
        every = [v for vals in att.values() for v in vals]
        self.mu = mean(every) if every else 1.35

        def strengths(d):
            return {k: shrink(sum(v), len(v), self.mu, 4) for k, v in d.items()}
        self.att, self.dfn = strengths(att), strengths(dfn)
        self.opp_att, self.opp_def = strengths(opp_att), strengths(opp_def)

        by_pos = defaultdict(list)
        for r in past:
            if r["minutes"] > 0:
                by_pos[r["pos"]].append(r["points"])
        self.prior = {p: mean(v) for p, v in by_pos.items()}

    def player(self, element, pos):
        h = self.history.get(element, [])
        apps = [r for r in h if r["minutes"] > 0]
        n = len(apps)
        # A player starts the season as the player he was last season, pulled
        # towards his position's average, and his new matches take over.
        was = self.prior_record.get(element)
        typical = self.prior.get(pos, 2.5)
        before = shrink(was["points"], was["apps"], typical, 8) if was else typical
        was90 = was["minutes"] / 90.0 if was else 0.0
        ppa = shrink(sum(r["points"] for r in apps), n, before, 5)
        last4 = apps[-4:]
        nineties = sum(r["minutes"] for r in apps) / 90.0
        carry = 3.0 if was else 0.0     # last season's rate, worth three matches of this one

        def share(recent):
            return mean(1.0 if r["minutes"] >= 60 else 0.0 for r in recent) if recent else 0.0
        return {
            "known": bool(h),
            "ppa": ppa,                                   # points per appearance, season
            "ppa4": shrink(sum(r["points"] for r in last4), len(last4), ppa, 2),
            "xgi90": (sum(r["xgi"] or 0.0 for r in apps) + carry * (was["xgi"] / (was90 + 3) if was else 0.0)) / (nineties + 3),
            "ict90": (sum(r["ict"] or 0.0 for r in apps) + carry * (was["ict"] / (was90 + 3) if was else 0.0)) / (nineties + 3),
            "mins4": mean(r["minutes"] for r in last4) / 90.0 if last4 else 0.5,
            "played1": 1.0 if h and h[-1]["minutes"] > 0 else 0.0,
            "start1": 1.0 if h and h[-1]["minutes"] >= 60 else 0.0,
            "start3": share(h[-3:]),
            "start6": share(h[-6:]),
            "app_share": n / len(h) if h else 0.0,
            "appear": self.appearance(h, was),
        }

    @staticmethod
    def appearance(h, was=None):
        """What says whether he plays next time and for how long: starts
        and minutes over his last one, three and six matches and the season,
        how many matches in a row he has missed, and whether he came off the
        bench last time. Tested over three past seasons against the older
        five (played, started, shares of 60-minute games): better in 78 of
        105 gameweeks. Price, position and games played added nothing."""
        st = [started(r) for r in h]
        mi = [min(r["minutes"], 90) / 90.0 for r in h]

        def share(v, k):
            v = v[-k:]
            return sum(v) / len(v) if v else 0.0
        missed = 0
        for r in reversed(h):
            if r["minutes"] > 0:
                break
            missed += 1
        n = len(h) or 1
        # Last season's share of starts and minutes, fading as this season's
        # matches arrive. Zero, with its flag, for a player new to the league.
        fade = PRIOR_FADE / (PRIOR_FADE + len(h))
        seen = was["matches"] if was and was["matches"] else 0
        return [1.0, share(st, 1), share(st, 3), share(st, 6), share(st, n),
                share(mi, 1), share(mi, 3), share(mi, 6), share(mi, n),
                min(missed, 4) / 4.0,
                1.0 if h and h[-1]["minutes"] > 0 and not st[-1] else 0.0,
                fade if seen else 0.0,
                fade * was["starts"] / seen if seen else 0.0,
                fade * was["minutes"] / (90.0 * seen) if seen else 0.0]

    def fixture(self, club, opp, home):
        mu = self.mu
        own_att = self.att.get(club, mu)
        adj = 1.12 if home else 0.89          # typical home/away split of goals
        goals_for = own_att * self.opp_def.get(opp, mu) / mu * adj
        goals_against = self.dfn.get(club, mu) * self.opp_att.get(opp, mu) / mu / adj
        return {"goals_for": goals_for, "own_att": own_att,
                "p_clean_sheet": math.exp(-goals_against),
                "home": 1.0 if home else 0.0}


POINTS_FEATURES = ["bias", "pts_per_app", "pts_per_app_last4", "xgi90_vs_fixture",
                   "ict90", "mins_per_app_last4", "p_clean_sheet", "team_goals", "home",
                   "is_def", "is_mid", "is_fwd", "clean_sheet_x_defender", "xgi90_x_attacker"]
PLAY_FEATURES = ["bias", "started_last", "start_share_last3", "start_share_last6", "start_share_season",
                 "minutes_last", "minutes_last3", "minutes_last6", "minutes_season",
                 "matches_missed_in_a_row", "came_off_bench_last",
                 "was_here_last_season", "start_share_last_season", "minutes_share_last_season"]
CAMEO_DEFAULT = 1.5       # points for under an hour, before any have been seen


def points_features(pos, pf, fx):
    """One model for all positions. Four separate ones left each with too
    few rows to learn how much a player's own record matters (242 keeper
    appearances, 425 for forwards); pooling them, with position intercepts
    and the two effects that really do differ by position, tested better."""
    lift = fx["goals_for"] / max(fx["own_att"], 0.3)   # this fixture vs the team's norm
    defender = 1.0 if pos in ("GK", "DEF") else 0.0
    return [1.0, pf["ppa"], pf["ppa4"], pf["xgi90"] * lift, pf["ict90"], pf["mins4"],
            fx["p_clean_sheet"], fx["goals_for"], fx["home"],
            1.0 if pos == "DEF" else 0.0, 1.0 if pos == "MID" else 0.0,
            1.0 if pos == "FWD" else 0.0,
            fx["p_clean_sheet"] * defender, pf["xgi90"] * (1.0 - defender)]


def play_features(pf):
    return pf["appear"]


def samples_for(rows, gw, prior=None):
    """(row, player features, fixture features) for one gameweek, as of its deadline."""
    ctx = Context(rows, gw, prior)
    return [(r, ctx.player(r["element"], r["pos"]), ctx.fixture(r["club"], r["opp"], r["home"]))
            for r in rows if r["gw"] == gw]


# ---------------------------------------------------------------- fitting (pure Python)

def solve(A, b):
    """Gauss-Jordan with partial pivoting."""
    n = len(A)
    M = [A[i][:] + [b[i]] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        d = M[c][c] if abs(M[c][c]) > 1e-12 else 1e-12
        for j in range(c, n + 1):
            M[c][j] /= d
        for r in range(n):
            if r != c and M[r][c]:
                f = M[r][c]
                for j in range(c, n + 1):
                    M[r][j] -= f * M[c][j]
    return [M[i][n] for i in range(n)]


def moments(X, y):
    """Everything ridge needs to know about a set of rows: [n, sum x,
    sum x x', sum x y]. Moments of two sets add up to the moments of both,
    so past seasons are summed once and each walk-forward fit only adds
    the weeks in front of it."""
    k = len(X[0]) if X else 0
    sx, sxy = [0.0] * k, [0.0] * k
    sxx = [[0.0] * k for _ in range(k)]
    for x, t in zip(X, y):
        for i in range(k):
            xi = x[i]
            sx[i] += xi
            sxy[i] += xi * t
            row = sxx[i]
            for j in range(i, k):
                row[j] += xi * x[j]
    for i in range(k):
        for j in range(i):
            sxx[i][j] = sxx[j][i]
    return [float(len(X)), sx, sxx, sxy]


def add_moments(a, b):
    if not a[0]:
        return b
    if not b[0]:
        return a
    k = len(a[1])
    return [a[0] + b[0], [a[1][i] + b[1][i] for i in range(k)],
            [[a[2][i][j] + b[2][i][j] for j in range(k)] for i in range(k)],
            [a[3][i] + b[3][i] for i in range(k)]]


def ridge_moments(m, lam=30.0):
    """Ridge regression on standardised features; the intercept isn't
    penalised. Column 0 must be the constant 1."""
    N, sx, sxx, sxy = m
    n = len(sx)
    mu = [0.0] + [sx[j] / N for j in range(1, n)]
    sd = [1.0] + [(max(sxx[j][j] / N - mu[j] ** 2, 0.0) ** 0.5) or 1.0 for j in range(1, n)]
    sy = sxy[0]
    A = [[0.0] * n for _ in range(n)]
    A[0][0] = N
    for i in range(1, n):
        for j in range(1, n):
            A[i][j] = (sxx[i][j] - N * mu[i] * mu[j]) / (sd[i] * sd[j])
        A[i][i] += lam
    b = [sy] + [(sxy[j] - mu[j] * sy) / sd[j] for j in range(1, n)]
    return {"weights": solve(A, b), "mean": mu, "sd": sd}


def ridge_fit(X, y, lam=30.0):
    return ridge_moments(moments(X, y), lam)


def ridge_predict(m, x):
    return m["weights"][0] + sum(
        w * (v - mu) / sd
        for w, v, mu, sd in zip(m["weights"][1:], x[1:], m["mean"][1:], m["sd"][1:]))


def summarise(samples):
    """A set of samples reduced to what the fits need: moments for the
    chance of playing at all and of playing an hour (every player with a
    record), moments for points over the hour-plus appearances, and the
    cameo points by position."""
    known = [(r, pf) for r, pf, _ in samples if pf["known"]]
    full = [(r, pf, fx) for r, pf, fx in samples if r["minutes"] >= 60 and r["pos"] in POS.values()]
    ax = [play_features(pf) for _, pf in known]
    cameo = {}
    for r, _, _ in samples:
        if 0 < r["minutes"] < 60 and r["pos"] in POS.values():
            c = cameo.setdefault(r["pos"], [0.0, 0.0])
            c[0] += 1.0
            c[1] += r["points"]
    return {"play": moments(ax, [1.0 if r["minutes"] > 0 else 0.0 for r, _ in known]),
            "sixty": moments(ax, [1.0 if r["minutes"] >= 60 else 0.0 for r, _ in known]),
            "points": moments([points_features(r["pos"], pf, fx) for r, pf, fx in full],
                              [r["points"] for r, _, _ in full]),
            "cameo": cameo}


def add_summaries(a, b):
    cameo = {p: v[:] for p, v in a["cameo"].items()}
    for p, v in b["cameo"].items():
        c = cameo.setdefault(p, [0.0, 0.0])
        c[0] += v[0]
        c[1] += v[1]
    return {"play": add_moments(a["play"], b["play"]), "sixty": add_moments(a["sixty"], b["sixty"]),
            "points": add_moments(a["points"], b["points"]), "cameo": cameo}


PLAY_LAMBDA = 5.0     # the chances are fitted on ten times the rows the points are


def fit_summary(summary):
    points = ridge_moments(summary["points"])
    points["n_samples"] = int(summary["points"][0])
    return {"play": ridge_moments(summary["play"], PLAY_LAMBDA),
            "sixty": ridge_moments(summary["sixty"], PLAY_LAMBDA),
            "points": points,
            "cameo": {p: round(v[1] / v[0], 3) for p, v in summary["cameo"].items() if v[0]}}


def fit(samples, base=None):
    """Fit the two chances (plays, plays an hour) and the points model.
    `base` is history_base(): past seasons added to the same fit."""
    summary = summarise(samples)
    return fit_summary(add_summaries(base, summary) if base else summary)


def chances(fitted, pf):
    """(P(plays), P(plays an hour or more)). A straight-line fit can stray
    outside 0..1 for the surest cases, so it is clipped."""
    if not pf["known"]:
        return 0.0, 0.0
    x = play_features(pf)
    p = min(1.0, max(0.0, ridge_predict(fitted["play"], x)))
    return p, min(p, max(0.0, ridge_predict(fitted["sixty"], x)))


def expected(fitted, pos, pf, fx):
    """(xPts, P(plays)) for one player in one fixture."""
    if not pf["known"] or pos not in POS.values():
        return 0.0, 0.0
    p, p60 = chances(fitted, pf)
    full = max(0.0, ridge_predict(fitted["points"], points_features(pos, pf, fx)))
    return p60 * full + (p - p60) * fitted["cameo"].get(pos, CAMEO_DEFAULT), p


# ---------------------------------------------------------------- validation

def _ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r, i = [0.0] * len(v), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0
        i = j + 1
    return r


def _corr(a, b):
    ma, mb = mean(a), mean(b)
    den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / den if den else 0.0


def _score(pred, actual):
    top = sorted(range(len(pred)), key=lambda i: -pred[i])[:20]
    return {"rmse": mean((p - a) ** 2 for p, a in zip(pred, actual)) ** 0.5,
            "mae": mean(abs(p - a) for p, a in zip(pred, actual)),
            "rank_corr": _corr(_ranks(pred), _ranks(actual)),
            "top20_actual": mean(actual[i] for i in top)}


FIRST_TRAIN_GW = 3    # earlier weeks have too little history to make features from
MIN_TRAIN_GWS = 3
MIN_TEST_GWS = 3


CAL_HOUR = (0.0, 0.1, 0.3, 0.5, 0.7, 0.9)      # lower edges: the chance he plays an hour
CAL_POINTS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0)    # lower edges: predicted points


def _tally(edges):
    return [{"lo": lo, "n": 0, "said": 0.0, "did": 0.0} for lo in edges]


def _count(bins, said, did):
    b = max((b for b in bins if said >= b["lo"]), key=lambda b: b["lo"], default=bins[0])
    b["n"] += 1
    b["said"] += said
    b["did"] += did


def _rates(bins):
    """What the model said against what happened, band by band."""
    return [{"lo": b["lo"], "n": b["n"], "said": round(b["said"] / b["n"], 3),
             "did": round(b["did"] / b["n"], 3)} for b in bins if b["n"]]


def walk_forward(rows, by_gw=None, verbose=False, base=None):
    """Score the model the way it is used: for each gameweek, fit on the
    weeks before it and predict that week for every player, including the
    ones who ended up not playing. The baseline is each player's mean over
    his last four gameweeks, which is what the old model failed to beat.

    With `base` (past seasons) every fit includes them too, and the first
    test week no longer has to wait for three training weeks of its own."""
    gws = sorted({r["gw"] for r in rows})
    by_gw = by_gw or {g: samples_for(rows, g) for g in gws if g >= FIRST_TRAIN_GW}
    per_gw = []
    summaries = {g: summarise(by_gw[g]) for g in by_gw}
    so_far, weeks = base, 0
    cal_hour, cal_points = _tally(CAL_HOUR), _tally(CAL_POINTS)
    for g in gws:
        if g not in by_gw:
            continue
        nxt = summaries[g]
        if not base and weeks < MIN_TRAIN_GWS:
            so_far, weeks = (add_summaries(so_far, nxt) if so_far else nxt), weeks + 1
            continue
        fitted = fit_summary(so_far)
        recent = defaultdict(list)
        for r in rows:
            if g - 4 <= r["gw"] < g:
                recent[r["element"]].append(r["points"])
        # A double gameweek is one decision, so score it per player, not per match.
        pred, naive, actual = defaultdict(float), {}, defaultdict(float)
        for r, pf, fx in by_gw[g]:
            pred[r["element"]] += expected(fitted, r["pos"], pf, fx)[0]
            actual[r["element"]] += r["points"]
            if pf["known"]:          # is a stated 70% chance of an hour right 70% of the time?
                _count(cal_hour, chances(fitted, pf)[1], 1.0 if r["minutes"] >= 60 else 0.0)
            naive[r["element"]] = mean(recent[r["element"]]) if recent[r["element"]] else 0.0
        ids = sorted(actual)
        for i in ids:
            _count(cal_points, pred[i], actual[i])
        y = [actual[i] for i in ids]
        m, b = _score([pred[i] for i in ids], y), _score([naive[i] for i in ids], y)
        # Spread of real scores around a prediction, for simulating seasons:
        # variance grows with the prediction, so keep the two sums.
        likely = [i for i in ids if pred[i] >= 1.0]
        per_gw.append({"gw": g, "n": len(ids), "model": m, "baseline": b,
                       "sq_err": sum((actual[i] - pred[i]) ** 2 for i in likely),
                       "pred_sum": sum(pred[i] for i in likely)})
        if verbose:
            print(f"    GW{g}: RMSE {m['rmse']:.2f} vs {b['rmse']:.2f} baseline · "
                  f"top-20 picks averaged {m['top20_actual']:.1f} vs {b['top20_actual']:.1f}")
        so_far, weeks = add_summaries(so_far, nxt), weeks + 1
    if not per_gw:
        return None

    def avg(side):
        return {k: round(mean(w[side][k] for w in per_gw), 3) for k in per_gw[0][side]}
    return {"gws": [w["gw"] for w in per_gw], "model": avg("model"), "baseline": avg("baseline"),
            "weeks_better": sum(1 for w in per_gw if w["model"]["rmse"] < w["baseline"]["rmse"]),
            "dispersion": round(sum(w["sq_err"] for w in per_gw)
                                / max(sum(w["pred_sum"] for w in per_gw), 1e-9), 3),
            "calibration": {"hour": _rates(cal_hour), "points": _rates(cal_points)},
            "per_gw": [{"gw": w["gw"], "n": w["n"],
                        "model_rmse": round(w["model"]["rmse"], 3),
                        "baseline_rmse": round(w["baseline"]["rmse"], 3)} for w in per_gw]}


# ---------------------------------------------------------------- backtest

def backtest(history=None, verbose=True, priors=None):
    """Score the model over every downloaded past season, each walked
    forward as if it were the current one: fitted on that season alone, and
    fitted with the seasons before it. Nine gameweeks cannot tell two models
    apart; a hundred can, so run this before and after changing the model."""
    history = load_history() if history is None else history
    if not history:
        if verbose:
            print("  No past seasons downloaded.")
        return None
    out, earlier = [], None
    priors = load_priors() if priors is None else priors
    for season in sorted(history):
        rows = history[season]
        by_gw = season_samples(rows, priors.get(season))
        alone = walk_forward(rows, by_gw)
        pooled = walk_forward(rows, by_gw, base=earlier) if earlier else None
        out.append({"season": season, "alone": alone, "with_earlier": pooled})
        if verbose and alone:
            line = (f"  {season}: RMSE {alone['model']['rmse']:.3f} vs {alone['baseline']['rmse']:.3f} baseline over "
                    f"{len(alone['gws'])} gameweeks (better in {alone['weeks_better']}), "
                    f"top-20 picks {alone['model']['top20_actual']:.2f} vs {alone['baseline']['top20_actual']:.2f}")
            if pooled:
                same = [w for w in pooled["per_gw"] if w["gw"] in alone["gws"]]
                line += (f"; with earlier seasons {mean(w['model_rmse'] for w in same):.3f}, and "
                         f"GW{pooled['gws'][0]}-{alone['gws'][0] - 1} become predictable")
            print(line)
        part = summarise([s for samples in by_gw.values() for s in samples])
        earlier = add_summaries(earlier, part) if earlier else part
    return out


# ---------------------------------------------------------------- train

def train(conn, verbose=True):
    """Fit on every scored gameweek, validate walk-forward, save both.

    The model only becomes the brief's primary ranking ("mature") when it
    has beaten the naive baseline out of sample. Sample counts alone were
    the old gate, and the old model passed it while losing every week."""
    rows = load_rows(conn)
    gws = sorted({r["gw"] for r in rows})
    prior = current_prior(conn)
    if verbose:
        print(f"  Last season's record found for {len(prior)} of this season's players.")
    by_gw = {g: samples_for(rows, g, prior) for g in gws if g >= FIRST_TRAIN_GW}
    # Past seasons, if they have been downloaded, join every fit. They let
    # the model work from the first weeks of a season; the gate below still
    # asks it to beat the baseline on this season's own gameweeks.
    base = history_base(verbose=verbose)
    if not gws or (not base and len(by_gw) < MIN_TRAIN_GWS):
        if verbose:
            print(f"  Only {len(gws)} gameweek(s) of data — need {FIRST_TRAIN_GW + MIN_TRAIN_GWS - 1} "
                  f"before a model can be fitted. The brief uses its heuristic until then.")
        return None

    if verbose:
        print("  Walk-forward validation (fit on earlier weeks, predict the next):")
    val = walk_forward(rows, by_gw, verbose=verbose, base=base) if by_gw else None
    fitted = fit([s for g in by_gw for s in by_gw[g]], base)

    n_real = fitted["points"]["n_samples"]
    if not val or len(val["gws"]) < MIN_TEST_GWS:
        mature, reason = False, "too few gameweeks to validate against"
    elif val["model"]["rmse"] >= val["baseline"]["rmse"]:
        mature, reason = False, (f"walk-forward RMSE {val['model']['rmse']:.2f} does not beat "
                                 f"the last-4 baseline's {val['baseline']['rmse']:.2f}")
    else:
        mature, reason = True, (f"walk-forward RMSE {val['model']['rmse']:.2f} vs "
                                f"{val['baseline']['rmse']:.2f} for the last-4 baseline over "
                                f"GW{val['gws'][0]}–{val['gws'][-1]} "
                                f"(better in {val['weeks_better']} of {len(val['gws'])} weeks)")

    output = {
        "version": MODEL_VERSION,
        "trained": datetime.now().strftime("%Y-%m-%d"),
        "trained_through_gw": gws[-1],
        "rows": len(rows),
        "maturity": {"mature": mature, "reason": reason, "real_samples": n_real,
                     "synthetic_samples": 0, "ratio": 1.0},
        "validation": val,
        "history": {"seasons": base["seasons"], "players_with_last_season": len(prior)} if base else None,
        "play": {**fitted["play"], "feature_names": PLAY_FEATURES},
        "sixty": {**fitted["sixty"], "feature_names": PLAY_FEATURES},
        "points": {**fitted["points"], "feature_names": POINTS_FEATURES},
        "cameo": fitted["cameo"],
    }
    MODEL.write_text(json.dumps(output, indent=2))

    if verbose:
        m = fitted["points"]
        print(f"  Points model: {m['n_samples']} appearances of an hour or more, {m['weights'][0]:.2f} pts on average; "
              f"a cameo is worth {', '.join(f'{p} {v:.1f}' for p, v in sorted(fitted['cameo'].items()))}. "
              f"Effect of one standard deviation:")
        for n, w in sorted(zip(POINTS_FEATURES[1:], m["weights"][1:]), key=lambda t: -abs(t[1])):
            print(f"    {n:24s} {w:+.2f}")
        print(f"\n  {'VALIDATED' if mature else 'NOT VALIDATED (heuristic preferred)'}: {reason}")
        print(f"Model saved to {MODEL}")
    return output


# ---------------------------------------------------------------- predict

def load_model():
    """Returns (model_dict, maturity_dict), or (None, None) when there is no
    usable model — including one saved by the pre-validation version."""
    if not MODEL.exists():
        return None, None
    try:
        data = json.loads(MODEL.read_text())
    except Exception:
        return None, None
    if data.get("version") != MODEL_VERSION:
        return None, None
    maturity = dict(data["maturity"])
    if data.get("validation"):
        maturity["validation"] = {k: data["validation"][k]
                                  for k in ("gws", "model", "baseline", "weeks_better", "dispersion", "calibration")
                                  if k in data["validation"]}
    return data, maturity


def availability(element, gws_ahead):
    """How much of the model's P(plays) survives the player's flag.
    FPL's chance_of_playing covers the next round only; beyond that a
    doubt or a ban is assumed to clear and an injury is a coin toss."""
    status = element.get("status", "a")
    if status == "a":
        return 1.0
    chance = element.get("chance_of_playing_next_round")
    chance = 0.0 if chance is None else num(chance) / 100.0
    if gws_ahead == 0:
        return chance
    if status in ("d", "s"):
        return 1.0 if status == "d" or gws_ahead >= 1 else chance
    return 0.5 if status == "i" else 0.0     # unavailable / left the league


def predict_all(conn, boot, fixtures_data, horizon=5):
    """Predict xPts for every player for the next gameweek and the horizon.
    Returns {element_id: {...}, "_maturity": {...}} or None without a model."""
    data, maturity = load_model()
    if not data:
        return None
    fitted = {k: data[k] for k in ("play", "sixty", "points", "cameo")}

    teams = {t["id"]: t["short_name"] for t in boot["teams"]}
    events = boot.get("events", [])
    nxt = next((e for e in events if e.get("is_next")), None)
    cur = next((e for e in events if e.get("is_current")), None)
    upcoming = nxt["id"] if nxt else (cur["id"] + 1 if cur else 1)

    fixture_map = defaultdict(list)
    for f in fixtures_data:
        ev = f.get("event")
        if ev is None or not upcoming <= ev < upcoming + horizon:
            continue
        fixture_map[f["team_h"]].append({"gw": ev, "opp": f["team_a"], "home": True})
        fixture_map[f["team_a"]].append({"gw": ev, "opp": f["team_h"], "home": False})

    ctx = Context(load_rows(conn), upcoming, current_prior(conn))
    predictions = {}
    for e in boot["elements"]:
        pos = POS.get(e.get("element_type"), "?")
        club = teams.get(e["team"], "?")
        pf = ctx.player(e["id"], pos)
        xpts_next = xpts_horizon = p_play = p_start = 0.0
        by_gw = defaultdict(float)   # per gameweek, so chips can be planned
        for f in fixture_map.get(e["team"], []):
            x, p = expected(fitted, pos, pf, ctx.fixture(club, f["opp"], f["home"]))
            a = availability(e, f["gw"] - upcoming)
            xpts_horizon += a * x
            by_gw[f["gw"]] += a * x
            if f["gw"] == upcoming:
                xpts_next += a * x
                p_play = max(p_play, a * p)
                p_start = max(p_start, a * chances(fitted, pf)[1])
        predictions[e["id"]] = {
            "name": e.get("web_name", "?"),
            "pos": pos,
            "club": club,
            "price": num(e.get("now_cost")) / 10,
            "xpts": round(xpts_next, 2),
            "xpts_horizon": round(xpts_horizon, 2),
            "by_gw": {str(g): round(v, 2) for g, v in sorted(by_gw.items())},
            "p_play": round(p_play, 2),
            "p_start": round(p_start, 2),
            "owned": num(e.get("selected_by_percent")),
        }

    predictions["_maturity"] = maturity
    return predictions


def differential_xpts(predictions, league_eo):
    """Adjust xPts for league context. A player with high xPts but high
    league EO gains you nothing — everyone benefits equally. A player with
    high xPts and low league EO is where you gain ground.

    diff_xpts = xpts * (1 - league_eo/200)

    At 0% EO: full value. At 100% EO: half value (they score, but so does
    everyone). At 200% EO (everyone captains): zero differential value."""
    for pid, pred in predictions.items():
        if pid == "_maturity":
            continue
        eo = league_eo.get(pid, {}).get("eo", 0.0)
        pred["league_eo"] = round(eo, 1)
        pred["diff_xpts"] = round(pred["xpts"] * (1.0 - eo / 200.0), 2)
        pred["diff_xpts_horizon"] = round(pred["xpts_horizon"] * (1.0 - eo / 200.0), 2)
    return predictions


# ---------------------------------------------------------------- output

def print_predictions(predictions, squad_ids=None, top_n=15):
    """Print a ranked table of predicted points."""
    items = sorted((v for k, v in predictions.items() if k != "_maturity"),
                    key=lambda x: -x["xpts"])

    print(f"\n{'Player':<20} {'Pos':<4} {'Club':<4} {'£':>5} {'xPts':>6} "
          f"{'5GW':>6} {'Own%':>6}" +
          (" {:>6} {:>6}".format("LEO%", "dxPts") if "diff_xpts" in items[0] else ""))
    print("-" * (75 if "diff_xpts" in items[0] else 57))

    shown = 0
    for p in items:
        if squad_ids and p.get("id") not in squad_ids and shown >= top_n:
            continue
        marker = " *" if squad_ids and p.get("id") in squad_ids else ""
        line = (f"{p['name']:<20} {p['pos']:<4} {p['club']:<4} "
                f"{p['price']:5.1f} {p['xpts']:6.2f} {p['xpts_horizon']:6.2f} "
                f"{p['owned']:6.1f}")
        if "diff_xpts" in p:
            line += f" {p.get('league_eo', 0):6.1f} {p['diff_xpts']:6.2f}"
        print(line + marker)
        shown += 1
        if shown >= top_n:
            break


def save_predictions(predictions):
    """Save predictions to JSON for use by other scripts."""
    out = HOME / "xpts_predictions.json"
    out.write_text(json.dumps(predictions, indent=1))
    return out


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="FPL expected points model.")
    ap.add_argument("--pull", action="store_true",
                    help="fetch historical data from FPL API")
    ap.add_argument("--pull-if-stale", action="store_true",
                    help="pull only when a gameweek has finished since the last pull")
    ap.add_argument("--full", action="store_true",
                    help="force full re-pull of all players")
    ap.add_argument("--train", action="store_true",
                    help="train the model on accumulated data")
    ap.add_argument("--predict", action="store_true",
                    help="predict xPts for all players")
    ap.add_argument("--backtest", action="store_true",
                    help="score the model over past seasons (downloads them once)")
    ap.add_argument("--no-history", action="store_true",
                    help="train on this season only")
    ap.add_argument("--league", action="store_true",
                    help="include league-differential xPts")
    ap.add_argument("--top", type=int, default=20,
                    help="number of players to show (default 20)")
    ap.add_argument("--home", help="override data directory")
    a = ap.parse_args()

    global HOME, DB, MODEL, HISTORY, HISTORY_SEASONS
    if a.home:
        HOME = Path(a.home)
        DB = HOME / "xpts.db"
        MODEL = HOME / "xpts_model.json"
        HISTORY = HOME / "history"
    HOME.mkdir(parents=True, exist_ok=True)
    if a.no_history:
        HISTORY_SEASONS = ()

    if a.backtest:
        pull_history()
        print("Backtest over past seasons (each fitted only on its own earlier weeks):")
        backtest()
        if not (a.pull or a.full or a.pull_if_stale or a.train or a.predict):
            return

    conn = sqlite3.connect(DB)
    init_db(conn)

    boot = get("bootstrap-static/")
    save_codes(conn, boot)

    if a.pull_if_stale and not (a.pull or a.full):
        if is_stale(conn, boot):
            print("A gameweek has finished since the last pull — fetching.")
            pull(conn, boot, full=True)
        else:
            print("Per-gameweek data is up to date — no pull needed.")

    if a.pull or a.full:
        pull(conn, boot, full=a.full)

    if a.train:
        print("Training and validating…")
        pull_history()
        train(conn)

    if a.predict:
        # Fitting takes seconds, so never predict from a model older than the data.
        saved, _ = load_model()
        have = conn.execute("SELECT MAX(gw) FROM player_gw_detail").fetchone()[0]
        # Rows, not just the gameweek: a model fitted halfway through a gameweek
        # is stale once the rest of its matches are in.
        if not a.train and (not saved or saved.get("trained_through_gw") != have
                            or saved.get("rows") != len(load_rows(conn))):
            print("Saved model is missing or older than the data — retraining…")
            pull_history()
            train(conn)
        fixtures_data = get("fixtures/")
        predictions = predict_all(conn, boot, fixtures_data)
        if not predictions:
            raise SystemExit("No model yet — not enough scored gameweeks. Run --pull first.")

        if a.league:
            # Load league EO from league.db if available
            league_db = HOME / "league.db"
            if league_db.exists():
                lconn = sqlite3.connect(league_db)
                max_gw = lconn.execute(
                    "SELECT MAX(gw) FROM picks").fetchone()[0]
                if max_gw:
                    n = lconn.execute(
                        "SELECT COUNT(DISTINCT entry_id) FROM picks WHERE gw=?",
                        (max_gw,)).fetchone()[0]
                    rows = lconn.execute("""
                        SELECT element,
                               SUM(CASE WHEN multiplier > 0 THEN 1 ELSE 0 END) AS starters,
                               SUM(CASE WHEN multiplier > 1 THEN multiplier - 1 ELSE 0 END) AS extra
                        FROM picks WHERE gw=? GROUP BY element""", (max_gw,)).fetchall()
                    league_eo = {r[0]: {"eo": 100.0 * (r[1] + r[2]) / n}
                                 for r in rows} if n else {}
                    predictions = differential_xpts(predictions, league_eo)
                    print(f"League-differential xPts computed ({n} managers, GW{max_gw})")
                lconn.close()
            else:
                print("No league.db found — run fpld_league.py --sync first for league-adjusted xPts.")

        print_predictions(predictions, top_n=a.top)
        out = save_predictions(predictions)
        print(f"\nPredictions saved to {out}")

    if not (a.pull or a.full or a.pull_if_stale or a.train or a.predict):
        # Default: pull + train + predict
        pull(conn, boot)
        print("\nTraining and validating…")
        pull_history()
        train(conn)
        fixtures_data = get("fixtures/")
        predictions = predict_all(conn, boot, fixtures_data)
        if predictions:
            print_predictions(predictions, top_n=a.top)
            save_predictions(predictions)

    conn.close()


if __name__ == "__main__":
    main()
