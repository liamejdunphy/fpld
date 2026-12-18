import type { Fixture } from "@/lib/brief";
import { fixtureLabel } from "@/lib/view";

/** Next fixtures as chips. The difficulty number is printed as well as coloured. */
export function Fixtures({ list }: { list: Fixture[] }) {
  return <>{list.map((f) => <span key={`${f.gw}-${f.opp}`} className={`fx d${Math.min(5, Math.max(2, f.fdr))}`}>{fixtureLabel(f)} {f.fdr}</span>)}</>;
}
