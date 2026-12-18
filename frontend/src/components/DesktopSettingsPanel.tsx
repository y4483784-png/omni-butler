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

type DesktopSection = "general" | "models" | "updates";

type Props = {
  section: DesktopSection;
  onOpenDevices?: () => void;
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

export function DesktopSettingsPanel({ section, onOpenDevices }: Props) {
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
    if (section === "general") {
      getLocalDeviceStatus()
        .then((status) => {
          if (!cancelled) setDevice(status);
        })
        .catch((err) => {
          if (!cancelled) setError(err instanceof Error ? err.message : "加载本机设备状态失败");
        });
    }
    return () => {
      cancelled = true;
    };
  }, [section]);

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
    <div className="desktop-settings">
      {error ? <p className="auth-error">{error}</p> : null}
      {notice ? <p className="admin-ok">{notice}</p> : null}
      {section === "general" ? (
        <>
          <section className="set-section">
            <div className="set-card">
              <label className="set-row desktop-switch">
                <span>开机自动启动</span>
                <input
                  type="checkbox"
                  role="switch"
                  checked={settings.openAtLogin}
                  onChange={(event) => void onLogin(event.target.checked)}
                />
              </label>
              <label className="set-row desktop-switch">
                <span>系统通知</span>
                <input
                  type="checkbox"
                  role="switch"
                  checked={settings.notifications}
                  onChange={(event) => void onNotifications(event.target.checked)}
                />
              </label>
            </div>
          </section>
          <section className="set-section">
            <h3>本机设备</h3>
            <div className="set-card">
              <div className="set-row">
                <div className="set-copy">
                  <span>本机设备状态</span>
                  <span className="set-hint">{deviceStatusText(device)}</span>
                </div>
                <div className="set-control">
                  <button type="button" className="btn-secondary" onClick={onOpenDevices}>
                    打开设备
                  </button>
                  <button type="button" className="btn-secondary" onClick={() => void onOpenLogs()}>
                    打开日志目录
                  </button>
                </div>
              </div>
            </div>
          </section>
        </>
      ) : null}
      {section === "models" ? (
        <form className="desktop-llm-form" onSubmit={(event) => void onSaveLlm(event)}>
          <section className="set-section">
            <div className="set-card set-card-form">
              <label className="auth-label">
                模型地址
                <input
                  className="auth-input"
                  value={settings.llmBaseUrl}
                  onChange={(event) => setSettings((current) => ({ ...current, llmBaseUrl: event.target.value }))}
                  autoComplete="off"
                />
              </label>
              <label className="auth-label">
                密钥
                <input
                  className="auth-input"
                  type="password"
                  value={apiKey}
                  onChange={(event) => setApiKey(event.target.value)}
                  autoComplete="new-password"
                />
              </label>
            </div>
          </section>
          <div className="admin-actions">
            <button type="submit" className="btn-primary" disabled={busy}>
              {busy ? "保存中…" : "保存"}
            </button>
          </div>
        </form>
      ) : null}
      {section === "updates" ? (
        <section className="set-section">
          <div className="set-card">
            <div className="set-row">
              <div className="set-copy">
                <span>当前版本</span>
                <span className="set-hint">{settings.version || "—"}</span>
              </div>
            </div>
            <div className="set-row">
              <div className="set-copy">
                <span>更新</span>
                <span className="set-hint">{settings.updateMessage || "尚未检查更新"}</span>
              </div>
            </div>
          </div>
          <div className="admin-actions">
            <button type="button" className="btn-secondary" onClick={() => void onCheckUpdate()}>
              检查更新
            </button>
            <button type="button" className="btn-primary" onClick={() => void onRestart()}>
              立即重启并更新
            </button>
          </div>
        </section>
      ) : null}
    </div>
  );
}
