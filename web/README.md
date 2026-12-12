# FPLD web

The manager's office as a web app: a 90s management-sim skin ("Touchline") over the files the daily run commits to `../data/`. Read-only. It never talks to FPL and never writes to `data/`.

```bash
npm install
npm run dev        # http://localhost:3000
npm test           # line-up rules and view helpers
npm run typecheck
npm run build
```

## Tabs

| Route | Screen | Reads |
| --- | --- | --- |
| `/` | Office: the call, staff inbox, the wire (matches, injuries) | `brief.json`, `staff_notes.json` |
| `/team` | Team: pitch or table, player file, captain and swaps | `brief.json` |
| `/transfers` | Transfers: this week's verdict, five-gameweek plans, goalscorer odds, Free Hit planner | `brief.json` |
| `/league` | League: table and title race | `brief.json`, `../config.json` |
| `/board` | Board room: the post-gameweek review | `briefs/review-latest.md` |

Set `FPLD_DATA` to read a data directory other than `../data`.

## How it is put together

- `src/lib/brief.ts` loads and types the data files. A missing file gives an empty state, not an error.
- `src/lib/view.ts` and `src/lib/lineup.ts` are pure: formatting, the formation rule, swaps and armbands. They are what the tests cover.
- `src/components/TeamBoard.tsx` is the only client component with state. Changes made there are a sketch and are not saved.
- `src/app/globals.css` holds every colour and typeface as a variable under `data-skin="touchline"`, so a second skin is a second block of variables.

## Not built yet

- Staff commentary: the agents post on the GitHub issue, and nothing saves their reports to `data/staff_notes.json`.
- Asking the staff and recording a transfer from the app.
- Transfer shortlists and the board report as data (the brief writes them as markdown only).
- The teletext skin.

## Player portraits

`npm run portraits` (also run before `dev` and `build`) draws a 16 x 16 portrait for every player the brief names: your squad, the transfer shortlists, the plans and the Free Hit squad. They appear in the player file on Team and in the shortlists on Transfers; the pitch keeps shirts.

Each portrait is assembled from fixed parts, like the staff avatars: two head shapes, five skin shades, six hair colours, five hairstyles, a beard or none, and the club's shirt from `src/lib/kits.json`. The script downloads the player's photo from the Premier League's image host only to measure which parts fit, then discards it. Lighting varies between photos, so a shade or hair colour can be a step out. Correct any player in `portraits.overrides.json`, keyed by FPL id or name:

```json
{ "Haaland": { "hair": "blonde", "style": "long", "beard": false, "skin": 0, "head": "narrow" } }
```

The drawings land in `public/portraits/`, which is not committed. A player whose photo cannot be fetched gets his club shirt instead, and a failed download never fails the build.
