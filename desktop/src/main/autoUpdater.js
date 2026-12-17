// Adapted from OpenMausBot electron/updater.mjs @ 0674580efe916bd6853dcaa52ec452f4b052f10b (Apache-2.0)
// and Goose ui/desktop/src/utils/autoUpdater.ts @ dd17bf2021f3fb3b326c471593c352e1b0d62bbd (Apache-2.0).
// Unsigned NSIS omits publisherName. ZIP and unpackaged builds stay off the installer feed.
// See desktop/THIRD_PARTY_NOTICES.md.

const fs = require("fs");
const path = require("path");

const GITHUB_FEED = {
  provider: "github",
  owner: "y4483784-png",
  repo: "omni-butler",
};
const FIRST_CHECK_MIN_MS = 15_000;
const FIRST_CHECK_MAX_MS = 30_000;
const CHECK_EVERY_MS = 4 * 60 * 60 * 1000;
const RESUME_CHECK_DELAY_MS = 10_000;
const DOWNLOAD_WAKE_LOCK_MAX_MS = 60 * 60 * 1000;
const UPDATE_STATES = new Set(["unknown", "idle", "available", "ready"]);

function installerChannelPresent({ execPath, existsSync = fs.existsSync } = {}) {
  if (typeof execPath !== "string" || !execPath) return false;
  return existsSync(path.join(path.dirname(execPath), ".installer-channel")) === true;
}

function canDownloadUpdates({ packaged, execPath, existsSync } = {}) {
  return packaged === true && installerChannelPresent({ execPath, existsSync });
}

function resolveFeed({ env, settings } = {}) {
  const fromEnv = env && typeof env.OMNI_UPDATE_FEED_URL === "string" ? env.OMNI_UPDATE_FEED_URL.trim() : "";
  if (fromEnv) return { provider: "generic", url: fromEnv };
  const fromSettings = settings && typeof settings.updateFeedUrl === "string" ? settings.updateFeedUrl.trim() : "";
  if (fromSettings) return { provider: "generic", url: fromSettings };
  return { ...GITHUB_FEED };
}

function firstCheckDelayMs(random = Math.random) {
  const span = FIRST_CHECK_MAX_MS - FIRST_CHECK_MIN_MS;
  const pick = typeof random === "function" ? Number(random()) : 0.5;
  const unit = Number.isFinite(pick) ? Math.min(1, Math.max(0, pick)) : 0.5;
  return FIRST_CHECK_MIN_MS + Math.round(span * unit);
}

function publicUpdateStatus(state) {
  const source = state && typeof state === "object" ? state : {};
  const updateState = UPDATE_STATES.has(source.updateState) ? source.updateState : "unknown";
  return {
    updateState,
    updateMessage: typeof source.updateMessage === "string" ? source.updateMessage : "",
    updateCheckedAt: typeof source.updateCheckedAt === "string" ? source.updateCheckedAt : null,
    version: typeof source.version === "string" ? source.version : "",
    sha512ok: source.sha512ok === true,
  };
}

