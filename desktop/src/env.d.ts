/// <reference types="vite/client" />
interface TeaDesktopBridge {
  getInfo(): Promise<{version: string; platform: 'darwin' | 'win32' | 'linux'; arch: 'x64' | 'arm64'; isPackaged: boolean}>;
  openExternal(key: 'website' | 'support' | 'privacy' | 'terms'): Promise<{ok: boolean; message?: string}>;
}
interface Window { teaDesktop?: TeaDesktopBridge }
