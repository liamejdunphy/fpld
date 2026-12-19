import { KitShirt } from "@/components/Kit";
import type { Live, LivePlayer, Pos } from "@/lib/brief";
import { deadlineLabel, ordinal } from "@/lib/view";
import { Panel } from "./Shell";

const LINES: Pos[] = ["FWD", "MID", "DEF", "GK"];
const STATE = { to_play: "to play", playing: "playing", done: "" } as const;
const minus = (n: number) => String(n).replace("-", "−");

function mark(live: Live, p: LivePlayer) {
  const t = live.team!;
  return p.id === t.captain ? (t.times === 3 ? "(TC)" : "(C)") : p.id === t.vice ? "(V)" : "";
}
/** His points as they count for you: doubled (or tripled) with the armband. */
const counted = (live: Live, p: LivePlayer) => p.pts * (p.id === live.team!.captain ? live.team!.times : 1);

function Shirt({ live, p, n, bench }: { live: Live; p: LivePlayer; n: number; bench?: boolean }) {
  const out = p.state === "done" && p.mins === 0;
  return (
    <div className={`shirt still${out ? " out" : ""}`}>
      <KitShirt club={p.club} keeper={p.pos === "GK"} n={n} />
      <span>{p.name} <span className="accent">{mark(live, p)}</span></span>
      <span className="soft meta">{p.state === "done"
        ? <span className={out ? "bad" : "pts"}>{out ? "did not play" : `${bench ? p.pts : counted(live, p)} pts`}</span>
        : <><span>{p.fixture}</span><span className="accent">{p.state === "playing" ? `${bench ? p.pts : counted(live, p)} pts, playing` : "to play"}</span></>}</span>
    </div>
  );
}

function Matches({ live }: { live: Live }) {
  return (
    <table className="t tight">
      <tbody>{live.fixtures.map((m) => (
        <tr key={m.home + m.away}>
          <th scope="row">{m.home}</th>
          <td className="r nw">{m.state === "to_play" ? "v" : `${m.home_goals ?? 0} – ${m.away_goals ?? 0}`}</td>
          <td>{m.away}</td>
          <td className={m.state === "done" ? "soft nw" : "accent nw"}>{m.state === "done" ? "Full time" : m.state === "playing" ? "Playing" : m.kickoff ? deadlineLabel(m.kickoff) : "To play"}</td>
        </tr>
      ))}</tbody>
    </table>
  );
}

function LeagueTable({ live, short }: { live: Live; short?: boolean }) {
  return (
    <div className="scroll"><table className={short ? "t tight" : "t stack"}>
      <thead><tr><th scope="col">#</th><th scope="col">TEAM</th><th scope="col" className="r">GW{live.gw}</th>
        {short ? null : <><th scope="col" className="r">HIT</th><th scope="col">CAPTAIN</th><th scope="col">CHIP</th></>}
        <th scope="col" className={short ? "r phonehide" : "r"}>LEFT</th><th scope="col" className="r">TOTAL</th><th scope="col" className="r">GAP</th></tr></thead>
      <tbody>{live.league.map((r) => (
        <tr key={r.entry} className={r.mine ? "mine" : undefined}>
          <th scope="row" data-label="#">{r.rank}</th><td>{r.name}</td>
          <td className="r" data-label={`GW${live.gw}`}>{r.gw_points}</td>
          {short ? null : <><td className={r.hit ? "r" : "r none"} data-label="Hit">{r.hit ? `−${r.hit}` : "—"}</td><td data-label="Captain">{r.captain ?? "—"}</td><td className={r.chip ? undefined : "none"} data-label="Chip">{r.chip ?? "—"}</td></>}
          <td className={short ? "r phonehide" : "r"} data-label="Still to play">{r.left}</td><td className="r" data-label="Total">{r.total}</td>
          <td className="r" data-label={r.rank === 1 ? "Lead" : "Gap"}>{r.rank === 1 ? `+${r.gap}` : minus(r.gap)}</td>
        </tr>
      ))}</tbody>
    </table></div>
  );
}

function Summary({ live, compact }: { live: Live; compact?: boolean }) {
  const t = live.team!, me = live.league.find((r) => r.mine);
  const all = [...t.xi, ...t.bench];
  const cap = all.find((p) => p.id === t.captain), picked = all.find((p) => p.id === t.picked_captain);
  const left = t.xi.filter((p) => p.state !== "done");
  const final = live.status === "finished";
  const subs = t.subs.length ? t.subs.map((s) => `${s.on} for ${s.off}`).join(", ") : final ? "None" : "None yet";
  // Beside the pitch there is room for a short list only.
  if (compact) return (
    <div className="kv">
      <span>{final ? "Points" : "Points so far"}</span><span className="accent">{t.points}{t.hit ? ` (after −${t.hit})` : ""}</span>
      <span>Still to play</span><span>{left.length ? left.map((p) => p.name).join(", ") : "Nobody"}</span>
      <span>Captain</span><span>{cap ? `${cap.name}, ${cap.pts} × ${t.times}` : "None played"}</span>
      <span>Substitutions</span><span>{subs}</span>
      {t.chip ? <><span>Chip</span><span>{t.chip}</span></> : null}
      {me ? <><span>League</span><span>{ordinal(me.rank)}, {me.rank === 1 ? `+${me.gap}` : minus(me.gap)}</span></> : null}
    </div>
  );
  return (
    <div className="cells">
      <div><div className="label">{final ? "POINTS" : "POINTS SO FAR"}</div><div className="huge accent">{t.points}</div><div className="soft">{t.hit ? `After a ${t.hit}-point hit. ` : ""}{t.chip ? `Chip: ${t.chip}.` : ""}</div></div>
      <div><div className="label">STILL TO PLAY</div><div className="big">{left.length ? left.map((p) => p.name).join(", ").toUpperCase() : "NOBODY"}</div>
        <div className="soft">{t.subs.length ? `Subs as they stand: ${t.subs.map((s) => `${s.on} for ${s.off}`).join(", ")}.` : final ? "No substitutions." : "No substitutions yet."}</div></div>
      <div><div className="label">CAPTAIN</div><div className="big">{cap ? `${cap.name.toUpperCase()} ${cap.pts * t.times}` : "NONE"}</div>
        <div className="soft">{cap && picked && cap.id !== picked.id ? `${picked.name} did not play, so the vice-captain has the armband.` : cap ? `${cap.pts} points, counted ${t.times === 3 ? "three times" : "twice"}.` : "Neither captain nor vice played."}</div></div>
      {me ? <div><div className="label">LEAGUE</div><div className="big">{ordinal(me.rank).toUpperCase()}, {me.rank === 1 ? `+${me.gap}` : minus(me.gap)}</div><div className="soft">{me.total} points in all.</div></div> : null}
    </div>
  );
}

