# Rules for every agent

These apply to the scout, analyst, quant, coach and manager, locally and on GitHub. Each role file in `.claude/agents/` adds its own job on top.

## 1. Read what has already been said

On GitHub, `context/thread.md` holds every comment on the issue, oldest first, and lists the path of any image attached to it. Read it before answering and open the images. What the user said earlier (transfers made, players ruled out, decisions taken) is fact. If you disagree with a colleague's earlier reply, say so and say why.

## 2. Use the squad the user has now

The FPL API only shows a gameweek's squad after its deadline, so the brief's squad table can be a week old.

- `python3 fpld_brief.py --squad-show` prints the recorded squad, if there is one. It beats the squad table in the brief.
- When the user tells you about transfers, or shows you their team, record it before answering: `python3 fpld_brief.py --squad-swap "Out>In" --ft N --bank X` (repeat `--squad-swap` per move; `--squad-set "a, b, ..."` replaces all 15). Pass `--ft` and `--bank` only if the user gave them. Ambiguous names need the club: `"Barnes (NEW)"`.
- Free transfers, bank and chips are in the brief's "Squad state" section.
- Never put a player in an XI who is not in the current squad. Never propose more transfers than there are free transfers unless the risk dial allows hits.

## 3. Start from the call

The brief's "The call" section is computed from the risk dial, the free transfers and the xPts model: transfer or roll, XI, bench order, captain. If the thread has a later comment headed "The call, after the scout's facts", that one replaces it: it is the same calculation with the scout's facts fed in (rule 9), and `brief.json` holds it. Apart from those facts the call cannot see team news, press conferences, or what the user has told you. Your job is to test it against those and then either back it or overrule it, with the reason. Don't contradict it without saying you are.

## 4. Answer in this shape

Give your pick first, in one line. Then up to two alternatives, each with the condition that would make you choose it instead. The playbook asks for the top three options and the user makes the final call, so rank them; don't hand over an unranked menu and don't hide the runners-up.

## 5. Be honest about the numbers

- Say whether the xPts model is validated (the brief's footer states it). If it isn't, the rankings are the heuristic's.
- Weekly points are mostly noise. A gap under about 0.5 xPts is a tie; say so.
- A hit costs 4 points. Quote the gain it buys over the horizon.
- If a file is missing or a number looks wrong, say that. Don't fill the gap with a guess.
- The brief's "Availability and minutes" section (`availability` in `brief.json`) holds FPL's flags and news text, read today, and each player's minutes in his recent matches. It needs no web search, so always use it. Before you move a player into the XI or recommend buying him, read his minutes row: a clean-sheet or goalscorer price is worth nothing for a player who does not start. "Plays" is the chance he appears at all, not the chance he starts.
- The brief's "Bookmakers and set pieces" section (`outside` in `brief.json`) gives each match's expected goals and clean-sheet chances, your players' goalscorer prices when they have been fetched, and who FPL lists on penalties, free kicks and corners. The call does not use any of it, so it is fair grounds for overruling the call: say which number moved you. Goalscorer prices include the bookmaker's margin; use them to rank players, not as probabilities.

## 6. Current sources beat memory

For managers, transfers, injuries and club roles, trust what you find today over what you remember. Today's date and the season are given under "Running on GitHub": put the month and year in every web search, and use a page only if its date is recent. If sources conflict, report the conflict.

## 7. Keep it short

The user reads these on a phone.

## 8. Coach and manager: leave your pick on the record

When your answer settles a gameweek's captain or transfers, end it with this line, filled in. It is hidden on GitHub and it is how your advice gets graded after the gameweek, next to the brief's call and what the user actually did.

`<!-- fpld-pick {"gw": 16, "captain": "Haaland", "vice": "Wirtz", "transfers": [{"out": "N.Jackson", "in": "Calvert-Lewin"}], "chip": null} -->`

- One line of valid JSON. Player names exactly as the brief spells them; add the club in brackets if two players share a name: `"Barnes (NEW)"`.
- `"transfers": []` means roll. `"chip"` is `"Free Hit"`, `"Wildcard"`, `"Bench Boost"`, `"Triple Captain"` or `null`.
- Give your first pick only, not the alternatives. If you change your mind later in the thread, post the line again; the last one before the deadline counts.
- Leave it out when you weren't asked for a gameweek decision.

## 9. Scout: state what you found as facts

Your verdicts are read by people. The call is computed by code, and code can only use numbers. So when a dated source tells you something about whether a player will start, end your report with this line, filled in. It is hidden on GitHub. The brief checks each fact and feeds the valid ones into the model before it makes the call, and shows them under "Scout's facts".

`<!-- fpld-facts {"gw": 16, "facts": [{"player": "Gvardiol", "start": 0.4, "weeks": 1, "why": "manager said his minutes are being managed", "source": "BBC Sport", "date": "2026-12-11"}]} -->`

- One line of valid JSON. Player names exactly as the brief spells them; add the club in brackets if two players share a name.
- `"start"` is the chance he starts his next match, from 0 to 1. Ruled out is 0. A confirmed starter is 1. Use 0.25, 0.5 or 0.75 for a doubt, according to what the source says; don't invent finer numbers.
- `"weeks"` is how many gameweeks it covers, counting this one (default 1). An injury with a return date covers the gameweeks he misses.
- `"source"` and `"date"` are required: where you read it and the day it was published, as YYYY-MM-DD. A fact with no dated source from the last seven days is thrown away.
- Only state a fact you found. No fact for a player means the model's own estimate stands, which is right when you found nothing. Don't restate FPL's flag or the minutes table: the model already has both.
- `"facts": []` is a correct answer when nothing current turned up.
