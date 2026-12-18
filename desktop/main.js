const { app, BrowserWindow, Notification, clipboard, dialog, ipcMain, powerMonitor, session, shell } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");
const { StringDecoder } = require("string_decoder");
const { WORKER_CONFIRM_ACTIONS } = require("./actions");
const {
  loadIdentity,
  signAction,
  signRecreate,
  updateLlm,
  rotateAdminPassword,
  passwordResetCwd,
  redactText,
  backendEnvironment,
  workerEnvironment,
  secretValues,
} = require("./src/main/desktopIdentity");
const {
  allocateLoopbackPort,
  appendCappedLog,
  createBackendSupervisor,
  healthLooksLikeOmni,
  terminateChild,
} = require("./src/main/backendSupervisor");
const { bundledGitBash, createWorkerSupervisor } = require("./src/main/workerSupervisor");
const {
  handleWillNavigate,
  recoverApiErrorPage,
  windowOpenHandler,
} = require("./src/main/externalNavigation");
const { activateExistingWindow, createSingleInstance } = require("./src/main/singleInstance");
const { createStartWindow, renderStartState, startPage } = require("./src/main/startWindow");
const { createSettingsStore, publicDesktopSettings } = require("./src/main/settingsStore");
const { createDesktopUpdater } = require("./src/main/autoUpdater");
const {
  LOOK_EVERY_MS,
  createQuietInstaller,
  createQuietRecord,
  launchAfter,
  userAway,
  workerIdle,
} = require("./src/main/updateWhenQuiet");
const { setLoginItem } = require("./src/main/loginItem");
const {
  APP_USER_MODEL_ID,
  SETTINGS_URL,
  classifyNotice,
  createNotifications,
  readWindowsNotificationsOff,
} = require("./src/main/notifications");
const {
  TRAY_HINT,
  activationForSecondLaunch,
  confirmPasswordReset,
  createTray,
  handleMainClose,
  hideToTray,
  initialWindows,
  quitRunningChildren,
  trayIconPath,
} = require("./src/main/trayManager");

const repoRoot = path.join(__dirname, "..");
const TOOL_WORKER_MODULE = "desktop.tool_worker";

app.setName("Omni-Butler");
if (typeof app.setAppUserModelId === "function") app.setAppUserModelId(APP_USER_MODEL_ID);

let identity = null;
let backend = null;
let worker = null;
let mainWindow = null;
let startWindow = null;
let startShown = false;
let bootStarted = 0;
let phaseText = "正在准备本地数据";
let failed = false;
let failureMessage = "";
let dismissedSlow = false;
let background = false;
let revealWhenReady = false;
let leaving = false;
let stopping = false;
let booting = false;
let ticking = false;
let settingsStore = null;
let tray = null;
let notifications = null;
let windowsToastOff = null;
let desktopUpdater = null;
let quietInstaller = null;
let quietRecord = null;
let hiddenSince = null;
let screenLocked = false;
let quietTimer = null;
let quietLaunch = null;
const seenSessionEvents = new Set();

function spawnChild(command, args, options = {}) {
  return spawn(command, args, {
    stdio: ["pipe", "pipe", "pipe"],
    windowsHide: true,
    ...options,
    shell: false,
  });
}

function pythonExecutable() {
  const configured = process.env.OMNI_PYTHON || process.env.PYTHON;
  if (typeof configured === "string" && configured.trim()) return configured.trim();
  return process.platform === "win32" ? "python" : "python3";
}

function pythonPath() {
  return [
    repoRoot,
    path.join(repoRoot, "packages", "hermes_basic_tools", "vendor"),
    path.join(repoRoot, "packages", "hermes_basic_tools", "shims"),
  ].join(path.delimiter);
}

function runtimeExe() {
  const names = process.platform === "win32" ? ["omni-runtime.exe"] : ["omni-runtime", "omni-runtime.exe"];
  for (const name of names) {
    const candidate = path.join(process.resourcesPath, "runtime", name);
    if (fs.existsSync(candidate)) return candidate;
  }
  return "";
}

