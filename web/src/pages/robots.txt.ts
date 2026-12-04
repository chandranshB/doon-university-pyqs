import type { APIRoute } from "astro";
import { withBase } from "../lib/archive";

export const GET: APIRoute = ({ site }) => {
  const origin = site ? new URL(withBase(""), site).toString() : "https://doon-archive.vercel.app/";
  const body = `User-agent: *\nAllow: /\n\nSitemap: ${origin}sitemap.xml\n`;
  return new Response(body, {
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
};
