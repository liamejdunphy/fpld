// Builds small pixel portraits for the players the brief names, into public/portraits/<code>-<club>.png.
// The photos are the Premier League's, so the output is not committed: it is rebuilt before dev and build.
// A photo that cannot be fetched is skipped and the app shows the club shirt instead. Never fails the build.
import fs from "node:fs";
import path from "node:path";
import sharp from "sharp";

const DATA = process.env.FPLD_DATA ?? path.join(process.cwd(), "..", "data");
const OUT = path.join(process.cwd(), "public", "portraits");
const HOST = "https://resources.premierleague.com";
const SOURCES = [(c) => `${HOST}/premierleague25/photos/players/110x140/${c}.png`, (c) => `${HOST}/premierleague/photos/players/110x140/p${c}.png`];
const SIZE = 16;      // pixels across the finished portrait
const PAUSE = 250;    // ms between downloads

const KITS = JSON.parse(fs.readFileSync(path.join(process.cwd(), "src", "lib", "kits.json"), "utf8"));

// Hand corrections: { "<FPL id or web name>": { "skin": 0, "hair": "blonde", "style": "short", "beard": false, "head": "wide" } }
let OVERRIDES = {};
try { OVERRIDES = JSON.parse(fs.readFileSync(path.join(process.cwd(), "portraits.overrides.json"), "utf8")); } catch { /* none */ }

const read = (f) => { try { return JSON.parse(fs.readFileSync(path.join(DATA, f), "utf8")); } catch { return null; } };

// Every player id the app can show a portrait for.
export function wanted(brief) {
  const ids = new Set();
  const add = (p) => { if (p && p.id != null) ids.add(String(p.id)); };
  (brief.squad ?? []).forEach(add);
  (brief.captain_shortlist ?? []).forEach(add);
  for (const s of brief.shortlists ?? []) { add(s.out); (s.options ?? []).forEach(add); }
  for (const p of Object.values(brief.plans ?? {})) for (const m of p.moves ?? []) { add(m.out); add(m.in); }
  for (const t of brief.recommendation?.transfers ?? []) { add(t.out); add(t.in); }
  for (const k of ["xi", "bench"]) (brief.free_hit?.[k] ?? []).forEach(add);
  return [...ids];
}

// Portraits are drawn from fixed parts, like the staff avatars: two head shapes, five skin shades,
// six hair colours, five hairstyles and a beard or none. The photo is only measured to choose the parts.
export const SKIN = ["#F2C9AC", "#DDA882", "#C08A62", "#8E5F40", "#5C3A27"];
export const HAIR = { black: "#1B1B1F", dark: "#3B2A1F", brown: "#6B4A2E", blonde: "#D9B45A", ginger: "#B5562B", grey: "#9A9AA0" };
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const lum = (c) => 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2];
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
// Which shade and hair colour a reading falls in. Lighting differs between photos, so a shade can be one step out;
// portraits.overrides.json corrects any player by hand.
export function skinShade(c) { const l = lum(c); return l >= 185 ? 0 : l >= 160 ? 1 : l >= 130 ? 2 : l >= 95 ? 3 : 4; }
export function hairColour(c) {
  const l = lum(c), warm = c[0] - c[2];
  if (l < 34) return "black";
  if (l < 56) return "dark";
  if (warm >= 60 && c[1] / c[0] < 0.62) return "ginger";
  if (l >= 85 && warm >= 25) return "blonde";
  if (l >= 80 && Math.max(...c) - Math.min(...c) < 22) return "grey";
  return "brown";
}