function frontendDist() {
  const packaged = path.join(process.resourcesPath, "frontend");
  if (fs.existsSync(path.join(packaged, "index.html"))) return packaged;
  const built = path.join(repoRoot, "frontend", "dist");
  if (fs.existsSync(path.join(built, "index.html"))) return built;
  return "";
}

function logsDir() {
  return path.join(app.getPath("userData"), "logs");
}

function openLogs() {
  const dir = logsDir();
  fs.mkdirSync(dir, { recursive: true });
  if (process.platform === "win32") spawnChild("explorer.exe", [dir]);
  else if (process.platform === "darwin") spawnChild("open", [dir]);
  else spawnChild("xdg-open", [dir]);
}

function redact(line) {
  if (!identity) return line;
  return redactText(line, secretValues(identity));
}

function publishStart() {
  if (!startWindow || startWindow.isDestroyed()) return;
  const elapsed = bootStarted ? Date.now() - bootStarted : 0;
  const state = renderStartState({
    phase: phaseText,
    elapsedMs: elapsed,
    failed,
    message: failureMessage,
    tail: backend ? backend.tail() : [],
    handoff: identity ? identity.handoff : null,
    dismissedSlow,
  });
  startWindow.webContents.send("start-state", state);
}

function showStart(force) {
  if ((background && force !== true) || startWindow) return;
  startShown = false;
  startWindow = createStartWindow();
  watchSessionEnd(startWindow);
  const fallback = setTimeout(() => {
    revealStart();
  }, 2000);
  fallback.unref?.();
  startWindow.webContents.on("did-finish-load", () => publishStart());
  startWindow.on("closed", () => {
    clearTimeout(fallback);
    startWindow = null;
  });
  startWindow.loadFile(startPage());
  publishStart();
}

function revealStart() {
  if (!startWindow || startWindow.isDestroyed() || startShown) return;
  startShown = true;
  startWindow.show();
}

function preferences() {
  if (!settingsStore) {
    settingsStore = createSettingsStore(path.join(app.getPath("userData"), "settings.json"));
  }
  return settingsStore;
}

function desktopView() {
  return publicDesktopSettings({
    stored: preferences().read(),
    secrets: identity ? identity.secrets : {},
    version: typeof app.getVersion === "function" ? app.getVersion() : "",
    update: desktopUpdater ? desktopUpdater.status() : null,
  });
}

function noteWindowHidden() {
  if (hiddenSince == null) hiddenSince = Date.now();
}

function noteWindowShown() {
  hiddenSince = null;
}

function desktopStateDir() {
  return path.join(app.getPath("userData"), "desktop-state");
}

async function composerHasDraft() {
  const win = mainWindow;
  if (!win || win.isDestroyed()) return false;
  try {
    const draft = await win.webContents.executeJavaScript(
      `(() => {
        const box = document.querySelector(".composer-bar textarea");
        const text = box && typeof box.value === "string" ? box.value.trim() : "";
        const images = document.querySelectorAll(".composer-image").length;
        return Boolean(text || images);
      })()`,
      true,
    );
    return draft === true;
  } catch {
    return true;
  }
}

async function runtimeJson(route, init) {
  if (!backend || backend.phase() !== "ready") return null;
  const response = await fetch(`http://127.0.0.1:${backend.port()}${route}`, init);
  if (!response.ok) return null;
  return response.json();
}

async function fetchBusy() {
  try {
    const body = await runtimeJson("/api/desktop/runtime/busy");
    return body && typeof body === "object" ? body : { busy: true };
  } catch {
    return { busy: true };
  }
}

async function holdForUpdate() {
  try {
    if (!backend || backend.phase() !== "ready") return null;
    const response = await fetch(`http://127.0.0.1:${backend.port()}/api/desktop/runtime/hold-for-update`, {
      method: "POST",
    });
    if (!response.ok) return null;
    return response.json();
  } catch {
    return null;
  }
}

