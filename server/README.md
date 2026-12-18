# The manager's door (Railway)

The public site is read-only. This service is the one way to change anything from it: put a question to the staff, or record a transfer you have made. Only your GitHub account can sign in. It's standard-library Python, the same as the scripts, and it never talks to FPL.

It posts your question on the open brief issue as you (`/coach …`, `/gaffer …`), so the staff answer it as they answer comments today. The Staff room tab then reads their reply from the same thread. The app calls only `/api/ask`, `/api/replies` and `/api/done`, so how the staff are reached can change behind them without touching the app.

## Set up once

1. **A GitHub OAuth app.** On GitHub: Settings → Developer settings → OAuth Apps → New OAuth App.
   - Homepage URL: `https://fpld.youmecicd.com`
   - Authorization callback URL: `https://<your Railway domain>/auth/callback` (fill it in after step 3, or use a custom domain).
   - Keep its client ID, and generate a client secret.
2. **A fine-grained personal access token** from your account (Settings → Developer settings → Fine-grained tokens):
   - Repository access: only `liamejdunphy/fpld`.
   - Permissions: Issues, read and write. Nothing else.
   - Comments are posted as you, which is what lets the staff answer them.
3. **The Railway service.** In your Railway project: New → GitHub repo → `liamejdunphy/fpld`.
   - Under Settings, set **Root directory** to `server`. `railway.json` there sets the start command and health check.
   - Under Networking, **Generate domain** (or add a custom one, such as `api.youmecicd.com`).
4. **Variables**, in the Railway service's Variables tab. Never put them in the repository or in chat:

   | Name | Value |
   | --- | --- |
   | `GITHUB_CLIENT_ID` | from step 1 |
   | `GITHUB_CLIENT_SECRET` | from step 1 |
   | `GITHUB_TOKEN` | from step 2 |
   | `SESSION_SECRET` | a long random string. Changing it signs you out everywhere. |
   | `OWNER` | `liamejdunphy` (the one login let in) |
   | `SITE_URL` | `https://fpld.youmecicd.com` |

5. **Tell the site where the service is.** On GitHub: the repository's Settings → Secrets and variables → Actions → Variables → `FPLD_API_URL` = `https://<your Railway domain>`. The next Pages build turns on the Staff room's sign-in.

## Endpoints

| Route | Who | What |
| --- | --- | --- |
| `GET /health` | anyone | `{"ok": true}` for Railway's health check |
| `GET /auth/login`, `/auth/callback` | anyone | GitHub sign-in; any account but `OWNER` is turned away |
| `GET /api/me` | you | who is signed in |
| `POST /api/ask` `{who, text}` | you | `who` is coach, gaffer, scout, analyst or quant |
| `GET /api/replies?issue=&after=` | you | the staff's replies after your question |
| `POST /api/done` `{moves: [[out, in]]}` | you | records a transfer, as `/done Out>In` |

At most 20 posts an hour, because each question starts a paid agent run. The session lasts 30 days on each device; "Sign out" forgets it there. Tests: the `server` group in `python3 test_fpld.py`.
