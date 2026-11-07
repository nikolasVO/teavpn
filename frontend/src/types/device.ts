import type { Platform } from "./app";

export type DeviceType = "phone" | "computer" | "tablet";

export interface Device {
  id: string;
  name: string;
  type: DeviceType;
  platform: Platform | "web";
  appName?: string;
  addedAt: string;
  lastActiveAt: string;
  current?: boolean;
  canRevoke?: boolean;
}

export interface DeviceInput {
  name: string;
  type: DeviceType;
  platform: Platform;
}

export interface DeviceUsage {
  used: number;
  limit: number;
}
