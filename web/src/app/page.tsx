import Link from "next/link";
import { Panel, Shell } from "@/components/Shell";
import { StaffLine } from "@/components/Staff";
import { Paged } from "@/components/Tabs";
import { LiveOffice } from "@/components/LiveViews";
import { loadBrief, loadCheck, loadLive, loadStaffNotes } from "@/lib/brief";
import { pct, signed } from "@/lib/view";

export default function Office() {
  const brief = loadBrief();
  if (!brief) return <Shell title="OFFICE">{null}</Shell>;
  const rec = brief.recommendation, fh = brief.free_hit, notes = loadStaffNotes();
  const move = rec.transfers[0];
  const best = fh?.weeks.find((w) => w.gw === fh.play_gw), now = fh?.weeks.find((w) => w.gw === brief.gw);
  const facts = (brief.facts?.applied ?? []).filter((x) => !x.skipped);   // what the scout reported, already in the call
  const flagged = (brief.availability?.flagged ?? []).slice(0, 12);   // the most-owned dozen
  const live = loadLive(), check = loadCheck();
  return (
    <Shell title="OFFICE" live={live ? <LiveOffice live={live} /> : undefined}>
      <Panel title={`THE CALL · GAMEWEEK ${rec.gw}`}>
        <div className="cells">
          <div><div className="label">TRANSFER</div><div className="big">{move ? `${move.out.name} → ${move.in.name}`.toUpperCase() : "NONE. ROLL."}</div><div className="soft">{rec.transfer_note || (move ? `Worth ${signed(move.gain ?? 0)} xPts over five gameweeks${move.hit ? ", for a hit" : ""}.` : "")}</div></div>
          <div><div className="label">CAPTAIN</div><div className="big accent">{rec.captain.name.toUpperCase()}</div><div className="soft">{rec.captain_why} Vice: {rec.vice.name}.</div></div>
          {fh ? <div><div className="label">FREE HIT</div><div className="big">{fh.play_now ? "PLAY IT NOW" : `HOLD FOR GW${fh.play_gw}`}</div><div className="soft">{best && now ? `${signed(best.gain)} then, ${signed(now.gain)} this week.` : fh.why}</div></div> : null}
          <div className="go"><Link className="btn" href="/team">SEE THE TEAM</Link><Link className="btn" href="/transfers">TRANSFER DESK</Link></div>
        </div>
        {facts.length ? (
          <div className="soft factline"><span className="label">SCOUT&apos;S FACTS IN THIS CALL </span>
            {facts.map((x) => `${x.player} ${Math.round(x.start * 100)}% to start (${x.source}, ${x.date.slice(5).split("-").reverse().join("/")})`).join(" · ")}</div>
        ) : null}
        {check ? (
          <div className="soft factline" title={check.items.map((i) => i.text).join("\n")}><span className="label warn">DEADLINE CHECK </span>
            {check.items.filter((i) => i.level !== "note").map((i) => i.text).join(" · ")}</div>
        ) : null}
      </Panel>
      <div className="grid3">
        <Panel title="THIS WEEK'S MATCHES">
          {brief.outside?.matches.length ? (
            <table className="t tight">
              <thead><tr><th scope="col">HOME</th><th scope="col" className="r">G</th><th scope="col" className="r">CS</th><th scope="col">AWAY</th><th scope="col" className="r">G</th><th scope="col" className="r">CS</th></tr></thead>
              <tbody>{brief.outside.matches.map((m) => (
                <tr key={m.home + m.away}><th scope="row">{m.home}</th><td className="r">{m.home_goals.toFixed(1)}</td><td className="r">{pct(m.home_cs)}</td><td>{m.away}</td><td className="r">{m.away_goals.toFixed(1)}</td><td className="r">{pct(m.away_cs)}</td></tr>
              ))}</tbody>
            </table>
          ) : <div className="empty">No bookmakers&apos; odds on file.</div>}
          <div className="soft foot">Bookmakers: G expected goals, CS clean-sheet chance.</div>
        </Panel>
        <Panel title="TREATMENT ROOM">
          {flagged.length ? (
            <Paged per={4} rows={flagged.map((f) => (
              <div key={f.id}><div>{f.name} <span className="soft">{f.club}</span> <span className={f.status === "d" || f.status === "doubtful" ? "accent" : "bad"}>{String(f.status).toUpperCase()}</span></div><div className="soft">{f.news}</div></div>
            ))} />
          ) : <div className="empty">Nobody flagged.</div>}
        </Panel>
        <Panel title="STAFF INBOX">
          {notes.length
            ? <Paged per={1} rows={notes.map((n, i) => <StaffLine key={i} who={n.who} when={n.when} text={n.text} url={n.url} />)} />
            : <div className="empty">No staff reports on file yet.</div>}
          <div className="soft foot">Ask them in the Staff room, or on the brief issue with /coach, /scout, /gaffer, /analyst or /quant.</div>
        </Panel>
      </div>
    </Shell>
  );
}
