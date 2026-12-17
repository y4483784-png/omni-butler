// Atomic settings.json follows Hermes apps/desktop/electron/minimize-to-tray.ts @ 786b952eb72e0e94f1c398cc790cfb69393fd15b (MIT). See desktop/THIRD_PARTY_NOTICES.md.

const fs = require("fs");
const path = require("path");

const DEFAULTS = {
  openAtLogin: false,
  notifications: true,
  trayHintShown: false,
};

function normalize(parsed) {
  const source = parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  const next = {
    openAtLogin: source.openAtLogin === true,
    notifications: source.notifications !== false,
    trayHintShown: source.trayHintShown === true,
  };
  if (typeof source.updateFeedUrl === "string" && source.updateFeedUrl.trim()) {
    next.updateFeedUrl = source.updateFeedUrl.trim();
  }
  return next;
}

function createSettingsStore(file, io = fs) {
  function read() {
    let raw;
    try {
      raw = io.readFileSync(file, "utf8");
    } catch (error) {
      if (error && error.code === "ENOENT") return { ...DEFAULTS };
      throw error;
    }
    try {
      return normalize(JSON.parse(raw));
    } catch {
      return { ...DEFAULTS };
    }
  }

  function write(patch) {
    const next = normalize({ ...read(), ...patch });
    const directory = path.dirname(file);
    io.mkdirSync(directory, { recursive: true });
    const tmp = `${file}.tmp`;
    io.writeFileSync(tmp, `${JSON.stringify(next, null, 2)}\n`);
    io.renameSync(tmp, file);
    const stored = read();
    if (
      stored.openAtLogin !== next.openAtLogin ||
      stored.notifications !== next.notifications ||
      stored.trayHintShown !== next.trayHintShown
    ) {
      throw new Error("settings readback failed");
    }
    return stored;
  }

  return { read, write };
}

const UPDATE_STATES = new Set(["unknown", "idle", "available", "ready"]);

function publicDesktopSettings({ stored, secrets, version, update }) {
  const secret = secrets && typeof secrets === "object" ? secrets : {};
  const saved = stored && typeof stored === "object" ? stored : {};
  const live = update && typeof update === "object" ? update : {};
  return {
    openAtLogin: saved.openAtLogin === true,
    notifications: saved.notifications !== false,
    llmBaseUrl: typeof secret.LLM_BASE_URL === "string" ? secret.LLM_BASE_URL : "",
    apiKeySet: typeof secret.LLM_API_KEY === "string" && secret.LLM_API_KEY.length > 0,
    version: typeof version === "string" ? version : "",
    updateState: UPDATE_STATES.has(live.updateState) ? live.updateState : "unknown",
    updateCheckedAt: typeof live.updateCheckedAt === "string" ? live.updateCheckedAt : null,
    updateMessage: typeof live.updateMessage === "string" ? live.updateMessage : "",
  };
}

module.exports = {
  createSettingsStore,
  publicDesktopSettings,
};
