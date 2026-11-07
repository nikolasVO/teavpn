import { Copy, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { CLIENT_APPS, PLATFORMS } from "@/config/apps";
import { copyToClipboard } from "@/lib/clipboard";
import type { SubscriptionLink } from "@/types";

export function AppsList({ link }: { link: SubscriptionLink }) {
  return (
    <ul data-testid="apps-list" className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
      {CLIENT_APPS.filter((a) => a.id !== "other").map((a) => {
        const deepLink = a.buildDeepLink?.(link.url, link.name);
        const platforms = PLATFORMS.filter((p) => a.platforms[p.id] === "supported").map((p) => p.label).join(", ");
        return (
          <li key={a.id} data-testid={`apps-list-${a.id}`} className="flex items-center gap-3 rounded-2xl border border-border/70 bg-muted/30 p-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-primary/25 to-secondary/25 font-display text-[11px] font-bold">{a.short}</span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold">{a.name}</span>
              <span className="block truncate text-[11px] text-muted-foreground">{platforms}</span>
            </span>
            {deepLink ? (
              <Button asChild size="sm" variant="outline" data-testid={`apps-list-${a.id}-open`}>
                <a href={deepLink}><ExternalLink /> Открыть</a>
              </Button>
            ) : (
              <Button size="sm" variant="outline" data-testid={`apps-list-${a.id}-copy`} onClick={() => copyToClipboard(link.url)}>
                <Copy /> Ссылка
              </Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}