// Measure a photo: { head: "narrow"|"wide", skin: 0..4, hair: colour name, style: "bald"|"short"|"full"|"tall"|"long", beard }.
export async function measure(buf) {
  const N = SIZE, W = N * 4, CHIN = 0.66;
  const meta = await sharp(buf).metadata();
  const side = Math.round(Math.min(meta.width * 0.66, meta.height));
  const left = Math.round((meta.width - side) / 2);
  const { data } = await sharp(buf).extract({ left, top: 0, width: side, height: side })
    .resize(W, W, { kernel: "mitchell" }).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  const px = (x, y) => { const i = (y * W + x) * 4; return [data[i], data[i + 1], data[i + 2], data[i + 3]]; };
  const median = (a) => (a.length ? [0, 1, 2].map((k) => a.map((c) => c[k]).sort((p, q) => p - q)[a.length >> 1]) : null);
  const sample = (x0, x1, y0, y1) => {
    const b = [];
    for (let y = Math.round(W * y0); y < W * y1; y++) for (let x = Math.round(W * x0); x < W * x1; x++) { const c = px(x, y); if (c[3] >= 128) b.push(c); }
    return median(b);
  };
  // The lit part of a region: the average of its brighter pixels, so shadow and stubble do not darken the reading.
  const lit = (x0, x1, y0, y1, lo, hi) => {
    const b = [];
    for (let y = Math.round(W * y0); y < W * y1; y++) for (let x = Math.round(W * x0); x < W * x1; x++) { const c = px(x, y); if (c[3] >= 128) b.push(c); }
    if (!b.length) return null;
    b.sort((p, q) => lum(p) - lum(q));
    const part = b.slice(Math.floor(b.length * lo), Math.max(Math.floor(b.length * lo) + 1, Math.floor(b.length * hi)));
    return [0, 1, 2].map((k) => Math.round(part.reduce((s, c) => s + c[k], 0) / part.length));
  };
  const skin = sample(0.42, 0.58, 0.40, 0.52);
  if (!skin) throw new Error("no face found");
  let top = 0; while (top < W && px(W >> 1, top)[3] < 128) top++;
  const t = top / W, cy = t + (CHIN - t) * 0.58;
  const hair = sample(0.40, 0.60, t + 0.01, t + 0.07) ?? skin;
  const bald = dist(hair, skin) < 32;
  const skinLit = lit(0.36, 0.64, cy - 0.14, cy + 0.06, 0.6, 0.9), hairLit = lit(0.34, 0.66, t + 0.01, t + 0.10, 0.5, 0.8) ?? hair;

  // 0 background, 1 skin, 2 hair, 3 below the chin; decided on a 4x finer grid, then each cell takes the majority.
  const cls = new Uint8Array(W * W);
  for (let y = 0; y < W; y++) for (let x = 0; x < W; x++) {
    const c = px(x, y), fx = x / W - 0.5, fy = y / W;
    if (c[3] < 128) continue;
    if (fy > 0.71) cls[y * W + x] = 3;
    else if (bald) cls[y * W + x] = 1;
    else {
      const inner = (fx / 0.125) ** 2 + ((fy - cy) / ((CHIN - t) * 0.27)) ** 2 < 1;
      cls[y * W + x] = inner || dist(c, skin) <= dist(c, hair) ? 1 : 2;
    }
  }
  const grid = [];
  for (let gy = 0; gy < N; gy++) {
    grid.push([]);
    for (let gx = 0; gx < N; gx++) {
      const n = [0, 0, 0, 0];
      for (let y = gy * 4; y < gy * 4 + 4; y++) for (let x = gx * 4; x < gx * 4 + 4; x++) n[cls[y * W + x]]++;
      grid[gy].push(n.indexOf(Math.max(...n)));
    }
  }
  const mid = N >> 1, eyeRow = Math.round((t + (CHIN - t) * 0.47) * N), mouthRow = Math.round((t + (CHIN - t) * 0.80) * N), chinRow = Math.round(CHIN * N);
  const count = (y0, y1, ok) => { let n = 0; for (let y = Math.max(0, y0); y <= Math.min(N - 1, y1); y++) for (let x = 0; x < N; x++) if (grid[y][x] === 2 && ok(x)) n++; return n; };
  const above = count(0, eyeRow - 1, () => true);
  let depth = 0;   // hair cells down the middle of the head, from the crown
  for (let y = 0; y < eyeRow; y++) if (grid[y][mid] === 2 || grid[y][mid - 1] === 2) depth++;
  const sides = count(eyeRow + 2, Math.round(0.71 * N) - 1, (x) => Math.abs(x - mid + 0.5) >= 3.5);
  const beard = !bald && count(mouthRow, chinRow, (x) => Math.abs(x - mid + 0.5) < 3.5) >= 8;
  const width = grid[eyeRow].filter((g) => g === 1 || g === 2).length;
  let style = bald || above < 3 ? "bald" : depth <= 1 ? "short" : depth === 2 ? "full" : "tall";
  if (style !== "bald" && sides >= 6) style = "long";
  return { head: width >= 8 ? "wide" : "narrow", skin: skinShade(skinLit), hair: hairColour(hairLit), style, beard };
}

