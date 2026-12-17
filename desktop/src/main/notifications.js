// Adapted from DS-Bot app/src/notifications.mjs @ d8f5996be175df1063b319906458671500792a6c (Apache-2.0)
// and OpenMausBot electron/desktop-notifications.mjs @ ea3099e7ebf6844a8999871d309e2bb8250e8ad7 (Apache-2.0).
// See desktop/THIRD_PARTY_NOTICES.md.

const { execFile } = require("child_process");

const APP_USER_MODEL_ID = "com.omnibutler.desktop";
const SETTINGS_URL = "ms-settings:notifications";
const MAX_LIVE = 50;
const LIVE_TTL_MS = 10 * 60 * 1000;
const WINDOWS_REFUSED = /\(HRESULT: (?:-2143420143|-2143420140)\)/;
const FINISHED = new Set(["completed", "stopped"]);
const TOKEN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function refusedBySystem(platform, error) {
  return platform === "win32" && WINDOWS_REFUSED.test(String(error && error.message ? error.message : error));
}

function readWindowsNotificationsOff(execFileImpl = execFile) {
  return new Promise((resolve) => {
    execFileImpl(
      "reg",
      ["query", "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\PushNotifications", "/v", "ToastEnabled"],
      { timeout: 3000, windowsHide: true },
      (error, stdout) => {
        if (error) {
          resolve(null);
          return;
        }
        const value = /ToastEnabled\s+REG_DWORD\s+0x([0-9a-f]+)/i.exec(String(stdout));
        resolve(value ? Number.parseInt(value[1], 16) === 0 : null);
      },
    );
  });
}

function sessionIdOf(event) {
  const value = event.sessionId != null ? event.sessionId : event.session_id;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isInteger(parsed) ? parsed : null;
}

function classifyNotice(event) {
  if (!event || typeof event !== "object") return null;
  const kind = event.kind;
  const body = typeof event.body === "string" ? event.body.trim() : "";
  const sessionId = sessionIdOf(event);
  if (kind === "confirm" && body) {
    return {
      kind: "confirm",
      title: "有待确认的操作",
      body: "有一张确认卡在等你处理。",
      sessionId,
    };
  }
  if (kind === "notice" && body) {
    return {
      kind: "progress",
      title: "任务进展",
      body: body.slice(0, 180),
      sessionId,
    };
  }
  if (kind === "status" && FINISHED.has(body)) {
    return {
      kind: "finished",
      title: body === "completed" ? "任务已完成" : "任务已结束",
      body: "一个长时间任务已经结束。",
      sessionId,
    };
  }
  if (kind === "message" && TOKEN.test(body)) {
    return {
      kind: "schedule",
      title: "日程提醒",
      body: "有一条日程提醒需要查看。",
      sessionId,
    };
  }
  return null;
}

function createNotifications({
  Notification,
  platform = process.platform,
  isSupported,
  windowsOff = () => null,
  maxLive = MAX_LIVE,
  ttlMs = LIVE_TTL_MS,
  schedule,
  openSettings,
  log = console,
} = {}) {
  const live = new Map();
  let blocked = false;
  let guided = false;
  const supported = () => (typeof isSupported === "function" ? isSupported() : Notification.isSupported?.() !== false);
  const later =
    schedule ||
    ((fn, ms) => {
      const timer = setTimeout(fn, ms);
      timer.unref?.();
      return () => clearTimeout(timer);
    });

  function guide() {
    if (guided || platform !== "win32" || typeof openSettings !== "function") return;
    guided = true;
    try {
      openSettings(SETTINGS_URL);
    } catch (error) {
      log.warn?.(`omni-butler: notification settings could not open: ${error && error.message ? error.message : error}`);
    }
  }

  function forget(notification) {
    const timer = live.get(notification);
    if (timer) timer();
    live.delete(notification);
  }

  function drop(notification) {
    if (!live.has(notification)) return;
    forget(notification);
    try {
      notification.close?.();
    } catch {
      // The banner is already gone.
    }
  }

  function show(notice, hooks = {}) {
    if (hooks.enabled === false) return false;
    if (blocked || windowsOff() === true) {
      guide();
      return false;
    }
    const inTray = hooks.inTray === true;
    const front = typeof hooks.focused === "function" && hooks.focused() === true;
    if (!inTray && front) return false;
    if (!supported()) return false;
    const title = String(notice && notice.title ? notice.title : "").slice(0, 120);
    const body = String(notice && notice.body ? notice.body : "").slice(0, 200);
    if (!title && !body) return false;
    let notification;
    try {
      notification = new Notification({ title, body, silent: false });
    } catch (error) {
      log.warn?.(`omni-butler: notification failed: ${error && error.message ? error.message : error}`);
      return false;
    }
    while (live.size >= maxLive && maxLive > 0) {
      const oldest = live.keys().next().value;
      if (oldest === undefined) break;
      drop(oldest);
    }
    let cancel = () => {};
    if (Number.isFinite(ttlMs) && ttlMs > 0) {
      cancel = later(() => drop(notification), ttlMs);
    }
    live.set(notification, cancel);
    let settled = false;
    notification.on("close", () => forget(notification));
    notification.on("failed", (_event, error) => {
      if (refusedBySystem(platform, error)) {
        blocked = true;
        guide();
      }
      forget(notification);
    });
    notification.on("click", () => {
      if (settled || !live.has(notification)) return;
      settled = true;
      drop(notification);
      try {
        if (typeof hooks.open === "function") hooks.open(notice);
      } catch (error) {
        log.warn?.(`omni-butler: notification open failed: ${error && error.message ? error.message : error}`);
      }
    });
    notification.show();
    return true;
  }

  function clear() {
    for (const notification of [...live.keys()]) drop(notification);
  }

  return {
    show,
    clear,
    status() {
      if (blocked || windowsOff() === true) return "blocked";
      if (!supported()) return "unsupported";
      return "on";
    },
  };
}

module.exports = {
  APP_USER_MODEL_ID,
  SETTINGS_URL,
  MAX_LIVE,
  LIVE_TTL_MS,
  refusedBySystem,
  readWindowsNotificationsOff,
  classifyNotice,
  createNotifications,
};