async function releaseHold(token) {
  if (!backend || backend.phase() !== "ready") return false;
  const response = await fetch(`http://127.0.0.1:${backend.port()}/api/desktop/runtime/release-update-hold`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ hold_token: token }),
  });
  return response.ok;
}

async function userIsAway() {
  let idleMs = 0;
  let locked = screenLocked;
  try {
    idleMs = powerMonitor.getSystemIdleTime() * 1000;
    if (typeof powerMonitor.getSystemIdleState === "function") {
      locked = locked || powerMonitor.getSystemIdleState(1) === "locked";
    }
  } catch {
    idleMs = 0;
  }
  return userAway({
    hiddenForMs: hiddenSince == null ? 0 : Date.now() - hiddenSince,
    locked,
    idleMs,
    hasDraft: await composerHasDraft(),
  });
}

async function stopForUpdate() {
  leaving = true;
  stopping = true;
  await quitRunningChildren({ worker, backend });
}

function readQuietLaunch() {
  if (quietLaunch) return quietLaunch;
  if (!quietRecord) quietRecord = createQuietRecord(path.join(app.getPath("userData"), "update-when-quiet.json"));
  quietLaunch = launchAfter(quietRecord, {
    version: typeof app.getVersion === "function" ? app.getVersion() : "",
  });
  return quietLaunch;
}

function ensureQuietInstaller() {
  if (quietInstaller) return quietInstaller;
  const launched = readQuietLaunch();
  quietInstaller = createQuietInstaller({
    record: quietRecord,
    updater: desktopUpdater,
    canInstall: () => app.isPackaged === true && desktopUpdater && desktopUpdater.allowed() === true,
    currentVersion: () => (typeof app.getVersion === "function" ? app.getVersion() : ""),
    fetchBusy,
    workerIdle: () => workerIdle(desktopStateDir()),
    hasDraft: composerHasDraft,
    userAway: userIsAway,
    windowVisible: () => Boolean(mainWindow && !mainWindow.isDestroyed() && mainWindow.isVisible() === true),
    holdForUpdate,
    releaseHold,
    releaseLock: () => instance.release(),
    stopAllForQuit: stopForUpdate,
    silentBlocked: launched.silentBlocked === true,
    log(line) {
      appendCappedLog(path.join(logsDir(), "updater.log"), redact(String(line)));
    },
  });
  return quietInstaller;
}

function startDesktopUpdates() {
  if (desktopUpdater) return;
  const launch = readQuietLaunch();
  desktopUpdater = createDesktopUpdater({
    packaged: app.isPackaged === true,
    execPath: process.execPath,
    env: process.env,
    readSettings: () => preferences().read(),
    silentBlocked: launch.silentBlocked === true,
    onReady() {
      if (quietInstaller) quietInstaller.look().catch(() => {});
    },
    log(line) {
      appendCappedLog(path.join(logsDir(), "updater.log"), redact(String(line)));
    },
  });
  desktopUpdater.start();
  ensureQuietInstaller();
  try {
    powerMonitor.on("lock-screen", () => {
      screenLocked = true;
      if (quietInstaller) quietInstaller.look().catch(() => {});
    });
    powerMonitor.on("unlock-screen", () => {
      screenLocked = false;
    });
  } catch {
    screenLocked = false;
  }
  if (!quietTimer) {
    quietTimer = setInterval(() => {
      if (quietInstaller) quietInstaller.look().catch(() => {});
    }, LOOK_EVERY_MS);
    quietTimer.unref?.();
  }
}

async function checkForUpdatesFromUi() {
  if (!desktopUpdater) startDesktopUpdates();
  await desktopUpdater.check({ manual: true });
  return desktopView();
}

