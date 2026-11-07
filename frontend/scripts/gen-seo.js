// Генерирует public/sitemap.xml и public/robots.txt из SITE_URL (REACT_APP_SITE_URL или fallback из site.config.json)
const fs = require("fs");
const path = require("path");

const root = path.join(__dirname, "..");
const cfg = require(path.join(root, "src/config/site.config.json"));

function envSiteUrl() {
  if (process.env.REACT_APP_SITE_URL) return process.env.REACT_APP_SITE_URL;
  const envFile = path.join(root, ".env");
  if (!fs.existsSync(envFile)) return "";
  const line = fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("REACT_APP_SITE_URL="));
  return line ? line.slice("REACT_APP_SITE_URL=".length).trim() : "";
}

const site = (envSiteUrl() || cfg.fallbackSiteUrl).replace(/\/+$/, "");
const urls = cfg.sitemap
  .map(([p, freq, prio]) => `  <url><loc>${site}${p}</loc><changefreq>${freq}</changefreq><priority>${prio}</priority></url>`)
  .join("\n");
fs.writeFileSync(path.join(root, "public/sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`);
const robots = ["User-agent: *", "Allow: /", ...cfg.robotsDisallow.map((d) => `Disallow: ${d}`), "", `Sitemap: ${site}/sitemap.xml`, ""].join("\n");
fs.writeFileSync(path.join(root, "public/robots.txt"), robots);
console.log(`[gen-seo] sitemap.xml + robots.txt → ${site}`);
