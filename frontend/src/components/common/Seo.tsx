import { Helmet } from "react-helmet-async";
import { BRAND_TAGLINE, SITE_URL, VPN_BRAND } from "@/config/brand";

interface SeoProps {
  title?: string;
  description: string;
  path: string;
  noindex?: boolean;
}

export function Seo({ title, description, path, noindex = false }: SeoProps) {
  const fullTitle = title ? `${title} — ${VPN_BRAND}` : `${VPN_BRAND} — Ваша сеть. Ваши правила.`;
  const url = `${SITE_URL}${path}`;
  return (
    <Helmet>
      <html lang="ru" />
      <title>{fullTitle}</title>
      <meta name="description" content={description} />
      <link rel="canonical" href={url} />
      <meta name="robots" content={noindex ? "noindex, nofollow" : "index, follow"} />
      <meta property="og:type" content="website" />
      <meta property="og:site_name" content={VPN_BRAND} />
      <meta property="og:locale" content="ru_RU" />
      <meta property="og:title" content={fullTitle} />
      <meta property="og:description" content={description} />
      <meta property="og:url" content={url} />
      <meta property="og:image" content={`${SITE_URL}/og-image.png`} />
      <meta property="og:image:width" content="1200" />
      <meta property="og:image:height" content="630" />
      <meta property="og:image:alt" content={`${VPN_BRAND} — ${BRAND_TAGLINE}`} />
      <meta name="twitter:card" content="summary_large_image" />
      <meta name="twitter:image" content={`${SITE_URL}/og-image.png`} />
      <meta name="twitter:title" content={fullTitle} />
      <meta name="twitter:description" content={description} />
    </Helmet>
  );
}
