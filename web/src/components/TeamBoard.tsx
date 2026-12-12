"use client";
import { useState } from "react";
import type { Pos } from "@/lib/brief";
import { kitFor, numberOutline } from "@/lib/kits";
import { armband, expected, formation, swap, type Lineup } from "@/lib/lineup";
import { money, pct, type PlayerView } from "@/lib/view";
import { Fixtures } from "./Fixtures";

const LINES: Pos[] = ["FWD", "MID", "DEF", "GK"];

function Shirt({ p, n, on, tag, onPick }: { p: PlayerView; n: number; on: boolean; tag: string; onPick: () => void }) {
  const kit = kitFor(p.club, p.pos === "GK");
  const outline = numberOutline(kit);
  return (
    <button type="button" className="shirt" onClick={onPick} aria-pressed={on} aria-label={`${p.name}, ${p.club}`}>
      <svg width="60" height="56" viewBox="0 0 30 28" aria-hidden="true" shapeRendering="crispEdges">
        <path d="M9 2h4l2 2 2-2h4l7 4-3 6-3-2v16H8V10l-3 2-3-6z" fill={kit.body} stroke={kit.trim} strokeWidth="2" />
        {kit.stripe && <g fill={kit.stripe}><rect x="10" y="4" width="2" height="21" /><rect x="14" y="6" width="2" height="19" /><rect x="18" y="4" width="2" height="21" /></g>}
        <text x="15" y="19" textAnchor="middle" fontSize={n > 9 ? 6 : 8} fontFamily="'Press Start 2P', monospace" fill={kit.ink} stroke={outline} strokeWidth={outline ? 2 : undefined} paintOrder="stroke">{n}</text>
      </svg>
      <span>{p.name} <span className="accent">{tag}</span></span>
      <span className="soft meta"><span>{p.fixture}</span><span>{p.xpts.toFixed(1)}</span></span>
    </button>
  );
}

