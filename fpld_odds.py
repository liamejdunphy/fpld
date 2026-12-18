#!/usr/bin/env python3
"""Outside information for the brief: bookmakers' odds and set-piece duty.

Three sources, all read-only:

  match odds       football-data.co.uk, free, no key. Win/draw/win and
                   over/under 2.5 goals become each side's expected goals
                   and clean-sheet chance.
  goalscorer odds  The Odds API, free plan, needs ODDS_API_KEY. Skipped
                   without a key.
  set pieces       FPL's own penalty, free-kick and corner order.

    python3 fpld_odds.py --pull          # fetch and write odds.json
    python3 fpld_odds.py --pull --print  # ...and show what was found

Nothing here feeds the xPts model. A walk-forward test over GW6-14 found
match odds forecast clean sheets better than the model's own fixture terms
but did not improve player predictions, so the brief shows these numbers
as information. Each gameweek's last snapshot before the deadline is kept
in odds_history.json so goalscorer odds and set-piece duty can be tested
the same way once enough weeks exist.
"""

import argparse
import csv
import io
import json
import math
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

import fpld_brief as B

HOME = Path(os.environ.get("FPLD_HOME", Path.home() / ".fpld"))
ODDS = HOME / "odds.json"
HISTORY = HOME / "odds_history.json"

FIXTURES_CSV = "https://www.football-data.co.uk/fixtures.csv"
ODDS_API = "https://api.the-odds-api.com/v4/sports/soccer_epl"
SCORER_MARKET = "player_goal_scorer_anytime"
# Bookmaker regions to ask for goalscorer prices, in order. The first that
# returns any is kept for the rest of the pull, so a region costs credits
# only when it has prices.
SCORER_REGIONS = [r.strip() for r in os.environ.get("ODDS_API_REGIONS", "uk,us").split(",") if r.strip()]
UA = "Mozilla/5.0 fpld (personal use)"

# Goalscorer odds cost one credit per match and the free plan has 500 a
# month, so they are fetched only close to a deadline and not every day.
SCORER_WINDOW_H = 96      # start this long before the deadline
SCORER_REFRESH_H = 48     # then at most this often...
SCORER_FINAL_H = 30       # ...except inside the last day and a bit,
SCORER_FINAL_REFRESH_H = 12   # when a fresher price is worth ten credits

# How the odds sites spell clubs, where it differs from FPL's own name.
ALIASES = {
    "man united": "man utd", "manchester united": "man utd", "manchester utd": "man utd",
    "manchester city": "man city",
    "tottenham": "spurs", "tottenham hotspur": "spurs",
    "nottingham forest": "nott'm forest", "nottm forest": "nott'm forest",
    "brighton and hove albion": "brighton", "brighton & hove albion": "brighton",
    "wolverhampton wanderers": "wolves", "wolverhampton": "wolves",
    "newcastle united": "newcastle", "west ham united": "west ham",
    "leicester city": "leicester", "leeds united": "leeds", "ipswich town": "ipswich",
    "hull city": "hull", "coventry city": "coventry", "luton town": "luton",
    "norwich city": "norwich", "sheffield utd": "sheffield united",
    "afc bournemouth": "bournemouth", "west bromwich albion": "west brom",
    "stoke city": "stoke", "swansea city": "swansea", "derby county": "derby",
    "birmingham city": "birmingham", "queens park rangers": "qpr",
}


