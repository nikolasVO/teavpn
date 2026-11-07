import { canConnect } from "@/lib/subscription";
import type { Subscription } from "@/types";

export const hasActiveVip = (subs: Subscription[]): boolean =>
  subs.some((s) => s.category === "vip" && canConnect(s));
