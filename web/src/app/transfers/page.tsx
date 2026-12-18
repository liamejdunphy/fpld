import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { Fixtures } from "@/components/Fixtures";
import { Portrait } from "@/components/Kit";
import { Paged, Tabs } from "@/components/Tabs";
import { loadBrief, loadPortraits, loadStaffNotes } from "@/lib/brief";
import { money, pct, signed } from "@/lib/view";

export default function Transfers() {
  const brief = loadBrief();
  if (!brief) return <Shell title="TRANSFERS">{null}</Shell>;
  const rec = brief.recommendation, fh = brief.free_hit, s = brief.squad_state;
  const move = rec.transfers[0];
  const plans = Object.entries(brief.plans ?? {}), chips = brief.chips;
  const faces = loadPortraits(), lists = brief.shortlists ?? [];
  const cal = brief.calendar, clubs = Object.keys(cal?.grid ?? {}), calWeeks = cal ? (cal.grid[clubs[0]] ?? []).map((w) => w.gw) : [];
  const odd = cal ? [...new Set([...Object.keys(cal.doubles), ...Object.keys(cal.blanks)])].map(Number).sort((a, b) => a - b) : [];
  return (
    <Shell title="TRANSFERS">
      <StaffNotes notes={loadStaffNotes()} about="transfers" />
      {/* On a phone the desk repeats the Office's call and the CLUB strip, so it shrinks to one line. */}
      <div className="phoneonly soft">This week: <span className="accent">{move ? `${move.out.name} → ${move.in.name}` : "no move, roll"}</span></div>
      <div className="phonehide"><Panel title="TRANSFER DESK">
        <div className="cells">
          <div><div className="label">THIS WEEK</div><div className="big">{move ? `${move.out.name} → ${move.in.name}`.toUpperCase() : "NO MOVE. ROLL."}</div><div className="soft">{rec.transfer_note}</div></div>
          <div><div className="label">TO SPEND</div><div className="big">{s.free_transfers} FREE · {money(s.bank)}</div><div className="soft">Risk dial: {brief.dial.mode}. {brief.dial.gloss}</div></div>
        </div>
      </Panel></div>
      <Panel>
        <Tabs label="Transfer desk" remember tabs={[
          { name: "SHORTLISTS", body: lists.length ? (<>
            <Tabs label="Player to replace" tabs={lists.map((l) => ({ name: l.out.name.toUpperCase(), body: (
              <div className="swap">
                <div className="from">
                  <Portrait src={faces[l.out.id]} club={l.out.club} keeper={l.out.pos === "GK"} name={l.out.name} size={84} />
                  <div><div className="label">OUT</div><div>{l.out.name}</div><div className="soft">{l.out.club} · {l.out.pos}</div><div className="soft">sells {money(l.out.sell)}</div><div className="soft">{l.ranked_by} {l.out.score.toFixed(1)}</div>{l.out.news && <div className="bad">{l.out.news}</div>}</div>
                </div>
                <div className="to">
                  {l.options.length ? l.options.map((o, i) => (
                    <div className="opt" key={o.id}>
                      <Portrait src={faces[o.id]} club={o.club} keeper={o.pos === "GK"} name={o.name} size={70} />
                      <div>
                        <div><span className="label">{i === 0 ? "IN, FIRST CHOICE" : `IN, CHOICE ${i + 1}`}</span> {o.name} <span className="soft">{o.club} · {money(o.price)} · {o.owned.toFixed(1)}% owned</span></div>
                        <div><span className="good">{signed(o.gain)}</span> <span className="soft">{l.ranked_by} {o.score.toFixed(1)} over five gameweeks, form {o.form.toFixed(1)}</span></div>
                        <div><Fixtures list={o.fixtures} /></div>
                      </div>
                    </div>
                  )) : <div className="soft">No affordable {l.out.pos} rates higher. Hold.</div>}
                </div>
              </div>
            ) }))} />
            <div className="soft foot">Your three weakest players and the best replacements each one&apos;s selling price can buy. Nothing is applied.</div>
          </>) : <div className="empty">No shortlists in this brief.</div> },
          { name: "TRANSFER PLAN", body: <>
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
          </> },
          { name: "CHIPS", body: <>
            {chips ? (
              <>
                <div className="scroll"><table className="t stack">
                  <thead><tr><th scope="col">CHIP</th>{chips.weeks.map((g) => <th scope="col" className="r" key={g}>GW{g}</th>)}<th scope="col">VERDICT</th></tr></thead>
                  <tbody>{chips.chips.map((c) => (
                    <tr key={c.chip}><th scope="row" className="wide accent">{c.chip.toUpperCase()}</th>
                      {chips.weeks.map((g) => <td className={`r${g === c.play_gw ? " good" : ""}`} data-label={`GW${g}`} key={g}>{c.gains[g] === undefined ? "–" : signed(c.gains[g])}</td>)}
                      <td className="wide">{c.play_now ? "PLAY IT THIS WEEK" : c.play_gw ? `HOLD FOR GW${c.play_gw}` : c.consider_gw ? `HOLD; CONSIDER GW${c.consider_gw}` : "HOLD"}</td></tr>
                  ))}</tbody>
                </table></div>
                {chips.chips.map((c) => <div className="soft" style={{ marginTop: 6 }} key={c.chip}>{c.chip}: {c.why}</div>)}
                <div className="soft" style={{ marginTop: 6 }}>xPts each chip adds in that gameweek. This set expires after GW{chips.expires_after}{chips.new_set ? `; a new set of four arrives at GW${chips.new_set}` : ""}.</div>
              </>
            ) : fh ? (
              <>
                <div className="scroll"><table className="t">
                  <thead><tr><th scope="col">WEEK</th><th scope="col" className="r">YOUR XI</th><th scope="col" className="r">FREE HIT</th><th scope="col" className="r">GAIN</th></tr></thead>
                  <tbody>{fh.weeks.map((w) => <tr key={w.gw} className={w.gw === fh.play_gw ? "mine" : undefined}><th scope="row">GW{w.gw}</th><td className="r">{w.own.toFixed(1)}</td><td className="r">{w.free_hit.toFixed(1)}</td><td className="r">{signed(w.gain)}</td></tr>)}</tbody>
                </table></div>
                <div className="soft" style={{ marginTop: 6 }}>{fh.why}</div>
              </>
            ) : <div className="empty">No chips left in this set.</div>}
          </> },
          { name: "CALENDAR", body: cal && clubs.length ? <>
            <div className="soft calnote">{cal.changes.length ? <span className="accent">CHANGED SINCE YESTERDAY: {cal.changes.join("; ")}. </span> : null}
              {odd.length ? odd.map((g) => `GW${g}: ${[cal.doubles[g] ? `double ${cal.doubles[g].join(", ")}` : "", cal.blanks[g] ? `blank ${cal.blanks[g].join(", ")}` : ""].filter(Boolean).join("; ")}`).join(" · ")
                : `No blank or double gameweeks from GW${cal.from} to GW38.`}
              {cal.unscheduled.length ? ` Waiting for a date: ${cal.unscheduled.map(([h, a]) => `${h} v ${a}`).join(", ")}.` : ""}</div>
            <Paged per={10} table="t cal" head={<thead><tr><th scope="col">CLUB</th>{calWeeks.map((g, i) => <th scope="col" key={g} className={i >= 5 ? "phonecut" : undefined}>GW{g}</th>)}</tr></thead>}
              rows={clubs.map((c) => (
                <tr key={c}><th scope="row">{c}</th>{cal.grid[c].map((w, i) => (
                  <td key={w.gw} className={`${i >= 5 ? "phonecut " : ""}${w.fixtures.length > 1 ? "dbl" : ""}`}>
                    {w.fixtures.length ? w.fixtures.map((f) => <span key={f.opp + f.home} className={`fx d${Math.min(5, Math.max(2, f.fdr))}`}>{f.home ? f.opp : f.opp.toLowerCase()}</span>)
                      : <span className="bad">BLANK</span>}
                  </td>))}</tr>
              ))} />
            <div className="soft foot">Opponent each gameweek, at home in capitals; colour is FPL&apos;s difficulty. Two in a cell is a double.</div>
          </> : <div className="empty">No fixture calendar in this brief.</div> },
          { name: "LIKELY SCORERS", body: <>
            {brief.outside?.top_scorers.length ? (
              <div className="scroll"><table className="t">
                <thead><tr><th scope="col">PLAYER</th><th scope="col">CLUB</th><th scope="col" className="r">CHANCE</th></tr></thead>
                <tbody>{brief.outside.top_scorers.slice(0, 12).map((t) => <tr key={t.name + t.club}><th scope="row">{t.name}</th><td>{t.club}</td><td className="r">{pct(t.to_score)}</td></tr>)}</tbody>
              </table></div>
            ) : <div className="empty">No goalscorer odds on file.</div>}
          </> },
        ]} />
      </Panel>
    </Shell>
  );
}
