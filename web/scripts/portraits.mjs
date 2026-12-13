// Builds small pixel portraits for the players the brief names, into public/portraits/<code>-<club>.png.
// The photos are the Premier League's, so the output is not committed: it is rebuilt before dev and build.
// A photo that cannot be fetched is skipped and the app shows the club shirt instead. Never fails the build.
import fs from "node:fs";
import path from "node:path";
import sharp from "sharp";

if (process.env.FPLD_PORTRAITS === "off") { console.log("portraits: switched off"); process.exit(0); }
const DATA = process.env.FPLD_DATA ?? path.join(process.cwd(), "..", "data");
const OUT = path.join(process.cwd(), "public", "portraits");
const HOST = "https://resources.premierleague.com";
const SOURCES = [(c) => `${HOST}/premierleague25/photos/players/110x140/${c}.png`, (c) => `${HOST}/premierleague/photos/players/110x140/p${c}.png`];
const SIZE = 16;      // pixels across the finished portrait
const PAUSE = 250;    // ms between downloads

const KITS = JSON.parse(fs.readFileSync(path.join(process.cwd(), "src", "lib", "kits.json"), "utf8"));

// Hand corrections: { "<FPL id or web name>": { "skin": 0, "hair": "blonde", "style": "short", "face": "stubble", "head": "wide", "jaw": "square" } }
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

// Portraits are drawn from fixed parts, like the staff avatars: head width and jaw, six skin shades,
// six hair colours, seven hairstyles and four kinds of facial hair. The photo is only measured to choose the parts.
export const SKIN = ["#F5D0B5", "#E6B592", "#CF9A72", "#B07C56", "#85573A", "#573626"];
export const HAIR = { black: "#1B1B1F", dark: "#3B2A1F", brown: "#6B4A2E", blonde: "#D9B45A", ginger: "#B5562B", grey: "#9A9AA0" };
export const STYLES = ["bald", "buzz", "short", "full", "tall", "curly", "long"];
export const FACES = ["none", "stubble", "goatee", "beard"];
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const toHex = (c) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
const mix = (a, b, k) => toHex(hex(a).map((v, i) => v * (1 - k) + hex(b)[i] * k));
const lum = (c) => 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2];
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
function lab(c) {
  const lin = (v) => { v /= 255; return v > 0.04045 ? ((v + 0.055) / 1.055) ** 2.4 : v / 12.92; };
  const [r, g, b] = c.map(lin), f = (t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  const x = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047), y = f(0.2126 * r + 0.7152 * g + 0.0722 * b), z = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}

// Skin shade 0 (lightest) to 5 from a lit-skin reading. Brightness alone confuses a tanned or flushed light face
// with a light-brown one, so the reading's hue decides between them: pinker reads lighter, yellower reads browner.
// It can still be a step out; portraits.overrides.json corrects any player by hand.
export function skinShade(c) {
  const [L, a, b] = lab(c), ita = Math.atan2(L - 50, b) * 180 / Math.PI, hue = Math.atan2(b, a) * 180 / Math.PI;
  if (ita < -30) return 5;
  if (ita < 10) return 4;
  const tone = ita + 2 * (44 - hue);
  return tone >= 55 ? 0 : tone >= 38 ? 1 : tone >= 27 ? 2 : 3;
}
export function hairColour(c) {
  const l = lum(c), warm = c[0] - c[2];
  if (l < 34) return "black";
  if (l < 56) return "dark";
  if (warm >= 60 && c[1] / c[0] < 0.62) return "ginger";
  if (l >= 80 && warm >= 25) return "blonde";
  if (l >= 125 && Math.max(...c) - Math.min(...c) < 18) return "grey";
  return "brown";
}

