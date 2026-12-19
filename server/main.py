#!/usr/bin/env python3
"""The manager's door: the only way to change anything from the web app.

The public site (GitHub Pages) is read-only for everyone. This small
service, run on Railway, lets one person sign in with GitHub and then:

    POST /api/ask     ask one of the staff (two ways, below)
    GET  /api/replies the staff's answers on the brief issue since a question
    POST /api/done    a transfer you have made, posted on the open brief
                      issue as "/done Out>In"

Two ways to answer, chosen by whether ANTHROPIC_API_KEY is set:

- On GitHub (no key: the default). The question is posted as you on the
  open brief issue, "/coach ...", "/gaffer ..." and so on, and the staff's
  workflow answers it there, on the owner's Claude subscription
  (CLAUDE_CODE_OAUTH_TOKEN in the repository's Actions secrets). /api/ask
  returns the comment; the app asks /api/replies until the answer lands,
  usually one to three minutes. The staff have the whole repository there:
  the scripts, the league database and web search.
- Direct (with a key). The answer comes from the Claude API straight away,
  streamed back as server-sent events, billed to API credits. The rest of
  this note describes that way.

Direct, a member of staff is the same role as on GitHub: the role file in
.claude/agents/, the shared rules in docs/agent-rules.md, and the files the
GitHub agents read (today's brief, the playbook, the latest league report,
every player's xPts by gameweek, the recorded squad), fetched from the
repository and kept for ten minutes. It has web search but no shell, so it
cannot run the scripts or record a transfer. These conversations are
what-ifs: they are not posted anywhere and the scorecard does not grade them.
The daily brief and the scheduled scout and coach runs stay on GitHub.

The "/done" comment must be posted as you, because the workflow that records
it only acts on the owner's comments: GITHUB_TOKEN is a fine-grained token
from your account, limited to this repository (Contents read, Issues read
and write). It never leaves this server.

Signing in: /auth/login sends you to GitHub, /auth/callback checks that the
account is OWNER and sends you back to the site with a signed session in the
address fragment (never sent to a server, so it stays out of logs). The site
keeps it on the device and sends it as "Authorization: Bearer ...". Any
other GitHub account is turned away. The GitHub sign-in token is used once,
to read who you are, and is not kept.

Environment (set in Railway's Variables, never in the repository):

    GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET   a GitHub OAuth app
    GITHUB_TOKEN     fine-grained token: this repository, Contents read and
                     Issues read and write
    ANTHROPIC_API_KEY  optional: answer directly from the API (Claude Console
                     credits) instead of through GitHub
    SESSION_SECRET   any long random string; changing it signs everyone out
    OWNER            the GitHub login let in (default: the repository's owner)
    REPO             owner/name (default liamejdunphy/fpld)
    SITE_URL         where the app lives (default https://fpld.youmecicd.com)
    EXTRA_ORIGINS    more sites allowed to call the API, comma-separated
                     (e.g. http://localhost:3000 while developing)
    PORT             set by Railway

Standard library, plus the Anthropic SDK for the staff's answers
(requirements.txt; imported only when someone asks). Nothing here talks to FPL.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://api.github.com"
REPO = os.environ.get("REPO", "liamejdunphy/fpld")
OWNER = os.environ.get("OWNER", REPO.split("/")[0])
SITE_URL = os.environ.get("SITE_URL", "https://fpld.youmecicd.com").rstrip("/")
ORIGINS = {SITE_URL} | {o.strip().rstrip("/") for o in os.environ.get("EXTRA_ORIGINS", "").split(",") if o.strip()}
PUBLIC_HOST = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")   # Railway sets it; else the request's Host
SESSION_DAYS = 30
LABELS = ("daily-brief", "deadline-pack")     # the labels the daily run gives a brief issue
MAX_TEXT = 4000                             # one message
MAX_TURNS = 16                              # messages in one conversation
POSTS_PER_HOUR = 30                         # each question starts a model run
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")          # every question
DEEP_MODEL = os.environ.get("CLAUDE_DEEP_MODEL", "claude-opus-5-5")  # "think harder", one question at a time
EFFORT = "medium"
CONTEXT_TTL = 600                           # seconds a fetched repository file is kept


def mode():
    """'api' when a key is set (answers straight from Claude), else 'github'."""
    return "api" if os.environ.get("ANTHROPIC_API_KEY") else "github"

# Each member of staff: role file, name, title and voice, as in
# .github/scripts/build_prompt.py (this folder is deployed on its own).
STAFF = {
    "coach":   ("coach", "Pep Talk", "coach", "You make this week's calls: XI, captain, bench, chip."),
    "gaffer":  ("manager", "Gaffer", "manager", "You think in windows, not weeks: transfer sequencing, chip timing, when to roll."),
    "scout":   ("scout", "Radar", "scout", "You research players on demand and come back with a verdict."),
    "analyst": ("analyst", "Dossier", "analyst", "You know what the rivals had for breakfast. You speak in league terms, not global."),
    "quant":   ("quant", "Moneyball", "quant", "You don't do feelings. Numbers first, narrative second."),
}

APP_RULES = """# Answering in the app

