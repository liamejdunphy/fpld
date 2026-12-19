#!/usr/bin/env python3
"""Make the agents' subscription token from a phone, in a GitHub Codespace.

`claude setup-token` wants a code pasted into a terminal, and a phone can't
paste into the Codespaces terminal. This runs the command behind a small web
page instead: open the page from the Ports tab, follow its sign-in link,
paste the code into an ordinary text box, then copy the token it shows into
the repository's Actions secret CLAUDE_CODE_OAUTH_TOKEN.

    python3 tools/token_page.py

The page is served on port 8765 of the codespace. Codespaces forwards it as
a private port, so only your GitHub account can open it. The token is shown
on the page and nowhere else: it isn't written to a file or printed in the
terminal. "Finished" stops the server. It installs Claude Code first if the
codespace doesn't have it. Standard library only.
"""

import fcntl
import html
import os
import pty
import re
import select
import shutil
import struct
import subprocess
import sys
import termios
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765
ESC = re.compile(r"\x1b\[(\d*)([CG])|\x1b\[[0-9;?]*[a-zA-Z]|\x1b\][^\x07]*\x07|\x1b[=>]")
TOKEN = re.compile(r"sk-ant-oat[\w-]+")
URL = re.compile(r"https://claude\.ai/oauth/authorize\?\S+")

out = []          # the command's output so far, escape codes removed
fd = None
child = None


def plain(raw):
    """Terminal output as text: cursor moves become spaces, other escapes go."""
    def swap(m):
        if m.group(2) == "C":
            return " " * int(m.group(1) or 1)
        return " " if m.group(2) == "G" else ""
    return ESC.sub(swap, raw).replace("\r", "")


def start():
    """Run the command afresh, forgetting any earlier attempt."""
    global child
    if child:
        try:
            os.kill(child, 9)
        except OSError:
            pass
    out.clear()
    threading.Thread(target=run, daemon=True).start()
    time.sleep(4)                        # long enough for the sign-in link to appear


def run():
    global fd, child
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp("claude", ["claude", "setup-token"])
    child = pid
    # A wide window, so the sign-in link isn't broken across lines.
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 1000, 0, 0))
    while True:
        r, _, _ = select.select([fd], [], [], 0.5)
        if r:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            out.append(plain(chunk.decode("utf-8", "replace")))


def page():
    text = "".join(out)
    token = TOKEN.findall(text)
    link = URL.findall(text)
    body = ["<h1>Subscription token</h1>"]
    if token:
        t = html.escape(token[-1])
        body += ["<p><b>Done.</b> Copy the token, then in the repository open Settings → Secrets and variables → "
                 "Actions → New repository secret. Name: <code>CLAUDE_CODE_OAUTH_TOKEN</code>. Paste the token as the value.</p>",
                 f'<textarea id="t" rows="4" readonly>{t}</textarea>',
                 '<p><button onclick="navigator.clipboard.writeText(document.getElementById(\'t\').value)'
                 '.then(()=>this.textContent=\'Copied\')">Copy token</button></p>',
                 '<form method="post" action="/stop"><button>Finished: stop this page</button></form>']
    elif link and "×" in text[text.rfind(link[-1]):]:
        after = text[text.rfind(link[-1]):]
        why = " ".join(l.strip() for l in after[after.rfind("×"):].split("\n")[:2]).lstrip("× ")
        body += [f"<p><b>That didn't work.</b> {html.escape(why)}</p>",
                 '<form method="post" action="/retry"><button>Start again with a new sign-in link</button></form>']
    elif link:
        body += [f'<p>1. <a href="{html.escape(link[-1])}" target="_blank" rel="noreferrer">Sign in to Claude</a> '
                 "with the account that has your subscription, and copy the code it gives you.</p>",
                 '<form method="post" action="/code"><p>2. Paste the code here:</p>'
                 '<input name="code" autocomplete="off" autocapitalize="off" spellcheck="false">'
                 "<p><button>Send the code</button></p></form>"]
    else:
        body.append("<p>Starting… this page refreshes itself.</p>")
    if not token:
        body.append('<details><summary>What the command says</summary><pre>'
                    + html.escape(re.sub(r"\n{3,}", "\n\n", text)[-3000:]) + "</pre></details>")
    refresh = "" if token or link else '<meta http-equiv="refresh" content="2">'
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>" + refresh +
            "<style>body{font:17px system-ui;margin:20px;max-width:640px}input,textarea{width:100%;font:16px monospace;"
            "box-sizing:border-box;padding:8px}button{font-size:17px;padding:10px 16px}pre{white-space:pre-wrap}</style>"
            + "".join(body))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):          # keeps the code and token out of the terminal
        pass

    def send(self, text, code=200):
        raw = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.send(page())

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        form = urllib.parse.parse_qs(self.rfile.read(size).decode("utf-8"))
        if self.path == "/code":
            code = (form.get("code") or [""])[0].strip()
            if code and fd is not None:
                os.write(fd, code.encode("utf-8"))
                time.sleep(0.3)
                os.write(fd, b"\r")
                time.sleep(4)            # the token takes a moment to come back
            return self.send(page())
        if self.path == "/retry":
            start()
            return self.send(page())
        if self.path == "/stop":
            self.send("<p>Stopped. You can close this page and delete the codespace.</p>")
            if child:
                try:
                    os.kill(child, 9)
                except OSError:
                    pass
            threading.Thread(target=self.server.shutdown).start()
            return
        self.send("not found", 404)


def main():
    if not shutil.which("claude"):
        print("Installing Claude Code (about a minute)…", flush=True)
        subprocess.run(["npm", "install", "-g", "@anthropic-ai/claude-code"], check=True,
                       stdout=subprocess.DEVNULL)
    start()
    print(f"Open port {PORT} from the Ports tab (the globe icon), or the pop-up that offers to open it in a browser.")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    sys.exit(0)


if __name__ == "__main__":
    main()
