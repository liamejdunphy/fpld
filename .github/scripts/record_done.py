#!/usr/bin/env python3
"""Record a transfer the user says they have made, from a /done comment.

    /done                      the transfers in the brief's call
    /done Calafiori>Hill       a named swap; separate several with commas
    /done Gvardiol>Bogle ft=0 bank=0.3
    /done ft=1 bank=0.4        correct the numbers on the recorded squad

FPL's API does not show a transfer until the deadline passes, so the
brief and the agents keep advising on the old squad until it is recorded
in data/squad_override.json. No model is involved.

Free transfers and bank are worked out from the brief (one free transfer
per move, the outgoing player's selling price less the incoming price)
unless ft= or bank= is given. Reads COMMENT_BODY; run from the repository
root. Writes the reply to reply.md. Stdlib only.
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, ".")
import fpld_brief as B

DATA = Path("data")


def parse(comment):
    """(swaps, ft, bank) from the text after /done."""
    text = re.sub(r"^\s*/done\b", "", comment.strip(), count=1, flags=re.I)
    ft = bank = None
    m = re.search(r"\bft\s*=\s*(\d+)", text, flags=re.I)
    if m:
        ft, text = int(m.group(1)), text.replace(m.group(0), " ")
    m = re.search(r"\bbank\s*=\s*£?(\d+(?:\.\d+)?)m?", text, flags=re.I)
    if m:
        bank, text = float(m.group(1)), text.replace(m.group(0), " ")
    text = text.replace("→", ">").replace("->", ">")
    swaps = [re.sub(r"\s*>\s*", ">", s.strip()) for s in re.split(r"[,;\n]", text) if ">" in s]
    return swaps, ft, bank


def set_numbers(brief, ft, bank):
    """Change free transfers and bank on the recorded squad, or record the
    brief's squad with them if nothing is recorded for this gameweek."""
    path = DATA / "squad_override.json"
    gw = brief.get("gw")
    try:
        if datetime.fromisoformat(brief["deadline"].replace("Z", "+00:00")) < datetime.now(timezone.utc):
            gw += 1
    except Exception:
        pass
    try:
        ov = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        ov = None
    if not ov or ov.get("gw") != gw:
        squad = brief.get("squad") or []
        if not squad or gw is None:
            return None
        ov = {"gw": gw, "players": [p["id"] for p in squad], "names": [p["name"] for p in squad],
              "free_transfers": None, "bank": None, "note": "Recorded from a /done reply on the brief"}
    if ft is not None:
        ov["free_transfers"] = ft
    if bank is not None:
        ov["bank"] = bank
    ov["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    path.write_text(json.dumps(ov, indent=1) + "\n", encoding="utf-8")
    return ov


def main():
    comment = os.environ.get("COMMENT_BODY", "")
    swaps, ft, bank = parse(comment)
    try:
        brief = json.loads((DATA / "brief.json").read_text(encoding="utf-8"))
    except Exception:
        brief = {}

    if not swaps and (ft is not None or bank is not None):
        ov = set_numbers(brief, ft, bank)
        if ov:
            show = lambda v, f: "not recorded" if v is None else f.format(v)
            reply = (f"Recorded for GW{ov['gw']}: free transfers {show(ov['free_transfers'], '{}')}, "
                     f"bank {show(ov['bank'], '£{:.1f}m')}. The squad itself is unchanged.")
        else:
            reply = "Nothing recorded: there is no squad in the brief to attach those numbers to."
        Path("reply.md").write_text(f"> 📝 **Squad record**\n\n{reply}\n", encoding="utf-8")
        return

    if not swaps:
        moves = (brief.get("recommendation") or {}).get("transfers") or []
        swaps = [f"{m['out']['name']}>{m['in']['name']}" for m in moves]
        if not swaps:
            reply = ("Nothing recorded. The brief's call had no transfer, so I don't know what you did. "
                     "Reply with the move, for example `/done Calafiori>Hill`.")
            Path("reply.md").write_text(f"> 📝 **Squad record**\n\n{reply}\n", encoding="utf-8")
            return

    # Work out free transfers and bank unless the comment gave them.
    B.HOME = DATA
    B.PLAYERS = DATA / "players.json"
    pmap = B.load_player_map() or {}
    state = brief.get("squad_state") or {}
    sells = {p["id"]: p.get("sell", p["price"]) for p in brief.get("squad") or []}
    notes = []
    try:
        if ft is None and state.get("free_transfers") is not None:
            ft = max(0, state["free_transfers"] - len(swaps))
        if bank is None and state.get("bank") is not None:
            money = state["bank"]
            for swap in swaps:
                out_raw, in_raw = swap.split(">", 1)
                out_id = B.resolve_player(pmap, out_raw.strip(), within=set(sells))
                in_id = B.resolve_player(pmap, in_raw.strip())
                money += sells[out_id] - pmap[str(in_id)]["price"]
            bank = round(money, 1)
            if bank < 0:
                notes.append(f"By the brief's prices this leaves the bank at £{bank:.1f}m, which can't be right. "
                             "Reply `/done bank=X` with the real figure.")
                bank = None
    except SystemExit:
        pass   # the squad command below reports the name problem properly

    cmd = [sys.executable, "fpld_brief.py", "--home", str(DATA)]
    for swap in swaps:
        cmd += ["--squad-swap", swap]
    if ft is not None:
        cmd += ["--ft", str(ft)]
    if bank is not None:
        cmd += ["--bank", str(bank)]
    cmd += ["--note", "Recorded from a /done reply on the brief"]
    run = subprocess.run(cmd, capture_output=True, text=True)
    out = (run.stdout + run.stderr).strip()

    if run.returncode != 0:
        reply = f"Nothing recorded.\n\n```\n{out}\n```\n\nFix the name and reply again, for example `/done Calafiori>Hill`."
    else:
        reply = (f"Recorded: {', '.join(s.replace('>', ' → ') for s in swaps)}.\n\n```\n{out}\n```\n\n"
                 "The next brief and the staff will use this squad. "
                 "If free transfers or bank are wrong, reply `/done ft=N bank=X`."
                 + ("\n\n" + "\n".join(notes) if notes else ""))
    Path("reply.md").write_text(f"> 📝 **Squad record**\n\n{reply}\n", encoding="utf-8")
    print(reply)


if __name__ == "__main__":
    main()
