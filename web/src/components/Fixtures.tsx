import type { Fixture } from "@/lib/brief";

/** Next fixtures as chips. The difficulty number is printed as well as coloured. */
export function Fixtures({ list }: { list: Fixture[] }) {
  return <>{list.map((f) => <span key={f.gw} className={`fx d${Math.min(5, Math.max(2, f.fdr))}`}>{f.home ? "" : "@"}{f.opp} {f.fdr}</span>)}</>;
}