// Measure a photo and choose the parts: { head, jaw, skin, hair, style, face }.
export async function measure(buf) {
  const W = 96, CHIN = 0.66;
  const meta = await sharp(buf).metadata();
  const side = Math.round(Math.min(meta.width * 0.66, meta.height));
  const left = Math.round((meta.width - side) / 2);
  const { data } = await sharp(buf).extract({ left, top: 0, width: side, height: side })
    .resize(W, W).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  const px = (x, y) => { const i = (y * W + x) * 4; return [data[i], data[i + 1], data[i + 2], data[i + 3]]; };
  const region = (x0, x1, y0, y1) => {
    const b = [];
    for (let y = Math.max(0, Math.round(W * y0)); y < Math.min(W, W * y1); y++) for (let x = Math.round(W * x0); x < W * x1; x++) { const c = px(x, y); if (c[3] >= 128) b.push(c); }
    return b;
  };
  // The average of a region's pixels between two brightness percentiles: the brighter part skips shadow.
  const lit = (b, lo, hi) => {
    if (!b.length) return null;
    b = [...b].sort((p, q) => lum(p) - lum(q));
    const part = b.slice(Math.floor(b.length * lo), Math.max(Math.floor(b.length * lo) + 1, Math.floor(b.length * hi)));
    return [0, 1, 2].map((k) => part.reduce((s, c) => s + c[k], 0) / part.length);
  };
  let top = 0; while (top < W && px(W >> 1, top)[3] < 128) top++;
  const t = top / W, cy = t + (CHIN - t) * 0.58;
  const skin = lit(region(0.36, 0.64, cy - 0.14, cy + 0.06), 0.5, 0.9);
  if (!skin) throw new Error("no face found");
  const hair = lit(region(0.34, 0.66, t + 0.01, t + 0.10), 0.5, 0.8) ?? skin;
  const isHair = (c) => dist(c, hair) < dist(c, skin);

  // Hair height: down the middle from the crown until a row is mostly skin.
  let line = top;
  for (; line < W * 0.5; line++) { let h = 0, n = 0; for (let x = Math.round(W * 0.44); x < W * 0.56; x++) { n++; if (isHair(px(x, line))) h++; } if (h / n < 0.4) break; }
  const hairH = (line - top) / W;
  const widthAt = (fy) => { const y = Math.round(W * fy); let a = 0; while (a < W && px(a, y)[3] < 128) a++; let b = W - 1; while (b > 0 && px(b, y)[3] < 128) b--; return Math.max(0, b - a) / W; };
  const wTop = widthAt(t + 0.10), wEye = widthAt(t + (CHIN - t) * 0.47), wJaw = widthAt(0.60), wChin = widthAt(0.63);
  // Facial hair: how dark the lit side of the jaw, the chin and the upper lip are next to the skin reading.
  // (The photos are lit from one side, so the other jaw is in shadow on everyone.)
  const dark = (b) => (b.length ? lum(lit(b, 0.2, 0.8)) / lum(skin) : 1);
  const jaw = dark(region(0.59, 0.66, 0.50, 0.60)), chin = dark(region(0.44, 0.56, 0.60, 0.65)), lip = dark(region(0.44, 0.56, 0.49, 0.52));

  // A shaved head reads as skin: the same hue as the face, where real hair is either yellower or has little colour at all.
  const [sL, sa, sb] = lab(skin), [hL, ha, hb] = lab(hair);
  const hueGap = Math.abs(Math.atan2(hb, ha) - Math.atan2(sb, sa)) * 180 / Math.PI;
  const scalp = Math.hypot(ha, hb) > 12 && hueGap < 8 && hL / sL >= 0.6;
  const bald = (scalp && hL / sL >= 0.85) || (hairH < 0.04 && hL / sL >= 0.6);
  // Long hair: something beside the jaw, below the ears, where a short cut leaves only background.
  const beside = [...region(0.24, 0.33, 0.55, 0.64), ...region(0.67, 0.76, 0.55, 0.64)].length / (2 * 0.09 * 0.09 * W * W);
  let style = bald ? "bald" : scalp || hairH <= 0.10 ? "buzz" : hairH <= 0.13 ? "short" : hairH <= 0.17 ? "full" : "tall";
  if (!bald && style !== "buzz" && wTop / wEye >= 0.92) style = "curly";
  if (!bald && beside >= 0.56) style = "long";
  let colour = hairColour(hair);
  const shade = skinShade(skin);
  if (style === "buzz" && shade >= 2 && (colour === "brown" || colour === "blonde")) colour = "black";   // scalp showing through
  const face = bald && chin > 0.6 ? "none" : jaw < 0.7 && chin < 0.6 ? "beard" : chin < 0.45 ? "goatee" : chin < 0.65 || lip < 0.45 ? "stubble" : "none";
  return { head: wEye >= 0.46 ? "wide" : "narrow", jaw: wJaw >= 0.36 ? "square" : "taper", skin: shade, hair: colour, style, face };
}

