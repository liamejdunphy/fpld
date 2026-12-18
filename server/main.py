#!/usr/bin/env python3
"""The manager's door: the only way to change anything from the web app.

The public site (GitHub Pages) is read-only for everyone. This small
service, run on Railway, lets one person sign in with GitHub and then:

    POST /api/ask    a question for one of the staff, posted on the open
                     brief issue as "/coach ...", "/gaffer ..." and so on
    GET  /api/replies the staff's answers on that issue since a comment
    POST /api/done   a transfer you have made, posted as "/done Out>In"

The staff only answer comments from the repository owner, so the comment
must be posted as you: GITHUB_TOKEN is a fine-grained token from your
account, limited to this repository's issues. It never leaves this server.

Signing in: /auth/login sends you to GitHub, /auth/callback checks that the
account is OWNER and sends you back to the site with a signed session in the
address fragment (never sent to a server, so it stays out of logs). The site
keeps it on the device and sends it as "Authorization: Bearer ...". Any
other GitHub account is turned away. The GitHub sign-in token is used once,
to read who you are, and is not kept.

Environment (set in Railway's Variables, never in the repository):

    GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET   a GitHub OAuth app
    GITHUB_TOKEN     fine-grained token: this repository, Issues read and write
    SESSION_SECRET   any long random string; changing it signs everyone out
    OWNER            the GitHub login let in (default: the repository's owner)
    REPO             owner/name (default liamejdunphy/fpld)
    SITE_URL         where the app lives (default https://fpld.youmecicd.com)
    EXTRA_ORIGINS    more sites allowed to call the API, comma-separated
                     (e.g. http://localhost:3000 while developing)
    PORT             set by Railway

Python standard library only, like the rest of the project. Nothing here
talks to FPL.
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
MAX_TEXT = 2000
POSTS_PER_HOUR = 20                         # each question starts a paid agent run

# The command for each member of staff, the name each signs with on the first
# line of a reply, and the word in its bot account's login (as in
# .github/scripts/collect_notes.py; this folder is deployed on its own).
STAFF = {"coach": ("Pep Talk", "coach"), "gaffer": ("Gaffer", "gaffer"), "scout": ("Radar", "radar"),
         "analyst": ("Dossier", "dossier"), "quant": ("Moneyball", "moneyball")}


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


def who_wrote(login, body):
    first = (body or "").lstrip().split("\n", 1)[0]
    for who, (name, _) in STAFF.items():
        if f"**{name}**" in first:
            return who
    for who, (_, word) in STAFF.items():
        if word in (login or "").lower():
            return who
    return None


def question_body(who, text):
    """The comment that asks one of the staff. Starts with their command, so
    the workflow for that member of staff answers it."""
    text = re.sub(r"^\s*/\w+\s*", "", text.strip())        # no second command
    return f"/{who} {text}\n\n_Asked from the app._"


def done_body(moves):
    """'/done A>B, C>D' from [["A", "B"], ...]; names may not hold > or ,."""
    clean = lambda n: re.sub(r"[>,\n]", " ", str(n)).strip()
    pairs = [f"{clean(a)}>{clean(b)}" for a, b in moves if clean(a) and clean(b)]
    return "/done " + ", ".join(pairs) + "\n\n_Recorded from the app._" if pairs else None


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
        if n > 20000:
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
            return self.reply(200, {"login": s["u"], "expires": s["exp"]}) if s else self.reply(401, {"error": "sign in"})
        if url.path == "/api/replies":
            if not self.session():
                return self.reply(401, {"error": "sign in"})
            try:
                issue, after = int(q.get("issue", "0")), int(q.get("after", "0"))
            except ValueError:
                return self.reply(400, {"error": "issue and after are numbers"})
            token = os.environ["GITHUB_TOKEN"]
            out, page = [], 1
            while page <= 5:
                got = github(f"repos/{REPO}/issues/{issue}/comments?per_page=100&page={page}", token)
                for c in got:
                    login = (c.get("user") or {}).get("login")
                    if c["id"] > after and login != OWNER:
                        who = who_wrote(login, c.get("body"))
                        if who:
                            out.append({"id": c["id"], "who": who, "at": c["created_at"],
                                        "url": c["html_url"], "body": c["body"]})
                if len(got) < 100:
                    break
                page += 1
            return self.reply(200, {"replies": out})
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
            who, text = data.get("who"), str(data.get("text") or "")
            if who not in STAFF or not text.strip() or len(text) > MAX_TEXT:
                return self.reply(400, {"error": f"who is one of {', '.join(STAFF)}; text is 1 to {MAX_TEXT} characters"})
            body = question_body(who, text)
        else:
            body = done_body(data.get("moves") or [])
            if not body:
                return self.reply(400, {"error": "moves is a list of [out, in] names"})
        if not LIMIT.ok():
            return self.reply(429, {"error": f"more than {POSTS_PER_HOUR} posts this hour; try again later"})
        token = os.environ["GITHUB_TOKEN"]
        try:
            issue = brief_issue(token)
            if not issue:
                return self.reply(409, {"error": "no open brief issue to post on"})
            c = github(f"repos/{REPO}/issues/{issue}/comments", token, "POST", {"body": body})
        except urllib.error.HTTPError as e:
            return self.reply(502, {"error": f"GitHub said {e.code}"})
        return self.reply(200, {"issue": issue, "id": c["id"], "url": c["html_url"], "at": c["created_at"]})


def main():
    secret()                                       # refuse to start without one
    for name in ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "GITHUB_TOKEN"):
        if not os.environ.get(name):
            raise SystemExit(f"{name} is not set (Railway: the service's Variables)")
    port = int(os.environ.get("PORT", "8080"))
    print(f"fpld server on port {port}, letting in {OWNER}, for {SITE_URL}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
