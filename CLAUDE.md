# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A read-only Fantasy Premier League assistant for the 2026/27 season. Python scripts read the public FPL API: a daily brief, a league tracker and an expected points model, plus a bookmakers' odds fetcher and a season replay. GitHub Actions run them daily and post the brief as an issue, where five Claude agents answer in the thread. Nothing ever writes to FPL.

## Running

Python 3.9+, stdlib only — no dependencies, no virtualenv, no build step.

```bash
# First run — creates ~/.fpld/config.json
python3 fpld_brief.py --init

# Daily brief
python3 fpld_brief.py --print

# Look up FPL's exact spelling for a player name
python3 fpld_brief.py --find odegaard

# League sync + report (needs at least GW1 scored)
python3 fpld_league.py --sync --report

# Verify IDs before the season starts
python3 fpld_league.py --peek

# Expected points model — one-off pull + train (~5 min first time)
python3 fpld_xpts.py --pull --train

# Score the model over three past seasons (~15 s after the first download). Run before and after changing it.
python3 fpld_xpts.py --backtest

# Predict with league-differential context
python3 fpld_xpts.py --predict --league

# Full-season fixture difficulty grid
python3 fpld_brief.py --fixtures

# Replay the season under different transfer thresholds (~1 min, read-only)
python3 fpld_replay.py

# The call's one-week rule against the multi-gameweek plan, this season and three past ones (~9 min)
python3 fpld_replay.py --plan

# The gameweek being played: your points so far and the league as it stands
python3 fpld_live.py --print

# Deadline safety net: the team FPL will play if nothing changes, against today's flags and the call
python3 fpld_check.py

# How the brief's price rise and fall guesses have done, from data/price_log.json
python3 fpld_brief.py --price-check

# Bookmakers' odds and set-piece takers for the brief (run before the brief)
python3 fpld_odds.py --pull --print
```

Override the data directory with `FPLD_HOME` env var or `--home` flag. Default is `~/.fpld/`.

Tests: `python3 test_fpld.py` (plain assertions, no framework). There is no linter configured.

## Architecture