function createDesktopUpdater(deps = {}) {
  const now = deps.now || Date.now;
  const schedule = deps.schedule || ((fn, ms) => {
    const timer = setTimeout(fn, ms);
    timer.unref?.();
    return () => clearTimeout(timer);
  });
  const log = deps.log || (() => {});
  let autoUpdater = deps.autoUpdater || null;
  let powerMonitor = deps.powerMonitor || null;
  let powerSaveBlocker = deps.powerSaveBlocker || null;
  let started = false;
  let downloading = false;
  let sha512ok = false;
  let readyVersion = "";
  let silentBlocked = deps.silentBlocked === true;
  let blockerId = null;
  let blockerDeadline = null;
  let cancelFirst = null;
  let cancelInterval = null;
  let cancelResume = null;
  let cancelBlocker = null;
  let state = publicUpdateStatus({
    updateState: "unknown",
    updateMessage: "",
    updateCheckedAt: null,
  });

  function emit() {
    if (typeof deps.onStatus === "function") deps.onStatus(status());
  }

  function setState(patch) {
    state = publicUpdateStatus({ ...state, ...patch });
    emit();
  }

  function allowed() {
    return canDownloadUpdates({
      packaged: deps.packaged === true,
      execPath: deps.execPath,
      existsSync: deps.existsSync,
    });
  }

  function loadElectron() {
    if (powerMonitor && powerSaveBlocker && autoUpdater) return;
    if (deps.skipElectron === true) return;
    const electron = require("electron");
    powerMonitor = powerMonitor || electron.powerMonitor;
    powerSaveBlocker = powerSaveBlocker || electron.powerSaveBlocker;
    if (!autoUpdater) autoUpdater = require("electron-updater").autoUpdater;
  }

  function onBattery() {
    try {
      return Boolean(powerMonitor && typeof powerMonitor.isOnBatteryPower === "function" && powerMonitor.isOnBatteryPower() === true);
    } catch {
      return false;
    }
  }

  function releaseSuspension() {
    if (cancelBlocker) cancelBlocker();
    cancelBlocker = null;
    if (blockerId == null || !powerSaveBlocker) {
      blockerId = null;
      return;
    }
    const id = blockerId;
    blockerId = null;
    try {
      powerSaveBlocker.stop(id);
    } catch {
      // The blocker can already be gone after sleep.
    }
  }

  function holdDownloadSuspension(active) {
    if (!active) blockerDeadline = null;
    else if (blockerDeadline == null) blockerDeadline = now() + DOWNLOAD_WAKE_LOCK_MAX_MS;
    const left = blockerDeadline == null ? 0 : blockerDeadline - now();
    const want = active && left > 0 && !onBattery() && powerSaveBlocker;
    if (!want) {
      releaseSuspension();
      return;
    }
    if (blockerId != null) return;
    try {
      const id = powerSaveBlocker.start("prevent-app-suspension");
      if (typeof id === "number") blockerId = id;
    } catch {
      blockerId = null;
    }
    if (blockerId == null) return;
    cancelBlocker = schedule(() => {
      cancelBlocker = null;
      releaseSuspension();
    }, left);
  }

  function applyFeed() {
    if (!autoUpdater || typeof autoUpdater.setFeedURL !== "function") return;
    const feed = resolveFeed({
      env: deps.env || process.env,
      settings: typeof deps.readSettings === "function" ? deps.readSettings() : {},
    });
    autoUpdater.setFeedURL(feed);
  }

  function bindEvents() {
    if (!autoUpdater || typeof autoUpdater.on !== "function") return;
    autoUpdater.on("checking-for-update", () => {
      if (state.updateState === "ready") return;
      setState({ updateMessage: "正在检查更新" });
    });
    autoUpdater.on("update-available", (info) => {
      const nextVersion = info && typeof info.version === "string" ? info.version : "";
      if (state.updateState === "ready" && sha512ok === true && nextVersion && nextVersion === readyVersion) {
        return;
      }
      downloading = true;
      sha512ok = false;
      readyVersion = nextVersion;
      holdDownloadSuspension(true);
      setState({
        updateState: "available",
        updateMessage: readyVersion ? `正在下载 ${readyVersion}` : "正在下载更新",
        version: readyVersion,
        sha512ok: false,
      });
    });
    autoUpdater.on("update-not-available", () => {
      downloading = false;
      sha512ok = false;
      readyVersion = "";
      holdDownloadSuspension(false);
      setState({
        updateState: "idle",
        updateMessage: "已是最新版本",
        updateCheckedAt: new Date(now()).toISOString(),
        version: "",
        sha512ok: false,
      });
    });
    autoUpdater.on("download-progress", () => {
      downloading = true;
      holdDownloadSuspension(true);
    });
    autoUpdater.on("update-downloaded", (info) => {
      downloading = false;
      sha512ok = true;
      readyVersion = info && typeof info.version === "string" ? info.version : readyVersion;
      holdDownloadSuspension(false);
      setState({
        updateState: "ready",
        updateMessage: readyVersion ? `更新 ${readyVersion} 已就绪` : "更新已就绪",
        updateCheckedAt: new Date(now()).toISOString(),
        version: readyVersion,
        sha512ok: true,
      });
      if (typeof deps.onReady === "function") deps.onReady(ready());
    });
    autoUpdater.on("error", (error) => {
      downloading = false;
      holdDownloadSuspension(false);
      if (state.updateState !== "ready") {
        sha512ok = false;
        setState({
          updateState: state.updateState === "unknown" ? "idle" : state.updateState,
          updateMessage: error && error.message ? String(error.message) : "无法检查更新",
          updateCheckedAt: new Date(now()).toISOString(),
          sha512ok: false,
        });
      }
      log(error && error.message ? error.message : "updater error");
    });
  }

  async function check({ manual } = {}) {
    if (!allowed()) {
      const message = deps.packaged === true
        ? "当前安装方式不能下载安装包更新"
        : "当前运行方式不能安装更新";
      setState({
        updateState: "idle",
        updateMessage: message,
        updateCheckedAt: new Date(now()).toISOString(),
        sha512ok: false,
      });
      return status();
    }
    loadElectron();
    if (!autoUpdater || typeof autoUpdater.checkForUpdates !== "function") {
      setState({
        updateState: "idle",
        updateMessage: "无法检查更新",
        updateCheckedAt: new Date(now()).toISOString(),
      });
      return status();
    }
    applyFeed();
    try {
      await autoUpdater.checkForUpdates();
      setState({ updateCheckedAt: new Date(now()).toISOString() });
    } catch (error) {
      setState({
        updateState: state.updateState === "ready" ? "ready" : "idle",
        updateMessage: manual ? "无法检查更新" : (error && error.message ? String(error.message) : "无法检查更新"),
        updateCheckedAt: new Date(now()).toISOString(),
      });
    }
    return status();
  }

  function start() {
    if (started) return status();
    started = true;
    if (!allowed()) {
      setState({
        updateState: "idle",
        updateMessage: deps.packaged === true
          ? "当前安装方式不能下载安装包更新"
          : "当前运行方式不能安装更新",
      });
      return status();
    }
    loadElectron();
    if (autoUpdater) {
      autoUpdater.autoDownload = true;
      autoUpdater.autoInstallOnAppQuit = false;
      applyFeed();
      bindEvents();
    }
    const delay = typeof deps.firstCheckDelayMs === "number" ? deps.firstCheckDelayMs : firstCheckDelayMs(deps.random);
    cancelFirst = schedule(() => {
      cancelFirst = null;
      check().catch(() => {});
    }, delay);
    cancelInterval = schedule(function tick() {
      check().catch(() => {});
      cancelInterval = schedule(tick, CHECK_EVERY_MS);
    }, CHECK_EVERY_MS);
    if (powerMonitor && typeof powerMonitor.on === "function") {
      powerMonitor.on("resume", () => {
        if (cancelResume) cancelResume();
        cancelResume = schedule(() => {
          cancelResume = null;
          check().catch(() => {});
        }, RESUME_CHECK_DELAY_MS);
      });
      for (const event of ["on-ac", "on-battery"]) {
        powerMonitor.on(event, () => holdDownloadSuspension(downloading));
      }
    }
    return status();
  }

  function stop() {
    if (cancelFirst) cancelFirst();
    if (cancelInterval) cancelInterval();
    if (cancelResume) cancelResume();
    cancelFirst = null;
    cancelInterval = null;
    cancelResume = null;
    holdDownloadSuspension(false);
    started = false;
  }

  function status() {
    return { ...state };
  }

  function ready() {
    if (state.updateState !== "ready" || sha512ok !== true || !readyVersion) return null;
    return { version: readyVersion, sha512ok: true };
  }

  function quitAndInstall(silent, forceRunAfter) {
    if (!allowed()) return false;
    loadElectron();
    if (!autoUpdater || typeof autoUpdater.quitAndInstall !== "function") return false;
    const useSilent = silent !== false && silentBlocked !== true;
    autoUpdater.quitAndInstall(useSilent, forceRunAfter !== false);
    return true;
  }

  function markSilentBlocked(reason) {
    silentBlocked = true;
    setState({
      updateMessage: typeof reason === "string" && reason ? reason : "静默安装被系统策略拦截，改用交互安装",
    });
    log(reason || "silent install blocked");
  }

  return {
    start,
    stop,
    check,
    status,
    ready,
    quitAndInstall,
    markSilentBlocked,
    allowed,
    downloading: () => downloading,
  };
}

module.exports = {
  GITHUB_FEED,
  FIRST_CHECK_MIN_MS,
  FIRST_CHECK_MAX_MS,
  CHECK_EVERY_MS,
  RESUME_CHECK_DELAY_MS,
  DOWNLOAD_WAKE_LOCK_MAX_MS,
  installerChannelPresent,
  canDownloadUpdates,
  resolveFeed,
  firstCheckDelayMs,
  publicUpdateStatus,
  createDesktopUpdater,
};
