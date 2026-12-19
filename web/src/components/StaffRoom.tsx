"use client";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Avatar, STAFF } from "./Staff";
import type { StaffNote } from "@/lib/brief";
import { blocks, question, search, span, strong, whatIf, type Pick } from "@/lib/whatif";

type Who = StaffNote["who"];
type Line = { role: "user" | "assistant"; text: string; deep?: boolean; url?: string };
/** A question posted on the brief issue, waiting for its answer: the comment it follows and when it went. */
type Wait = { issue: number; after: number; url: string; at: number };
/** One conversation with one member of staff. Kept on the device; on GitHub the brief issue keeps it too. */
type Thread = { id: number; who: Who; lines: Line[]; wait?: Wait };
/** How the server answers: straight from the Claude API, or by asking the staff on the brief issue. */
type Mode = "api" | "github";
type Reply = { id: number; who: Who; text: string; url: string; failed: boolean };

/** The Railway service's address, fixed when the site is built. Without it the room is read-only for everyone. */
const API = (process.env.NEXT_PUBLIC_FPLD_API ?? "").replace(/\/$/, "");
const SESSION = "fpld-session", TALK = "fpld-talk-2"; // conversations; "fpld-talk" held the GitHub-era questions
const WHO: Who[] = ["coach", "gaffer", "scout", "analyst", "quant"];
const KEEP = 8, MAX_LINES = 16;
const POLL = 15_000, GIVE_UP = 20 * 60_000; // check every 15 s; a GitHub run that takes over 20 minutes has gone wrong

/** The session the sign-in left in the address, or the one kept on this device. */
function takeSession(): string | null {
  const m = window.location.hash.match(/fpld-session=([\w.-]+)/);
  if (m) {
    try { localStorage.setItem(SESSION, m[1]); } catch { /* private mode: lasts for the page */ }
    history.replaceState(null, "", window.location.pathname + window.location.search);
    return m[1];
  }
  try { return localStorage.getItem(SESSION); } catch { return null; }
}

async function call<T>(path: string, session: string, body?: unknown): Promise<T> {
  const r = await fetch(API + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { Authorization: `Bearer ${session}`, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.error ?? `error ${r.status}`), { status: r.status });
  return data as T;
}

type Event = { text?: string; searching?: boolean; done?: boolean; cut?: boolean; error?: string };

/** Ask, and hand each piece of the answer to onEvent as it arrives (server-sent events). */
async function ask(session: string, who: Who, lines: Line[], deep: boolean, onEvent: (e: Event) => void) {
  const r = await fetch(API + "/api/ask", {
    method: "POST",
    headers: { Authorization: `Bearer ${session}`, "Content-Type": "application/json" },
    body: JSON.stringify({ who, deep, messages: lines.map(({ role, text }) => ({ role, text })) }),
  });
  if (!r.ok || !r.body) {
    const data = await r.json().catch(() => ({}));
    throw Object.assign(new Error(data.error ?? `error ${r.status}`), { status: r.status });
  }
  const reader = r.body.getReader(), dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let cut;
    while ((cut = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, cut); buf = buf.slice(cut + 2);
      if (chunk.startsWith("data: ")) try { onEvent(JSON.parse(chunk.slice(6))); } catch { /* a broken line */ }
    }
  }
}

function Said({ text }: { text: string }) {
  return <>{blocks(text).map((b, i) => b.kind === "ul"
    ? <ul key={i}>{b.items.map((t, j) => <li key={j}>{strong(t).map(([s, bold], k) => bold ? <strong key={k}>{s}</strong> : s)}</li>)}</ul>
    : <p key={i} className={b.kind === "h" ? "accent" : undefined}>{strong(b.text).map(([s, bold], k) => bold ? <strong key={k}>{s}</strong> : s)}</p>)}</>;
}

