# fpld

**New ownership. New era.**

Welcome to the club. You've just taken over a Fantasy Premier League side, and you've brought in a full backroom staff to make sure you win the mini-league. No half measures.

The operation runs itself: a daily pipeline reads the FPL API, tracks your rivals, trains a machine learning model, and posts a briefing to your phone every morning. Before each deadline, the staff assembles and gives you a plan. You just make the call.

Nothing ever writes to FPL. Every move is yours to confirm.

---

## Meet the staff

### Gaffer — *The Manager*

> "I see the big picture. While the coach worries about Saturday, I'm thinking about the next five gameweeks. When the scout brings me a name, my first question isn't *is he good?* — it's *when do we bring him in, and who makes way?* I sequence the transfers, time the chips, and make sure we're not scrambling at the deadline because we burned our free transfers on impulse buys in GW3."

Runs the full pre-deadline operation. Chains the staff together, reviews the computed transfer plan and chip planner, and delivers the final brief. Thinks in windows, not weeks.

`fpl-manager` · Opus · 30 turns

---

### Pep Talk — *The Coach*

> "The gaffer handles the transfer window. I handle matchday. Who starts, who's benched, who wears the armband. I read the risk dial and I commit — no hedging, no *it depends*. You ask me who to captain, you get a name and a reason, not a shortlist with caveats."

Makes concrete gameweek decisions: formation, starting XI, captain, bench order, and whether this is the week for a chip. Follows the playbook religiously.

`fpl-coach` · Opus · 15 turns

---

### Radar — *The Scout*

> "I'm out there every day, watching, reading, listening. Press conferences, training photos, community chatter. When someone says *is Shaw fit?*, I don't guess — I go and find out. I bring you a verdict: buy, hold, or avoid. With receipts."

Researches individual players on demand. Checks fitness, form, expected minutes, ownership trends, and what the FPL community is saying. Returns a structured scouting report.

`fpl-scout` · Sonnet · 12 turns

---

### Dossier — *The Analyst*

> "I know what your rivals had for breakfast. Who they transferred in, who they captained, which chips they've burned. While you're watching the match, I'm watching *them*. That differential edge you're sitting on? I'm the one who spotted that three of your rivals just sold the same player."

Rival intelligence specialist. Tracks league effective ownership, transfer patterns, captaincy splits, and chip ammunition. Tells you where you're exposed and where you have an edge that nobody else sees.

`fpl-analyst` · Sonnet · 12 turns

---

### Moneyball — *The Quant*

> "I don't do feelings. I do features, coefficients, and residuals. The model trains on real per-gameweek FPL data — form, fixture difficulty, home advantage, xGI, minutes, price — and spits out expected points for every player in the game. When the model says a 5.0m midfielder is projected higher than a 12.0m premium, that's not a bug. That's an edge."

Manages the xPts pipeline. Pulls per-gameweek data, fits the model (chance he plays an hour × expected points if he does, plus a little for a cameo), scores it walk-forward against a naive baseline so an unproven model can't make decisions, and produces league-differential xPts — predictions adjusted for *your* mini-league's ownership, not the global template.

`fpl-quant` · Opus · 15 turns

---

## How the operation runs

### Every morning, and again before each deadline

The daily pipeline fires automatically via GitHub Actions. The workflow wakes every hour, because GitHub starts scheduled runs late; it writes the first brief of the day from 05:00 UTC and one more 1 to 3.5 hours before each deadline, when team news is out:

1. **Brief** — prices, injuries, fixture flags, transfer proposals, captain shortlist
2. **League sync** — rival squads, transfers, chips, EO
3. **xPts predict** — fresh predictions (data is pulled once each gameweek finishes; the model refits and re-validates on every run)
4. **Board report** — after each gameweek: the league table, why you trail or lead, how your decisions did, and where your title chance moved
5. **Transfer plan and chip planner** — transfers planned together over the next five gameweeks, and what each unused chip is worth in each of them
6. **Title race** — your chance of winning the mini-league, from a simulation of the rest of the season
7. **Free Hit planner** — while the chip is unused: what it is worth in each remaining gameweek, and the squad to play
8. **Bookmakers and set pieces** — each match's expected goals and clean-sheet chances from bookmakers' odds, goalscorer prices near a deadline (needs a free `ODDS_API_KEY` secret from the-odds-api.com), and who is on penalties, free kicks and corners