async function restartAndUpdateFromUi({ interrupt } = {}) {
  if (!desktopUpdater) startDesktopUpdates();
  const installer = ensureQuietInstaller();
  if (!desktopUpdater.ready()) {
    await desktopUpdater.check({ manual: true });
  }
  if (!desktopUpdater.ready()) return { started: false, reason: "not-ready" };
  let force = interrupt === true;
  if (!force) {
    const preview = await installer.restartAndUpdate({ interrupt: false });
    if (preview.started) return preview;
    if (preview.needsConfirm !== true) return preview;
    const asked = await dialog.showMessageBox({
      type: "question",
      buttons: ["等待空闲后更新", "中断并立即更新", "取消"],
      defaultId: 0,
      cancelId: 2,
      noLink: true,
      title: "立即重启并更新",
      message: "当前有任务正在执行，可选择等待完成后自动更新，或确认中断后立即更新。",
    });
    if (!asked || asked.response === 2) return { started: false, reason: "cancelled" };
    if (asked.response === 0) return { started: false, reason: "wait" };
    force = true;
  }
  return installer.restartAndUpdate({ interrupt: force });
}

function notifier() {
  if (!notifications) {
    notifications = createNotifications({
      Notification,
      platform: process.platform,
      windowsOff: () => windowsToastOff,
      openSettings() {
        shell.openExternal(SETTINGS_URL);
      },
    });
  }
  return notifications;
}

function shouldReveal(reveal) {
  return reveal === true || revealWhenReady || !background;
}

function noteTrayHint() {
  const stored = preferences().read();
  if (stored.trayHintShown || stored.notifications === false) return;
  const shown = notifier().show(TRAY_HINT, {
    enabled: true,
    inTray: true,
    focused: () => false,
    open() {
      if (mainWindow && !mainWindow.isDestroyed()) activateExistingWindow([mainWindow]);
    },
  });
  if (shown) preferences().write({ trayHintShown: true });
}

function requestQuit() {
  leaving = true;
  app.quit();
}

function watchSessionEnd(win) {
  win.on("session-end", () => requestQuit());
  win.on("query-session-end", () => requestQuit());
}

function ensureTray() {
  if (tray) return;
  try {
    tray = createTray({
      iconPath: trayIconPath({
        packaged: app.isPackaged === true,
        resourcesPath: process.resourcesPath,
        desktopRoot: __dirname,
      }),
      onOpen() {
        if (mainWindow && !mainWindow.isDestroyed()) {
          activateExistingWindow([mainWindow]);
          return;
        }
        if (backend && backend.phase() === "ready") {
          revealWhenReady = true;
          openMain(`http://127.0.0.1:${backend.port()}`, true);
          return;
        }
        showStart(true);
      },
      onCheckUpdate() {
        checkForUpdatesFromUi()
          .then((view) => {
            dialog.showMessageBox({
              type: "info",
              buttons: ["关闭"],
              title: "检查更新",
              message: view.updateMessage || "检查更新完成",
            });
          })
          .catch(() => {
            dialog.showMessageBox({
              type: "info",
              buttons: ["关闭"],
              title: "检查更新",
              message: "无法检查更新",
            });
          });
      },
      onRestartAndUpdate() {
        restartAndUpdateFromUi().catch(() => {});
      },
      updateReady() {
        return Boolean(desktopUpdater && desktopUpdater.ready());
      },
      onResetPassword() {
        if (!identity) return;
        confirmPasswordReset({
          dialog,
          clipboard,
          rotate: () => rotateAdminPassword(identity, {
            backendCwd: passwordResetCwd({ runtime: runtimeExe(), repoRoot }),
            runtime: runtimeExe(),
          }),
        }).catch(() => {});
      },
      onExit() {
        requestQuit();
      },
    });
  } catch {
    tray = null;
  }
}

