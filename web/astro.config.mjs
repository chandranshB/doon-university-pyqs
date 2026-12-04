import { defineConfig } from "astro/config";

const base = process.env.ASTRO_BASE || "/";
const site = process.env.SITE_URL || (base === "/" ? "https://doon-archive.vercel.app" : "https://chandranshb.github.io");

export default defineConfig({
  site,
  output: "static",
  base,
  outDir: "../_site",
  trailingSlash: "always",
  build: {
    inlineStylesheets: "auto",
  },
});