// Draw the 16 x 16 portrait for a set of parts, in the club's shirt. Pure: no photo involved.
export function draw(parts, club, keeper = false) {
  const N = SIZE, g = Array.from({ length: N }, () => Array(N).fill(null));
  const k = KITS[club] ?? { body: "#061233", trim: "#FFD83D" };
  const kit = keeper ? { body: "#FFD83D", trim: k.body === "#FFFFFF" ? k.trim : k.body } : k;
  const skin = SKIN[parts.skin], shade = "#" + hex(skin).map((v) => Math.round(v * 0.72).toString(16).padStart(2, "0")).join("");
  const hair = HAIR[parts.hair], L = parts.head === "wide" ? 4 : 5, R = N - 1 - L;
  const fill = (y, x0, x1, c) => { for (let x = x0; x <= x1; x++) if (y >= 0 && y < N && x >= 0 && x < N) g[y][x] = c; };
  // shoulders and shirt
  fill(12, 3, 12, kit.body); for (let y = 13; y < N; y++) fill(y, 1, 14, kit.body);
  if (kit.stripe) for (let y = 12; y < N; y++) for (let x = 2; x < 14; x += 2) if (g[y][x]) g[y][x] = kit.stripe;
  fill(12, 6, 9, kit.trim); fill(12, 7, 8, skin); fill(11, 7, 8, skin);
  // head: rows 3 to 10, chin one cell narrower
  for (let y = 3; y <= 9; y++) fill(y, L, R, skin);
  fill(10, L + 1, R - 1, skin);
  g[6][6] = g[6][9] = "#061233"; fill(9, 7, 8, shade);
  if (parts.beard) { fill(10, L + 1, R - 1, hair); g[9][L] = g[9][R] = g[9][L + 1] = g[9][R - 1] = hair; g[8][L] = g[8][R] = hair; }
  const s = parts.style;
  if (s === "short") { fill(2, L + 1, R - 1, hair); fill(3, L, R, hair); }
  if (s === "full" || s === "long") { fill(1, L + 1, R - 1, hair); fill(2, L, R, hair); fill(3, L, R, hair); g[4][L] = g[4][R] = hair; }
  if (s === "tall") { fill(0, L + 1, R - 1, hair); fill(1, L - 1, R + 1, hair); fill(2, L - 1, R + 1, hair); fill(3, L, R, hair); g[4][L] = g[4][R] = hair; }
  if (s === "long") for (let y = 3; y <= 11; y++) { g[y][L - 1] = hair; g[y][R + 1] = hair; }
  const out = Buffer.alloc(N * N * 4);
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) if (g[y][x]) { const c = hex(g[y][x]); out.set([c[0], c[1], c[2], 255], (y * N + x) * 4); }
  return sharp(out, { raw: { width: N, height: N, channels: 4 } }).png().toBuffer();
}

async function fetchPhoto(code) {
  for (const url of SOURCES) {
    try {
      const r = await fetch(url(code), { signal: AbortSignal.timeout(8000) });
      if (r.ok && (r.headers.get("content-type") ?? "").startsWith("image/")) return Buffer.from(await r.arrayBuffer());
    } catch { /* try the next address */ }
  }
  return null;
}

async function main() {
  const brief = read("brief.json"), players = read("players.json");
  if (!brief || !players) { console.log("portraits: no brief or player list on file, nothing to do"); return; }
  fs.mkdirSync(OUT, { recursive: true });
  let made = 0, kept = 0, missed = 0, streak = 0;
  for (const id of wanted(brief)) {
    const code = players[id]?.code;
    if (!code) { missed++; continue; }
    const who = players[id];
    const file = path.join(OUT, `${code}-${who.club}.png`);
    if (fs.existsSync(file)) { kept++; continue; }
    if (streak >= 3) { missed++; continue; }   // the host is not answering; stop asking
    const photo = await fetchPhoto(code);
    if (!photo) { missed++; streak++; continue; }
    try { const parts = { ...(await measure(photo)), ...(OVERRIDES[id] ?? OVERRIDES[who.web_name] ?? {}) };
      fs.writeFileSync(file, await draw(parts, who.club, who.pos === "GK")); made++; streak = 0; } catch { missed++; }
    await new Promise((r) => setTimeout(r, PAUSE));
  }
  console.log(`portraits: ${made} new, ${kept} already there, ${missed} without one`);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => console.log("portraits: skipped,", e.message));
