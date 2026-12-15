import { Panel, Shell } from "@/components/Shell";
import { StaffNotes } from "@/components/Staff";
import { TeamBoard } from "@/components/TeamBoard";
import { LiveTeam } from "@/components/LiveViews";
import { loadBrief, loadLive, loadPortraits, loadStaffNotes } from "@/lib/brief";
import { playerViews } from "@/lib/view";

export default function Team() {
  const brief = loadBrief();
  if (!brief) return <Shell title="TEAM">{null}</Shell>;
  const rec = brief.recommendation;
  const players = playerViews(brief, loadPortraits());
  // An older brief may name a player it holds no details for; leave him out instead of failing.
  const known = (list: { name: string }[]) => list.map((p) => p.name).filter((n) => n in players);
  const call = { xi: known(rec.xi), bench: known(rec.bench), captain: rec.captain.name, vice: rec.vice.name };
  // The call's team includes its transfer. Until you have made it, your own squad is the one to show first.
  const cur = rec.current;
  const moves = rec.transfers.map((m) => m.in.name).join(" + ");   // short: it shares a row with the title
  const teams = cur && cur.captain && cur.vice
    ? [{ name: "YOUR SQUAD", lineup: { xi: known(cur.xi), bench: known(cur.bench), captain: cur.captain.name, vice: cur.vice.name } },
       { name: `WITH ${moves.toUpperCase()}`, lineup: call }]
    : [{ name: moves ? `WITH ${moves.toUpperCase()}` : "YOUR SQUAD", lineup: call }];
  const live = loadLive();
  return (
    <Shell title="TEAM" live={live ? <LiveTeam live={live} /> : undefined}>
      <TeamBoard players={players} teams={teams} gw={brief.gw}>
        <StaffNotes notes={loadStaffNotes()} about="team" />
      </TeamBoard>
    </Shell>
  );
}