function openMain(origin, reveal) {
  const show = shouldReveal(reveal);
  if (mainWindow && !mainWindow.isDestroyed()) {
    const current = mainWindow.webContents.getURL();
    if (!current.startsWith(origin)) mainWindow.loadURL(origin);
    if (show) {
      activateExistingWindow([mainWindow]);
      noteWindowShown();
    }
    if (show && startWindow && !startWindow.isDestroyed()) startWindow.close();
    return;
  }
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 860,
    minHeight: 580,
    show: false,
    backgroundColor: "#FCFCFC",
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, "preload.js"),
    },
  });
  const openExternal = (href) => {
    void shell.openExternal(href);
  };
  mainWindow.webContents.setWindowOpenHandler(({ url }) => windowOpenHandler(url, openExternal));
  mainWindow.webContents.on("will-navigate", (event, url) => {
    handleWillNavigate(event, url, origin, openExternal);
  });
  mainWindow.webContents.on("will-redirect", (event, url) => {
    handleWillNavigate(event, url, origin, openExternal);
  });
  mainWindow.webContents.on("did-navigate", (_event, url, httpResponseCode) => {
    recoverApiErrorPage(url, httpResponseCode, origin, (home) => {
      void mainWindow.loadURL(home);
    });
  });
  mainWindow.on("close", (event) => {
    const result = handleMainClose({
      event,
      leaving,
      win: mainWindow,
      platform: process.platform,
    });
    if (result.hidden) {
      noteTrayHint();
      noteWindowHidden();
    }
  });
  mainWindow.on("show", () => {
    noteWindowShown();
  });
  mainWindow.on("closed", () => {
    mainWindow = null;
    noteWindowHidden();
  });
  watchSessionEnd(mainWindow);
  if (!show) {
    hideToTray(mainWindow, process.platform);
    noteWindowHidden();
  }
  mainWindow.once("ready-to-show", () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (shouldReveal(reveal)) {
      activateExistingWindow([mainWindow]);
      noteWindowShown();
      if (startWindow && !startWindow.isDestroyed()) startWindow.close();
      return;
    }
    hideToTray(mainWindow, process.platform);
    noteWindowHidden();
  });
  mainWindow.loadURL(origin);
}

function backendCommand(port) {
  const env = {
    ...process.env,
    ...backendEnvironment(identity, {
      port,
      parentPid: process.pid,
      frontendDist: frontendDist(),
    }),
  };
  const runtime = runtimeExe();
  if (runtime) {
    return { command: runtime, args: ["backend"], cwd: path.dirname(runtime), env };
  }
  return {
    command: pythonExecutable(),
    args: ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(port)],
    cwd: path.join(repoRoot, "backend"),
    env,
  };
}

function workerCommand() {
  const origin = `http://127.0.0.1:${backend.port()}`;
  const env = {
    ...process.env,
    ...workerEnvironment(identity, {
      apiUrl: origin,
      parentPid: process.pid,
      pythonPath: pythonPath(),
      gitBash: bundledGitBash(process.resourcesPath),
    }),
  };
  const runtime = runtimeExe();
  if (runtime) {
    return { command: runtime, args: ["tool-worker"], cwd: path.dirname(runtime), env };
  }
  return {
    command: pythonExecutable(),
    args: ["-m", TOOL_WORKER_MODULE],
    cwd: repoRoot,
    env,
  };
}

function wait(ms) {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    timer.unref?.();
  });
}

function terminate(options) {
  return terminateChild({
    ...options,
    platform: process.platform,
    spawnImpl: spawnChild,
    wait,
  });
}

async function probeHealth(port) {
  try {
    const response = await fetch(`http://127.0.0.1:${port}/health`);
    if (!response.ok) return false;
    return healthLooksLikeOmni(await response.json());
  } catch {
    return false;
  }
}

const pendingConfirms = new Map();

function settlePending(child, body) {
  for (const [token, waitFor] of pendingConfirms) {
    if (waitFor.child !== child) continue;
    pendingConfirms.delete(token);
    waitFor.resolve(body);
  }
}

