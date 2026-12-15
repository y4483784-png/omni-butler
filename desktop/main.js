const { app, BrowserWindow, ipcMain, session } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { LOCAL_ACTIONS, WORKER_CONFIRM_ACTIONS } = require("./actions");

const API = process.env.DESKTOP_API_URL || "http://127.0.0.1:8001";
const SESSION_COOKIE = "omni_session";

let packageToken = "";
let packageDeviceId = "";
let enrolling = null;

function createWindow() {
  const win = new BrowserWindow({
    width: 1100,
    height: 800,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, "preload.js"),
    },
  });
  win.loadURL("http://127.0.0.1:5173");
}

function tokenFile() {
  return path.join(app.getPath("userData"), "package-token");
}

function deviceFile() {
  return path.join(app.getPath("userData"), "package-device");
}

function readTokenFile() {
  try {
    return fs.readFileSync(tokenFile(), "utf8").trim();
  } catch {
    return "";
  }
}

function writeTokenFile(token) {
  const file = tokenFile();
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, token, { encoding: "utf8", mode: 0o600 });
  fs.chmodSync(file, 0o600);
}

function writeDeviceFile(id) {
  const file = deviceFile();
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, String(id), { encoding: "utf8", mode: 0o600 });
  fs.chmodSync(file, 0o600);
}

function readDeviceFile() {
  try {
    return fs.readFileSync(deviceFile(), "utf8").trim();
  } catch {
    return "";
  }
}

function loadToken() {
  if (!packageToken) packageToken = readTokenFile();
  return packageToken;
}

function loadDeviceId() {
  if (!packageDeviceId) packageDeviceId = readDeviceFile();
  return packageDeviceId;
}

async function cookieHeader() {
  const seen = new Map();
  for (const url of ["http://127.0.0.1:5173", API]) {
    const rows = await session.defaultSession.cookies.get({ url });
    for (const row of rows) seen.set(row.name, row.value);
  }
  return [...seen.entries()].map(([name, value]) => `${name}=${value}`).join("; ");
}

async function sessionCookieValue() {
  for (const url of ["http://127.0.0.1:5173", API]) {
    const rows = await session.defaultSession.cookies.get({ url, name: SESSION_COOKIE });
    if (rows.length > 0 && rows[0].value) return rows[0].value;
  }
  return "";
}

async function enrollOnce() {
  if (loadToken()) return;
  const cookie = await sessionCookieValue();
  if (!cookie) return;
  let response;
  try {
    response = await fetch(`${API}/api/desktop/devices`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Cookie: `${SESSION_COOKIE}=${cookie}`,
      },
      body: JSON.stringify({ label: os.hostname() }),
    });
  } catch {
    return;
  }
  if (!response.ok) return;
  const body = await response.json();
  if (!body || typeof body.token !== "string" || !body.token) return;
  if (typeof body.id !== "number" || !Number.isInteger(body.id)) return;
  packageDeviceId = String(body.id);
  writeDeviceFile(body.id);
  packageToken = body.token;
  writeTokenFile(body.token);
}

function enrollIfNeeded() {
  if (loadToken()) return Promise.resolve();
  if (enrolling) return enrolling;
  enrolling = enrollOnce().finally(() => {
    enrolling = null;
  });
  return enrolling;
}

function pythonExecutable() {
  const configured = process.env.OMNI_PYTHON || process.env.PYTHON;
  if (typeof configured === "string" && configured.trim()) return configured.trim();
  return process.platform === "win32" ? "python" : "python3";
}

function runPackage(args, cookie, stdin) {
  const python = pythonExecutable();
  const repo = path.join(__dirname, "..");
  const token = loadToken();
  return new Promise((resolve) => {
    const child = spawn(python, ["-m", "desktop.confirm_local", ...args], {
      cwd: repo,
      env: {
        ...process.env,
        PYTHONPATH: repo,
        DESKTOP_PACKAGE_TOKEN: token,
        DESKTOP_DEVICE_ID: loadDeviceId(),
        DESKTOP_API_URL: API,
        DESKTOP_COOKIE: cookie,
      },
      shell: false,
    });
    let out = "";
    child.stdout.on("data", (buf) => {
      out += buf.toString("utf8");
    });
    if (stdin) {
      child.stdin.write(stdin);
      child.stdin.end();
    }
    child.on("exit", (code) => resolve({ code: code ?? 1, out }));
    child.on("error", () => resolve({ code: 1, out: "" }));
  });
}

