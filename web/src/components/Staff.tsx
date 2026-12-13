import type { StaffNote } from "@/lib/brief";

type Who = StaffNote["who"];
interface Person { name: string; role: string; tile: string; pal: Record<string, string>; grid: string[] }

const BASE = ["............", "...hhhhhh...", "..hhhhhhhh..", "..hssssssh..", "..ssssssss..", "..ssdssdss..", "..ssssssss..", "..sssmmsss..", "...ssssss...", "..cccccccc..", ".cccccccccc.", ".cccccccccc."];
const face = (over: Record<number, string>) => BASE.map((row, i) => over[i] ?? row);

/** The five staff, each a 12 by 12 pixel portrait drawn for this project. */
export const STAFF: Record<Who, Person> = {
  coach: { name: "PEP TALK", role: "COACH", tile: "#1E7A3C", pal: { s: "#F2C9A0", h: "#3B2A1A", d: "#061233", m: "#8A3B2E", c: "#FFD83D", a: "#FFD83D", w: "#FFFFFF" },
    grid: face({ 1: "...aaaaaa...", 2: "..aaaaaaaa..", 3: ".aaaaaaaaaa.", 9: "..ccwccwcc..", 10: ".ccccwwcccc." }) },
  scout: { name: "RADAR", role: "SCOUT", tile: "#0E6E7A", pal: { s: "#D9A77A", h: "#7A5A3A", d: "#061233", m: "#7A2E2E", c: "#C9B38A", a: "#061233", w: "#FFFFFF" },
    grid: face({ 1: "....hhhh....", 2: ".hhhhhhhhhh.", 5: "..saassaas..", 8: "...shhhhs...", 9: "..ccchhccc.." }) },
  gaffer: { name: "GAFFER", role: "DIRECTOR", tile: "#8A6A00", pal: { s: "#F0C4A0", h: "#D8D8D8", d: "#061233", m: "#8A3B2E", c: "#061233", a: "#C1121F", w: "#FFFFFF" },
    grid: face({ 1: "...ssssss...", 2: "..hssssssh..", 9: "..ccwaawcc..", 10: ".cccwaawccc.", 11: ".ccccaacccc." }) },
  analyst: { name: "DOSSIER", role: "ANALYST", tile: "#7A2E6E", pal: { s: "#C68E5E", h: "#1A1A1A", d: "#061233", m: "#7A2E2E", c: "#FFFFFF", a: "#FFFFFF", w: "#FFFFFF" },
    grid: face({ 3: ".hhsssssshh.", 4: ".hssssssssh.", 5: ".hsadaadash.", 6: ".hssssssssh.", 7: ".hhssmmsshh.", 8: ".hhsssssshh.", 9: ".hccccccccc." }) },
  quant: { name: "MONEYBALL", role: "QUANT", tile: "#8A3A12", pal: { s: "#E8B890", h: "#5A2E12", d: "#061233", m: "#7A2E2E", c: "#3A3A4A", a: "#7CF29A", w: "#FFFFFF" },
    grid: face({ 1: "..aaaaaaaa..", 4: ".assssssssa.", 5: ".assdssdssa.", 6: ".assssssssa.", 7: ".a.ssmmss...", 8: ".aa.sssss...", 10: ".ccccaacccc." }) },
};

export function Avatar({ who, size = 48 }: { who: Who; size?: number }) {
  const p = STAFF[who];
  return (
    <svg className="avatar" width={size} height={size} viewBox="0 0 12 12" shapeRendering="crispEdges" role="img"
      aria-label={`${p.name}, ${p.role.toLowerCase()}`} style={{ background: p.tile }}>
      {p.grid.flatMap((row, y) => [...row].map((ch, x) => (ch === "." ? null : <rect key={`${x}-${y}`} x={x} y={y} width={1} height={1} fill={p.pal[ch]} />)))}
    </svg>
  );
}

export function StaffLine({ who, when, text, url }: { who: Who; when: string; text: string; url?: string }) {
  const p = STAFF[who];
  return (
    <div className="staff">
      <Avatar who={who} />
      <div>
        <div><span className="accent">{p.name}, {p.role}</span> <span className="soft">· {when}</span></div>
        <div>{text}{url ? <> <a className="lnk" href={url} target="_blank" rel="noreferrer">Full report</a></> : null}</div>
      </div>
    </div>
  );
}

/** What the staff said about one subject, as a panel. Nothing at all when they have said nothing: the Office inbox says so once. */
export function StaffNotes({ notes, about }: { notes: StaffNote[]; about: string }) {
  const mine = notes.filter((n) => n.about === about);
  if (!mine.length) return null;
  return (
    <section className="pnl note">
      <h2 className="hd">FROM THE STAFF</h2>
      <div className="vstack">{mine.map((n, i) => <StaffLine key={i} who={n.who} when={n.when} text={n.text} url={n.url} />)}</div>
    </section>
  );
}
