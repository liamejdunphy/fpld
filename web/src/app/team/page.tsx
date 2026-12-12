import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { TeamBoard } from "@/components/TeamBoard";
import { loadBrief, loadStaffNotes } from "@/lib/brief";
import { playerViews } from "@/lib/view";

export default function Team() {
  const brief = loadBrief();
  if (!brief) return <Shell title="TEAM">{null}</Shell>;
  const rec = brief.recommendation;
  const call = { xi: rec.xi.map((p) => p.name), bench: rec.bench.map((p) => p.name), captain: rec.captain.name, vice: rec.vice.name };
  return (
    <Shell title="TEAM">
      <TeamBoard players={playerViews(brief)} call={call} gw={brief.gw}>
        <Panel title="FROM THE STAFF" tone="note"><StaffNotes notes={loadStaffNotes()} about="team" fallback="coach" /></Panel>
      </TeamBoard>
    </Shell>
  );
}
