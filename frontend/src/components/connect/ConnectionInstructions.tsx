import { buildSteps } from "@/config/apps";
import type { ClientApp, PlatformInfo } from "@/types";
import { SubscriptionLinkPanel } from "./SubscriptionLinkPanel";

interface ConnectionInstructionsProps {
  app: ClientApp;
  platform: PlatformInfo;
}

export function ConnectionInstructions({ app, platform }: ConnectionInstructionsProps) {
  const steps = buildSteps(app, platform);
  return (
    <div data-testid="connection-instructions" className="grid min-w-0 grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_400px] lg:gap-10">
      <ol className="space-y-4">
        {steps.map((s, i) => (
          <li key={s.title} data-testid={`instruction-step-${i + 1}`} className="glass card-hover flex gap-4 rounded-3xl p-5 sm:gap-5 sm:p-6">
            <span className="grid size-10 shrink-0 place-items-center rounded-2xl bg-primary/10 font-display text-sm font-bold text-primary">{i + 1}</span>
            <div className="min-w-0">
              <h3 className="text-sm font-semibold sm:text-base">{s.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{s.text}</p>
            </div>
          </li>
        ))}
      </ol>
      <div className="lg:sticky lg:top-28 lg:self-start">
        <SubscriptionLinkPanel app={app} />
      </div>
    </div>
  );
}
