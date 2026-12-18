"use client";
import { useEffect, useState, type ReactNode } from "react";

const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

/** Sub-tabs inside a screen: one body shown at a time, so a busy screen still fits without scrolling.
 *  With `remember`, the chosen tab goes in the address (#chips), so a reload or Back returns to it. */
export function Tabs({ label, tabs, remember = false }: { label: string; tabs: { name: string; body: ReactNode }[]; remember?: boolean }) {
  const [at, setAt] = useState(0);
  useEffect(() => {
    if (!remember) return;
    const k = tabs.findIndex((t) => slug(t.name) === window.location.hash.slice(1));
    if (k > 0) setAt(k);
  }, [remember]); // eslint-disable-line react-hooks/exhaustive-deps -- once, on arrival
  const choose = (k: number) => {
    setAt(k);
    if (remember) history.replaceState(null, "", k ? `#${slug(tabs[k].name)}` : window.location.pathname + window.location.search);
  };
  const i = Math.min(at, tabs.length - 1);
  return (
    <div className="tabs">
      <div className="tabstrip" role="tablist" aria-label={label}>
        {tabs.map((t, k) => <button key={t.name} type="button" role="tab" aria-selected={k === i} className="tab" onClick={() => choose(k)}>{t.name}</button>)}
      </div>
      <div role="tabpanel">{tabs[i]?.body}</div>
    </div>
  );
}

/** A long list a few rows at a time, with previous and next. */
export function Paged({ rows, per, table, head }: { rows: ReactNode[]; per: number; table?: string; head?: ReactNode }) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(rows.length / per)), p = Math.min(page, pages - 1);
  const shown = rows.slice(p * per, p * per + per);
  return (
    <div>
      {table ? <table className={table}>{head}<tbody>{shown}</tbody></table> : <div className="vstack">{shown}</div>}
      {pages > 1 ? (
        <div className="pager">
          <button type="button" className="tab" onClick={() => setPage(p - 1)} disabled={p === 0} aria-label="Previous page">◀</button>
          <span className="soft">{p + 1} of {pages}</span>
          <button type="button" className="tab" onClick={() => setPage(p + 1)} disabled={p === pages - 1} aria-label="Next page">▶</button>
        </div>
      ) : null}
    </div>
  );
}