**`fpld_brief.py`** — daily brief pipeline:
- `get()` fetches from the FPL API (stdlib `urllib`, 0.4s pacing, SSL context)
- `build()` transforms bootstrap + fixtures into a player model with fixture-difficulty runs over a configurable horizon
- `squad_of()` resolves your 15: `squad_override.json` if one is recorded for the upcoming gameweek, else the API picks endpoint (last scored gameweek), else `squad_fallback` names in config (matched accent-insensitively via `norm()`)
- `--squad-swap "Out>In"` / `--squad-set` / `--squad-show` / `--squad-clear` maintain `squad_override.json` offline from `players.json` and `brief.json`. The API cannot see transfers made since the last deadline; the override is how the brief and the agents learn about them. It is tied to one gameweek and ignored afterwards.
- `squad_state()` derives free transfers (replayed from `entry/{id}/history/`), bank and chips left; the override's `--ft`/`--bank` win when given. Shown in the brief's "Squad state" section and fed to the 5-GW plans.
- `score()` is the fallback transfer heuristic: form 32%, fixtures 28%, points-per-million 22%, threat/defence 18%, scaled for blanks. Replaced by xPts when a model is available.
- `captain_score()` is a separate ceiling-based ranking (no price term), also replaced by xPts when available
- `load_xpts()` loads ML predictions from `xpts_predictions.json` if present — the brief auto-switches to xPts for proposals and captaincy
- `recommend()` computes one call per gameweek and `render_call()` prints it as "The call": `recommend_transfers()` (a move must add enough xPts to your best XI over the horizon — 2.0 with one free transfer, 1.0 with two or three, 6.0 for a hit, and hits only in AGGRESSIVE/SWING), `best_xi()` and bench order, and `pick_captain()` (SHIELD/SAFE take the template, i.e. the rivals' most-captained player from `league.db`; BALANCED takes top xPts; AGGRESSIVE goes off-template within 0.5; SWING within 1.5). These thresholds are the playbook's rules in code — change them together.
- `plan_transfers()` plans transfers together over the gameweeks `by_gw` covers ("Transfer plan" in the brief, `plans` in `brief.json` as `plan` and `alternative`). It is a beam search (deterministic; `PLAN_BEAM` wide) over roll, one move or two each week, tracking bank (`sell()`), free transfers and hits. Each week is scored by `week_score()` (that week's best XI, captain doubled, 0.15 for the outfield bench) less 4 a hit. A move is allowed only when its gain over the rest of the plan clears the same `TRANSFER_BARS` the call uses, so the plan cannot make a move the playbook would refuse. It does not replace the call: `recommend_transfers()` is still what is logged and graded, and the brief says when the two open differently. `fpld_replay.py --plan` found no difference in points between them.
- `chip_plan()` values each unused chip in each visible gameweek ("Chip planner", `chips` in `brief.json`): Triple Captain is the captain's xPts again, Bench Boost the bench's, Free Hit comes from `free_hit_row()`, Wildcard is the best squad for the rest of the visible weeks against the plan's squads (so it understates). When the set expires inside the visible weeks, chips are assigned one a gameweek to maximise the total, with this week needing to win by `CLOSE`. Otherwise every chip is held, and a double (Bench Boost, Triple Captain) or blank (Free Hit) in view is flagged as `consider`, not played. The dial is not applied to chips.
- `free_hit_plan()` runs while a Free Hit is unused: for each gameweek before the chip expires, `free_hit_squad()` builds the best legal 15 the budget can buy for that week alone (per-gameweek xPts come from `by_gw` in `xpts_predictions.json`) and compares it with your own best XI. It says play now only when this week beats every later week by more than 0.5, or when it is the last week. Shown as "Free Hit planner" in the brief and `free_hit` in `brief.json`.
- `title_race()` simulates the rest of the season for the mini-league and reports each manager's chance of finishing first ("Title race" in the brief, `title_race` in `brief.json`). Gameweeks inside the horizon are drawn player by player from `by_gw` xPts (gamma, variance = `dispersion` × mean, where `dispersion` is measured in `walk_forward()`), so shared players cancel. Later gameweeks use each manager's season form against the league from `league_state()`, shrunk by how much of the spread between managers exceeds luck. Weekly scores are rebuilt from `picks` × `player_gw` less hits; the `standings.event_total` column is not reliable. First-set chips each manager still holds (`chips_held()`, from `entry_gw.chip`; your own from `squad_state()`) are played by `race_chips()` in their best weeks in view up to GW19, one a gameweek: Triple Captain counts the captain three times, Bench Boost counts the bench, Free Hit fields `free_hit_squad()` for that week on the rival's squad value plus bank. Each rival captains last gameweek's captain while he is in their XI (right 56 times in 70 over GW2-15), else their top pick. Wildcards, the second set from GW20 (the same for everyone) and future transfers are not modelled. It informs the reader; `dial()` still sets the mode.
- "Title chance by decision" (`decisions` in `title_race` in `brief.json`): `race_decisions()` lists the call, rolling (or the best move when the call rolls), the next `RACE_MOVES` single transfers from `move_options()` and `RACE_CAPTAINS` other captains; `title_race(..., decisions=)` scores every one on the same simulated seasons, so each row's difference from the call (with its standard error, about 0.3 points) comes from the decision, not from luck. A captain counts for the next gameweek only. It does not change the call: that would change the playbook's rules, and needs testing in `fpld_replay.py` by titles won rather than points.
- `log_decision()` writes each gameweek's call to `decisions.json`; `--review` grades it against what you did (`grade_decision()`), stores it in `scorecard.json` and prints the season scorecard. The headline is the whole week: `call_team()` scores the call's transfers, XI, bench order and captain by FPL's rules (auto-subs from `event/{gw}/live/` minutes, vice-captain, hits) against your points after hits. Weeks where you played a chip, or where the call was looking at a different squad, are shown but left out of the season total.
- `model_check_lines()` adds "Is the model honest?" to the board report: the calibration bands saved by `walk_forward()` (the chance of an hour against how often it happened, predicted points against points scored), read from `_maturity.validation.calibration` in `xpts_predictions.json`.
- `--review` writes the board report once a gameweek's matches are all played: `board_report_lines()` adds the league's week, the gap to the leader split by `gap_parts()` into players only one side fielded, captaincy and hits (the parts sum to the gap exactly), and the title chance now against a week ago from `title_race.json`. It reads `league.db`, so the league sync must run first.
- The scorecard is three-way. The coach and manager end a gameweek decision with a hidden `<!-- fpld-pick {...} -->` line (rule 8 in `docs/agent-rules.md`); `.github/scripts/collect_picks.py` gathers those from bot comments into `agent_picks.json`; `agent_pick_for()` takes the last one before the deadline and `grade_agent()` scores its captain and transfers next to the brief's call and what you did, including the weeks the staff overruled the brief.
- `load_facts()` and `apply_facts()` take the scout's typed facts (rule 9 in `docs/agent-rules.md`: the chance a player starts, with a dated source, in a hidden `<!-- fpld-facts {...} -->` line that `.github/scripts/collect_facts.py` gathers into `scout_facts.json`). `check_fact()` drops any without a matching player, a source or a date within seven days. Each valid fact replaces the model's `p_play` for the gameweeks it covers, inside `load_xpts()`, so the call, the Free Hit planner and the title race are all computed from it; the brief lists them under "Scout's facts" (`facts` in `brief.json`). `--recall` recomputes the call from new facts without rewriting the day's brief; the `recall` job in `daily.yml` runs it after the scout and posts the result. The agents state facts and explain; they do not change the call any other way.
- `availability()` gathers what is known about who will play without a web search: FPL's status and news for the squad and every flagged player, each squad player's minutes in his last six matches from `xpts.db` (`recent_minutes()`), and the model's `p_play`. Shown as "Availability and minutes" and in `brief.json` under `availability`. The scout reports from it first, because web search in the GitHub runner has returned only old-season pages.
- `calendar()` (in `build()`, as `model["calendar"]`) lists blank and double gameweeks from the next one to GW38 from FPL's fixtures, plus matches with no gameweek ("waiting for a date": postponed or moved for a cup tie, each a future double), and the next `CAL_GRID` gameweeks fixture by fixture for the app's Transfers tab. `state.json` keeps yesterday's, and `calendar_changes()` says what moved overnight. Shown as "Blank and double gameweeks" in the brief and `calendar` in `brief.json`. `chip_plan()` names a double (Bench Boost, Triple Captain) or blank (Free Hit) beyond the model's weeks when it holds a chip.
- `diff()` compares today's model against `state.json` to detect overnight price changes, flag changes and calendar changes
- `log_prices()` checks the price guesses before anything relies on them. Each morning (only when the last snapshot is from an earlier day, since prices change overnight) it writes to `price_log.json` each player's net transfers at the last brief (`state.json` keeps `net`), his net now, the change in price and ownership, for anyone past `PRICE_FLOOR` either way or whose price moved. `--price-check` (`price_check()`) scores "net past a threshold means a change tonight" at each of `PRICE_RULES`. Logging started 19 Dec 2026; nothing uses it yet.
- `dial()` computes the risk mode (SHIELD/SAFE/BALANCED/AGGRESSIVE/SWING) from points-behind and gameweeks-left

**`fpld_league.py`** — stateful league tracker:
- Stores all rival squads, captains, transfers, and chips in SQLite (`~/.fpld/league.db`)
- `sync()` fetches bootstrap, league standings (paginated), and per-manager picks for each scored gameweek (fetched once, then cached)
- `league_eo()` computes effective ownership within the league (captains count double)
- `snoop_transfers()` fetches each rival's transfer history from the API and stores in `transfer_history` table
- `report()` generates: table, rival grid (≤8 managers), head-to-head diffs, recent rival activity (3-GW transfer patterns), rival moves, exposure/edge, league differentials, EO-aware captain recommendation, season tracker (captain hit rate, bench leak, transfer ROI), chip ammunition per rival, captaincy split, chip history
- API requests are rate-limited with `PAUSE = 0.4` — do not remove this

**`fpld_xpts.py`** — expected points model:
- `pull()` fetches `element-summary/{id}/` for every player and replaces that player's rows for the season (one row per fixture, so double gameweeks are kept). `--pull-if-stale` pulls only when a gameweek has finished since the last one, or when stored rows lack the starts flag or belong to a finished gameweek fetched half played. Rows for a match not yet played hold zeros; `load_rows()` and the brief's `recent_minutes()` leave them out (a played match has someone on 90 minutes), so nobody is read as having missed a game that has not kicked off.
- The model is `xPts = P(plays 60+) × E[points | 60+] + P(cameo) × E[points | cameo]`. The two chances (`chances()`: plays at all, plays an hour) are linear fits on `Context.appearance()`: starts and minutes over his last one, three and six matches and the season, matches missed in a row, and whether he came off the bench last time. E[points | 60+] is one ridge regression pooled across positions (position intercepts, plus clean-sheet and xGI terms that differ by position), fitted on appearances of an hour or more; a cameo is worth its position's average. Pure Python — no numpy/sklearn. Predictions carry `p_play` and `p_start` (the hour); the scout's facts replace `p_start`.
- `Context(rows, gw)` builds every feature from rows before `gw` only. Do not add a feature that reads `player_meta` season totals or bootstrap form/PPG for a past gameweek: that is the leak the previous model had.
- `pull_history()` downloads three past seasons (`HISTORY_SEASONS`) from Vaastav Anand's public FPL dataset on GitHub into `~/.fpld/history/` when the model trains; the files are not committed. `history_base()` reduces them to summed statistics (`summarise()`: a tally for the appearance model, moments for the ridge) that `fit(samples, base)` adds to this season's. Each past season builds its features from its own earlier weeks only, because player ids are reused between seasons. If the download fails the model trains on this season alone.
- Each player starts a season as the player he was the season before. FPL renumbers players every summer, so `load_priors()` follows them by their permanent `code` (each past season's `players_raw.csv`; this season's codes are kept in the `player_code` table by `save_codes()`), and `season_record()` sums what they did. `Context(rows, gw, prior)` uses it as the prior for points per appearance, xGI and ICT, and as three fading features in the chance of playing. 2022-23 (`PRIOR_SEASON`) is downloaded only for this. Backtested with earlier seasons in the fit: error down 0.012 over GW3-8 (better in 9 of 12 weeks), 0.003 over GW9-19, level after that. `fpld_replay.py` does not use it.
- `walk_forward()` fits on gameweeks before g and predicts g, for each g, and compares with a last-four-gameweeks average. It also tallies calibration (`calibration` in its result): what the model said in each band against what happened. `train()` saves the result; the model is "mature" only if its walk-forward RMSE beats that baseline over at least three test gameweeks of this season. With past seasons in the fit the first test week is GW3, without them GW6.
- `backtest()` (`--backtest`) walks forward through each past season as if it were the current one. About a hundred test gameweeks can tell two models apart where this season's handful cannot; use it before changing features.
- `predict_all()` produces xPts per player for next GW and 5-GW horizon, scaled by `availability()` for flagged players. Saved to `xpts_predictions.json` (with `_maturity` metadata, including the validation numbers). The brief ranks by xPts only when the file says the model is validated; otherwise heuristic scores rank proposals and xPts appear as a reference column.
- `differential_xpts()` adjusts predictions using league EO: high-EO players are worth less (everyone benefits), low-EO players are where you gain ground.
- Data stored in `~/.fpld/xpts.db` (SQLite): `player_gw_detail` (one row per player per fixture), `player_meta`, `player_history` (FPL's season totals; not used for training).

**`fpld_replay.py`** — replays past gameweeks for every squad in the league under `recommend_transfers()` with different `TRANSFER_BARS`, refitting the model walk-forward each week. Use it before changing the thresholds; it also reports whether moves delivered the gain the rule saw. `--plan` (about nine minutes) plays the call's rule against the first week of `plan_transfers()` for your league's squads this season and ten made-up squads in each downloaded past season (`made_up_squads()`, with each week's real prices from `season_prices()`). Run on 13 Dec 2026 over 36 squads, the two were level (plan minus call +0.04 points a gameweek, ± 0.81), so the call stays the one-week rule and the plan is shown for timing only.

**`fpld_live.py`** — the gameweek being played, written to `live.json`. The brief always looks at the next deadline, so from a deadline until that gameweek's last match this is the only view of the one in play. `score_team()` scores FPL's own picks as they stand: a starter is replaced only once his club's matches are over and he has no minutes, by the first substitute not himself out who keeps the formation legal; the vice-captain takes the armband only when the captain is out; Bench Boost and Triple Captain come from the picks' multipliers. `build()` adds the fixtures and a league table (each side's total before the deadline plus this week's points less hits). About ten requests, no model. A finished gameweek is written once and then left alone.

**`fpld_check.py`** — the deadline safety net, written to `check.json` (and `check.md` when something needs doing). The public API shows a gameweek's picks only after its deadline, and pending changes need a login this project never asks for, so it checks the line-up from the last deadline (FPL carries it forward), with each transfer recorded in `squad_override.json` put in the sold player's slot by position (`apply_transfers()`). `check()` flags, most urgent first: a sold captain, a starter or armband who is injured, suspended or has no match (fix), a doubt at 75% or under or a model chance of starting under 50% (check), and differences from the call: captain, an unrecorded transfer, who it would start (note). The `recall` job in `daily.yml` runs it after the scout and posts `check.md` on the brief issue on deadline day; the Office shows the fix and check items.

**`fpld_odds.py`** — outside information, written to `odds.json` and shown in the brief as "Bookmakers and set pieces" (`outside` in `brief.json`). Match odds come from football-data.co.uk (no key); `implied_goals()` turns win/draw/win and over/under 2.5 prices into each side's expected goals and clean-sheet chance. Anytime-goalscorer odds come from The Odds API when `ODDS_API_KEY` is set, and `scorers_due()` limits them to a few pulls per gameweek because the free plan has 500 credits a month. Set-piece duty is FPL's own order from bootstrap. Match odds are kept only for matches FPL lists in the gameweek (`fixtures/?event=`): football-data's file can hold last weekend's games for days. None of it feeds the xPts model or the call: match odds were tested walk-forward and did not improve player predictions, and the other two have no history yet. The last snapshot before each deadline is kept in `odds_history.json` so they can be tested later. The key travels in the request URL, so never print a URL from this file.

**`.github/`** — `daily.yml` runs league sync, xPts, then the brief (in that order, so the brief reads today's predictions), opens the issue, and runs the scout and coach. It is scheduled hourly because GitHub starts scheduled runs many hours late; `.github/scripts/gate.py` lets through the first run of the day and one run 1 to 3.5 hours before each deadline (it compares `written` in `brief.json` with the deadline), and a `concurrency` group keeps runs from overlapping. The wake-ups the gate turns away run the `live` job instead, which runs `fpld_live.py` and commits `data/live.json` only when it changed; that is the app's match-day refresh. Before the scout's prompt is built, `fetch_news.py` reads RSS and Atom feeds (BBC and Fantasy Football Scout) into `context/news.md` (dated items naming squad players, plus team news from the Premier League and FPL feeds; a feed that fails is skipped), because the scout's web search in the runner returns old-season pages. `pages.yml` publishes `web/` to GitHub Pages after the daily run and after any staff reply; before building it runs `collect_notes.py`, which saves a short version of each staff report from the brief issues to `data/staff_notes.json` for the app's inbox (not committed). `record.yml` answers a `/done` comment with `record_done.py`, which records a transfer in `data/squad_override.json` without a model. `claude-*.yml` answer slash commands on the issue; each first runs `.github/scripts/thread_context.py`, which writes the whole comment thread and its images to `context/thread.md`, and ends with `post_reply.py`, which posts the answer or a failure notice. Agents may write only `data/squad_override.json`; a workflow step commits it. Prompts are not written in the workflows: `.github/scripts/build_prompt.py` assembles them from the role file in `.claude/agents/fpl-<role>.md` and the shared rules in `docs/agent-rules.md`, so local agents and GitHub agents get the same instructions. Edit those files, not the YAML. In CI `~/.fpld` is a symlink to `data/`, so the paths in the role files hold in both places.

**`web/`** — a Next.js app (TypeScript, React, no database) that shows the same data as six tabs in a 90s skin: Office, Team, Transfers, League, Board room, Staff room. It reads `data/brief.json`, `data/briefs/review-latest.md` and `config.json` from the filesystem at build time and writes nothing. `scripts/portraits.mjs` draws each named player's portrait from fixed parts (it measures his Premier League photo to choose them; output in `public/portraits/`, not committed, corrections in `portraits.overrides.json`), using each player's `code` from `players.json`; the Transfers tab reads `shortlists` and `calendar` and the Team tab `incoming` from `brief.json`. When `data/live.json` holds the gameweek before the brief's, every tab has two views switched from the header (`ViewSwitch`, which sets `data-view` on `<html>`; CSS shows `.only-live` or `.only-next`): the gameweek in play (`LiveViews.tsx`: Office, Team and League) and the next one. It opens on "in play" until the last match is over. `src/lib/lineup.ts` (formation rule, swaps, armbands) and `src/lib/view.ts` are pure and tested with `npm test`; colours and typefaces are CSS variables under `data-skin` in `src/app/globals.css`, with two skins ('98, the default, and Touchline) picked by `SkinSwitch` in the header and kept on the device. The stdlib-only rule is for the Python scripts, not this folder. Run it with `cd web && npm install && npm run dev`.

**`server/`** — the manager's door, a stdlib-Python service run on Railway (`server/README.md` has the setup). The public site is read-only. Signing in with GitHub lets in only `OWNER`, and then `POST /api/ask` posts a question on the open brief issue as the owner (`/coach …`, so the staff workflows answer it), `GET /api/replies` reads their answers, and `POST /api/done` records a transfer as `/done Out>In`. The GitHub token and OAuth secret live in Railway's variables. Sessions are HMAC-signed with `SESSION_SECRET`, handed to the site in the address fragment and kept in local storage. The app's Staff room tab (`StaffRoom.tsx`, `src/lib/whatif.ts`) lets the owner pick players out and in, see the model's xPts per gameweek from `all_players` in `brief.json`, and ask a member of staff. It is read-only unless `NEXT_PUBLIC_FPLD_API` (the repo variable `FPLD_API_URL`) is set at build time.

**`config.json`** — contains `team_id`, `league_id`, `horizon`, `watchlist`, and optional `squad_fallback`. IDs are public. The repo copy has real IDs filled in.

## Key design decisions

- The FPL API is undocumented and field names change between seasons. If a stat reads zero across the board, a field was likely renamed.
- `norm()` handles accent-insensitive matching (Ødegaard → Odegaard, Dúbravka → Dubravka) using Unicode decomposition plus a manual transliteration table for Nordic/special characters.
- Selling price isn't exposed by the API, so `purchase_prices()` rebuilds what you paid: the latest transfer in from `entry/{id}/transfers/` (Free Hit weeks skipped), or the first-gameweek value from `element-summary` for original picks (cached in `purchase_prices.json`). `sell_price()` applies FPL's rule (half of any rise, rounded down). Every budget uses `sell(p)`: transfers, plans, options and the Free Hit planner. A player recorded with `--squad-swap` since the last deadline is taken at today's price.
- Price-change pressure uses net transfers as a proxy — FPL's real formula is private.
- The playbook (`docs/playbook.md`) defines the risk-dial mechanic and chip strategy that the scripts implement. The dial logic in code must stay consistent with the playbook thresholds.
