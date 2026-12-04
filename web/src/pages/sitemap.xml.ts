import type { APIRoute } from "astro";
import archive from "../data/archive.json";
import { withBase, type ArchiveData } from "../lib/archive";

function escXml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

export const GET: APIRoute = ({ site }) => {
  const data = archive as ArchiveData;
  const origin = site ? new URL(withBase(""), site).toString() : "https://doon-archive.vercel.app/";

  const urls: string[] = [];
  const add = (path: string, priority: string, changefreq: string, lastmod?: string) => {
    const loc = escXml(`${origin}${path.replace(/^\/+/, "")}`);
    const lm = lastmod && /^\d{4}-\d{2}-\d{2}$/.test(lastmod) ? `<lastmod>${lastmod}</lastmod>` : "";
    urls.push(`<url><loc>${loc}</loc>${lm}<changefreq>${changefreq}</changefreq><priority>${priority}</priority></url>`);
  };

  add("", "1.0", "daily");
  add("browse/", "0.8", "daily");
  add("contribute/", "0.7", "weekly");
  add("contributors/", "0.7", "weekly");

  for (const d of data.departments) {
    add(`dept/${d.slug}/`, "0.9", "weekly");
  }
  for (const p of data.papers) {
    add(`paper/${p.id}/`, "0.7", "monthly", p.dt);
  }

  const xml =
    `<?xml version="1.0" encoding="UTF-8"?>\n` +
    `<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n` +
    urls.join("\n") +
    `\n</urlset>\n`;

  return new Response(xml, {
    headers: { "Content-Type": "application/xml; charset=utf-8" },
  });
};
