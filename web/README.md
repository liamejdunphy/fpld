# FPLD web

The manager's office as a web app: a 90s skin ("'98" by default, "Touchline" on the switch) over the files the daily run commits to `../data/`. Read-only. It never talks to FPL and never writes to `data/`.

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
| `/transfers` | Transfers: this week's verdict, shortlists, the transfer plan, the chip planner, goalscorer odds | `brief.json` |
| `/league` | League: table and title race | `brief.json`, `../config.json` |
| `/board` | Board room: the post-gameweek review | `briefs/review-latest.md` |

Set `FPLD_DATA` to read a data directory other than `../data`.

## How it is put together

- `src/lib/brief.ts` loads and types the data files. A missing file gives an empty state, not an error.
- `src/lib/view.ts` and `src/lib/lineup.ts` are pure: formatting, the formation rule, swaps and armbands. They are what the tests cover.
- `src/components/TeamBoard.tsx` is the only client component with state. Changes made there are a sketch and are not saved.
- `src/app/globals.css` holds every colour and typeface as a variable under `data-skin`. There are two skins: "'98" (`ninetyeight`, the default, an homage to late-90s console football menus: royal blue and violet with magenta swirls, rounded violet panels, yellow section labels, a white lowercase title, magenta pill menus, round icon buttons and a mown pitch) and "Touchline" (pixel type). The '98 block also carries a few shapes the variables can't. The switch in the header (`SkinSwitch.tsx`) keeps the choice in local storage, and a script in `layout.tsx` applies it before the first paint.

## Not built yet

- Staff commentary: the agents post on the GitHub issue, and nothing saves their reports to `data/staff_notes.json`.
- Asking the staff and recording a transfer from the app.
- Transfer shortlists and the board report as data (the brief writes them as markdown only).
- The teletext skin.

## Hosting

`.github/workflows/pages.yml` publishes the app to GitHub Pages as plain HTML. It runs after each daily brief, after a `/done` reply, on a push to `main` that touches `web/`, and on demand. In the repo, Settings → Pages → Source must be "GitHub Actions"; a custom domain is set on the same page and needs no change here, because the workflow asks Pages which path the site sits under.

The staff inbox is filled from the agents' comments on the brief issues: the workflow runs `.github/scripts/collect_notes.py` before the build. To fill it locally, run `FPLD_HOME=data python3 .github/scripts/collect_notes.py` from the repo root.

To build the same output locally: `FPLD_STATIC=1 npm run build`, then serve `out/`. Set the repository variable `FPLD_PORTRAITS` to `off` to publish club shirts in place of portraits.

## Two gameweeks

From a deadline until that gameweek's last match, `data/live.json` (written by `fpld_live.py`) holds the gameweek being played, and the header shows a switch: "GW15 IN PLAY" and "GW16 NEXT". Office, Team and League have an in-play view (`src/components/LiveViews.tsx`); Transfers and Board room are the same in both. The switch sets `data-view` on `<html>` and CSS hides the other view, so it works in the static build. The page opens on "in play" while matches remain, and the choice lasts for the visit. To see it locally: `python3 fpld_live.py --home data`, then restart the app.

## Layout rule

On a desktop (1000 px wide and up) every tab is sized to fit a 1280 x 720 window without scrolling. When a screen has more than fits, it is split with sub-tabs (`Tabs` in `src/components/Tabs.tsx`) or shown a few rows at a time (`Paged`), not allowed to grow. On a phone the same content stacks and scrolls down; nothing scrolls sideways.

The Board room reads the review markdown through `src/lib/report.ts`, which splits it into sections of tables, lists and lines; each section becomes a panel.

## Player portraits

`npm run portraits` (also run before `dev` and `build`) draws a 16 x 16 portrait for every player the brief names: your squad, the transfer shortlists, the plans and the Free Hit squad. They appear in the player file on Team and in the shortlists on Transfers; the pitch keeps shirts.

Each portrait is assembled from fixed parts, like the staff avatars:

| Part | Choices |
|---|---|
| Head | narrow or wide, with a tapered or square jaw |
| Skin | six shades, 0 (lightest) to 5 |
| Hair colour | black, dark, brown, blonde, ginger, grey |
| Hairstyle | bald, buzz, short, full, tall, curly, long |
| Facial hair | none, stubble, goatee, beard |
| Shirt | the club's colours from `src/lib/kits.json`; keepers in yellow |

The script downloads the player's photo from the Premier League's image host only to measure which parts fit, then discards it. It reads skin from the lit part of the face (brightness and hue together), hair from the crown, hair height and width from the outline, and facial hair from how dark the jaw, chin and lip are. Lighting varies between photos, so expect some misses. Correct any player in `portraits.overrides.json`, keyed by FPL id or name; give only the parts you want to change:

```json
{ "Haaland": { "style": "long" }, "Forster": { "hair": "dark", "face": "beard" } }
```

After editing it, delete `public/portraits/` and run `npm run portraits` again.

The drawings land in `public/portraits/`, which is not committed. A player whose photo cannot be fetched gets his club shirt instead, and a failed download never fails the build.
