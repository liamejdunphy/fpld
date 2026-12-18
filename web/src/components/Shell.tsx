import type { ReactNode } from "react";
import { loadBrief, loadLive, teamId } from "@/lib/brief";
import { deadlineLabel, money, ordinal, standings } from "@/lib/view";
import { Nav } from "./Nav";
import { ViewSwitch } from "./ViewSwitch";
import { SkinSwitch } from "./SkinSwitch";

export function Panel({ title, tone, children }: { title?: string; tone?: "deep" | "note"; children: ReactNode }) {
  return (
    <section className={`pnl${tone ? ` ${tone}` : ""}`}>
      {title ? <h2 className="hd">{title}</h2> : null}
      {children}
    </section>
  );
}

/** The frame every tab shares: header strip, menu, club panel.
 *  `live` is the tab's view of the gameweek being played; a tab without one shows the same thing in both views. */
export function Shell({ title, children, live: liveBody }: { title: string; children: ReactNode; live?: ReactNode }) {
  const brief = loadBrief();
  if (!brief) {
    return (
      <div className="page"><div className="wrap">
        <Panel title="NO BRIEF ON FILE">The app reads data/brief.json, which the daily run writes. Run <span className="accent">python3 fpld_brief.py --json</span> first.</Panel>
      </div></div>
    );
  }
  const rows = standings(brief.title_race?.table ?? [], teamId());
  const me = rows.find((r) => r.mine);
  const s = brief.squad_state;
  const live = loadLive();
  const liveWord = live?.status === "in_play" ? "IN PLAY" : "FINAL";
  return (
    <div className="page">
      <div className="wrap">
        <header className="pnl deep top">
          <div className="club">{(me?.name ?? "MY CLUB").toUpperCase()} F.C.</div>
          <h1>{title}</h1>
          <div className="headright">
            <div className={live ? "label only-next" : "label"}>GAMEWEEK {brief.gw} · DEADLINE {deadlineLabel(brief.deadline)}</div>
            {live ? <div className="label only-live">GAMEWEEK {live.gw} {liveWord} · {liveBody ? `AS OF ${deadlineLabel(live.written)}` : `THIS TAB IS FOR GAMEWEEK ${brief.gw}`}</div> : null}
            {live ? <ViewSwitch live={`GW${live.gw} ${liveWord}`} next={`GW${brief.gw} NEXT`} /> : null}
            <SkinSwitch />
          </div>
        </header>
        <div className="cols">
          <nav className="side" aria-label="Sections">
            <Nav />
            <Panel title="CLUB">
              <div className="kv">
                <span>Position</span><span>{me ? `${ordinal(me.rank)}${me.gap ? `, ${String(me.gap).replace("-", "−")}` : ""}` : "—"}</span>
                <span>Bank</span><span>{money(s.bank)}</span>
                <span>Transfers</span><span>{s.free_transfers}</span>
                <span>Sells for</span><span>{money(s.squad_sell)}</span>
                <span>Chips</span><span>{s.chips.length > 2 ? `${s.chips.length} left` : s.chips.join(", ") || "None left"}</span>
                {/* Chips come in two sets: the first must be used by GW19, the second unlocks at GW20. */}
                <span>Use by</span><span>{brief.gw <= 19 ? "GW19" : "GW38"}</span>
                {brief.gw <= 19 ? <><span>New set</span><span>GW20</span></> : null}
                <span>Risk dial</span><span className="good">{brief.dial.mode}</span>
              </div>
            </Panel>
          </nav>
          {live && liveBody
            ? <main className="main"><div className="view only-next">{children}</div><div className="view only-live">{liveBody}</div></main>
            : <main className="main">{children}</main>}
        </div>
      </div>
    </div>
  );
}