def fetch(url, secret=None):
    """Text of a URL and its response headers, or (None, reason). Never
    fatal: the brief must still run when an odds site is down. A key in the
    URL is kept out of every message."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30, context=ssl.create_default_context()) as r:
            return r.read().decode("utf-8-sig", errors="replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        reason = f"HTTP {e.code} {body}".strip()
    except Exception as e:
        reason = type(e).__name__
    if secret:
        reason = reason.replace(secret, "***")
    return None, reason


# ------------------------------------------------------------ match odds

def _pois(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def outcome_probs(home_goals, away_goals, top=11):
    """P(home win), P(away win), P(over 2.5 goals) for two Poisson sides."""
    ph = [_pois(home_goals, i) for i in range(top)]
    pa = [_pois(away_goals, i) for i in range(top)]
    home = sum(ph[i] * pa[j] for i in range(top) for j in range(i))
    away = sum(ph[i] * pa[j] for i in range(top) for j in range(i + 1, top))
    under = sum(ph[i] * pa[j] for i in range(top) for j in range(top) if i + j <= 2)
    return home, away, 1.0 - under


def implied_goals(home, draw, away, over, under):
    """Expected goals for each side from decimal odds.

    The bookmaker's margin is taken out in proportion. Total goals is then
    set by the over/under price and the split between the sides by the gap
    between the home and away win prices; both are found by bisection."""
    s = 1 / home + 1 / draw + 1 / away
    p_home, p_away = 1 / home / s, 1 / away / s
    p_over = (1 / over) / (1 / over + 1 / under)
    lo, hi, share = 0.5, 7.0, 0.0
    for _ in range(40):
        total = (lo + hi) / 2
        a, b = -0.98, 0.98
        for _ in range(40):
            share = (a + b) / 2
            h, w, o = outcome_probs(total * (1 + share) / 2, total * (1 - share) / 2)
            if h - w < p_home - p_away:
                a = share
            else:
                b = share
        if o < p_over:
            lo = total
        else:
            hi = total
    return total * (1 + share) / 2, total * (1 - share) / 2


def club_lookup(boot):
    """Normalised club name, in any spelling we know, to FPL short name."""
    look = {}
    for t in boot["teams"]:
        for name in (t.get("name"), t.get("short_name")):
            if name:
                look[B.norm(name)] = t["short_name"]
    for theirs, fpl in ALIASES.items():
        if B.norm(fpl) in look:
            look[B.norm(theirs)] = look[B.norm(fpl)]
    return look


def club_of(name, look):
    k = B.norm(name or "")
    if k in look:
        return look[k]
    # "Brighton" for "Brighton & Hove Albion", "Leeds" for "Leeds United"
    hits = {v for n, v in look.items() if len(n) > 3 and (k.startswith(n) or n.startswith(k))}
    return hits.pop() if len(hits) == 1 else None


def _price(row, suffix):
    for book in ("Avg", "AvgC", "B365", "Max"):
        try:
            v = float(row.get(book + suffix) or 0)
        except ValueError:
            v = 0
        if v > 1:
            return v
    return None


def parse_match_odds(text, look, wanted=None):
    """football-data.co.uk fixtures file -> {"HOME-AWAY": {...}} for the
    Premier League rows. Clubs are FPL short names. With `wanted`, a set of
    (home, away) pairs from FPL's fixtures for the gameweek, rows for any
    other match are dropped: the file can still hold last weekend's games
    for days after they are played."""
    out, unknown = {}, set()
    for row in csv.DictReader(io.StringIO(text)):
        if row.get("Div") != "E0":
            continue
        home, away = club_of(row.get("HomeTeam"), look), club_of(row.get("AwayTeam"), look)
        if not home or not away:
            unknown.update(n for n, c in ((row.get("HomeTeam"), home), (row.get("AwayTeam"), away)) if not c)
            continue
        if wanted is not None and (home, away) not in wanted:
            continue
        prices = [_price(row, s) for s in ("H", "D", "A", ">2.5", "<2.5")]
        if None in prices:
            continue
        hg, ag = implied_goals(*prices)
        out[f"{home}-{away}"] = {
            "home": home, "away": away, "date": row.get("Date", ""),
            "home_goals": round(hg, 2), "away_goals": round(ag, 2),
            "home_cs": round(math.exp(-ag), 3), "away_cs": round(math.exp(-hg), 3),
        }
    return out, sorted(unknown)


# -------------------------------------------------------- goalscorer odds

def match_player(name, candidates):
    """The FPL player a bookmaker's spelling refers to, among the players
    of the two clubs in the match. None when it isn't clear.

    Tried in order, each only if it singles out one player: the same full
    name; the same web name; every word of the bookmaker's name in FPL's
    full name ("Bruno Fernandes" for "Bruno Borges Fernandes"); every word
    of FPL's full name in the bookmaker's ("Carlos Baleba Noom Quomah" for
    "Carlos Baleba"); FPL's web name inside the bookmaker's name ("Fatawu"
    in "Abdul Fatawu Issahaku"); then surname plus first initial."""
    k = B.norm(name or "")
    if not k:
        return None
    words = k.split()
    full = lambda e: B.norm(f"{e.get('first_name','')} {e.get('second_name','')}")
    web = lambda e: B.norm(e.get("web_name", ""))
    tests = (
        lambda e: full(e) == k,
        lambda e: web(e) == k,
        lambda e: set(words) <= set(full(e).split()),
        lambda e: bool(full(e)) and set(full(e).split()) <= set(words),
        lambda e: len(web(e)) > 3 and set(web(e).split()) <= set(words),
        lambda e: words[-1] in B.norm(e.get("second_name", "")).split()
        and words[0][:1] == full(e)[:1],
    )
    for test in tests:
        hits = [e for e in candidates if test(e)]
        if len(hits) == 1:
            return hits[0]["id"]
    return None


def parse_scorers(payload, candidates):
    """One match's goalscorer market -> {element id: implied chance}.

    The chance is the median across bookmakers of 1/price. It still holds
    the bookmaker's margin, which on this market is large, so read it as a
    ranking, not as a true probability."""
    prices, unmatched = {}, set()
    for book in payload.get("bookmakers", []):
        for market in book.get("markets", []):
            if market.get("key") != SCORER_MARKET:
                continue
            for o in market.get("outcomes", []):
                if (o.get("name") or "").lower() == "no":
                    continue
                who = o.get("description") or o.get("name")
                try:
                    price = float(o.get("price") or 0)
                except (TypeError, ValueError):
                    continue
                if price <= 1:
                    continue
                pid = match_player(who, candidates)
                if pid is None:
                    unmatched.add(who)
                else:
                    prices.setdefault(pid, []).append(price)
    return ({pid: {"p": round(median(1 / x for x in v), 3), "books": len(v)}
             for pid, v in prices.items()}, unmatched)


def scorers_due(prev, deadline, now):
    """Whether goalscorer odds are worth their credits right now."""
    if not deadline:
        return False
    hours = (deadline - now).total_seconds() / 3600
    if not 0 < hours <= SCORER_WINDOW_H:
        return False
    try:
        age = (now - datetime.fromisoformat(prev["scorers_pulled"])).total_seconds() / 3600
    except (KeyError, TypeError, ValueError):
        return True
    return age > (SCORER_FINAL_REFRESH_H if hours <= SCORER_FINAL_H else SCORER_REFRESH_H)


def pull_scorers(boot, key, deadline, look, verbose=True):
    """Anytime-goalscorer odds for the matches of the coming gameweek."""
    text, info = fetch(f"{ODDS_API}/events?" + urllib.parse.urlencode({"apiKey": key, "dateFormat": "iso"}), key)
    if text is None:
        print(f"  goalscorer odds: could not list matches ({info})")
        return None, None
    by_club = {}
    for e in boot["elements"]:
        by_club.setdefault(e["team"], []).append(e)
    short_to_id = {t["short_name"]: t["id"] for t in boot["teams"]}
    scorers, left, missed = {}, None, set()
    regions = list(SCORER_REGIONS)
    for ev in json.loads(text):
        try:
            kick = datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        if not deadline <= kick <= deadline + timedelta(days=5):
            continue
        home, away = club_of(ev.get("home_team"), look), club_of(ev.get("away_team"), look)
        if not home or not away:
            print(f"  goalscorer odds: unknown club in {ev.get('home_team')} v {ev.get('away_team')}")
            continue
        cands = by_club.get(short_to_id[home], []) + by_club.get(short_to_id[away], [])
        found, unmatched = {}, set()
        for region in list(regions):
            q = urllib.parse.urlencode({"apiKey": key, "regions": region, "markets": SCORER_MARKET,
                                        "oddsFormat": "decimal"})
            text, info = fetch(f"{ODDS_API}/events/{ev['id']}/odds?{q}", key)
            if text is None:
                print(f"  goalscorer odds: {home} v {away} failed in region {region} ({info})")
                continue
            left = info.get("x-requests-remaining", info.get("X-Requests-Remaining", left))
            found, unmatched = parse_scorers(json.loads(text), cands)
            if found:
                regions = [region]
                break
        scorers.update(found)
        missed |= unmatched
        if verbose:
            print(f"  goalscorer odds: {home} v {away}, {len(found)} players")
    if missed and verbose:
        print(f"  goalscorer odds: {len(missed)} names not matched to an FPL player, e.g. "
              + ", ".join(sorted(missed)[:5]))
    return scorers, left


# ------------------------------------------------------------- set pieces

def set_pieces(boot):
    """{element id: {"pen": 1, "fk": 2, "corner": 1}} for players FPL lists
    in a club's penalty, direct free-kick or corner order."""
    out = {}
    for e in boot["elements"]:
        duty = {k: e.get(f) for k, f in (("pen", "penalties_order"), ("fk", "direct_freekicks_order"),
                                         ("corner", "corners_and_indirect_freekicks_order")) if e.get(f)}
        if duty:
            out[e["id"]] = duty
    return out


