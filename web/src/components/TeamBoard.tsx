"use client";
import { useState } from "react";
import type { Pos } from "@/lib/brief";
import { KitShirt, Portrait } from "@/components/Kit";
import { armband, expected, formation, swap, type Lineup } from "@/lib/lineup";
import { money, pct, type PlayerView } from "@/lib/view";
import { Fixtures } from "./Fixtures";

const LINES: Pos[] = ["FWD", "MID", "DEF", "GK"];

function Shirt({ p, n, on, tag, onPick }: { p: PlayerView; n: number; on: boolean; tag: string; onPick: () => void }) {
  return (
    <button type="button" className="shirt" onClick={onPick} aria-pressed={on} aria-label={`${p.name}, ${p.club}`}>
      <KitShirt club={p.club} keeper={p.pos === "GK"} n={n} />
      <span>{p.name} <span className="accent">{tag}</span></span>
      <span className="soft meta"><span>{p.fixture}</span><span>{p.xpts.toFixed(1)}</span></span>
    </button>
  );
}

export function TeamBoard({ players, teams, gw, children }: { players: Record<string, PlayerView>; teams: { name: string; lineup: Lineup }[]; gw: number; children?: React.ReactNode }) {
  const [team, setTeam] = useState(0);
  const call = teams[team].lineup;
  const [lineup, setLineup] = useState<Lineup>(call);
  const [selected, setSelected] = useState(call.captain);
  const [swapping, setSwapping] = useState(false);
  const [view, setView] = useState<"pitch" | "table">("pitch");
  const [message, setMessage] = useState("");
  // On a phone the player file is a sheet over the pitch, open once a shirt is tapped. Elsewhere it is always shown.
  const [sheet, setSheet] = useState(false);

  const posOf = (n: string) => players[n].pos;
  const all = [...lineup.xi, ...lineup.bench];
  const tag = (n: string) => (n === lineup.captain ? "(C)" : n === lineup.vice ? "(V)" : "");
  const pick = (name: string) => {
    setSheet(true);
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
        <th scope="row" className="phonehide">{p.pos}</th>
        <td className="wide"><span className="phoneonly soft">{p.pos} </span><button type="button" className="lnk" onClick={() => pick(n)}>{p.name}</button> <span className="soft">{p.club}</span> {tag(n)}</td>
        <td className="r" data-label="xPts">{p.xpts.toFixed(1)}</td><td className="r" data-label="5 GW">{p.xpts5.toFixed(1)}</td>
        <td className={p.toScore == null ? "r none" : "r"} data-label="To score">{pct(p.toScore)}</td><td className={p.cleanSheet == null ? "r none" : "r"} data-label="Clean sheet">{pct(p.cleanSheet)}</td>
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
        <tr><td colSpan={8} className="label wide" style={{ paddingTop: 6 }}>SUBSTITUTES, IN ORDER</td></tr>
        {subs.map(row)}
      </tbody>
    </table></div>
  );
  const f = players[selected];

  return (
    <div className="cols">
      <section className="pnl" style={{ flex: view === "table" ? "1 1 100%" : "2 1 440px", minWidth: 0 }}>
        <div className="top" style={{ marginBottom: 8 }}>
          <h2 className="hd" style={{ margin: 0 }}>GW{gw} · {formation(lineup.xi, posOf)} · EXPECTED {expected(lineup, (n) => players[n].xpts).toFixed(1)}</h2>
          <div className="btns">
            {teams.length > 1 ? teams.map((t, i) => (
              <button type="button" className="tab" key={t.name} aria-pressed={i === team}
                onClick={() => { setTeam(i); setLineup(t.lineup); setSelected(t.lineup.captain); setSwapping(false); setMessage(i ? "The team if you make the brief's transfer." : "Your squad as it stands."); }}>{t.name}</button>
            )) : null}
            <button type="button" className="tab" aria-pressed={view === "pitch"} onClick={() => setView("pitch")}>PITCH</button>
            <button type="button" className="tab" aria-pressed={view === "table"} onClick={() => setView("table")}>TABLE</button>
          </div>
        </div>
        {view === "pitch" ? (
          <>
            <div className="pitch">{LINES.map((pos) => <div key={pos} className={`line n${lineup.xi.filter((n) => posOf(n) === pos).length}`}>{lineup.xi.filter((n) => posOf(n) === pos).map(shirt)}</div>)}</div>
            <div className="subs"><div className="label">SUBSTITUTES, IN ORDER</div><div className="line">{lineup.bench.map(shirt)}</div></div>
          </>
        ) : (
          <>
            {table(lineup.xi, lineup.bench)}
            <div className="soft key">(H) home, (A) away, then difficulty 2 (easy) to 5 (hard). Last six: minutes played; ! is a rotation risk. <span className="deskonly">PITCH shows a player&apos;s file.</span></div>
          </>
        )}
      </section>

      <div className={view === "table" ? "col deskhide" : "col"} style={{ flex: "1 1 340px" }}>
        <section className={sheet ? "pnl file open" : "pnl file"} aria-label="Player file">
          <div className="filehead">
            <h2 className="hd">PLAYER FILE · {f.name.toUpperCase()}</h2>
            <button type="button" className="tab phoneonly" onClick={() => setSheet(false)} aria-label="Close the player file">✕</button>
          </div>
          <div className="tabstrip">
            <button type="button" className="tab" onClick={() => band("captain")}>CAPTAIN</button>
            <button type="button" className="tab" onClick={() => band("vice")}>VICE</button>
            <button type="button" className="tab" aria-pressed={swapping} onClick={() => { setSwapping(!swapping); setSheet(swapping); setMessage(""); }}>SWAP WITH</button>
            <button type="button" className="tab" onClick={() => { setLineup(call); setSelected(call.captain); setSwapping(false); setMessage("Back to the brief's call."); }}>RESET</button>
          </div>
          <div className="status soft" role="status">{swapping ? `Now pick the player to swap ${selected} with.` : message || "A sketch only: nothing is saved or sent to FPL."}</div>
          <div className="who">
            <Portrait src={f.portrait} club={f.club} keeper={f.pos === "GK"} name={f.name} size={72} />
            <div><div className="big">{f.name.toUpperCase()}</div><div className="soft">{f.club} · {f.pos}</div><div className="soft">{f.fixture} · {f.xpts.toFixed(1)} xPts</div></div>
          </div>
          <div className="kv">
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
      </div>
      {/* While choosing who to swap in, the sheet is out of the way and this line says what to do. */}
      {swapping && !sheet ? <div className="toast phoneonly" role="status">Now pick the player to swap {selected} with. <button type="button" className="lnk" onClick={() => { setSwapping(false); setSheet(true); }}>Cancel</button></div> : null}
    </div>
  );
}