function attachWorkerStdout(child) {
  if (!child.stdout) return;
  const decoder = new StringDecoder("utf8");
  let buf = "";
  child.stdout.on("data", (chunk) => {
    buf += decoder.write(chunk);
    let nl = buf.indexOf("\n");
    while (nl >= 0) {
      const line = buf.slice(0, nl).replace(/\r$/, "");
      buf = buf.slice(nl + 1);
      nl = buf.indexOf("\n");
      let msg;
      try {
        msg = JSON.parse(line);
      } catch {
        continue;
      }
      if (!msg || typeof msg.confirm_token !== "string") continue;
      const pending = pendingConfirms.get(msg.confirm_token);
      if (!pending || pending.child !== child) continue;
      pendingConfirms.delete(msg.confirm_token);
      pending.resolve({ ok: msg.ok === true, kind: msg.kind || "" });
    }
  });
  child.on("exit", () => settlePending(child, { ok: false }));
}

function spawnWorker(command, args, options) {
  const child = spawnChild(command, args, options);
  attachWorkerStdout(child);
  return child;
}

function parseConfirm(offer) {
  if (!offer || typeof offer !== "object") return null;
  if (!WORKER_CONFIRM_ACTIONS.includes(offer.action)) return null;
  if (typeof offer.confirm_token !== "string" || !offer.confirm_token.trim()) return null;
  if (typeof offer.fingerprint !== "string" || !offer.fingerprint.trim()) return null;
  return {
    confirm_token: offer.confirm_token.trim(),
    action: offer.action,
    fingerprint: offer.fingerprint.trim(),
  };
}

function confirmViaWorker(offer) {
  const stdin = worker ? worker.stdin() : null;
  const current = worker ? worker.child() : null;
  if (!stdin || !stdin.writable || !current) return Promise.resolve({ ok: false });
  return new Promise((resolve) => {
    pendingConfirms.set(offer.confirm_token, { child: current, resolve });
    stdin.write(`${JSON.stringify(offer)}\n`);
  });
}

ipcMain.handle("desktop-propose", async () => null);

ipcMain.handle("desktop-confirm", async (_event, offer) => {
  const parsed = parseConfirm(offer);
  if (!parsed) return { ok: false };
  return confirmViaWorker(parsed);
});

ipcMain.handle("desktop-recreate", async () => {
  if (!identity || !backend || backend.phase() !== "ready") {
    throw new Error("无法重新建立本机设备");
  }
  const origin = `http://127.0.0.1:${backend.port()}`;
  const stamp = String(Math.floor(Date.now() / 1000));
  const cookies = await session.defaultSession.cookies.get({ url: origin, name: "omni_session" });
  const cookie = cookies[0] && cookies[0].value ? cookies[0].value : "";
  if (!cookie) throw new Error("无法重新建立本机设备");
  const response = await fetch(`${origin}/api/desktop/devices/local/recreate`, {
    method: "POST",
    headers: {
      "X-Omni-Desktop-Action": "recreate",
      "X-Omni-Desktop-Timestamp": stamp,
      "X-Omni-Desktop-Signature": signRecreate(identity.deviceSecret, stamp),
      Cookie: `omni_session=${cookie}`,
    },
  });
  if (!response.ok) throw new Error("无法重新建立本机设备");
  const body = await response.json();
  const stdin = worker ? worker.stdin() : null;
  if (stdin && stdin.writable) {
    stdin.write(`${JSON.stringify({ cmd: "resume" })}\n`);
  } else if (worker) {
    await worker.start();
  }
  return { id: body.id, label: body.label, created_at: body.created_at };
});

ipcMain.on("start-painted", (event) => {
  if (!startWindow || event.sender !== startWindow.webContents) return;
  revealStart();
});

ipcMain.on("start-copy", () => {
  if (!identity || !identity.handoff) return;
  clipboard.writeText(identity.handoff.password);
});

ipcMain.on("start-keep-waiting", () => {
  dismissedSlow = true;
  publishStart();
});

ipcMain.on("start-open-logs", () => {
  openLogs();
});

ipcMain.on("start-quit", () => {
  requestQuit();
});