export function StaffRoom({ squad, players, weeks, bank, publicView }: { squad: Pick[]; players: Pick[]; weeks: number[]; bank: number | null; publicView: ReactNode }) {
  const [session, setSession] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [outs, setOuts] = useState<number[]>([]);
  const [ins, setIns] = useState<number[]>([]);
  const [q, setQ] = useState("");
  const [n, setN] = useState(Math.min(3, weeks.length));
  const [captain, setCaptain] = useState<number | 0>(0);
  const [who, setWho] = useState<Who>("coach");
  const [text, setText] = useState("");
  const [talk, setTalk] = useState<Thread[]>([]);
  const [open, setOpen] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [searching, setSearching] = useState(false);
  const [deep, setDeep] = useState(false);
  const [note, setNote] = useState("");
  const [mode, setMode] = useState<Mode | null>(null);

  useEffect(() => {
    const s = takeSession();
    setSession(s);
    try { localStorage.removeItem("fpld-talk"); setTalk((JSON.parse(localStorage.getItem(TALK) ?? "[]") as Thread[]).filter((t) => Array.isArray(t.lines))); } catch { /* nothing kept */ }
    setReady(true);
    if (s && API) call<{ mode?: Mode }>("/api/me", s).then((me) => setMode(me.mode ?? "api"))
      .catch((e) => { if (e.status === 401) { localStorage.removeItem(SESSION); setSession(null); } });
  }, []);
  useEffect(() => { if (ready) try { localStorage.setItem(TALK, JSON.stringify(talk.slice(0, KEEP))); } catch { /* full */ } }, [talk, ready]);

  // Questions asked on GitHub: look for each answer until it lands. Survives a reload, since the wait is kept with the talk.
  const waiting = talk.filter((t) => t.wait).map((t) => `${t.id}:${t.wait!.after}`).join(",");
  useEffect(() => {
    if (!session || !API || !waiting) return;
    let stop = false;
    async function look() {
      const open_ = talk.filter((t) => t.wait);
      for (const t of open_) {
        const w = t.wait!;
        try {
          const { replies } = await call<{ replies: Reply[] }>(`/api/replies?issue=${w.issue}&after=${w.after}`, session!);
          const r = replies.find((x) => x.who === t.who);
          if (stop) return;
          if (r) {
            setTalk((all) => all.map((x) => x.id !== t.id ? x : r.failed
              ? { ...x, wait: undefined, lines: x.lines.slice(0, -1) }
              : { ...x, wait: undefined, lines: [...x.lines, { role: "assistant", text: r.text, url: r.url }] }));
            if (r.failed) setNote(`${STAFF[t.who].name}'s run failed, so the question was taken back. Ask again, or see the issue.`);
            else requestAnimationFrame(() => document.getElementById(`thread-${t.id}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" }));
          } else if (Date.now() - w.at > GIVE_UP) {
            setTalk((all) => all.map((x) => x.id === t.id ? { ...x, wait: undefined, lines: [...x.lines, { role: "assistant", text: "No answer after 20 minutes. The run may have failed: see the issue.", url: w.url }] } : x));
          }
        } catch { /* try again next time */ }
      }
    }
    look();
    const timer = setInterval(look, POLL);
    return () => { stop = true; clearInterval(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, waiting]);

  const byId = useMemo(() => new Map([...squad, ...players].map((p) => [p.id, p])), [squad, players]);
  const owned = useMemo(() => new Set(squad.map((p) => p.id)), [squad]);
  const span_ = weeks.slice(0, n);
  const w = whatIf(outs.map((i) => byId.get(i)!).filter(Boolean), ins.map((i) => byId.get(i)!).filter(Boolean), span_, bank);
  const found = search(players.filter((p) => !owned.has(p.id) && !ins.includes(p.id)), q);
  const capName = captain ? byId.get(captain)?.name ?? null : null;
  const draft = question(w, capName, text);

  // A follow-up goes to the open conversation when it is with the same member of staff; otherwise a new one starts.
  const current = talk.find((t) => t.id === open && t.who === who) ?? null;
  const full = !!current && current.lines.length >= MAX_LINES - 1;
  const onGithub = mode === "github";
  // The first question carries the what-if numbers; a follow-up is just what you type.
  const outgoing = current ? text.trim() : draft;

  async function send() {
    if (!session || !outgoing.trim() || busy || full) return;
    const id = current?.id ?? Date.now();
    const lines: Line[] = [...(current?.lines ?? []), { role: "user", text: outgoing }];
    const put = (ls: Line[]) => setTalk((t) => [{ id, who, lines: ls }, ...t.filter((x) => x.id !== id)].slice(0, KEEP));
    put(lines); setOpen(id); setText(""); setBusy(true); setNote("");
    if (onGithub) {
      try {
        const r = await call<{ issue: number; id: number; url: string }>("/api/ask", session, { who, messages: lines.map(({ role, text }) => ({ role, text })) });
        setTalk((t) => [{ id, who, lines, wait: { issue: r.issue, after: r.id, url: r.url, at: Date.now() } }, ...t.filter((x) => x.id !== id)].slice(0, KEEP));
      } catch (e) {
        setNote(`Not asked: ${(e as Error).message}.`);
        put(lines.slice(0, -1)); setText(current ? outgoing : text);
      }
      setBusy(false);
      return;
    }
    let said = "";
    try {
      await ask(session, who, lines, deep, (e) => {
        if (e.searching) setSearching(true);
        if (e.text) {
          // The first words of an answer: bring the conversation into view, in case the page is scrolled elsewhere.
          if (!said) requestAnimationFrame(() => document.getElementById(`thread-${id}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" }));
          setSearching(false); said += e.text; put([...lines, { role: "assistant", text: said, deep }]);
        }
        if (e.cut) setNote("The answer was cut off at its length limit.");
        if (e.error) throw new Error(e.error);
      });
      if (!said) throw new Error("no answer came back");
    } catch (e) {
      setNote(`${said ? "The answer stopped" : "Not answered"}: ${(e as Error).message}.`);
      if (!said) put(lines.slice(0, -1).length ? lines.slice(0, -1) : []);
      if (!said) setText(current ? outgoing : text);
    }
    setSearching(false); setBusy(false); setDeep(false);
  }

  async function done() {
    const pairs = outs.map((o, i) => [byId.get(o)?.name, byId.get(ins[i] ?? -1)?.name]).filter(([a, b]) => a && b);
    if (!session || !pairs.length || pairs.length !== outs.length || outs.length !== ins.length) { setNote("Pick the same number going out and coming in."); return; }
    if (!window.confirm(`Record ${pairs.map(([a, b]) => `${a} → ${b}`).join(", ")} as made? Do this after making it on the FPL site; nothing is sent to FPL.`)) return;
    setBusy(true);
    try { await call("/api/done", session, { moves: pairs }); setNote("Recorded. The next brief and the staff will work from the new squad."); }
    catch (e) { setNote(`Not recorded: ${(e as Error).message}.`); }
    setBusy(false);
  }

  const toggle = (list: number[], set: (x: number[]) => void, id: number) => set(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  // Built only once mounted: the server doesn't know the page's address.
  const signIn = API && ready ? `${API}/auth/login?return=${encodeURIComponent(window.location.pathname)}` : null;

  if (!ready) return <section className="pnl"><h2 className="hd">ASK THE STAFF</h2><div className="soft">Loading…</div></section>;
  if (!session || !API) {
    return (
      <><section className="pnl">
        <h2 className="hd">ASK THE STAFF</h2>
        <div className="soft">Only the manager can put questions to the staff or record a transfer. Everyone else can read their reports below.</div>
        {signIn ? <div className="btns" style={{ marginTop: 10 }}><a className="tab" href={signIn}>MANAGER SIGN-IN</a></div> : null}
      </section>{publicView}</>
    );
  }

  return (
    <div className="cols room">
      <section className="pnl col">
        <h2 className="hd">WHAT IF · {span(span_)}</h2>
        <div className="btns" role="group" aria-label="Gameweeks">
          {[1, 3, 5].filter((k) => k <= weeks.length).map((k) => <button key={k} type="button" className="tab" aria-pressed={n === k} onClick={() => setN(k)}>{k === 1 ? "THIS WEEK" : `NEXT ${k}`}</button>)}
        </div>
        <div className="label room-gap">OUT</div>
        <div className="chips">{squad.map((p) => <button key={p.id} type="button" className="chip" aria-pressed={outs.includes(p.id)} onClick={() => toggle(outs, setOuts, p.id)}>{p.name}</button>)}</div>
        <div className="label room-gap">IN</div>
        <input className="field" placeholder="Search a name or club (e.g. palmer, CHE)" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search players" />
        {outs.length && ins.length ? <div className="room-total phoneonly"><span className={w.gain >= 0 ? "good" : "bad"}>{w.gain >= 0 ? "+" : ""}{w.gain.toFixed(1)} xPts</span>
            {w.money ? <span className={w.money.fits ? "soft" : "bad"}> · £{w.money.have.toFixed(1)}m to spend, £{w.money.need.toFixed(1)}m needed</span> : null}</div> : null}
        <div className="chips">
          {ins.map((i) => <button key={i} type="button" className="chip" aria-pressed onClick={() => toggle(ins, setIns, i)}>{byId.get(i)?.name} ✕</button>)}
          {found.map((p) => <button key={p.id} type="button" className="chip" onClick={() => { setIns([...ins, p.id]); setQ(""); }}>+ {p.name} <span className="soft">{p.club} £{p.price.toFixed(1)}m</span></button>)}
        </div>
        {w.rows.length ? (
          <div className="room-wrap"><table className="t room-t">
            <thead><tr><th scope="col">PLAYER</th><th scope="col" className="r phonecut">£M</th>{span_.map((g) => <th scope="col" className="r" key={g}><span className="phonecut">GW</span>{g}</th>)}<th scope="col" className="r">T<span className="phonecut">OTAL</span></th></tr></thead>
            <tbody>{w.rows.map((r) => (
              <tr key={r.side + r.id}><th scope="row"><span className={r.side === "out" ? "bad" : "good"}>{r.side === "out" ? "−" : "+"}</span> {r.name} <span className="soft">{r.club}</span></th>
                <td className="r phonecut">{r.cost.toFixed(1)}</td>{span_.map((g) => <td className="r" key={g}>{(r.xpts[String(g)] ?? 0).toFixed(1)}</td>)}<td className="r">{r.total.toFixed(1)}</td></tr>
            ))}</tbody>
          </table></div>
        ) : <div className="soft room-gap">Pick players to see the model&apos;s expected points.</div>}
        {outs.length && ins.length ? (
          <div className="room-gap phonehide"><span className={w.gain >= 0 ? "good" : "bad"}>{w.gain >= 0 ? "+" : ""}{w.gain.toFixed(1)} xPts</span>
            {w.money ? <span className={w.money.fits ? "soft" : "bad"}> · £{w.money.have.toFixed(1)}m to spend, £{w.money.need.toFixed(1)}m needed</span> : null}</div>
        ) : null}
      </section>
      <section className="pnl col">
        <h2 className="hd">ASK THE STAFF</h2>
        <div className="btns" role="group" aria-label="Who to ask">
          {WHO.map((k) => <button key={k} type="button" className="tab" aria-pressed={who === k} onClick={() => setWho(k)}>{STAFF[k].name}<span className="role"> · {STAFF[k].role.toLowerCase()}</span></button>)}
        </div>
        <div className="room-row">
          <label className="label" htmlFor="cap">CAPTAIN</label>
          <select id="cap" className="field" value={captain} onChange={(e) => setCaptain(Number(e.target.value))}>
            <option value={0}>No change</option>
            {[...squad.filter((p) => !outs.includes(p.id)), ...ins.map((i) => byId.get(i)!).filter(Boolean)].map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>
        <textarea className="field" rows={2} placeholder={current ? `Reply to ${STAFF[who].name}` : "Your question, e.g. worth it before the double?"} value={text} onChange={(e) => setText(e.target.value)} aria-label="Question" />
        <div className="btns room-gap">
          <button type="button" className="tab" onClick={send} disabled={busy || full || !outgoing.trim() || !!current?.wait}>{current ? "REPLY" : `ASK ${STAFF[who].name}`}</button>
          {onGithub ? null : <button type="button" className="tab" aria-pressed={deep} onClick={() => setDeep(!deep)} disabled={busy} title="Asks Opus instead of Sonnet: slower and dearer, for the big calls. Applies to the next question only.">THINK HARDER</button>}
          {current ? <button type="button" className="tab" onClick={() => setOpen(null)} disabled={busy}>NEW QUESTION</button> : null}
          <button type="button" className="tab" onClick={done} disabled={busy || !outs.length}>I MADE THIS TRANSFER</button>
        </div>
        {busy ? <div className="soft room-gap" aria-live="polite">{onGithub ? "Posting your question…" : searching ? "Searching the web…" : `${STAFF[who].name} is thinking${deep ? " hard" : ""}…`}</div>
          : deep ? <div className="soft room-gap">The next answer comes from Opus: slower, and about twice the cost.</div> : null}
        {full ? <div className="soft room-gap">This conversation is at its length limit. Start a new question.</div> : null}
        {note ? <div className="soft room-gap">{note}</div> : null}
        <div className="talk">
          {talk.length ? talk.map((t) => (
            <div key={t.id} id={`thread-${t.id}`} className="ask">
              {t.lines.map((l, i) => l.role === "user"
                ? <div key={i} className="soft small" style={{ whiteSpace: "pre-line" }}>You to {STAFF[t.who].name}: {l.text}</div>
                : <div key={i} className="staff"><Avatar who={t.who} size={36} /><div className="reply"><Said text={l.text} />{l.deep ? <div className="soft small">Thought harder (Opus)</div> : null}{l.url ? <div className="soft small"><a className="lnk" href={l.url} target="_blank" rel="noreferrer">On the brief issue</a></div> : null}</div></div>)}
              {t.wait ? <div className="staff" aria-live="polite"><Avatar who={t.who} size={36} /><div className="reply soft">{STAFF[t.who].name} is on it. Answers usually take one to three minutes. <a className="lnk" href={t.wait.url} target="_blank" rel="noreferrer">See it on GitHub</a></div></div> : null}
              {t.id !== open ? <button type="button" className="lnk small" onClick={() => { setWho(t.who); setOpen(t.id); }} disabled={busy}>Carry on with {STAFF[t.who].name}</button> : null}
            </div>
          )) : <div className="soft">Questions and answers appear here.</div>}
        </div>
        <div className="soft small room-gap"><button type="button" className="lnk" onClick={() => { localStorage.removeItem(SESSION); setSession(null); }}>Sign out</button></div>
      </section>
    </div>
  );
}
