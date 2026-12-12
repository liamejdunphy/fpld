import { kitFor, numberOutline } from "@/lib/kits";

// A shirt in the club's colours. With a number it is a squad shirt; without, a stand-in for a missing portrait.
export function KitShirt({ club, keeper = false, n, width = 60 }: { club: string; keeper?: boolean; n?: number; width?: number }) {
  const kit = kitFor(club, keeper);
  const outline = numberOutline(kit);
  return (
    <svg width={width} height={Math.round(width * 28 / 30)} viewBox="0 0 30 28" aria-hidden="true" shapeRendering="crispEdges">
      <path d="M9 2h4l2 2 2-2h4l7 4-3 6-3-2v16H8V10l-3 2-3-6z" fill={kit.body} stroke={kit.trim} strokeWidth="2" />
      {kit.stripe && <g fill={kit.stripe}><rect x="10" y="4" width="2" height="21" /><rect x="14" y="6" width="2" height="19" /><rect x="18" y="4" width="2" height="21" /></g>}
      {n != null && <text x="15" y="19" textAnchor="middle" fontSize={n > 9 ? 6 : 8} fontFamily="'Press Start 2P', monospace" fill={kit.ink} stroke={outline} strokeWidth={outline ? 2 : undefined} paintOrder="stroke">{n}</text>}
    </svg>
  );
}

// The player's pixel portrait on a tile edged in his club's colour, or his club shirt when there is no portrait.
export function Portrait({ src, club, keeper = false, name, size = 64 }: { src?: string | null; club: string; keeper?: boolean; name: string; size?: number }) {
  const kit = kitFor(club);
  return (
    <span className="portrait" style={{ width: size, height: size, borderColor: kit.body === "#FFFFFF" ? kit.trim : kit.body }}>
      {src
        // eslint-disable-next-line @next/next/no-img-element
        ? <img src={src} alt={`${name}, ${club}`} width={size - 6} height={size - 6} />
        : <KitShirt club={club} keeper={keeper} width={Math.round(size * 0.62)} />}
    </span>
  );
}
