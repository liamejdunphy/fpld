import type { ReactNode } from "react";
import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { LiveLeague } from "@/components/LiveViews";
import { loadBrief, loadLive, loadStaffNotes, teamId } from "@/lib/brief";
import { pct, signed, standings } from "@/lib/view";

const SHORT: Record<string, string> = { "Free Hit": "FH", "Bench Boost": "BB", "Triple Captain": "TC" };
const chipList = (r: { chips?: { chip: string; gw: number; gain: number }[] }) => {
  const c = r.chips ?? [];
  return c.length ? `${c.map((x) => `${SHORT[x.chip] ?? x.chip} ${x.gw}`).join(", ")} (${signed(c.reduce((a, x) => a + x.gain, 0))})` : "—";
};

export default function League() {
  const brief = loadBrief();
  if (!brief) return <Shell title="LEAGUE">{null}</Shell>;
  const race = brief.title_race;
  const rows = standings(race?.table ?? [], teamId());
  const live = loadLive();
  // The headline: first on a phone, after the table on a desktop.
  const chance = (cls: string): ReactNode => race ? (
    <div className={cls}><Panel title="YOUR TITLE CHANCE">
      <div className="cells">
        <div><div className="label">WIN THE LEAGUE</div><div className="huge accent">{pct(race.win)}</div></div>
        <div><div className="label">FINISH TOP TWO</div><div className="huge">{pct(race.top2)}</div></div>
        <div><div className="label">LIKELY FINAL MARGIN</div><div className="huge">{signed(race.margin.p50, 0)}</div><div className="soft">Between {signed(race.margin.p10, 0)} and {signed(race.margin.p90, 0)} in 8 seasons of 10.</div></div>
      </div>
    </Panel></div>
  ) : null;
  return (
    <Shell title="LEAGUE" live={live ? <LiveLeague live={live} /> : undefined}>
      {chance("phoneonly")}
      <StaffNotes notes={loadStaffNotes()} about="league" />
      <Panel title={`LEAGUE TABLE · BEFORE GAMEWEEK ${brief.gw}`}>
        {/* On a phone, one line per manager; tap a line for the rest. */}
        {rows.length ? (
          <div className="phoneonly leaguelist">
            <div className="ll-head label"><span>#</span><span>TEAM</span><span className="r">PTS</span><span className="r">GAP</span><span className="r">TITLE</span></div>
            {rows.map((r) => (
              <details key={r.entry} className={r.mine ? "ll mine" : "ll"}>
                <summary><span>{r.rank}</span><span className="ll-name">{r.name}</span><span className="r">{r.total}</span><span className="r">{r.gap ? String(r.gap).replace("-", "−") : "—"}</span><span className="r">{pct(r.win)}</span></summary>
                <div className="kv">
                  <span>Title chance</span><span><span className="bar"><span style={{ width: `${Math.max(2, Math.round(r.win * 100))}%` }} /></span>{pct(r.win)}</span>
                  <span>Top two</span><span>{pct(r.top2)}</span>
                  <span>Projected</span><span>{r.projected}</span>
                  <span>Chips to play</span><span>{chipList(r)}</span>
                  <span>Edge per gameweek</span><span>{signed(r.edge_per_gw)}</span>
                </div>
              </details>
            ))}
          </div>
        ) : null}
        {rows.length ? (
          <div className="scroll phonehide"><table className="t stack">
            <thead><tr><th scope="col">#</th><th scope="col">TEAM</th><th scope="col" className="r">TOTAL</th><th scope="col" className="r">GAP</th><th scope="col">TITLE CHANCE</th><th scope="col" className="r">TOP TWO</th><th scope="col" className="r">PROJECTED</th><th scope="col" style={{ paddingLeft: 24 }}>CHIPS TO PLAY</th><th scope="col" className="r">EDGE / GW</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.entry} className={r.mine ? "mine" : undefined}>
                <th scope="row" data-label="#">{r.rank}</th><td>{r.name}</td><td className="r" data-label="Points">{r.total}</td><td className="r" data-label="Gap">{r.gap ? String(r.gap).replace("-", "−") : "—"}</td>
                <td className="wide" data-label="Title"><span className="bar"><span style={{ width: `${Math.max(2, Math.round(r.win * 100))}%` }} /></span>{pct(r.win)}</td>
                <td className="r" data-label="Top two">{pct(r.top2)}</td><td className="r" data-label="Projected">{r.projected}</td><td className="wide padl" data-label="Chips">{chipList(r)}</td><td className="r wide" data-label="Edge per gameweek">{signed(r.edge_per_gw)}</td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <div className="empty">No league table on file. The league sync needs at least one scored gameweek.</div>}
        {race ? <div className="soft" style={{ marginTop: 8 }}>Title chance from {race.sims.toLocaleString("en-GB")} simulated seasons. Chips still held before GW19 are played in their best week (FH Free Hit, BB Bench Boost, TC Triple Captain, with the xPts they add); Wildcards and transfers are not modelled.</div> : null}
      </Panel>
      {chance("phonehide")}
    </Shell>
  );
}