// Draw the 16 x 16 portrait for a set of parts, in the club's shirt. Pure: no photo involved.
export function draw(parts, club, keeper = false) {
  const N = SIZE, g = Array.from({ length: N }, () => Array(N).fill(null));
  const k = KITS[club] ?? { body: "#061233", trim: "#FFD83D" };
  const kit = keeper ? { body: "#FFD83D", trim: k.body === "#FFFFFF" ? k.trim : k.body } : k;
  const skin = SKIN[parts.skin] ?? SKIN[1], shade = mix(skin, "#000000", 0.28);
  const hair = HAIR[parts.hair] ?? HAIR.dark, L = parts.head === "wide" ? 4 : 5, R = N - 1 - L;
  const fill = (y, x0, x1, c) => { for (let x = x0; x <= x1; x++) if (y >= 0 && y < N && x >= 0 && x < N) g[y][x] = c; };
  // shoulders and shirt
  fill(12, 3, 12, kit.body); for (let y = 13; y < N; y++) fill(y, 1, 14, kit.body);
  if (kit.stripe) for (let y = 12; y < N; y++) for (let x = 2; x < 14; x += 2) if (g[y][x]) g[y][x] = kit.stripe;
  fill(12, 6, 9, kit.trim); fill(12, 7, 8, skin); fill(11, 7, 8, skin);
  // head: rows 3 to 10; a tapered jaw is one cell narrower at the chin
  const J = parts.jaw === "square" ? 0 : 1;
  for (let y = 3; y <= 9; y++) fill(y, L, R, skin);
  fill(10, L + J, R - J, skin);
  g[6][6] = g[6][9] = "#061233"; fill(9, 7, 8, shade);
  const f = parts.face ?? (parts.beard ? "beard" : "none");
  if (f === "beard") { fill(10, L + J, R - J, hair); g[9][L] = g[9][R] = g[9][L + 1] = g[9][R - 1] = hair; g[8][L] = g[8][R] = hair; }
  if (f === "goatee") { fill(10, 6, 9, hair); g[8][7] = g[8][8] = mix(skin, hair, 0.6); }
  if (f === "stubble") { const s5 = mix(skin, hair, 0.35); fill(10, L + J, R - J, s5); g[9][L] = g[9][R] = s5; g[9][L + 1] = g[9][R - 1] = s5; }
  const s = parts.style;
  if (s === "buzz") { const c = mix(skin, hair, 0.6); fill(2, L + 1, R - 1, c); fill(3, L, R, c); }
  if (s === "short") { fill(2, L + 1, R - 1, hair); fill(3, L, R, hair); }
  if (s === "full" || s === "long") { fill(1, L + 1, R - 1, hair); fill(2, L, R, hair); fill(3, L, R, hair); g[4][L] = g[4][R] = hair; }
  if (s === "tall") { fill(0, L + 1, R - 1, hair); fill(1, L, R, hair); fill(2, L, R, hair); fill(3, L, R, hair); g[4][L] = g[4][R] = hair; }
  if (s === "curly") { for (let x = L; x <= R; x += 2) g[0][x] = hair; fill(1, L - 1, R + 1, hair); fill(2, L - 1, R + 1, hair); fill(3, L - 1, R + 1, hair); g[4][L - 1] = g[4][R + 1] = g[4][L] = g[4][R] = hair; }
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
