import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { loadBrief, loadStaffNotes } from "@/lib/brief";
import { money, pct, signed } from "@/lib/view";

export default function Transfers() {
  const brief = loadBrief();
  if (!brief) return <Shell title="TRANSFERS">{null}</Shell>;
  const rec = brief.recommendation, fh = brief.free_hit, s = brief.squad_state;
  const move = rec.transfers[0];
  const plans = Object.entries(brief.plans ?? {});
  return (
    <Shell title="TRANSFERS">
      <Panel title="FROM THE STAFF" tone="note"><StaffNotes notes={loadStaffNotes()} about="transfers" fallback="gaffer" /></Panel>
      <Panel title="TRANSFER DESK">
        <div className="cells">
          <div><div className="label">THIS WEEK</div><div className="big">{move ? `${move.out.name} → ${move.in.name}`.toUpperCase() : "NO MOVE. ROLL."}</div><div className="soft">{rec.transfer_note}</div></div>
          <div><div className="label">TO SPEND</div><div className="big">{s.free_transfers} FREE · {money(s.bank)}</div><div className="soft">Risk dial: {brief.dial.mode}. {brief.dial.gloss}</div></div>
        </div>
      </Panel>
      <Panel title="FIVE-GAMEWEEK PLANS">
        {plans.length ? (
          <div className="scroll"><table className="t stack">
            <thead><tr><th scope="col">PLAN</th><th scope="col">MOVES</th><th scope="col">SUMMARY</th></tr></thead>
            <tbody>{plans.map(([name, p]) => (
              <tr key={name}><th scope="row" className="wide accent">{name.toUpperCase()}</th>
                <td className="wrapcell wide" data-label="Moves:">{p.moves.length ? p.moves.map((m) => `GW${m.gw}: ${m.out.name} → ${m.in.name} (${m.in.club}, ${money(m.in.price)})${m.is_hit ? ", a hit" : ""}`).join("; ") : "None"}</td>
                <td className="wide soft">{p.summary}</td></tr>
            ))}</tbody>
          </table></div>
        ) : <div className="empty">No plans on file.</div>}
        <div className="soft" style={{ marginTop: 6 }}>The ranked shortlists from the brief are not in brief.json yet, so they are not shown here.</div>
      </Panel>
      <div className="cols">
        <div className="col" style={{ flex: "1 1 280px" }}>
          <Panel title={`BOOKMAKERS · MOST LIKELY TO SCORE, GW${brief.gw}`}>
            {brief.outside?.top_scorers.length ? (
              <div className="scroll"><table className="t">
                <thead><tr><th scope="col">PLAYER</th><th scope="col">CLUB</th><th scope="col" className="r">CHANCE</th></tr></thead>
                <tbody>{brief.outside.top_scorers.slice(0, 10).map((t) => <tr key={t.name + t.club}><th scope="row">{t.name}</th><td>{t.club}</td><td className="r">{pct(t.to_score)}</td></tr>)}</tbody>
              </table></div>
            ) : <div className="empty">No goalscorer odds on file.</div>}
          </Panel>
        </div>
        <div className="col" style={{ flex: "1 1 320px" }}>
          <Panel title="FREE HIT · GAIN OVER YOUR OWN XI">
            {fh ? (
              <>
                <div className="scroll"><table className="t">
                  <thead><tr><th scope="col">WEEK</th><th scope="col" className="r">YOUR XI</th><th scope="col" className="r">FREE HIT</th><th scope="col" className="r">GAIN</th></tr></thead>
                  <tbody>{fh.weeks.map((w) => <tr key={w.gw} className={w.gw === fh.play_gw ? "mine" : undefined}><th scope="row">GW{w.gw}</th><td className="r">{w.own.toFixed(1)}</td><td className="r">{w.free_hit.toFixed(1)}</td><td className="r">{signed(w.gain)}</td></tr>)}</tbody>
                </table></div>
                <div className="soft" style={{ marginTop: 6 }}>{fh.why}</div>
              </>
            ) : <div className="empty">The Free Hit has been played.</div>}
          </Panel>
        </div>
      </div>
    </Shell>
  );
}
