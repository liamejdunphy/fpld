# Handover: planned improvements

Written 18 December 2026, before the GW16 deadline (Sat 19 Dec, 11:00 UTC). It lists what is done, what is waiting, and the ideas not yet started, each with enough context to pick it up. `CLAUDE.md` describes the code as it stands; read it first.

## Where things stand

- **Since this was written:** PRs #163 to #166 merged the safety net, title chance by decision, the '98 skin (now the default), the calendar, the price log, the shortlist and odds fixes, and the Staff room with its Railway service (`server/`). A later branch has the Staff room talk to Claude directly instead of through the brief issue.
- **`main`** at the time of writing had everything up to PR #158: the starts-and-minutes xPts model with three past seasons and last season's record per player, the call and the multi-gameweek plan, the chip planner, chips in the title race, the whole-week scorecard, the live "in play" view and the web app on GitHub Pages at `fpld.youmecicd.com`.
- **Branch `claude/amazing-mayer-e293hn`** is one commit ahead of `main`, with no pull request: `bdaaa29 Add a deadline safety net` (`fpld_check.py`, its test, a step in the `recall` job of `daily.yml`, and a line on the Office). Tests pass (22 Python groups, 16 app). The workflow step has not run on GitHub.
- **Scheduled task** "Start the FPL daily brief" (`trig_01PLZhTRApbJkLpmC28LUnmf`, on Haiku) dispatches `daily.yml` with `gated=true` every two hours from 06:38 to 22:38 UTC. The gate decides which runs write a brief; the rest refresh the live view. GitHub's own hourly schedule is a patchy backup.
- **Secrets on the repo:** `ODDS_API_KEY` (The Odds API, free plan, 500 credits a month). No FPL login secret.

## Decisions waiting on the owner

1. **Merge the deadline safety net** (open a PR for `bdaaa29` first; ask before opening it).
2. **The risk dial and rivals' chips.** The dial sets SAFE from the points gap alone. Everyone a winner holds first-set chips worth about 25 xPts (Triple Captain, Bench Boost, Free Hit, all due by GW19) against about 5 for your Free Hit. Accounting for that would change the playbook's rule, and `docs/playbook.md` is the owner's document: don't edit it without being asked.
3. **Railway setup for the Staff room** (steps in `server/README.md`): GitHub OAuth app, Anthropic API key, fine-grained token, the service with root directory `server`, its variables, and the repo variable `FPLD_API_URL`. Until then the Staff room is read-only.
4. **FPL login for the deadline check.** Parked. See "Reading your real team before the deadline" below.

## Ideas not started, in the order I'd do them

### 1. Judge decisions by title chance, not xPts
The call ranks transfers and captains by expected points. In a six-team league, what matters is the chance of finishing first. The title race simulation (`title_race()`) can score each candidate move or captain by how it changes that chance: a differential captain when chasing, matching the rivals' captain when leading. This is the biggest edge left. Test it with `fpld_replay.py` before it changes the call; the transfer bars in `TRANSFER_BARS` are the playbook's rules.

**Started 18 December** on `claude/laughing-bell-3xz23c`: the brief now shows "Title chance by decision" (the call, rolling, three other transfers, four other captains, scored on the same simulated seasons), and rivals captain last week's captain (idea 2, in part). On the GW16 data the call came out best: rolling cost 2.3 points of title chance and the other captains 0.3 to 0.8, in the same order as xPts. Next: a `fpld_replay.py` test that counts titles won, not points, before anything changes the call.

### 2. Cover or attack rivals' likely captain and chips
Same simulation as idea 1. Each rival's likely captain comes from their history in `league.db`; their chips from `chips_held()`. When a rival is likely to Triple Captain Haaland, owning and captaining him covers it. Build 1 and 2 together.

### 3. Blank and double gameweek calendar
Fixtures move when cup ties clash. A grid of which clubs blank or double in the next ten gameweeks, from `fixtures/`, shown on the Transfers tab and fed to the chip planner (which already flags doubles and blanks in view).

**Done 18 December:** `calendar()` in the brief ("Blank and double gameweeks", with what changed overnight), a CALENDAR sub-tab on the Transfers tab, and the chip planner names a double or blank beyond the model's weeks. None were scheduled from GW16 to GW38 when it was built.

### 4. Second-set chip plan
The second set of chips (Wildcard, Free Hit, Bench Boost, Triple Captain) unlocks at GW20 and must be used by GW38. `chip_plan()` holds every chip when the set has weeks out of view; a season-long plan would line chips up with the calendar from idea 3.

### 5. Price-rise timing
The brief guesses rises and falls from net transfers, which has never been checked. First log predictions against actual changes for a few weeks; only then use them to time transfers.

**Logging started 18 December:** `log_prices()` writes `data/price_log.json` each morning and `python3 fpld_brief.py --price-check` scores the thresholds. The first night with counts is 19 to 20 December. Look again in mid-January.

### 6. Late team-news diff
On deadline morning, post only what changed since yesterday: new flags, press-conference news from `fetch_news.py`, the scout's facts. Shorter and more useful than the scout's full report.

