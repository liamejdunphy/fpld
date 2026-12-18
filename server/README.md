# The manager's door (Railway)

The public site is read-only. This service is the one way to change anything from it: talk to the staff, or record a transfer you have made. Only your GitHub account can sign in. It's Python, standard library plus the Anthropic SDK (`requirements.txt`), and it never talks to FPL.

**Talking to the staff.** Your question goes straight to Claude, and the answer streams back into the Staff room within seconds. You can reply to carry the conversation on. Each member of staff gets what the GitHub agents get, read from the repository and kept for ten minutes:

- their role file in `.claude/agents/`;
- the shared rules in `docs/agent-rules.md`;
- the playbook;
- today's brief;
- the latest league report;
- every player's xPts by gameweek;
- the recorded squad.

They can search the web but have no shell, so they can't run the scripts or record a transfer.

These conversations are what-ifs. Nothing is posted on GitHub, the server keeps nothing (the conversation lives on your phone), and the scorecard doesn't grade them. The daily brief and the scheduled scout and coach runs stay on GitHub, and you can still ask there with `/coach …`.

**Recording a transfer** still posts `/done Out>In` on the open brief issue as you, because the workflow that records it acts only on your comments.

## Set up once

1. **A GitHub OAuth app.** On GitHub: Settings → Developer settings → OAuth Apps → New OAuth App.
   - Homepage URL: `https://fpld.youmecicd.com`
   - Authorization callback URL: `https://<your Railway domain>/auth/callback` (fill it in after step 4, or use a custom domain).
   - Keep its client ID, and generate a client secret.
2. **An Anthropic API key**, from the Claude Console (console.anthropic.com → API keys). Answers are billed to that account. Answers come from Sonnet 5.5 at medium effort: a few cents a question with the shared context cached, more when it searches the web. THINK HARDER in the app sends one question to Opus 5.5 instead, at about twice the cost.
3. **A fine-grained personal access token** from your account (Settings → Developer settings → Fine-grained tokens):
   - Repository access: only `liamejdunphy/fpld`.
   - Permissions: Contents, read (the staff's files); Issues, read and write (for `/done`). Nothing else.
   - `/done` is posted as you, which is what lets the workflow record it.
4. **The Railway service.** In your Railway project: New → GitHub repo → `liamejdunphy/fpld`.
   - Under Settings, set **Root directory** to `server`. `railway.json` there sets the start command and health check.
   - Under Networking, **Generate domain** (or add a custom one, such as `api.youmecicd.com`).
5. **Variables**, in the Railway service's Variables tab. Never put them in the repository or in chat:

   | Name | Value |
   | --- | --- |
   | `GITHUB_CLIENT_ID` | from step 1 |
   | `GITHUB_CLIENT_SECRET` | from step 1 |
   | `ANTHROPIC_API_KEY` | from step 2 |
   | `GITHUB_TOKEN` | from step 3 |
   | `SESSION_SECRET` | a long random string. Changing it signs you out everywhere. |
   | `OWNER` | `liamejdunphy` (the one login let in) |
   | `SITE_URL` | `https://fpld.youmecicd.com` |

6. **Tell the site where the service is.** On GitHub: the repository's Settings → Secrets and variables → Actions → Variables → `FPLD_API_URL` = `https://<your Railway domain>`. The next Pages build turns on the Staff room's sign-in.

## Endpoints

| Route | Who | What |
| --- | --- | --- |
| `GET /health` | anyone | `{"ok": true}` for Railway's health check |
| `GET /auth/login`, `/auth/callback` | anyone | GitHub sign-in; any account but `OWNER` is turned away |
| `GET /api/me` | you | who is signed in |
| `POST /api/ask` `{who, messages: [{role, text}]}` | you | `who` is coach, gaffer, scout, analyst or quant; `messages` is the conversation so far, ending with your question; `deep: true` asks Opus instead of Sonnet. The answer comes back as server-sent events: `{"text": …}` pieces, `{"searching": true}` during a web search, then `{"done": true}` or `{"error": …}`. |
| `POST /api/done` `{moves: [[out, in]]}` | you | records a transfer, as `/done Out>In` |

At most 30 questions and transfers an hour between them, because each question is a paid call. A conversation holds up to 16 messages. `CLAUDE_MODEL` overrides the usual model (default `claude-sonnet-5-5`) and `CLAUDE_DEEP_MODEL` the THINK HARDER one (default `claude-opus-5-5`). The session lasts 30 days on each device; "Sign out" forgets it there. Tests: the `server` group in `python3 test_fpld.py`.
