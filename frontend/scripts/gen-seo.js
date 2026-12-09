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
// Publish the same offer as plain HTML so it can be saved, printed, and read
// without the application runtime. The JSON is also consumed by LegalPage.
const offer = require(path.join(root, "src/content/offer.json"));
const paragraph = text => `<p>${escapeHtml(text)}</p>`;
const offerSections = offer.sections.map(section => {
  const table = section.table;
  return `<section${section.id ? ` id="${escapeHtml(section.id)}"` : ""}><h2>${escapeHtml(section.title)}</h2>${section.paragraphs.map(paragraph).join("")}${table ? `<div class="table-scroll" role="region" aria-label="${escapeHtml(table.caption)}" tabindex="0"><table><caption>${escapeHtml(table.caption)}</caption><thead><tr>${table.columns.map(column => `<th scope="col">${escapeHtml(column)}</th>`).join("")}</tr></thead><tbody>${table.rows.map(row => `<tr>${row.map((cell, i) => i === 0 ? `<th scope="row">${escapeHtml(cell)}</th>` : `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : ""}</section>`;
}).join("\n");
const offerRequisites = [company.legalName, `БИН: ${company.bin}. Республика Казахстан.`, company.address,
  `Email: ${company.email}. Телефон: ${company.phone}.`, `Банк: ${company.bank}. БИК / SWIFT: ${company.swift}.`,
  ...company.accounts.map(account => `ИИК / IBAN (${account.currency}): ${account.iban}.`),
  "Поддержка: https://t.me/vpn_tea_support_bot"].map(paragraph).join("");
fs.writeFileSync(path.join(root, "public/offer.html"), `<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${escapeHtml(offer.title)} — VPN TEA</title><meta name="description" content="${escapeHtml(offer.description)}"><link rel="canonical" href="${site}/legal/terms">
<style>body{font:1rem/1.75 system-ui,sans-serif;color:#14211a;background:#fff;margin:0 auto;padding:32px 20px;max-width:960px;overflow-wrap:anywhere}h1{font-size:2rem;line-height:1.2}h2{font-size:1.25rem;margin-top:40px}a{color:#146537}nav{display:flex;flex-wrap:wrap;gap:12px 24px}nav a{display:inline-flex;align-items:center;min-height:44px}section{scroll-margin-top:24px}.table-scroll{overflow-x:auto;max-width:100%}table{border-collapse:collapse;width:100%;font-size:1rem}caption{text-align:left;font-weight:600;padding:12px 0}th,td{text-align:left;vertical-align:top;padding:12px;border:1px solid #b5bdb8;min-width:92px}@media print{body{max-width:none;padding:0;font-size:10pt}nav{display:none}a{color:inherit}h2{break-after:avoid}tr{break-inside:avoid}.table-scroll{overflow:visible}th,td{min-width:0;padding:6px}table{font-size:9pt}}</style></head>
<body><nav aria-label="Навигация"><a href="/legal/terms">Оферта на сайте</a><a href="#referrals">Реферальная программа</a><a href="/legal/company">Реквизиты и контакты</a></nav><main><h1>${escapeHtml(offer.title)}</h1><p>VPN TEA · Редакция от ${escapeHtml(offer.edition)}</p>${offerSections}<section><h2>Реквизиты исполнителя</h2>${offerRequisites}</section></main></body></html>\n`);
console.log(`[gen-seo] sitemap.xml + robots.txt → ${site}`);
