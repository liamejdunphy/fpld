"use client";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { Avatar, STAFF } from "./Staff";
import type { StaffNote } from "@/lib/brief";
import { blocks, question, search, span, strong, whatIf, type Pick } from "@/lib/whatif";

type Who = StaffNote["who"];
type Reply = { id: number; who: Who; at: string; url: string; body: string };
type Asked = { id: number; issue: number; who: Who; text: string; at: string; url: string; replies: Reply[] };

/** The Railway service's address, fixed when the site is built. Without it the room is read-only for everyone. */
const API = (process.env.NEXT_PUBLIC_FPLD_API ?? "").replace(/\/$/, "");
const SESSION = "fpld-session", TALK = "fpld-talk";
const WHO: Who[] = ["coach", "gaffer", "scout", "analyst", "quant"];
const POLL_MS = 20000, POLL_FOR_MS = 25 * 60000;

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
  const [talk, setTalk] = useState<Asked[]>([]);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  useEffect(() => {
    const s = takeSession();
    setSession(s);
    try { setTalk(JSON.parse(localStorage.getItem(TALK) ?? "[]")); } catch { /* nothing kept */ }
    setReady(true);
    if (s && API) call("/api/me", s).catch((e) => { if (e.status === 401) { localStorage.removeItem(SESSION); setSession(null); } });
  }, []);
  useEffect(() => { if (ready) try { localStorage.setItem(TALK, JSON.stringify(talk.slice(0, 12))); } catch { /* full */ } }, [talk, ready]);

  const byId = useMemo(() => new Map([...squad, ...players].map((p) => [p.id, p])), [squad, players]);
  const owned = useMemo(() => new Set(squad.map((p) => p.id)), [squad]);
  const span_ = weeks.slice(0, n);
  const w = whatIf(outs.map((i) => byId.get(i)!).filter(Boolean), ins.map((i) => byId.get(i)!).filter(Boolean), span_, bank);
  const found = search(players.filter((p) => !owned.has(p.id) && !ins.includes(p.id)), q);
  const capName = captain ? byId.get(captain)?.name ?? null : null;
  const draft = question(w, capName, text);

  // Ask for the staff's replies until each question has its answer, or it has been long enough.
  const poll = useCallback(async () => {
    if (!session) return;
    const open = talk.filter((a) => !a.replies.some((r) => r.who === a.who) && Date.now() - Date.parse(a.at) < POLL_FOR_MS);
    if (!open.length) return;
    for (const a of open) {
      try {
        const { replies } = await call<{ replies: Reply[] }>(`/api/replies?issue=${a.issue}&after=${a.id}`, session);
        if (replies.length) setTalk((t) => t.map((x) => (x.id === a.id ? { ...x, replies: replies.filter((r) => r.who === a.who).slice(0, 1) } : x)));
      } catch { /* try again next time */ }
    }
  }, [session, talk]);
  useEffect(() => { const t = setInterval(poll, POLL_MS); return () => clearInterval(t); }, [poll]);

  async function ask() {
    if (!session || !draft.trim()) return;
    setBusy(true); setNote("");
    try {
      const r = await call<{ issue: number; id: number; url: string; at: string }>("/api/ask", session, { who, text: draft });
      setTalk((t) => [{ ...r, who, text: draft, at: new Date().toISOString(), replies: [] }, ...t]);
      setText("");
      setNote(`Sent to ${STAFF[who].name}. Replies take a few minutes.`);
    } catch (e) { setNote(`Not sent: ${(e as Error).message}.`); }
    setBusy(false);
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

  if (!ready || !session || !API) {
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
        <div className="chips">
          {ins.map((i) => <button key={i} type="button" className="chip" aria-pressed onClick={() => toggle(ins, setIns, i)}>{byId.get(i)?.name} ✕</button>)}
          {found.map((p) => <button key={p.id} type="button" className="chip" onClick={() => { setIns([...ins, p.id]); setQ(""); }}>+ {p.name} <span className="soft">{p.club} £{p.price.toFixed(1)}m</span></button>)}
        </div>
        {w.rows.length ? (
          <table className="t room-t">
            <thead><tr><th scope="col">PLAYER</th><th scope="col" className="r">£M</th>{span_.map((g) => <th scope="col" className="r" key={g}>GW{g}</th>)}<th scope="col" className="r">TOTAL</th></tr></thead>
            <tbody>{w.rows.map((r) => (
              <tr key={r.side + r.id}><th scope="row"><span className={r.side === "out" ? "bad" : "good"}>{r.side === "out" ? "−" : "+"}</span> {r.name} <span className="soft">{r.club}</span></th>
                <td className="r">{r.cost.toFixed(1)}</td>{span_.map((g) => <td className="r" key={g}>{(r.xpts[String(g)] ?? 0).toFixed(1)}</td>)}<td className="r">{r.total.toFixed(1)}</td></tr>
            ))}</tbody>
          </table>
        ) : <div className="soft room-gap">Pick players to see the model&apos;s expected points.</div>}
        {outs.length && ins.length ? (
          <div className="room-gap"><span className={w.gain >= 0 ? "good" : "bad"}>{w.gain >= 0 ? "+" : ""}{w.gain.toFixed(1)} xPts</span>
            {w.money ? <span className={w.money.fits ? "soft" : "bad"}> · £{w.money.have.toFixed(1)}m to spend, £{w.money.need.toFixed(1)}m needed</span> : null}</div>
        ) : null}
      </section>
      <section className="pnl col">
        <h2 className="hd">ASK THE STAFF</h2>
        <div className="btns" role="group" aria-label="Who to ask">
          {WHO.map((k) => <button key={k} type="button" className="tab" aria-pressed={who === k} onClick={() => setWho(k)}>{STAFF[k].name}</button>)}
        </div>
        <div className="room-row">
          <label className="label" htmlFor="cap">CAPTAIN</label>
          <select id="cap" className="field" value={captain} onChange={(e) => setCaptain(Number(e.target.value))}>
            <option value={0}>No change</option>
            {[...squad.filter((p) => !outs.includes(p.id)), ...ins.map((i) => byId.get(i)!).filter(Boolean)].map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>
        <textarea className="field" rows={2} placeholder="Your question, e.g. worth it before the double?" value={text} onChange={(e) => setText(e.target.value)} aria-label="Question" />
        <div className="btns room-gap">
          <button type="button" className="tab" onClick={ask} disabled={busy || !draft.trim()}>ASK {STAFF[who].name}</button>
          <button type="button" className="tab" onClick={done} disabled={busy || !outs.length}>I MADE THIS TRANSFER</button>
        </div>
        {note ? <div className="soft room-gap">{note}</div> : null}
        <div className="talk">
          {talk.length ? talk.map((a) => (
            <div key={a.id} className="ask">
              <div className="soft small">You to {STAFF[a.who].name}: {a.text.split("\n")[0]}</div>
              {a.replies.length ? a.replies.map((r) => (
                <div key={r.id} className="staff"><Avatar who={r.who} size={36} />
                  <div className="reply">{blocks(r.body).map((b, i) => b.kind === "ul"
                    ? <ul key={i}>{b.items.map((t, j) => <li key={j}>{strong(t).map(([s, bold], k) => bold ? <strong key={k}>{s}</strong> : s)}</li>)}</ul>
                    : <p key={i} className={b.kind === "h" ? "accent" : undefined}>{strong(b.text).map(([s, bold], k) => bold ? <strong key={k}>{s}</strong> : s)}</p>)}
                    <a className="lnk small" href={r.url} target="_blank" rel="noreferrer">On GitHub</a></div></div>
              )) : <div className="soft small">{Date.now() - Date.parse(a.at) < POLL_FOR_MS ? "Waiting for a reply…" : <>No reply yet. <a className="lnk" href={a.url} target="_blank" rel="noreferrer">See the thread</a></>}</div>}
            </div>
          )) : <div className="soft">Questions and answers appear here.</div>}
        </div>
        <div className="soft small room-gap"><button type="button" className="lnk" onClick={() => { localStorage.removeItem(SESSION); setSession(null); }}>Sign out</button></div>
      </section>
    </div>
  );
}