export function TeamBoard({ players, call, gw, children }: { players: Record<string, PlayerView>; call: Lineup; gw: number; children?: React.ReactNode }) {
  const [lineup, setLineup] = useState<Lineup>(call);
  const [selected, setSelected] = useState(call.captain);
  const [swapping, setSwapping] = useState(false);
  const [view, setView] = useState<"pitch" | "table">("pitch");
  const [message, setMessage] = useState("Pick a player to open his file.");

  const posOf = (n: string) => players[n].pos;
  const all = [...lineup.xi, ...lineup.bench];
  const tag = (n: string) => (n === lineup.captain ? "(C)" : n === lineup.vice ? "(V)" : "");
  const pick = (name: string) => {
    if (!swapping || name === selected) { setSelected(name); setSwapping(false); setMessage(""); return; }
    const r = swap(lineup, selected, name, posOf);
    if (r.ok) { setLineup(r.lineup); setSelected(name); }
    setSwapping(false); setMessage(r.message);
  };
  const band = (role: "captain" | "vice") => {
    const r = armband(lineup, selected, role);
    if (r.ok) setLineup(r.lineup);
    setMessage(r.message);
  };
  const shirt = (n: string) => <Shirt key={n} p={players[n]} n={all.indexOf(n) + 1} on={n === selected} tag={tag(n)} onPick={() => pick(n)} />;
  const row = (n: string) => {
    const p = players[n];
    return (
      <tr key={n} className={n === selected ? "on" : undefined}>
        <th scope="row">{p.pos}</th>
        <td><button type="button" className="lnk" onClick={() => pick(n)}>{p.name}</button> <span className="soft">{p.club}</span> {tag(n)}</td>
        <td className="r" data-label="xPts">{p.xpts.toFixed(1)}</td><td className="r" data-label="5 GW">{p.xpts5.toFixed(1)}</td>
        <td className="r" data-label="To score">{pct(p.toScore)}</td><td className="r" data-label="Clean sheet">{pct(p.cleanSheet)}</td>
        <td className="wide"><Fixtures list={p.fixtures} /></td>
        <td className={p.minutesRisk ? "mins bad wide" : "mins wide"} data-label="Last six">{p.minutes.join(" ")}{p.minutesRisk ? " !" : ""}</td>
      </tr>
    );
  };
  const table = (names: string[], subs: string[]) => (
    <div className="scroll"><table className="t stack">
      <thead><tr><th scope="col">POS</th><th scope="col">PLAYER</th><th scope="col" className="r">XPTS</th><th scope="col" className="r">5 GW</th><th scope="col" className="r">TO SCORE</th><th scope="col" className="r">C. SHEET</th><th scope="col">NEXT FIVE</th><th scope="col">LAST SIX</th></tr></thead>
      <tbody>{names.map(row)}</tbody>
      <tbody>
        <tr><td colSpan={8} className="label wide" style={{ paddingTop: 12 }}>SUBSTITUTES, IN ORDER</td></tr>
        {subs.map(row)}
      </tbody>
    </table></div>
  );
  const f = players[selected];

  return (
    <div className="cols">
      <section className="pnl" style={{ flex: view === "table" ? "1 1 100%" : "2 1 440px", minWidth: 0 }}>
        <div className="top" style={{ marginBottom: 10 }}>
          <h2 className="hd" style={{ margin: 0 }}>GAMEWEEK {gw} · {formation(lineup.xi, posOf)} · EXPECTED {expected(lineup, (n) => players[n].xpts).toFixed(1)} POINTS</h2>
          <div className="btns">
            <button type="button" className="btn" aria-pressed={view === "pitch"} onClick={() => setView("pitch")}>PITCH</button>
            <button type="button" className="btn" aria-pressed={view === "table"} onClick={() => setView("table")}>TABLE</button>
          </div>
        </div>
        {view === "pitch" ? (
          <>
            <div className="pitch">{LINES.map((pos) => <div key={pos} className={`line n${lineup.xi.filter((n) => posOf(n) === pos).length}`}>{lineup.xi.filter((n) => posOf(n) === pos).map(shirt)}</div>)}</div>
            <div className="label" style={{ marginTop: 10 }}>SUBSTITUTES, IN ORDER</div>
            <div className="subs line">{lineup.bench.map(shirt)}</div>
          </>
        ) : (
          <>
            {table(lineup.xi, lineup.bench)}
            <div className="soft" style={{ marginTop: 8 }}>Next five: (H) home, (A) away, then difficulty from 2 (easy) to 5 (hard). Last six: minutes played; ! marks a rotation risk.</div>
          </>
        )}
      </section>

      <div className="col" style={{ flex: "1 1 340px" }}>
        <section className="pnl">
          <h2 className="hd">PLAYER FILE · {f.name.toUpperCase()}</h2>
          <div className="kv">
            <span>Club, position</span><span>{f.club}, {f.pos}</span>
            <span>This week</span><span>{f.fixture}, {f.xpts.toFixed(1)} xPts</span>
            <span>Next five gameweeks</span><span>{f.xpts5.toFixed(1)} xPts</span>
            <span>Price now / sells for</span><span>{money(f.price)} / {money(f.sell)}</span>
            <span>Form</span><span>{f.form.toFixed(1)}</span>
            <span>Owned overall</span><span>{f.owned.toFixed(1)}%</span>
            <span>Minutes, last six</span><span className={f.minutesRisk ? "bad" : undefined}>{f.minutes.join(" ") || "—"}</span>
            <span>Starts</span><span className={f.minutesRisk ? "bad" : undefined}>{f.starts} of {f.matches}</span>
            <span>Chance of playing</span><span>{pct(f.play)}</span>
            <span>Bookmakers: to score</span><span>{pct(f.toScore)}</span>
            <span>Bookmakers: clean sheet</span><span>{pct(f.cleanSheet)}</span>
            <span>Bookmakers: team goals</span><span>{f.teamGoals == null ? "—" : f.teamGoals.toFixed(1)}</span>
            <span>Set pieces</span><span>{f.setPieces}</span>
          </div>
          {f.news ? <div className="bad" style={{ marginTop: 8 }}>{f.status.toUpperCase()}: {f.news}</div> : null}
          <div className="label" style={{ marginTop: 8 }}>NEXT FIVE</div>
          <div><Fixtures list={f.fixtures} /></div>
        </section>
        {children}
        <section className="pnl">
          <div style={{ minHeight: 50, marginBottom: 10 }} role="status">{swapping ? `Now pick the player to swap ${selected} with.` : message}</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 8 }}>
            <button type="button" className="btn" onClick={() => band("captain")}>MAKE CAPTAIN</button>
            <button type="button" className="btn" onClick={() => band("vice")}>MAKE VICE</button>
            <button type="button" className="btn" aria-pressed={swapping} onClick={() => { setSwapping(!swapping); setMessage(""); }}>SWAP WITH</button>
            <button type="button" className="btn" onClick={() => { setLineup(call); setSelected(call.captain); setSwapping(false); setMessage("Back to the brief's call."); }}>BACK TO THE CALL</button>
          </div>
          <div className="soft" style={{ marginTop: 8 }}>Changes here are a sketch. Nothing is saved and nothing is sent to FPL.</div>
        </section>
      </div>
    </div>
  );
}
