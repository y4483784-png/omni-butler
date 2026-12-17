export type LocalDeviceState = "active" | "revoked" | "not_enrolled";

export type LocalDeviceStatus = {
  state: LocalDeviceState;
  label: string | null;
};

export type DesktopUpdateState = "unknown" | "idle" | "available" | "ready";

export type DesktopSettings = {
  openAtLogin: boolean;
  notifications: boolean;
  llmBaseUrl: string;
  apiKeySet: boolean;
  version: string;
  updateState: DesktopUpdateState;
  updateCheckedAt: string | null;
  updateMessage: string;
};

export type DesktopLlmInput = {
  baseUrl: string;
  apiKey: string;
};

type OmniDesktopBridge = {
  recreateLocalDevice?: () => Promise<unknown>;
  getSettings?: () => Promise<unknown>;
  setLoginItem?: (openAtLogin: boolean) => Promise<unknown>;
  setNotifications?: (enabled: boolean) => Promise<unknown>;
  setLlm?: (input: DesktopLlmInput) => Promise<unknown>;
  checkUpdate?: () => Promise<unknown>;
  restartAndUpdate?: () => Promise<unknown>;
  openLogs?: () => Promise<unknown>;
  reportSessionEvent?: (event: {
    sessionId?: number;
    seq?: number;
    kind?: string;
    body?: string;
  }) => Promise<unknown>;
  onFocusSession?: (callback: (sessionId: number) => void) => () => void;
};

declare global {
  interface Window {
    omniDesktop?: OmniDesktopBridge | null;
  }
}

export const DESKTOP_RECREATE_CHANNEL = "desktop-recreate";

export const DEFAULT_DESKTOP_SETTINGS: DesktopSettings = {
  openAtLogin: false,
  notifications: true,
  llmBaseUrl: "",
  apiKeySet: false,
  version: "",
  updateState: "unknown",
  updateCheckedAt: null,
  updateMessage: "",
};

const LOCAL_STATES: readonly LocalDeviceState[] = ["active", "revoked", "not_enrolled"];
const UPDATE_STATES: readonly DesktopUpdateState[] = ["unknown", "idle", "available", "ready"];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isLocalState(value: unknown): value is LocalDeviceState {
  return typeof value === "string" && LOCAL_STATES.includes(value as LocalDeviceState);
}

function isUpdateState(value: unknown): value is DesktopUpdateState {
  return typeof value === "string" && UPDATE_STATES.includes(value as DesktopUpdateState);
}

export function parseLocalDeviceStatus(payload: unknown): LocalDeviceStatus {
  const record = isRecord(payload) ? payload : {};
  return {
    state: isLocalState(record.state) ? record.state : "not_enrolled",
    label: typeof record.label === "string" ? record.label : null,
  };
}

export function parseDesktopSettings(
  payload: unknown,
  base: DesktopSettings = DEFAULT_DESKTOP_SETTINGS,
): DesktopSettings {
  const record = isRecord(payload) ? payload : null;
  if (!record) return { ...base };
  return {
    openAtLogin: typeof record.openAtLogin === "boolean" ? record.openAtLogin : base.openAtLogin,
    notifications: typeof record.notifications === "boolean" ? record.notifications : base.notifications,
    llmBaseUrl: typeof record.llmBaseUrl === "string" ? record.llmBaseUrl : base.llmBaseUrl,
    apiKeySet: typeof record.apiKeySet === "boolean" ? record.apiKeySet : base.apiKeySet,
    version: typeof record.version === "string" ? record.version : base.version,
    updateState: isUpdateState(record.updateState) ? record.updateState : base.updateState,
    updateCheckedAt:
      record.updateCheckedAt === null
        ? null
        : typeof record.updateCheckedAt === "string"
          ? record.updateCheckedAt
          : base.updateCheckedAt,
    updateMessage: typeof record.updateMessage === "string" ? record.updateMessage : base.updateMessage,
  };
}

export function isDesktopShell(): boolean {
  const host = globalThis.window;
  if (host == null || typeof host !== "object") return false;
  const bridge = host.omniDesktop;
  return bridge != null && typeof bridge === "object";
}

function desktopBridge(): OmniDesktopBridge | null {
  if (!isDesktopShell()) return null;
  return globalThis.window.omniDesktop ?? null;
}

async function invoke(
  call: (desktop: OmniDesktopBridge) => Promise<unknown> | undefined,
  unavailable: string,
): Promise<unknown> {
  const desktop = desktopBridge();
  if (!desktop) throw new Error(unavailable);
  const pending = call(desktop);
  if (!pending) throw new Error(unavailable);
  return pending;
}

export function recreateLocalDevice(): Promise<unknown> {
  return invoke((desktop) => desktop.recreateLocalDevice?.(), "无法重新建立本机设备");
}

export function getSettings(): Promise<unknown> {
  return invoke((desktop) => desktop.getSettings?.(), "无法读取桌面设置");
}

export function setLoginItem(openAtLogin: boolean): Promise<unknown> {
  return invoke((desktop) => desktop.setLoginItem?.(openAtLogin), "无法设置开机启动");
}

export function setNotifications(enabled: boolean): Promise<unknown> {
  return invoke((desktop) => desktop.setNotifications?.(enabled), "无法设置系统通知");
}

export function setLlm(input: DesktopLlmInput): Promise<unknown> {
  return invoke((desktop) => desktop.setLlm?.(input), "无法保存模型连接");
}

export function checkUpdate(): Promise<unknown> {
  return invoke((desktop) => desktop.checkUpdate?.(), "无法检查更新");
}

export function restartAndUpdate(): Promise<unknown> {
  return invoke((desktop) => desktop.restartAndUpdate?.(), "无法重启并更新");
}

export function openLogs(): Promise<unknown> {
  return invoke((desktop) => desktop.openLogs?.(), "无法打开日志目录");
}
