export type BridgeConfig = {
  enabled: boolean;
  serverUrl: string;
  sharedFolders: string[];
  allowFileWrite: boolean;
  clipboardEnabled: boolean;
  screenshotEnabled: boolean;
  allowedApps: string[];
};

export type BridgeStatusSnapshot = {
  connected: boolean;
  connectionId: string | null;
  lastError: string | null;
  config: BridgeConfig;
};

export type ElectronBridgeApi = {
  getStatus: () => Promise<BridgeStatusSnapshot>;
  updateConfig: (patch: Partial<BridgeConfig>) => Promise<BridgeStatusSnapshot>;
  addSharedFolder: () => Promise<BridgeStatusSnapshot>;
  connect: (payload: { token: string }) => Promise<BridgeStatusSnapshot>;
  disconnect: () => Promise<BridgeStatusSnapshot>;
  onStatusChange: (cb: (status: BridgeStatusSnapshot) => void) => () => void;
};

export function getElectronBridge(): ElectronBridgeApi | null {
  if (typeof window === "undefined") return null;
  const candidate = (window as unknown as { electron?: { bridge?: ElectronBridgeApi } }).electron
    ?.bridge;
  return candidate ?? null;
}