### 7. Bench order by risk
Order the bench by who is likely to come on (whose starters are doubts), not by xPts. Small, but free points.

### 8. "This week" checklist on the Office
Deadline countdown, the move, captain, bench order and anything flagged, each ticked once your picks match. Pairs with the deadline check.

### 9. Rival activity feed
"Everyone a winner sold Saka for Palmer", from `transfer_history` in `league.db`, within an hour of a deadline passing.

### 10. Phone install and notifications
Make the site installable to the home screen (a web manifest), with notifications for the deadline check and the rival feed. Notifications need a push service; GitHub Pages can't send them alone.

### 11. Record a move from the app
Done: the Staff room's I MADE THIS TRANSFER button, through the Railway service. The staff answer in the app too, straight from Claude.

### 12. Teletext skin
Done differently on 18 December: the owner chose a late-90s console football menu look instead, now the "'98" skin with a switch in the header. A teletext skin would be a third block in the same place.

The second look the owner liked from the first mock-ups. Colours and typefaces are CSS variables under `data-skin` in `web/src/app/globals.css`, so a skin is a new block of variables plus a switch. Mock-ups are on the design canvas artifact (`267b2fac-9c15-48f3-b4cb-f2e985b203fa`).

### 13. Season replay and retrospective
Your points against the call's, week by week, and where you lost ground to the league (captaincy, bench, hits).

## Waiting on data

- **Goalscorer odds and set pieces in the model.** `odds_history.json` has kept the last snapshot before each deadline since GW15. After about three more gameweeks (from GW19), test them in the xPts model with `fpld_xpts.py --backtest` style walk-forward. They are the input most likely to improve captain picks. Match odds were tested and did not help player predictions; the bookmakers' clean-sheet chance did beat the model's own at team level.
- **Staff overrules.** The three-way scorecard grades the coach's and manager's picks against the call. After about ten graded gameweeks, if overrules don't add points, take the coach's ability to overrule away.

## Model work, lower priority

- **GW1 and GW2 predictions.** With last season's record per player, the model could cover the first two weeks of a season. Matters from August.
- **`fpld_replay.py` doesn't use last season's record yet.**
- **Wildcards in the title race.** Their worth depends on modelling transfers, which nothing does.

### Tested and rejected
- **A separate chance-of-a-big-score model for captaincy:** no gain over xPts over 98 past gameweeks (+0.08 ± 0.13 points a week).
- **A component model (goals, assists, clean sheets, bonus scored separately):** no better than the current model over 108 past gameweeks.
- **The multi-gameweek plan as the call:** level with the one-week rule over 36 squads (+0.04 ± 0.81 points a gameweek). The plan is shown for timing only.

## Reading your real team before the deadline (parked)

The public API shows a gameweek's picks only after its deadline, so the deadline check works from the last deadline's line-up plus moves recorded with `/done`. FPL's site reads the real pending team from `my-team/{id}/` with a login token. What I found, without credentials:

- Login is OAuth with PKCE at `https://account.premierleague.com/as` (token endpoint `/as/token`), public client id `bfcbaf69-aade-4c1b-8f00-c1cb8a193030`, scope `openid profile email offline_access p1:update:user consent interest`. So a refresh token exists.
- The browser keeps the tokens in local storage under `oidc.user:https://account.premierleague.com/as:bfcbaf69-…`. FPL's API takes the access token as `X-API-Authorization: Bearer …`. Tokens are not bound to the browser (no DPoP).
- A refresh with no client secret is accepted: a dummy token from a cloud machine got `invalid_grant`, not a bot block.
- Unknown until tested with a real token: how long a refresh token lasts, and whether each use returns a new one (rotation). If it rotates, the workflow must store the latest token itself, encrypted (the Actions cache is readable by pull requests from forks).
- Plan if resumed: a probe script and manual workflow that report only yes/no facts and never print a token; the owner copies a refresh token from a private-window login into a GitHub secret (`FPL_REFRESH_TOKEN`) and closes the window without signing out. The token can do anything the account can, the code would only read, and the Premier League's terms may not allow automated use: the owner's call.

## Rules to keep

- Python scripts are stdlib only; keep `PAUSE = 0.4` on API calls. `web/` is exempt.
- Nothing writes to FPL. Agents may write only `data/squad_override.json`.
- Thresholds and the dial follow `docs/playbook.md`; change code and playbook together, and only edit the playbook when asked.
- Before changing the model, run `python3 fpld_xpts.py --backtest` before and after. Before changing transfer rules, run `fpld_replay.py`.
- Every app tab must fit a 1280 × 720 window without scrolling, and nothing may scroll sideways on a phone.
- Never print a URL from `fpld_odds.py` (the key is in it). Never ask for a secret in chat; secrets go into the repo's Actions secrets.
- Don't commit downloaded data (`data/history/`) or portraits (`web/public/portraits/`).
- Develop on a branch, and open a pull request only when the owner asks.