ipcMain.handle("desktop-propose", async (_event, action) => {
  if (!LOCAL_ACTIONS.includes(action)) return null;
  await enrollIfNeeded();
  const result = await runPackage(["propose", action], await cookieHeader());
  if (result.code !== 0) return null;
  try {
    return JSON.parse(result.out);
  } catch {
    return null;
  }
});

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

const pendingConfirms = new Map();

function settlePending(child, body) {
  for (const [token, wait] of pendingConfirms) {
    if (wait.child !== child) continue;
    pendingConfirms.delete(token);
    wait.resolve(body);
  }
}

function attachWorkerStdout(child) {
  let buf = "";
  child.stdout.on("data", (chunk) => {
    buf += chunk.toString("utf8");
    let nl = buf.indexOf("\n");
    while (nl >= 0) {
      const line = buf.slice(0, nl);
      buf = buf.slice(nl + 1);
      nl = buf.indexOf("\n");
      let msg;
      try {
        msg = JSON.parse(line);
      } catch {
        continue;
      }
      if (!msg || typeof msg.confirm_token !== "string") continue;
      const wait = pendingConfirms.get(msg.confirm_token);
      if (!wait || wait.child !== child) continue;
      pendingConfirms.delete(msg.confirm_token);
      wait.resolve({ ok: msg.ok === true, kind: msg.kind || "" });
    }
  });
  child.stderr.on("data", (chunk) => {
    process.stderr.write(chunk);
  });
}

function confirmViaWorker(offer) {
  const child = toolWorker;
  if (!child || !child.stdin || !child.stdin.writable) return Promise.resolve({ ok: false });
  return new Promise((resolve) => {
    pendingConfirms.set(offer.confirm_token, { child, resolve });
    child.stdin.write(`${JSON.stringify(offer)}\n`);
  });
}

ipcMain.handle("desktop-confirm", async (_event, offer) => {
  const parsed = parseConfirm(offer);
  if (parsed) {
    if (!toolWorker) {
      await enrollIfNeeded();
      startToolWorker(await cookieHeader());
    }
    return confirmViaWorker(parsed);
  }
  if (!offer || !LOCAL_ACTIONS.includes(offer.action)) return { ok: false };
  const result = await runPackage(["confirm"], await cookieHeader(), JSON.stringify(offer));
  return { ok: result.code === 0 };
});

let toolWorker = null;
let workerStopped = false;

function startToolWorker(cookie) {
  if (workerStopped || toolWorker || !loadToken() || !loadDeviceId()) return;
  const repo = path.join(__dirname, "..");
  const child = spawn(pythonExecutable(), ["-m", "desktop.tool_worker"], {
    cwd: repo,
    env: {
      ...process.env,
      PYTHONPATH: [repo, path.join(repo, "packages", "hermes_basic_tools", "vendor"), path.join(repo, "packages", "hermes_basic_tools", "shims")].join(path.delimiter),
      PYTHONUTF8: "1",
      DESKTOP_PACKAGE_TOKEN: loadToken(),
      DESKTOP_DEVICE_ID: loadDeviceId(),
      DESKTOP_API_URL: API,
      DESKTOP_COOKIE: cookie || "",
    },
    stdio: ["pipe", "pipe", "pipe"],
    shell: false,
  });
  toolWorker = child;
  attachWorkerStdout(child);
  child.on("exit", () => {
    settlePending(child, { ok: false });
    if (toolWorker === child) toolWorker = null;
    if (!workerStopped) setTimeout(() => startToolWorker(cookie), 2000);
  });
  child.on("error", () => {
    settlePending(child, { ok: false });
    if (toolWorker === child) toolWorker = null;
  });
}

app.whenReady().then(() => {
  loadToken();
  loadDeviceId();
  session.defaultSession.cookies.on("changed", () => {
    enrollIfNeeded();
  });
  createWindow();
  enrollIfNeeded().then(async () => {
    startToolWorker(await cookieHeader());
  });
});
app.on("before-quit", () => {
  workerStopped = true;
  if (toolWorker) {
    if (toolWorker.stdin) toolWorker.stdin.end();
    toolWorker.kill();
  }
});
app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
