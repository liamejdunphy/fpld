import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { Tabs } from "@/components/Tabs";
import { loadReview, loadStaffNotes } from "@/lib/brief";
import { parseReport, runs, type Block, type Section } from "@/lib/report";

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

function SectionBody({ s }: { s: Section }) {
  // A long section (a table and then its detail) shows the table first, with the detail one click away.
  const cut = s.blocks.findIndex((b, i) => i > 0 && b.kind === "list" && s.blocks[0].kind === "table");
  if (cut <= 0) return <Blocks blocks={s.blocks} />;
  const tail = s.blocks.slice(cut);
  const closing = tail.filter((b) => b.kind === "line"), detail = tail.filter((b) => b.kind !== "line");
  return <Tabs label={s.title} tabs={[{ name: "SUMMARY", body: <Blocks blocks={[...s.blocks.slice(0, cut), ...closing]} /> }, { name: "DETAIL", body: <Blocks blocks={detail} /> }]} />;
}

// Tab names for the sections that share the last panel.
const short = (title: string) =>
  /your decisions/i.test(title) ? "YOU" : /brief's call/i.test(title) ? "THE CALL" : /model/i.test(title) ? "MODEL" : title.toUpperCase().slice(0, 14);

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
  const first = report.sections.slice(0, 2), rest = report.sections.slice(2);
  return (
    <Shell title="BOARD ROOM">
      <StaffNotes notes={loadStaffNotes()} about="board" />
      {report.lead.length ? (
        <section className="pnl deep leadrow"><h2 className="hd">{report.title.toUpperCase()}</h2><div className="lead"><Blocks blocks={report.lead} /></div></section>
      ) : null}
      <div className="grid3">
        {first.map((s) => <Panel key={s.title} title={s.title.toUpperCase()}><SectionBody s={s} /></Panel>)}
        {rest.length === 1 ? <Panel title={rest[0].title.toUpperCase()}><SectionBody s={rest[0]} /></Panel> : null}
        {rest.length > 1 ? (
          // More sections than columns: the rest share the last panel, one click apart, so the page still fits a desktop window.
          <Panel>
            <Tabs label="More of the report" tabs={rest.map((s) => ({ name: short(s.title), body: <SectionBody s={s} /> }))} />
          </Panel>
        ) : null}
      </div>
    </Shell>
  );
}