- The manager is talking to you in the FPLD web app, usually on a phone. Rule 1's thread is this conversation.
- You have no shell and no files. Everything your role file tells you to read is below: today's brief, the playbook, the latest league report, every player's xPts by gameweek and the recorded squad. Where it says to run a script or open a file, use the copy here. If something you need isn't here, say so instead of guessing.
- You can search the web. Put the month and year in every search and use a page only if its date is recent.
- You can't record a transfer. When the manager says they have made one, tell them to press I MADE THIS TRANSFER in the app, and work from the squad with that move made.
- Leave out the hidden fpld-pick and fpld-facts lines. These conversations are what-ifs and nobody grades them; the scheduled runs on GitHub keep the record.
- A question may carry the app's what-if numbers: players out and in, the model's xPts for each gameweek, and whether the money works. They come from the same model as the brief.
- Start with your answer. No header line, no sign-off."""


def secret():
    s = os.environ.get("SESSION_SECRET", "")
    if len(s) < 16:
        raise RuntimeError("SESSION_SECRET is missing or shorter than 16 characters")
    return s.encode()


# ------------------------------------------------------------- signed tokens

def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(payload, key=None):
    """A payload and its HMAC, as one URL-safe string."""
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    mac = hmac.new(key or secret(), body.encode(), hashlib.sha256).digest()
    return f"{body}.{_b64(mac)}"


def verify(token, key=None, now=None):
    """The payload of a token this server signed and that has not expired, else None."""
    try:
        body, mac = token.split(".")
        want = hmac.new(key or secret(), body.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(want, _unb64(mac)):
            return None
        payload = json.loads(_unb64(body))
    except Exception:
        return None
    if payload.get("exp", 0) < (now or time.time()):
        return None
    return payload


# ------------------------------------------------------------------ GitHub

def github(path, token, method="GET", data=None, base=API):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "fpld-server", "Authorization": f"Bearer {token}"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{base}/{path}", data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8") or "null")


def oauth_exchange(code):
    """GitHub's sign-in token for a callback code."""
    data = urllib.parse.urlencode({"client_id": os.environ["GITHUB_CLIENT_ID"],
                                   "client_secret": os.environ["GITHUB_CLIENT_SECRET"],
                                   "code": code}).encode()
    req = urllib.request.Request("https://github.com/login/oauth/access_token", data=data,
                                 headers={"Accept": "application/json", "User-Agent": "fpld-server"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8")).get("access_token")


def brief_issue(token):
    """The newest open brief issue's number."""
    for label in LABELS:
        found = github(f"repos/{REPO}/issues?state=open&labels={label}&per_page=1", token)
        if found:
            return found[0]["number"]
    return None


def done_body(moves):
    """'/done A>B, C>D' from [["A", "B"], ...]; names may not hold > or ,."""
    clean = lambda n: re.sub(r"[>,\n]", " ", str(n)).strip()
    pairs = [f"{clean(a)}>{clean(b)}" for a, b in moves if clean(a) and clean(b)]
    return "/done " + ", ".join(pairs) + "\n\n_Recorded from the app._" if pairs else None


# --------------------------------------------------------- the staff's context

_files = {}


def question_body(who, text):
    """The comment that asks one of the staff on GitHub. It starts with their
    command, so the workflow for that member of staff answers it."""
    text = re.sub(r"^\s*/\w+\s*", "", text.strip())        # no second command
    return f"/{who} {text}\n\n_Asked from the app._"


def reply_from(body):
    """Which member of staff wrote a comment, from the header line their
    workflow starts every answer with ("> 🎯 **Pep Talk** · Coach"), or from
    the notice it posts when a run fails. Price alerts and other posts by the
    same bots carry another title and are left out."""
    first = (body or "").lstrip().split("\n", 1)[0]
    for who, (_, name, title, _) in STAFF.items():
        if f"**{name}**" in first and (f"· {title.title()}" in first or "didn't produce an answer" in first):
            return who
    return None


def answer_text(body):
    """The answer without its header line and hidden fpld-pick/fpld-facts lines."""
    text = re.sub(r"<!--.*?-->", "", body or "", flags=re.S).strip()
    lines = text.split("\n")
    if lines and lines[0].lstrip().startswith(">") and "**" in lines[0] and "didn't produce" not in lines[0]:
        lines = lines[1:]
    return "\n".join(lines).strip()


def replies(issue, after, token):
    """The staff's answers on an issue posted after comment `after`, oldest first."""
    out, page = [], 1
    while page <= 10:
        got = github(f"repos/{REPO}/issues/{issue}/comments?per_page=100&page={page}", token)
        for c in got:
            login = (c.get("user") or {}).get("login")
            if c["id"] > after and login != OWNER:
                who = reply_from(c.get("body"))
                if who:
                    out.append({"id": c["id"], "who": who, "at": c["created_at"], "url": c["html_url"],
                                "failed": "didn't produce an answer" in (c.get("body") or "").split("\n", 1)[0],
                                "text": answer_text(c.get("body"))})
        if len(got) < 100:
            break
        page += 1
    return out


def repo_file(path, token=None):
    """A file from the repository's default branch, kept for CONTEXT_TTL seconds."""
    hit = _files.get(path)
    if hit and time.time() - hit[0] < CONTEXT_TTL:
        return hit[1]
    req = urllib.request.Request(f"{API}/repos/{REPO}/contents/{urllib.parse.quote(path)}", headers={
        "Accept": "application/vnd.github.raw", "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "fpld-server", "Authorization": f"Bearer {token or os.environ['GITHUB_TOKEN']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8")
    _files[path] = (time.time(), text)
    return text


def latest_in(folder, pattern):
    """The newest file in a repository folder whose name matches, by name (they are dated)."""
    names = sorted(f["name"] for f in json.loads(repo_file(folder)) if re.fullmatch(pattern, f["name"]))
    return f"{folder}/{names[-1]}" if names else None


def optional(fn, missing):
    try:
        return fn()
    except (urllib.error.URLError, ValueError, KeyError, TypeError):
        return missing


def players_table(brief):
    """Every player the brief rates, one line each: club, position, price, status, xPts by gameweek."""
    rows = []
    for p in sorted((brief.get("all_players") or {}).values(), key=lambda p: -sum((p.get("xpts") or {}).values())):
        xp = ", ".join(f"GW{g} {x:.1f}" for g, x in sorted((p.get("xpts") or {}).items(), key=lambda kv: int(kv[0])))
        flag = "" if p.get("status", "a") == "a" else f", status {p['status']}"
        mine = ", in the squad" if p.get("mine") else ""
        rows.append(f"- {p['name']} ({p.get('club')}, {p.get('pos')}, £{p.get('price', 0):.1f}m{flag}{mine}): {xp}")
    return "\n".join(rows) or "Not in today's brief."


def role_text(role):
    return re.sub(r"\A---\n.*?\n---\n", "", repo_file(f".claude/agents/fpl-{role}.md"), count=1, flags=re.S).strip()


def today_line(brief, now=None):
    from datetime import datetime, timezone
    now = now or datetime.now(timezone.utc)
    start = now.year if now.month >= 7 else now.year - 1
    line = f"Today is {now:%A} {now.day} {now:%B %Y} (UTC). The season is {start}/{str(start + 1)[2:]}."
    try:
        dl = datetime.fromisoformat(brief["deadline"].replace("Z", "+00:00"))
        hours = (dl - now).total_seconds() / 3600
        line += (f" The next deadline is gameweek {brief['gw']}: {dl:%A} {dl.day} {dl:%B}, {dl:%H:%M} UTC, "
                 + (f"{hours:.0f} hours from now." if hours > 0 else "already passed."))
    except (KeyError, ValueError, TypeError, AttributeError):
        pass
    return line


def system_for(who, now=None):
    """The system prompt as two cached blocks: what every member of staff reads, then this one's role.

    The shared block comes first so a question to the coach and then one to
    the scout read the same cached prefix."""
    role, name, title, voice = STAFF[who]
    brief = optional(lambda: json.loads(repo_file("data/brief.json")), {})
    brief_md = optional(lambda: repo_file(latest_in("data/briefs", r"\d{4}-\d{2}-\d{2}\.md")), "No brief today.")
    report = optional(lambda: repo_file(latest_in("data/reports", r"league-\d{4}-\d{2}-\d{2}\.md"))[:15000], "No league report.")
    squad = optional(lambda: repo_file("data/squad_override.json"), "None recorded.")
    shared = "\n\n".join([
        APP_RULES,
        "# Shared rules\n\n" + repo_file("docs/agent-rules.md").strip(),
        "# The playbook (docs/playbook.md)\n\n" + optional(lambda: repo_file("docs/playbook.md"), "Missing.").strip(),
        "# Today's brief\n\n" + brief_md.strip(),
        "# Latest league report\n\n" + report.strip(),
        "# Every player's xPts by gameweek (all_players in brief.json)\n\n" + players_table(brief),
        "# Recorded squad changes since the last deadline (squad_override.json)\n\n" + squad.strip(),
    ])
    mine = "\n\n".join([f"You are {name}, the FPL {title}. {voice}",
                         "# Your role\n\n" + role_text(role),
                         "# Now\n\n" + today_line(brief, now)])
    return [{"type": "text", "text": shared, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": mine, "cache_control": {"type": "ephemeral"}}]


def clean_history(history):
    """The conversation as the app sent it: text only, user first, user last, within the limits.

    Only text goes back to the model, never thinking blocks, so every turn's
    reasoning is dropped as a whole, which the API allows."""
    if not isinstance(history, list) or not 0 < len(history) <= MAX_TURNS:
        return None
    out = []
    for m in history:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            return None
        text = str(m.get("text") or "").strip()
        if not text or len(text) > (MAX_TEXT if m["role"] == "user" else 4 * MAX_TEXT):
            return None
        out.append({"role": m["role"], "content": text})
    if out[0]["role"] != "user" or out[-1]["role"] != "user":
        return None
    return out


def converse(who, messages, emit, deep=False):
    """Stream one answer from a member of staff. emit() gets {"text": ...},
    {"searching": true} while a web search runs, then {"done": ...} or {"error": ...}.
    deep=True asks DEEP_MODEL instead of MODEL. Only text goes back in the
    history, so a conversation can switch models between questions."""
    import anthropic                               # only the staff's answers need it
    client = anthropic.Anthropic()
    system = system_for(who)
    messages = list(messages)
    try:
        for _ in range(4):                         # a long search pauses the turn; carry on from it
            with client.beta.messages.stream(
                    model=DEEP_MODEL if deep else MODEL, max_tokens=16000, system=system, messages=messages,
                    thinking={"type": "adaptive"}, output_config={"effort": EFFORT},
                    tools=[{"type": "web_search_20260318", "name": "web_search", "max_uses": 5}],
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default") as stream:
                for ev in stream:
                    if ev.type == "text":
                        emit({"text": ev.text})
                    elif ev.type == "content_block_start" and ev.content_block.type == "server_tool_use":
                        emit({"searching": True})
                final = stream.get_final_message()
            if final.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": final.content})
    except anthropic.RateLimitError:
        return emit({"error": "Claude is busy; try again in a minute"})
    except anthropic.APIStatusError as e:
        return emit({"error": f"Claude said {e.status_code}"})
    except anthropic.APIConnectionError:
        return emit({"error": "couldn't reach Claude"})
    if final.stop_reason == "refusal":
        return emit({"error": "Claude declined to answer that"})
    emit({"done": True, "cut": final.stop_reason == "max_tokens", "model": final.model})


class Limiter:
    """At most `n` posts in any hour: a mistake in the app can't start a stream of agent runs."""

    def __init__(self, n):
        self.n, self.times = n, []

    def ok(self, now=None):
        now = now or time.time()
        self.times = [t for t in self.times if now - t < 3600]
        if len(self.times) >= self.n:
            return False
        self.times.append(now)
        return True


LIMIT = Limiter(POSTS_PER_HOUR)


# ------------------------------------------------------------------ server

class Handler(BaseHTTPRequestHandler):
    server_version = "fpld"

    def log_message(self, fmt, *args):            # paths only: tokens travel in headers and fragments
        sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    # -- helpers
    def cors(self):
        origin = self.headers.get("Origin", "").rstrip("/")
        if origin in ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Max-Age", "600")

    def reply(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def stream(self, who, messages, deep=False):
        """Server-sent events: one "data:" line of JSON per piece of the answer."""
        self.send_response(200)
        self.cors()
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def emit(event):
            try:
                self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
                self.wfile.flush()
            except OSError:                        # the phone went away; nothing to tell it
                pass
        try:
            converse(who, messages, emit, deep)
        except (urllib.error.URLError, KeyError, ValueError) as e:
            emit({"error": f"couldn't read the brief from GitHub ({type(e).__name__})"})

    def redirect(self, url):
        self.send_response(302)
        self.send_header("Location", url)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def page(self, code, text):
        raw = f"<!doctype html><meta charset=utf-8><title>FPLD</title><p>{text}</p>".encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def session(self):
        auth = self.headers.get("Authorization", "")
        payload = verify(auth[7:]) if auth.startswith("Bearer ") else None
        return payload if payload and payload.get("u") == OWNER else None

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 200000:
            return None
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return None

    # -- routes
    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        if url.path == "/health":
            return self.reply(200, {"ok": True})
        if url.path == "/auth/login":
            back = q.get("return", "/")
            back = back if back.startswith("/") and not back.startswith("//") else "/"
            state = sign({"r": back, "n": secrets.token_urlsafe(8), "exp": time.time() + 600})
            return self.redirect("https://github.com/login/oauth/authorize?" + urllib.parse.urlencode(
                {"client_id": os.environ["GITHUB_CLIENT_ID"], "state": state, "allow_signup": "false",
                 "redirect_uri": f"https://{PUBLIC_HOST or self.headers.get('Host')}/auth/callback"}))
        if url.path == "/auth/callback":
            state = verify(q.get("state", ""))
            if not state or not q.get("code"):
                return self.page(400, "That sign-in link has expired. Go back to the app and try again.")
            try:
                token = oauth_exchange(q["code"])
                login = github("user", token)["login"] if token else None
            except (urllib.error.URLError, KeyError, ValueError):
                login = None
            if login != OWNER:
                return self.page(403, "This app is managed by one person. The public version is at "
                                      f'<a href="{SITE_URL}">{SITE_URL}</a>.')
            session = sign({"u": login, "exp": time.time() + SESSION_DAYS * 86400})
            return self.redirect(f"{SITE_URL}{state['r']}#fpld-session={session}")
        if url.path == "/api/me":
            s = self.session()
            return (self.reply(200, {"login": s["u"], "expires": s["exp"], "mode": mode()}) if s
                    else self.reply(401, {"error": "sign in"}))
        if url.path == "/api/replies":
            if not self.session():
                return self.reply(401, {"error": "sign in"})
            try:
                issue, after = int(q.get("issue", "0")), int(q.get("after", "0"))
            except ValueError:
                return self.reply(400, {"error": "issue and after are numbers"})
            if issue <= 0:
                return self.reply(400, {"error": "issue is a number"})
            try:
                return self.reply(200, {"replies": replies(issue, after, os.environ["GITHUB_TOKEN"])})
            except urllib.error.HTTPError as e:
                return self.reply(502, {"error": f"GitHub said {e.code}"})
        return self.reply(404, {"error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path not in ("/api/ask", "/api/done"):
            return self.reply(404, {"error": "not found"})
        if not self.session():
            return self.reply(401, {"error": "sign in"})
        data = self.body()
        if data is None:
            return self.reply(400, {"error": "send JSON"})
        if path == "/api/ask":
            who, messages = data.get("who"), clean_history(data.get("messages"))
            if who not in STAFF or not messages:
                return self.reply(400, {"error": f"who is one of {', '.join(STAFF)}; messages alternate user and "
                                                 f"assistant, start and end with user, at most {MAX_TURNS}"})
            if not LIMIT.ok():
                return self.reply(429, {"error": f"more than {POSTS_PER_HOUR} questions this hour; try again later"})
            if mode() == "api":
                return self.stream(who, messages, data.get("deep") is True)
            # On GitHub the issue holds the conversation: post only the newest question.
            return self.post(question_body(who, messages[-1]["content"]), mode="github", who=who)
        body = done_body(data.get("moves") or [])
        if not body:
            return self.reply(400, {"error": "moves is a list of [out, in] names"})
        if not LIMIT.ok():
            return self.reply(429, {"error": f"more than {POSTS_PER_HOUR} posts this hour; try again later"})
        return self.post(body)

    def post(self, body, **extra):
        """Post a comment as the owner on the open brief issue."""
        token = os.environ["GITHUB_TOKEN"]
        try:
            issue = brief_issue(token)
            if not issue:
                return self.reply(409, {"error": "no open brief issue to post on"})
            c = github(f"repos/{REPO}/issues/{issue}/comments", token, "POST", {"body": body})
        except urllib.error.HTTPError as e:
            return self.reply(502, {"error": f"GitHub said {e.code}"})
        return self.reply(200, {"issue": issue, "id": c["id"], "url": c["html_url"], "at": c["created_at"], **extra})


def main():
    secret()                                       # refuse to start without one
    for name in ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "GITHUB_TOKEN"):
        if not os.environ.get(name):
            raise SystemExit(f"{name} is not set (Railway: the service's Variables)")
    port = int(os.environ.get("PORT", "8080"))
    how = "answering from the API" if mode() == "api" else "asking the staff on GitHub"
    print(f"fpld server on port {port}, letting in {OWNER}, for {SITE_URL}, {how}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
