"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [["OFFICE", "/"], ["TEAM", "/team"], ["TRANSFERS", "/transfers"], ["LEAGUE", "/league"], ["BOARD ROOM", "/board"], ["STAFF ROOM", "/staff"]] as const;

export function Nav() {
  const here = usePathname();
  return (
    <>
      {TABS.map(([name, href]) => {
        const on = here === href;
        return <Link key={href} href={href} className="btn" aria-current={on ? "page" : undefined}>{on ? <span className="caret">&gt; </span> : null}{name}</Link>;
      })}
    </>
  );
}
