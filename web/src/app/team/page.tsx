import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { TeamBoard } from "@/components/TeamBoard";
import { loadBrief, loadPortraits, loadStaffNotes } from "@/lib/brief";
import { playerViews } from "@/lib/view";

export default function Team() {
  const brief = loadBrief();
  if (!brief) return <Shell title="TEAM">{null}</Shell>;
  const rec = brief.recommendation;
  const players = playerViews(brief, loadPortraits());
  // An older brief may name a player it holds no details for; leave him out instead of failing.
  const known = (list: { name: string }[]) => list.map((p) => p.name).filter((n) => n in players);
  const call = { xi: known(rec.xi), bench: known(rec.bench), captain: rec.captain.name, vice: rec.vice.name };
  return (
    <Shell title="TEAM">
      <TeamBoard players={players} call={call} gw={brief.gw}>
        <Panel title="FROM THE STAFF" tone="note"><StaffNotes notes={loadStaffNotes()} about="team" fallback="coach" /></Panel>
      </TeamBoard>
    </Shell>
  );
}
