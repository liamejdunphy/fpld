"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [["OFFICE", "/", "Office"], ["TEAM", "/team", "Team"], ["TRANSFERS", "/transfers", "Transfers"], ["LEAGUE", "/league", "League"], ["BOARD ROOM", "/board", "Board"], ["STAFF ROOM", "/staff", "Staff"]] as const;

/** The six tabs: a menu down the side on a desktop, a bar along the bottom of a phone (`bar`). */
export function Nav({ bar = false }: { bar?: boolean }) {
  const here = (usePathname() ?? "/").replace(/(.)\/$/, "$1");
  return (
    <>
      {TABS.map(([name, href, short]) => {
        const on = here === href;
        return bar
          ? <Link key={href} href={href} className="tb" aria-current={on ? "page" : undefined}>{short}</Link>
          : <Link key={href} href={href} className="btn" aria-current={on ? "page" : undefined}>{on ? <span className="caret">&gt; </span> : null}{name}</Link>;
      })}
    </>
  );
}