# ------------------------------------------------------------------- pull

def _load(path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def pull(verbose=True):
    boot = B.get("bootstrap-static/")
    events = boot.get("events", [])
    nxt = next((e for e in events if e.get("is_next")), None)
    gw = nxt["id"] if nxt else None
    deadline = None
    if nxt and nxt.get("deadline_time"):
        deadline = datetime.fromisoformat(nxt["deadline_time"].replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    look = club_lookup(boot)
    prev = _load(ODDS)
    if prev.get("gw") != gw:
        prev = {}
    # Only this gameweek's matches count, as FPL lists them.
    teams = {t["id"]: t["short_name"] for t in boot.get("teams", [])}
    fx = B.get(f"fixtures/?event={gw}", optional=True) if gw else None
    wanted = {(teams.get(f.get("team_h")), teams.get(f.get("team_a"))) for f in fx or []} or None
    if wanted:
        prev["matches"] = {k: m for k, m in (prev.get("matches") or {}).items() if (m["home"], m["away"]) in wanted}

    out = {"gw": gw, "pulled": now.isoformat(), "matches": prev.get("matches", {}),
           "matches_pulled": prev.get("matches_pulled"),
           "scorers": prev.get("scorers", {}), "scorers_pulled": prev.get("scorers_pulled"),
           "credits_left": prev.get("credits_left")}

    text, info = fetch(FIXTURES_CSV)
    if text is None:
        print(f"  match odds: football-data.co.uk not reachable ({info}); keeping the last copy")
    else:
        matches, unknown = parse_match_odds(text, look, wanted)
        if unknown:
            print("  match odds: clubs not recognised: " + ", ".join(unknown))
        if matches:
            out["matches"], out["matches_pulled"] = matches, now.isoformat()
        if verbose:
            print(f"  match odds: {len(matches)} Premier League matches")

    key = os.environ.get("ODDS_API_KEY", "").strip()
    if not key:
        if verbose:
            print("  goalscorer odds: skipped, ODDS_API_KEY is not set")
    elif scorers_due(prev, deadline, now):
        scorers, left = pull_scorers(boot, key, deadline, look, verbose)
        if scorers:
            out["scorers"] = {str(k): v for k, v in scorers.items()}
            out["scorers_pulled"] = now.isoformat()
        if left is not None:
            out["credits_left"] = left
            if verbose:
                print(f"  goalscorer odds: {left} credits left this month")
    elif verbose:
        print("  goalscorer odds: not due (fetched near each deadline to save credits)")

    out["set_pieces"] = {str(k): v for k, v in set_pieces(boot).items()}
    ODDS.write_text(json.dumps(out))

    # What was known before the deadline, kept for a later walk-forward test.
    if gw and (deadline is None or now < deadline):
        hist = _load(HISTORY)
        hist[str(gw)] = {"at": now.isoformat(), "matches": out["matches"],
                         "scorers": out["scorers"], "set_pieces": out["set_pieces"]}
        HISTORY.write_text(json.dumps(hist))
    return out


def main():
    ap = argparse.ArgumentParser(description="Bookmakers' odds and set-piece duty for the brief.")
    ap.add_argument("--pull", action="store_true", help="fetch and write odds.json")
    ap.add_argument("--print", dest="show", action="store_true", help="show what odds.json holds")
    ap.add_argument("--home", help="override the data directory")
    a = ap.parse_args()

    global HOME, ODDS, HISTORY
    if a.home:
        HOME = Path(a.home)
        ODDS, HISTORY = HOME / "odds.json", HOME / "odds_history.json"
    HOME.mkdir(parents=True, exist_ok=True)

    data = pull() if a.pull else _load(ODDS)
    if a.show or not a.pull:
        if not data:
            print("No odds.json yet. Run with --pull.")
            return
        print(f"GW{data.get('gw')}, pulled {data.get('pulled', '?')[:16]}")
        for m in data.get("matches", {}).values():
            print(f"  {m['home']:>4} {m['home_goals']:.2f} - {m['away_goals']:.2f} {m['away']:<4} "
                  f"clean sheet {m['home_cs']:.0%} / {m['away_cs']:.0%}")
        print(f"  goalscorer odds for {len(data.get('scorers', {}))} players, "
              f"set-piece duty for {len(data.get('set_pieces', {}))}")


if __name__ == "__main__":
    main()
