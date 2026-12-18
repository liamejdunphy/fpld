import { Shell } from "@/components/Shell";
import { StaffLine } from "@/components/Staff";
import { StaffRoom } from "@/components/StaffRoom";
import { Paged } from "@/components/Tabs";
import { loadBrief, loadStaffNotes } from "@/lib/brief";
import type { Pick } from "@/lib/whatif";

export default function Staff() {
  const brief = loadBrief();
  if (!brief) return <Shell title="STAFF ROOM">{null}</Shell>;
  const all = brief.all_players ?? {};
  const pick = (id: number, sell?: number): Pick | null => {
    const p = all[String(id)];
    return p ? { id, name: p.name, pos: p.pos, club: p.club, price: p.price, sell, xpts: p.xpts ?? {} } : null;
  };
  const squad = brief.squad.map((p) => pick(p.id, p.sell)).filter((p): p is Pick => p !== null);
  const players = Object.keys(all).map((id) => pick(Number(id))).filter((p): p is Pick => p !== null).sort((a, b) => b.price - a.price);
  const weeks = [...new Set(players.flatMap((p) => Object.keys(p.xpts).map(Number)))].sort((a, b) => a - b);
  const notes = loadStaffNotes();
  return (
    <Shell title="STAFF ROOM">
      <StaffRoom squad={squad} players={players} weeks={weeks} bank={brief.squad_state.bank ?? null}
        publicView={<section className="pnl">
          <h2 className="hd">LATEST FROM THE STAFF</h2>
          {notes.length ? <Paged per={3} rows={notes.map((n, i) => <StaffLine key={i} who={n.who} when={n.when} text={n.text} url={n.url} />)} />
            : <div className="empty">No staff reports on file yet.</div>}
        </section>} />
    </Shell>
  );
}