A GitHub Issue appears on your phone with the full brief. Claude reads it and scouts any flagged players autonomously.

### Before each deadline

The daily pipeline auto-detects when the next GW deadline is within 24h. It labels the issue as a **deadline-pack**, the scout runs deeper checks, and the coach auto-posts a recommended team sheet. No hardcoded crons — it handles midweek GWs, rescheduled deadlines, everything.

### While a gameweek is being played

The brief turns to the next deadline as soon as one passes. Until that gameweek's last match is over, the hourly wake-ups that write no brief run `fpld_live.py` instead: your points so far, who has still to play, substitutions as they would fall now, and the league table with this week's points added. The app shows it as "in play", next to the "next" gameweek, with a switch in the header. It is a snapshot stamped with its time, refreshed about every hour or two, not a live feed.

On deadline day, after the scout has reported, `fpld_check.py` checks the team FPL will play if you change nothing: your line-up from the last deadline, with any transfer you recorded with `/done` put in the sold player's place. If a starter or either armband is injured, suspended, doubtful or has no match, or the model doubts he starts, it comments on the brief issue, and the Office shows it. FPL doesn't show changes made since the last deadline without logging in, which this project never does, so if you've already fixed something it flags, ignore it.

### Every evening at 21:00 UTC

A price alert checks if any squad or watchlist player is near a price rise or fall. If so, Dossier comments on the open issue: *"Saka about to rise (net +185k transfers). Act before ~02:30."*

### Talk to your staff

Comment on any daily-brief or deadline-pack issue to get a response from the right staff member:

| Command | Who answers | What they do |
|---|---|---|
| `/scout Palmer` | Radar | Web research — fitness, form, community sentiment, verdict |
| `/coach pick my team` | Pep Talk | Starting XI, captain, bench order, chip decision |
| `/gaffer should I take a hit?` | Gaffer | Transfer sequencing, 5-GW planning, chip timing |
| `/analyst who's gaining on me?` | Dossier | Rival intel, league EO, differential edges |
| `/quant compare Salah vs Palmer` | Moneyball | xPts side-by-side, model health, value picks |
| `/claude anything` | Gaffer (catch-all) | Routes to the right person or answers directly |
| `/done` or `/done Calafiori>Hill` | No model | Records the transfer you made, so the next brief and the staff use your real squad. `/done` alone records the call's transfer; `/done ft=1 bank=0.4` corrects the numbers |

Each command triggers a GitHub Action that runs Claude with web access. Responses appear as comments from the staff member's bot identity (`fpld-radar[bot]`, `fpld-coach[bot]`, etc).

Commands work on any issue labelled `daily-brief`, `deadline-pack`, or `scout-report`. To make any issue staff-interactive, add one of these labels.

---

## Quick start

Python 3.9+, no dependencies.

```bash
# First run
mkdir -p ~/.fpld && cp config.json ~/.fpld/
python3 fpld_brief.py --print          # today's brief
python3 fpld_brief.py --find odegaard  # check FPL's spelling

# League intel (needs GW1 scored)
python3 fpld_league.py --sync --report

# ML model
python3 fpld_xpts.py --pull --train    # one-off: ~5 min
python3 fpld_xpts.py --predict --league
```

### Run it on GitHub

