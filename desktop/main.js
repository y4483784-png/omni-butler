const { app, BrowserWindow, clipboard, ipcMain, session } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");
const { StringDecoder } = require("string_decoder");
const { WORKER_CONFIRM_ACTIONS } = require("./actions");
const {
  loadIdentity,
  signRecreate,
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
const { activateExistingWindow, createSingleInstance } = require("./src/main/singleInstance");
const { createStartWindow, renderStartState, startPage } = require("./src/main/startWindow");

const repoRoot = path.join(__dirname, "..");
const TOOL_WORKER_MODULE = "desktop.tool_worker";

app.setName("Omni-Butler");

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
let quitting = false;
let booting = false;
let ticking = false;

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

function showStart() {
  if (background || startWindow) return;
  startShown = false;
  startWindow = createStartWindow();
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

function openMain(origin) {
  if (background) return;
  if (mainWindow && !mainWindow.isDestroyed()) {
    const current = mainWindow.webContents.getURL();
    if (!current.startsWith(origin)) mainWindow.loadURL(origin);
    activateExistingWindow([mainWindow]);
    if (startWindow && !startWindow.isDestroyed()) startWindow.close();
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
  mainWindow.once("ready-to-show", () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    mainWindow.show();
    mainWindow.focus();
    if (startWindow && !startWindow.isDestroyed()) startWindow.close();
  });
  mainWindow.on("closed", () => {
    mainWindow = null;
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
  app.quit();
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

const instance = createSingleInstance(app);
if (!instance.acquire()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (activateExistingWindow([mainWindow, startWindow])) return;
    if (backend && backend.phase() === "ready") openMain(`http://127.0.0.1:${backend.port()}`);
    else showStart();
  });

  app.whenReady().then(boot).catch((error) => {
    failed = true;
    failureMessage = redact(error && error.message ? error.message : "启动失败");
    publishStart();
  });
}

async function boot() {
  if (booting) return;
  booting = true;
  background = process.argv.includes("--background");
  bootStarted = Date.now();
  if (!background) showStart();
  if (!ticking) {
    ticking = true;
    const tick = setInterval(publishStart, 500);
    tick.unref?.();
  }
  try {
    identity = loadIdentity(app.getPath("userData"), {
      backendCwd: path.join(repoRoot, "backend"),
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
        if (!background) openMain(`http://127.0.0.1:${backend.port()}`);
        return;
      }
      if (next === "failed") {
        phaseText = "正在启动本地服务";
        failed = true;
        failureMessage = "本地服务连续启动失败。";
        worker.stopForRestart();
        publishStart();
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
  if (quitting) return;
  const busy = (backend && backend.child()) || (worker && worker.child());
  if (!busy) {
    instance.release();
    return;
  }
  event.preventDefault();
  quitting = true;
  Promise.resolve()
    .then(() => (worker ? worker.stopAllForQuit() : null))
    .then(() => (backend ? backend.stopAllForQuit() : null))
    .then(() => instance.release())
    .finally(() => app.quit());
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
