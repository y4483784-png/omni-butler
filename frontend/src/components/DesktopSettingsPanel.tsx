import { FormEvent, useEffect, useState } from "react";
import { getLocalDeviceStatus } from "../api/client";
import {
  DEFAULT_DESKTOP_SETTINGS,
  checkUpdate,
  getSettings,
  openLogs,
  parseDesktopSettings,
  restartAndUpdate,
  setLlm,
  setLoginItem,
  setNotifications,
  type DesktopSettings,
  type LocalDeviceStatus,
} from "../desktop/bridge";
import { useAdminDialog } from "./useAdminDialog";

type Props = {
  onClose: () => void;
  onOpenDevices: () => void;
};

function mergeFlag(
  current: DesktopSettings,
  payload: unknown,
  key: "openAtLogin" | "notifications",
  value: boolean,
): DesktopSettings {
  const next = parseDesktopSettings(payload, current);
  if (typeof payload === "object" && payload !== null && typeof (payload as Record<string, unknown>)[key] === "boolean") {
    return next;
  }
  return { ...next, [key]: value };
}

const SETTINGS_KEYS = [
  "openAtLogin",
  "notifications",
  "llmBaseUrl",
  "apiKeySet",
  "version",
  "updateState",
  "updateMessage",
  "updateCheckedAt",
] as const;

function carriesSettings(payload: unknown): payload is Record<string, unknown> {
  if (typeof payload !== "object" || payload === null || Array.isArray(payload)) return false;
  return SETTINGS_KEYS.some((key) => key in payload);
}

function deviceStatusText(status: LocalDeviceStatus | null): string {
  if (!status) return "";
  if (status.state === "active") {
    return status.label ? `${status.label} 本机工具已就绪` : "本机工具已就绪";
  }
  if (status.state === "revoked") return "本机设备已撤销，本地工具已停用";
  return "本机设备尚未建立";
}

export function DesktopSettingsPanel({ onClose, onOpenDevices }: Props) {
  const dialog = useAdminDialog(onClose);
  const [settings, setSettings] = useState<DesktopSettings>(DEFAULT_DESKTOP_SETTINGS);
  const [apiKey, setApiKey] = useState("");
  const [device, setDevice] = useState<LocalDeviceStatus | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getSettings()
      .then((payload) => {
        if (!cancelled) setSettings(parseDesktopSettings(payload));
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "无法读取桌面设置");
      });
    getLocalDeviceStatus()
      .then((status) => {
        if (!cancelled) setDevice(status);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "加载本机设备状态失败");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function onLogin(openAtLogin: boolean) {
    setError("");
    try {
      const payload = await setLoginItem(openAtLogin);
      setSettings((current) => mergeFlag(current, payload, "openAtLogin", openAtLogin));
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法设置开机启动");
    }
  }

  async function onNotifications(enabled: boolean) {
    setError("");
    try {
      const payload = await setNotifications(enabled);
      setSettings((current) => mergeFlag(current, payload, "notifications", enabled));
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法设置系统通知");
    }
  }

  async function readSettings(payload: unknown, current: DesktopSettings): Promise<DesktopSettings> {
    const source = carriesSettings(payload) ? payload : await getSettings();
    return parseDesktopSettings(source, current);
  }

  async function onSaveLlm(event: FormEvent) {
    event.preventDefault();
    setError("");
    setNotice("");
    setBusy(true);
    const sentKey = apiKey.length > 0;
    try {
      const payload = await setLlm({ baseUrl: settings.llmBaseUrl, apiKey });
      const next = await readSettings(payload, settings);
      setSettings(next);
      setApiKey("");
      if (!sentKey || next.apiKeySet) setNotice("已保存");
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法保存模型连接");
    } finally {
      setBusy(false);
    }
  }

  async function onCheckUpdate() {
    setError("");
    try {
      const payload = await checkUpdate();
      setSettings(await readSettings(payload, settings));
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法检查更新");
    }
  }

  async function onRestart() {
    setError("");
    try {
      await restartAndUpdate();
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法重启并更新");
    }
  }

  async function onOpenLogs() {
    setError("");
    try {
      await openLogs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法打开日志目录");
    }
  }

  return (
    <dialog className="admin-card" ref={dialog.ref} onClick={dialog.onClick} onCancel={dialog.onCancel}>
      <h2>桌面设置</h2>
      {error ? <p className="auth-error">{error}</p> : null}
      {notice ? <p className="admin-ok">{notice}</p> : null}
      <div className="desktop-settings">
        <label className="desktop-switch">
          <span>开机自动启动</span>
          <input
            type="checkbox"
            role="switch"
            checked={settings.openAtLogin}
            onChange={(event) => void onLogin(event.target.checked)}
          />
        </label>
        <label className="desktop-switch">
          <span>系统通知</span>
          <input
            type="checkbox"
            role="switch"
            checked={settings.notifications}
            onChange={(event) => void onNotifications(event.target.checked)}
          />
        </label>
        <form className="desktop-settings" onSubmit={(event) => void onSaveLlm(event)}>
          <label className="auth-label">
            LLM Base URL
            <input
              className="auth-input"
              value={settings.llmBaseUrl}
              onChange={(event) => setSettings((current) => ({ ...current, llmBaseUrl: event.target.value }))}
              autoComplete="off"
            />
          </label>
          <label className="auth-label">
            API Key
            <input
              className="auth-input"
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              autoComplete="new-password"
            />
          </label>
          <div className="admin-actions">
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? "保存中…" : "保存"}
            </button>
          </div>
        </form>
        <div className="desktop-settings-status">
          <p>当前版本 {settings.version}</p>
          <p>{settings.updateMessage || "尚未检查更新"}</p>
          <div className="admin-actions">
            <button type="button" className="ghost-btn" onClick={() => void onCheckUpdate()}>
              检查更新
            </button>
            <button type="button" className="btn-primary" onClick={() => void onRestart()}>
              立即重启并更新
            </button>
          </div>
        </div>
        <div className="desktop-settings-status">
          <p>本机设备状态 {deviceStatusText(device)}</p>
          <div className="admin-actions">
            <button type="button" className="ghost-btn" onClick={onOpenDevices}>
              打开设备
            </button>
            <button type="button" className="ghost-btn" onClick={() => void onOpenLogs()}>
              打开日志目录
            </button>
          </div>
        </div>
      </div>
      <div className="admin-actions">
        <button type="button" className="admin-cancel" onClick={onClose}>
          关闭
        </button>
      </div>
    </dialog>
  );
}
