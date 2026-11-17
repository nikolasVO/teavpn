// Генерирует public/sitemap.xml и public/robots.txt из SITE_URL (REACT_APP_SITE_URL или fallback из site.config.json)
const fs = require("fs");
const path = require("path");

const root = path.join(__dirname, "..");
const cfg = require(path.join(root, "src/config/site.config.json"));
const company = require(path.join(root, "src/config/company.json"));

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
// Seller details are also available in the initial HTML and without JavaScript.
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
const organization = { "@context": "https://schema.org", "@type": "Organization", "@id": `${site}/#seller`,
  name: company.name, legalName: company.legalName, taxID: company.bin,
  url: `${site}/legal/company`, email: company.email, telephone: company.phoneHref, address: company.address };
const schema = `<script id="seller-organization" type="application/ld+json">${JSON.stringify(organization).replace(/</g, "\\u003c")}</script>`;
const fallback = `<noscript id="seller-noscript"><p>Для работы сайта включите JavaScript.</p><section aria-label="Сведения о продавце"><h2>Продавец услуг VPN TEA</h2><p>${escapeHtml(company.legalName)}. БИН ${company.bin}.</p><p>${escapeHtml(company.address)}</p><p><a href="mailto:${company.email}">${company.email}</a> · <a href="tel:${company.phoneHref}">${escapeHtml(company.phone)}</a></p><p>${escapeHtml(company.bank)}. БИК / SWIFT: ${company.swift}.</p>${company.accounts.map(account => `<p>ИИК / IBAN (${account.currency}): ${account.iban}</p>`).join("")}</section></noscript>`;
const indexPath = path.join(root, "public/index.html");
let index = fs.readFileSync(indexPath, "utf8");
index = /<script id="seller-organization"[\s\S]*?<\/script>/.test(index)
  ? index.replace(/<script id="seller-organization"[\s\S]*?<\/script>/, schema)
  : index.replace("</head>", `${schema}\n    </head>`);
index = index.replace(/<noscript(?: id="seller-noscript")?>[\s\S]*?<\/noscript>/, fallback);
fs.writeFileSync(indexPath, index);
console.log(`[gen-seo] sitemap.xml + robots.txt → ${site}`);
