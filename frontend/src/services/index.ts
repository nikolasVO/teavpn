import { API_BASE_URL } from "@/config/app";
import { ApiProvider } from "./ApiProvider";
import { MockDataProvider } from "./MockDataProvider";
import { ApiAuthProvider } from "./auth/ApiAuthProvider";
import { MockAuthProvider } from "./auth/MockAuthProvider";
import type { AuthService } from "./auth/AuthService";
import type { VpnService } from "./VpnService";

const mockProvider = new MockDataProvider();
const apiProvider = new ApiProvider(API_BASE_URL);
const mockAuth = new MockAuthProvider(mockProvider);
const apiAuth = new ApiAuthProvider();

export const getVpnService = (demoMode: boolean): VpnService => (demoMode ? mockProvider : apiProvider);
export const getAuthService = (demoMode: boolean): AuthService => (demoMode ? mockAuth : apiAuth);

export type { VpnService } from "./VpnService";
export type { AuthService } from "./auth/AuthService";
export * from "./errors";
