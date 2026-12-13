import type { NextConfig } from "next";

// FPLD_STATIC=1 writes plain HTML to out/ for a static host (GitHub Pages).
// FPLD_BASE_PATH is the path the site sits under: "/fpld" at liamejdunphy.github.io/fpld, empty on a custom domain.
const basePath = process.env.FPLD_BASE_PATH || "";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  devIndicators: false,
  ...(process.env.FPLD_STATIC ? { output: "export" as const, trailingSlash: true } : {}),
  ...(basePath ? { basePath } : {}),
};

export default nextConfig;
