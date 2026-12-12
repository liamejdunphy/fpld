import Link from "next/link";
import { Panel, Shell } from "@/components/Shell";
import { StaffLine } from "@/components/Staff";
import { loadBrief, loadStaffNotes } from "@/lib/brief";
import { pct, signed } from "@/lib/view";

export default function Office() {
  const brief = loadBrief();
  if (!brief) return <Shell title="OFFICE">{null}</Shell>;
  const rec = brief.recommendation, fh = brief.free_hit, notes = loadStaffNotes();
  const move = rec.transfers[0];
  const best = fh?.weeks.find((w) => w.gw === fh.play_gw), now = fh?.weeks.find((w) => w.gw === brief.gw);
  return (
    <Shell title="OFFICE">
      <Panel title={`THE CALL · GAMEWEEK ${rec.gw}`}>
        <div className="cells">
          <div><div className="label">TRANSFER</div><div className="big">{move ? `${move.out.name} → ${move.in.name}`.toUpperCase() : "NONE. ROLL."}</div><div className="soft">{rec.transfer_note}</div></div>
          <div><div className="label">CAPTAIN</div><div className="big accent">{rec.captain.name.toUpperCase()}</div><div className="soft">{rec.captain_why} Vice: {rec.vice.name}.</div></div>
          {fh ? <div><div className="label">FREE HIT</div><div className="big">{fh.play_now ? "PLAY IT NOW" : `HOLD FOR GW${fh.play_gw}`}</div><div className="soft">{best && now ? `${signed(best.gain)} then, ${signed(now.gain)} this week.` : fh.why}</div></div> : null}
        </div>
        <div className="btns" style={{ marginTop: 12 }}><Link className="btn" href="/team">SEE THE TEAM</Link></div>
      </Panel>
      <div className="cols">
        <div className="col">
          <Panel title="INBOX">
            {notes.length
              ? <div className="stack">{notes.map((n, i) => <StaffLine key={i} who={n.who} when={n.when} text={n.text} />)}</div>
              : <div className="empty">No staff reports on file. They are posted on the GitHub issue for now; the daily run does not save them for this app yet.</div>}
          </Panel>
          <Panel title="ASK THE STAFF">
            <div className="empty">Not connected yet. Ask on the brief's GitHub issue with /coach, /scout, /gaffer, /analyst or /quant.</div>
          </Panel>
        </div>
        <div className="col">
          <Panel title="THE WIRE · THIS WEEK'S MATCHES">
            {brief.outside?.matches.length ? (
              <div className="scroll"><table className="t stack c3">
                <thead><tr><th scope="col">HOME</th><th scope="col" className="r">GOALS</th><th scope="col" className="r">CLEAN SHEET</th><th scope="col">AWAY</th><th scope="col" className="r">GOALS</th><th scope="col" className="r">CLEAN SHEET</th></tr></thead>
                <tbody>{brief.outside.matches.map((m) => (
                  <tr key={m.home + m.away}><th scope="row">{m.home} (H)</th><td className="r" data-label="goals">{m.home_goals.toFixed(1)}</td><td className="r" data-label="CS">{pct(m.home_cs)}</td><td>{m.away} (A)</td><td className="r" data-label="goals">{m.away_goals.toFixed(1)}</td><td className="r" data-label="CS">{pct(m.away_cs)}</td></tr>
                ))}</tbody>
              </table></div>
            ) : <div className="empty">No bookmakers' odds on file.</div>}
            <div className="soft" style={{ marginTop: 6 }}>Bookmakers' expected goals and clean-sheet chances.</div>
          </Panel>
          <Panel title="THE WIRE · TREATMENT ROOM">
            {brief.availability?.flagged.length ? (
              <div className="scroll"><table className="t stack">
                <thead><tr><th scope="col">PLAYER</th><th scope="col">CLUB, STATUS</th><th scope="col">FPL SAYS</th></tr></thead>
                <tbody>{brief.availability.flagged.slice(0, 8).map((f) => (
                  <tr key={f.id}><th scope="row">{f.name}</th><td className="r">{f.club} · {f.status.toUpperCase()}</td><td className="wrapcell wide">{f.news}</td></tr>
                ))}</tbody>
              </table></div>
            ) : <div className="empty">Nobody flagged.</div>}
          </Panel>
        </div>
      </div>
    </Shell>
  );
}