1. Fork or push this repo (private is fine — `config.json` holds only public IDs)
2. **Update `config.json`** with your own `team_id` and `league_id` (from your FPL URLs)
3. Settings > Actions > General > Workflow permissions > **Read and write**
4. Settings > Pages > Source > **GitHub Actions**
5. Give the agents a way to call Claude (Settings > Secrets and variables > Actions). With a Claude Pro or Max subscription, run `claude setup-token` on your own computer and save the token it prints as the `CLAUDE_CODE_OAUTH_TOKEN` secret: the agents then count against your subscription's usage limits. Otherwise add an `ANTHROPIC_API_KEY` secret from the Claude Console, which is billed per token from prepaid credits. When both are set, the token is used.
6. Actions tab > *FPL daily brief* > **Run workflow**

This gives you the full daily pipeline (brief, league sync, xPts, scout). The slash commands will work with `github-actions[bot]` as the commenter.

### Staff bot identities (optional)

To have each persona comment as its own bot (`fpld-radar[bot]`, `fpld-coach[bot]`, etc), create a GitHub App per persona:

1. Go to Settings > Developer settings > GitHub Apps > **New GitHub App**
2. Name it (e.g. `fpld-radar`), give it **Issues: Read & write** permission
3. Install it on your repo
4. Note the **App ID** and generate a **Private Key**
5. Add both as repo secrets:

| Persona | App ID secret | Private Key secret |
|---|---|---|
| Radar (scout) | `RADAR_APP_ID` | `RADAR_PRIVATE_KEY` |
| Pep Talk (coach) | `COACH_APP_ID` | `COACH_PRIVATE_KEY` |
| Gaffer (manager) | `GAFFER_APP_ID` | `GAFFER_PRIVATE_KEY` |
| Dossier (analyst) | `DOSSIER_APP_ID` | `DOSSIER_PRIVATE_KEY` |
| Moneyball (quant) | `QUANT_APP_ID` | `QUANT_PRIVATE_KEY` |

Without these, everything still works — comments just come from `github-actions[bot]` instead.

Every run commits to `data/`, so you get a permanent history. By March you can `git log data/` and see exactly what your squad looked like in GW12.

---

## What lands on your phone each morning

**The brief** (`data/briefs/YYYY-MM-DD.md`)
- Deadline countdown and risk-dial mode
- Overnight injury flags and price changes for your squad and watchlist
- Double and blank gameweek alerts
- Price watch — players near a rise or fall
- Your 15 mapped across the next five fixtures
- Three proposed replacements with xPts
- Captain shortlist with EO context

**The league report** (`data/reports/league-YYYY-MM-DD.md`)
- League table with your gap
- Rival grid — per-manager matrix of split picks
- Head-to-head diffs for every rival ahead of you
- Rival transfers this week
- Your exposure (what they own that you don't)
- Your edge (what you own that they don't)
- Captaincy split and chip ammunition per rival

The last four are the point. Global ownership tells you what the world does. League EO tells you about the people who can actually beat you.

---

## The fine print

- **The FPL API is undocumented.** Field names change between seasons. If a stat reads zero across the board, something got renamed.
- **Selling price isn't exposed.** Budget maths uses current price and drifts once players rise.
- **xPts is a model, not a crystal ball.** It only ranks proposals and captains once it has beaten "average of his last four gameweeks" out of sample, and the brief prints that comparison. Weekly FPL points are mostly noise; treat small gaps as ties.
- **Past seasons come from a public dataset.** The model also trains on three earlier seasons from Vaastav Anand's [FPL Historical Dataset](https://github.com/vaastav/Fantasy-Premier-League) (MIT licence), downloaded to `~/.fpld/history/` when it trains and not committed here. `python3 fpld_xpts.py --backtest` scores the model over them. The same dataset says what each player did last season, which is his starting point until this season's matches take over.
- **Transfers made since the last deadline are invisible to the API.** Record them with `--squad-swap` (or tell any agent on the issue) so the brief advises on the squad you actually have.
- **Requests are paced at 0.4s.** Don't remove that.
- Squad names in `squad_fallback` are matched accent-insensitively (`Odegaard` finds `Odegaard`). Use `--find` to check FPL's exact spelling.
- stdlib only. No numpy, no sklearn, no Flask. Pure Python, pure football.
