# The manager's door (Railway)

The public site is read-only. This service is the one way to change anything from it: ask the staff, or record a transfer you have made. Only your GitHub account can sign in. It's Python, standard library plus the Anthropic SDK (`requirements.txt`, used only for the direct answers below), and it never talks to FPL.

**Asking the staff.** There are two ways, and the service picks one by whether `ANTHROPIC_API_KEY` is set in its Variables.

- **On GitHub (no key, the default).** Your question is posted as you on the open brief issue, as `/coach …`, `/gaffer …` and so on, and that member of staff's workflow answers it there. It runs on your Claude subscription, through the `CLAUDE_CODE_OAUTH_TOKEN` secret in the repository's Actions secrets. The Staff room shows "on it" and checks every 15 seconds; an answer usually lands in one to three minutes, and it waits across a reload. The staff work in a copy of the repository, so they can run the scripts, read the league database and search the web. The first question carries the app's what-if numbers; a reply posts only what you type, because the issue holds the conversation. The issue is public, so anyone who can read it can read your questions.
- **Direct (with a key).** The answer comes from the Claude API and streams into the Staff room within seconds, billed to API credits (a few cents a question on Sonnet 5.5). The staff get what the GitHub agents get, read from the repository and kept for ten minutes: their role file, `docs/agent-rules.md`, the playbook, today's brief, the latest league report, every player's xPts by gameweek and the recorded squad. They can search the web but have no shell. THINK HARDER appears in this mode only and sends one question to Opus 5.5. Nothing is posted on GitHub and the scorecard doesn't grade these answers.

Adding or removing the key switches between the two; the app asks `/api/me` which one is on.

**Recording a transfer** posts `/done Out>In` on the open brief issue as you, because the workflow that records it acts only on your comments.

## Set up once

1. **A GitHub OAuth app.** On GitHub: Settings → Developer settings → OAuth Apps → New OAuth App.
   - Homepage URL: `https://fpld.youmecicd.com`
   - Authorization callback URL: `https://<your Railway domain>/auth/callback` (fill it in after step 4, or use a custom domain).
   - Keep its client ID, and generate a client secret.
2. **Your subscription for the staff.** On your own computer, run `claude setup-token` and save the token it prints as the `CLAUDE_CODE_OAUTH_TOKEN` secret in the repository (Settings → Secrets and variables → Actions). The GitHub agents use it in place of an API key. Skip this only if you want direct answers billed to API credits, in which case get a key from the Claude Console and use it in step 5.
3. **A fine-grained personal access token** from your account (Settings → Developer settings → Fine-grained tokens):
   - Repository access: only `liamejdunphy/fpld`.
   - Permissions: Issues, read and write (questions, answers and `/done`); Contents, read (only for direct answers). Nothing else.
   - Questions and `/done` are posted as you, which is what lets the workflows act on them.
4. **The Railway service.** In your Railway project: New → GitHub repo → `liamejdunphy/fpld`.
   - Under Settings, set **Root directory** to `server`. `railway.json` there sets the start command and health check.
   - Under Networking, **Generate domain** (or add a custom one, such as `api.youmecicd.com`).
5. **Variables**, in the Railway service's Variables tab. Never put them in the repository or in chat:

   | Name | Value |
   | --- | --- |
   | `GITHUB_CLIENT_ID` | from step 1 |
   | `GITHUB_CLIENT_SECRET` | from step 1 |
   | `GITHUB_TOKEN` | from step 3 |
   | `SESSION_SECRET` | a long random string. Changing it signs you out everywhere. |
   | `OWNER` | `liamejdunphy` (the one login let in) |
   | `SITE_URL` | `https://fpld.youmecicd.com` |
   | `ANTHROPIC_API_KEY` | leave it out to ask on GitHub; set it for direct answers |

6. **Tell the site where the service is.** On GitHub: the repository's Settings → Secrets and variables → Actions → Variables → `FPLD_API_URL` = `https://<your Railway domain>`. The next Pages build turns on the Staff room's sign-in.

## Endpoints

| Route | Who | What |
| --- | --- | --- |
| `GET /health` | anyone | `{"ok": true}` for Railway's health check |
| `GET /auth/login`, `/auth/callback` | anyone | GitHub sign-in; any account but `OWNER` is turned away |
| `GET /api/me` | you | who is signed in, and `mode`: `github` or `api` |
| `POST /api/ask` `{who, messages: [{role, text}]}` | you | `who` is coach, gaffer, scout, analyst or quant; `messages` is the conversation so far, ending with your question. On GitHub: posts the last question and returns `{issue, id, url, at}`. Direct: `deep: true` asks Opus instead of Sonnet, and the answer comes back as server-sent events: `{"text": …}` pieces, `{"searching": true}` during a web search, then `{"done": true}` or `{"error": …}`. |
| `GET /api/replies?issue=&after=` | you | the staff's answers on that issue after comment `after`: `{id, who, text, url, failed}`, without the header line or hidden lines. Price alerts are left out. |
| `POST /api/done` `{moves: [[out, in]]}` | you | records a transfer, as `/done Out>In` |

At most 30 questions and transfers an hour between them, because each question starts a model run. A conversation holds up to 16 messages. `CLAUDE_MODEL` overrides the direct model (default `claude-sonnet-5-5`) and `CLAUDE_DEEP_MODEL` the THINK HARDER one (default `claude-opus-5-5`). The session lasts 30 days on each device; "Sign out" forgets it there. Tests: the `server` group in `python3 test_fpld.py`.