ipcMain.on("start-retry", () => {
  failed = false;
  failureMessage = "";
  dismissedSlow = false;
  phaseText = "正在启动本地服务";
  bootStarted = Date.now();
  publishStart();
  if (backend) {
    backend.retry();
    return;
  }
  booting = false;
  boot();
});

ipcMain.handle("desktop-open-logs", () => {
  openLogs();
  return { ok: true };
});

ipcMain.handle("desktop-settings-get", () => desktopView());

ipcMain.handle("desktop-check-update", async () => {
  await checkForUpdatesFromUi();
  return desktopView();
});

ipcMain.handle("desktop-restart-and-update", async () => restartAndUpdateFromUi());

ipcMain.handle("desktop-settings-login", (_event, openAtLogin) => {
  setLoginItem({
    app,
    store: preferences(),
    packaged: app.isPackaged === true,
    openAtLogin: openAtLogin === true,
  });
  return desktopView();
});

ipcMain.handle("desktop-settings-notifications", (_event, enabled) => {
  preferences().write({ notifications: enabled === true });
  return desktopView();
});

ipcMain.handle("desktop-settings-llm", async (_event, input) => {
  if (!identity) throw new Error("无法保存模型连接");
  const previous = { ...identity.secrets };
  const baseUrl = input && typeof input.baseUrl === "string" ? input.baseUrl : "";
  const apiKey = input && typeof input.apiKey === "string" ? input.apiKey : "";
  updateLlm(identity, { baseUrl, apiKey });
  if (backend && backend.phase() === "ready") {
    try {
      const origin = `http://127.0.0.1:${backend.port()}`;
      const stamp = String(Math.floor(Date.now() / 1000));
      const cookies = await session.defaultSession.cookies.get({ url: origin, name: "omni_session" });
      const cookie = cookies[0] && cookies[0].value ? cookies[0].value : "";
      if (!cookie) throw new Error("无法保存模型连接");
      const response = await fetch(`${origin}/api/desktop/local/llm`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Omni-Desktop-Action": "llm",
          "X-Omni-Desktop-Timestamp": stamp,
          "X-Omni-Desktop-Signature": signAction(identity.deviceSecret, stamp, "llm"),
          Cookie: `omni_session=${cookie}`,
        },
        body: JSON.stringify({
          baseUrl: identity.secrets.LLM_BASE_URL,
          apiKey: identity.secrets.LLM_API_KEY,
        }),
      });
      if (!response.ok) throw new Error("无法保存模型连接");
      await response.json();
    } catch {
      updateLlm(identity, {
        baseUrl: typeof previous.LLM_BASE_URL === "string" ? previous.LLM_BASE_URL : "",
        apiKey: typeof previous.LLM_API_KEY === "string" ? previous.LLM_API_KEY : "",
        keepKey: false,
      });
      throw new Error("无法保存模型连接");
    }
  }
  return desktopView();
});

ipcMain.handle("desktop-session-event", (_event, payload) => {
  const notice = classifyNotice(payload);
  if (!notice) return { shown: false };
  const seq = payload && Number.isInteger(payload.seq) ? payload.seq : null;
  if (seq != null && notice.sessionId != null) {
    const key = `${notice.sessionId}:${seq}`;
    if (seenSessionEvents.has(key)) return { shown: false };
    seenSessionEvents.add(key);
    if (seenSessionEvents.size > 500) {
      const oldest = seenSessionEvents.values().next().value;
      seenSessionEvents.delete(oldest);
    }
  }
  const win = mainWindow;
  const hidden = !win || win.isDestroyed() || win.isVisible() === false;
  const shown = notifier().show(notice, {
    enabled: preferences().read().notifications !== false,
    inTray: hidden,
    focused: () => Boolean(win && !win.isDestroyed() && !hidden && win.isFocused() === true),
    open() {
      if (win && !win.isDestroyed()) {
        activateExistingWindow([win]);
        if (Number.isInteger(notice.sessionId)) win.webContents.send("desktop-focus-session", notice.sessionId);
      }
    },
  });
  return { shown };
});

