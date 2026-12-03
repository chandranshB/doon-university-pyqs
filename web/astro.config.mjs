import { defineConfig } from "astro/config";

const base = process.env.ASTRO_BASE || "/";

export default defineConfig({
  output: "static",
  base,
  outDir: "../_site",
  trailingSlash: "always",
  build: {
    inlineStylesheets: "auto",
  },
});
