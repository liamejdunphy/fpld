import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { Tabs } from "@/components/Tabs";
import { loadReview, loadStaffNotes } from "@/lib/brief";
import { parseReport, runs, type Block } from "@/lib/report";

function Rich({ text }: { text: string }) {
  return <>{runs(text).map((r, i) => (r.strong ? <span key={i} className="accent">{r.text}</span> : <span key={i}>{r.text}</span>))}</>;
}

function Blocks({ blocks }: { blocks: Block[] }) {
  return (
    <div className="report">
      {blocks.map((b, i) => {
        if (b.kind === "table") return (
          <table key={i} className="t tight">
            <thead><tr>{b.head.map((h, k) => <th key={k} scope="col" className={k > 1 ? "r" : undefined}>{h.replace(/\*\*/g, "").toUpperCase()}</th>)}</tr></thead>
            <tbody>{b.rows.map((row, r) => (
              <tr key={r} className={row.some((c) => c.includes("**")) ? "mine" : undefined}>
                {row.map((c, k) => <td key={k} className={k > 1 ? "r nw" : c.length <= 6 ? "nw" : undefined}>{c.replace(/\*\*/g, "")}</td>)}
              </tr>
            ))}</tbody>
          </table>
        );
        if (b.kind === "list") return <ul key={i}>{b.items.map((t, k) => <li key={k}><Rich text={t} /></li>)}</ul>;
        if (b.kind === "note") return <div key={i} className="soft small">{b.text}</div>;
        return <div key={i}><Rich text={b.text} /></div>;
      })}
    </div>
  );
}

export default function Board() {
  const md = loadReview();
  if (!md) {
    return (
      <Shell title="BOARD ROOM">
        <Panel title="BOARD REPORT"><div className="empty">No board report on file. It is written after a gameweek&apos;s matches are all played.</div></Panel>
      </Shell>
    );
  }
  const report = parseReport(md);
  return (
    <Shell title="BOARD ROOM">
      <StaffNotes notes={loadStaffNotes()} about="board" />
      {report.lead.length ? (
        <section className="pnl deep leadrow"><h2 className="hd">{report.title.toUpperCase()}</h2><div className="lead"><Blocks blocks={report.lead} /></div></section>
      ) : null}
      <div className="grid3">
        {report.sections.map((s) => {
          // A long section (a table and then its detail) shows the table first, with the detail one click away.
          const cut = s.blocks.findIndex((b, i) => i > 0 && b.kind === "list" && s.blocks[0].kind === "table");
          const tail = cut > 0 ? s.blocks.slice(cut) : [];
          const closing = tail.filter((b) => b.kind === "line"), detail = tail.filter((b) => b.kind !== "line");
          return (
            <Panel key={s.title} title={s.title.toUpperCase()}>
              {cut > 0
                ? <Tabs label={s.title} tabs={[{ name: "SUMMARY", body: <Blocks blocks={[...s.blocks.slice(0, cut), ...closing]} /> }, { name: "DETAIL", body: <Blocks blocks={detail} /> }]} />
                : <Blocks blocks={s.blocks} />}
            </Panel>
          );
        })}
      </div>
    </Shell>
  );
}
