import type { MetadataRoute } from "next";

export const dynamic = "force-static";
const base = process.env.FPLD_BASE_PATH || "";

/** Lets a phone add the site to its home screen and open it full screen, like an app. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "FPLD · the manager's office",
    short_name: "FPLD",
    description: "A read-only Fantasy Premier League assistant.",
    start_url: `${base}/`,
    scope: `${base}/`,
    display: "standalone",
    background_color: "#1a0f5c",
    theme_color: "#1a0f5c",
    icons: [
      { src: `${base}/icons/icon-192.png`, sizes: "192x192", type: "image/png" },
      { src: `${base}/icons/icon-512.png`, sizes: "512x512", type: "image/png" },
      { src: `${base}/icons/maskable-512.png`, sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