const stamp = (live: Live) => live.status === "finished"
  ? "Final at the last whistle; bonus points and FPL's own substitutions can still move a point or two."
  : `Snapshot from ${deadlineLabel(live.written)}. Substitutions as they would fall now.`;

export function LiveOffice({ live }: { live: Live }) {
  return (
    <>
      <Panel title={`GAMEWEEK ${live.gw} ${live.status === "finished" ? "· FINAL" : "IN PLAY"}`}>
        <Summary live={live} />
        <div className="soft factline" style={{ marginTop: 6 }}>{stamp(live)}</div>
      </Panel>
      <div className="grid3">
        <Panel title="THE MATCHES"><Matches live={live} /></Panel>
        <Panel title="LEAGUE AS IT STANDS"><LeagueTable live={live} short /><div className="soft foot phonehide">LEFT: players still to play.</div></Panel>
        <Panel title="YOUR PLAYERS">
          <table className="t tight">
            <tbody>{[...live.team!.xi].sort((a, b) => counted(live, b) - counted(live, a)).slice(0, 8).map((p) => (
              <tr key={p.id}><th scope="row">{p.name} <span className="accent">{mark(live, p)}</span></th><td className="soft">{p.club}</td><td className="r">{p.state === "to_play" ? "—" : counted(live, p)}</td><td className="accent nw">{STATE[p.state]}</td></tr>
            ))}</tbody>
          </table>
          <div className="soft foot">Your top eight this week. The Team tab has all fifteen.</div>
        </Panel>
      </div>
    </>
  );
}

export function LiveTeam({ live }: { live: Live }) {
  const t = live.team!;
  const all = [...t.xi, ...t.bench];
  const count = (pos: Pos) => t.xi.filter((p) => p.pos === pos).length;
  return (
    <div className="cols">
      <section className="pnl" style={{ flex: "2 1 440px", minWidth: 0 }}>
        <div className="top" style={{ marginBottom: 8 }}>
          <h2 className="hd" style={{ margin: 0 }}>GW{live.gw} · {count("DEF")}-{count("MID")}-{count("FWD")} · {t.points} POINTS{live.status === "finished" ? "" : " SO FAR"}</h2>
        </div>
        <div className="pitch">{LINES.map((pos) => <div key={pos} className={`line n${count(pos)}`}>{t.xi.filter((p) => p.pos === pos).map((p) => <Shirt key={p.id} live={live} p={p} n={all.indexOf(p) + 1} />)}</div>)}</div>
        <div className="subs"><div className="label">SUBSTITUTES, IN ORDER{t.chip === "bboost" ? " (BENCH BOOST)" : ""}</div><div className="line">{t.bench.map((p) => <Shirt key={p.id} live={live} p={p} n={all.indexOf(p) + 1} bench />)}</div></div>
      </section>
      <div className="col" style={{ flex: "1 1 340px" }}>
        <Panel title="AS IT STANDS"><Summary live={live} compact /></Panel>
        <Panel title="THE MATCHES"><Matches live={live} /><div className="soft foot small">{stamp(live)}</div></Panel>
      </div>
    </div>
  );
}

export function LiveLeague({ live }: { live: Live }) {
  const me = live.league.find((r) => r.mine), top = live.league[0];
  const rival = me?.rank === 1 ? live.league[1] : top;
  return (
    <>
      <Panel title={`LEAGUE TABLE · GAMEWEEK ${live.gw} ${live.status === "finished" ? "FINAL" : "IN PLAY"}`}>
        <LeagueTable live={live} />
        <div className="soft" style={{ marginTop: 8 }}>{stamp(live)} Totals add this week&apos;s points, less hits, to each side&apos;s total before the deadline.</div>
      </Panel>
      {me && rival && rival !== me ? (
        <Panel title="WHERE YOU STAND">
          <div className="cells">
            <div><div className="label">THIS WEEK</div><div className="huge accent">{me.gw_points}</div><div className="soft">{ordinal([...live.league].sort((a, b) => b.gw_points - a.gw_points).findIndex((r) => r.mine) + 1)} best of {live.league.length} so far.</div></div>
            <div><div className="label">{me.rank === 1 ? "LEAD OVER SECOND" : "GAP TO THE LEADER"}</div><div className="huge">{me.rank === 1 ? `+${me.gap}` : minus(me.gap)}</div><div className="soft">{rival.name}: {rival.gw_points} this week, {rival.left} still to play.</div></div>
            <div><div className="label">YOU HAVE LEFT</div><div className="huge">{me.left}</div><div className="soft">{me.captain ? `Captain ${me.captain}; theirs ${rival.captain ?? "none"}.` : ""}</div></div>
          </div>
        </Panel>
      ) : null}
    </>
  );
}
