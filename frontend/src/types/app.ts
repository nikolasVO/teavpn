export type Platform = "ios" | "android" | "windows" | "macos";

export type Compatibility = "supported" | "unconfirmed";

export type ImportMethod = "deeplink" | "manual";

export interface PlatformInfo {
  id: Platform;
  label: string;
  hint: string;
  store: string;
}

export interface InstructionStep {
  title: string;
  text: string;
}

export interface ClientApp {
  id: string;
  name: string;
  short: string;
  description: string;
  importMethod: ImportMethod;
  buildDeepLink?: (subscriptionUrl: string, name: string) => string;
  platforms: Partial<Record<Platform, Compatibility>>;
}