const instance = createSingleInstance(app);
if (!instance.acquire()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const decision = activationForSecondLaunch({
      windows: [mainWindow, startWindow],
      launchedHidden: background,
      ready: Boolean(backend && backend.phase() === "ready"),
    });
    if (decision.action === "focus") return;
    if (decision.action === "open-main") {
      revealWhenReady = true;
      openMain(`http://127.0.0.1:${backend.port()}`, true);
      return;
    }
    if (decision.action === "show-start") {
      showStart();
      return;
    }
    revealWhenReady = true;
  });

  app.whenReady().then(() => {
    readWindowsNotificationsOff().then((off) => {
      windowsToastOff = off;
    });
    ensureTray();
    startDesktopUpdates();
    return boot();
  }).catch((error) => {
    failed = true;
    failureMessage = redact(error && error.message ? error.message : "启动失败");
    publishStart();
  });
}

async function boot() {
  if (booting) return;
  booting = true;
  background = initialWindows(process.argv).background;
  if (readQuietLaunch().hidden === true) background = true;
  bootStarted = Date.now();
  if (!background) showStart();
  if (!ticking) {
    ticking = true;
    const tick = setInterval(publishStart, 500);
    tick.unref?.();
  }
  try {
    identity = loadIdentity(app.getPath("userData"), {
      backendCwd: passwordResetCwd({ runtime: runtimeExe(), repoRoot }),
      runtime: runtimeExe(),
    });
  } catch (error) {
    failed = true;
    failureMessage = redact(error && error.message ? error.message : "启动失败");
    publishStart();
    return;
  }
  publishStart();
  const logFile = path.join(logsDir(), "backend.log");
  backend = createBackendSupervisor({
    allocatePort: allocateLoopbackPort,
    spawn: spawnChild,
    terminate,
    health: probeHealth,
    commandFor: backendCommand,
    redact,
    logFile,
    onPhase(next) {
      if (next === "ready") {
        phaseText = "正在打开工作区";
        failed = false;
        publishStart();
        worker.start().catch(() => {});
        openMain(`http://127.0.0.1:${backend.port()}`, false);
        return;
      }
      if (next === "failed") {
        phaseText = "正在启动本地服务";
        failed = true;
        failureMessage = "本地服务连续启动失败。";
        worker.stopForRestart();
        publishStart();
        const startFront = Boolean(startWindow && !startWindow.isDestroyed() && startWindow.isFocused() === true);
        notifier().show(
          { title: "本地服务需要处理", body: "本地服务连续启动失败。", kind: "crash" },
          {
            enabled: preferences().read().notifications !== false,
            inTray: background || !startFront,
            focused: () => startFront && !background,
            open() {
              if (!background) showStart();
            },
          },
        );
        return;
      }
      if (next === "backingOff") worker.stopForRestart();
      if (next === "starting" || next === "backingOff") {
        phaseText = "正在启动本地服务";
        publishStart();
      }
    },
  });
  worker = createWorkerSupervisor({
    spec: workerCommand,
    spawn: spawnWorker,
    terminate,
    log(line) {
      appendCappedLog(path.join(logsDir(), "tool-worker.log"), redact(line));
    },
  });
  phaseText = "正在启动本地服务";
  publishStart();
  await backend.start();
}

app.on("before-quit", (event) => {
  if (stopping) return;
  leaving = true;
  const busy = (backend && backend.child()) || (worker && worker.child());
  if (!busy) {
    if (tray) {
      tray.destroy();
      tray = null;
    }
    instance.release();
    return;
  }
  event.preventDefault();
  stopping = true;
  Promise.resolve()
    .then(() => quitRunningChildren({ worker, backend }))
    .then(() => {
      if (tray) {
        tray.destroy();
        tray = null;
      }
    })
    .then(() => instance.release())
    .finally(() => app.quit());
});

app.on("window-all-closed", () => {});
