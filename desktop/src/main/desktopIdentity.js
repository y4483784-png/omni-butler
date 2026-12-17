// Adapted from Eigent desktopIdentity.ts @ 4a628e8098e3570cec0a367668dc669f8d12b32b (Apache-2.0). See desktop/THIRD_PARTY_NOTICES.md.

const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

const INSTANCE_FILE = "desktop-instance-id";
const SECRET_FILE = "local-device-secret";
const SECRETS_FILE = "runtime-secrets.json";
const RESET_FLAG = "reset-admin-password.flag";
const PENDING_FILE = "bootstrap_password_pending";
const INSTANCE_ID = /^desk_[0-9a-f]{32}$/;
const SECRET_HEX = /^[0-9a-f]{64}$/;

const RESET_SCRIPT = `
import os, sys
try:
    import bcrypt
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import OperationalError
except Exception:
    raise SystemExit(2)
password = os.environ.get("ADMIN_PASSWORD", "")
url = os.environ.get("DATABASE_URL", "")
if not password or not url:
    raise SystemExit(3)
hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
engine = create_engine(url)
try:
    with engine.begin() as conn:
        try:
            updated = conn.execute(
                text("UPDATE users SET password_hash = :h WHERE id = 1"),
                {"h": hashed},
            ).rowcount
        except OperationalError:
            raise SystemExit(4)
        if not updated:
            conn.execute(
                text(
                    "INSERT INTO users (id, external_id, name, password_hash, is_active, is_admin) "
                    "VALUES (1, 'admin', :name, :h, 1, 1)"
                ),
                {"h": hashed, "name": "管理员"},
            )
except OperationalError:
    raise SystemExit(4)
finally:
    engine.dispose()
`;

function quoteSqlitePath(database) {
  const unreserved = /[A-Za-z0-9\-._~]/;
  const extra = new Set([" ", "+", "/"]);
  let encoded = "";
  for (const byte of Buffer.from(database, "utf8")) {
    const char = String.fromCharCode(byte);
    if (unreserved.test(char) || extra.has(char)) encoded += char;
    else encoded += `%${byte.toString(16).toUpperCase().padStart(2, "0")}`;
  }
  return `sqlite:///${encoded}`;
}

function sqliteDatabaseUrl(database) {
  return quoteSqlitePath(database);
}

function sqliteFileUrl(filePath) {
  return sqliteDatabaseUrl(path.resolve(filePath));
}

function fernetKey(randomBytes) {
  return randomBytes(32).toString("base64").replaceAll("+", "-").replaceAll("/", "_");
}

function adminPassword(randomBytes) {
  return randomBytes(15).toString("base64url");
}

function writeAtomic(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.${process.pid}.tmp`;
  const fd = fs.openSync(tmp, "w", 0o600);
  try {
    fs.writeFileSync(fd, text);
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  try {
    fs.chmodSync(tmp, 0o600);
  } catch {
    // Windows rejects POSIX modes. The file stays in the user profile.
  }
  fs.renameSync(tmp, file);
  try {
    fs.chmodSync(file, 0o600);
  } catch {
    // Same Windows limit as the temp file.
  }
}

function createExclusive(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  let fd;
  try {
    fd = fs.openSync(file, "wx", 0o600);
  } catch (error) {
    if (error && error.code === "EEXIST") return false;
    throw error;
  }
  try {
    fs.writeFileSync(fd, text);
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  try {
    fs.chmodSync(file, 0o600);
  } catch {
    // Windows rejects POSIX modes.
  }
  return true;
}

function readTrim(file) {
  try {
    return fs.readFileSync(file, "utf8").trim();
  } catch (error) {
    if (error && error.code === "ENOENT") return null;
    throw error;
  }
}

function exclusiveValue(file, pattern, create) {
  const existing = readTrim(file);
  if (existing != null && pattern.test(existing)) return existing;
  if (existing == null) {
    const created = create();
    if (createExclusive(file, `${created}\n`)) return created;
    const winner = readTrim(file);
    if (winner != null && pattern.test(winner)) return winner;
    throw new Error(`invalid ${path.basename(file)}`);
  }
  const created = create();
  writeAtomic(file, `${created}\n`);
  return created;
}

function emptySecrets(randomBytes) {
  return {
    SECRET_KEY: randomBytes(32).toString("hex"),
    CALENDAR_TOKEN_KEY: fernetKey(randomBytes),
    ERRAND_VAULT_KEY: fernetKey(randomBytes),
    ADMIN_PASSWORD: adminPassword(randomBytes),
    LLM_BASE_URL: "",
    LLM_API_KEY: "",
  };
}

function readSecrets(file) {
  const raw = readTrim(file);
  if (raw == null) return null;
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new Error("runtime-secrets.json is unreadable");
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("runtime-secrets.json is unreadable");
  }
  return parsed;
}

function pendingPath(root) {
  return path.join(root, "data", PENDING_FILE);
}

function databasePath(root) {
  return path.join(root, "data", "omni_butler.db");
}

function passwordResetCwd({ runtime, repoRoot }) {
  if (typeof runtime === "string" && runtime) return path.dirname(runtime);
  return path.join(repoRoot, "backend");
}

function defaultApplyPassword({ python, runtime, databaseUrl, password, cwd }) {
  const command = runtime || python;
  const args = runtime ? ["reset-admin-password"] : ["-c", RESET_SCRIPT];
  const result = spawnSync(command, args, {
    cwd,
    env: {
      ...process.env,
      ADMIN_PASSWORD: password,
      DATABASE_URL: databaseUrl,
    },
    encoding: "utf8",
    shell: false,
    windowsHide: true,
  });
  const status = result.status;
  if (status === 0) return { ok: true };
  if (status === 4) return { ok: true, skipped: true };
  return { ok: false, status: status == null ? 1 : status };
}

function signAction(secret, timestamp, action) {
  return crypto.createHmac("sha256", secret).update(`${timestamp}\n${action}`).digest("hex");
}

function signRecreate(secret, timestamp) {
  return signAction(secret, timestamp, "recreate");
}

function updateLlm(identity, input) {
  const current = identity.secrets;
  const baseUrl = typeof input.baseUrl === "string" ? input.baseUrl.trim() : current.LLM_BASE_URL;
  const apiKey = typeof input.apiKey === "string" ? input.apiKey.trim() : "";
  const next = { ...current, LLM_BASE_URL: baseUrl };
  if (apiKey) next.LLM_API_KEY = apiKey;
  else if (input && input.keepKey === false) next.LLM_API_KEY = "";
  writeAtomic(path.join(identity.root, SECRETS_FILE), `${JSON.stringify(next, null, 2)}\n`);
  identity.secrets = next;
  return {
    llmBaseUrl: typeof next.LLM_BASE_URL === "string" ? next.LLM_BASE_URL : "",
    apiKeySet: typeof next.LLM_API_KEY === "string" && next.LLM_API_KEY.length > 0,
  };
}

function rotateAdminPassword(identity, options = {}) {
  const randomBytes = options.randomBytes || crypto.randomBytes;
  const applyPassword = options.applyPassword || defaultApplyPassword;
  const python =
    options.python || process.env.OMNI_PYTHON || process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
  const next = adminPassword(randomBytes);
  const db = databasePath(identity.root);
  if (fs.existsSync(db)) {
    const applied = applyPassword({
      python,
      runtime: options.runtime || "",
      databaseUrl: sqliteFileUrl(db),
      password: next,
      cwd: options.backendCwd || identity.root,
    });
    if (!applied || applied.ok !== true) {
      throw new Error("admin password reset failed");
    }
  }
  const secrets = { ...identity.secrets, ADMIN_PASSWORD: next };
  writeAtomic(path.join(identity.root, SECRETS_FILE), `${JSON.stringify(secrets, null, 2)}\n`);
  identity.secrets = secrets;
  if (identity.handoff) identity.handoff = { username: "admin", password: next };
  return next;
}

function redactText(text, secrets) {
  let out = String(text);
  const values = [];
  for (const value of secrets) {
    if (typeof value === "string" && value.length >= 4) values.push(value);
  }
  values.sort((left, right) => right.length - left.length);
  for (const value of values) out = out.split(value).join("[redacted]");
  out = out.replace(/sk-[A-Za-z0-9_-]{8,}/g, "[redacted]");
  out = out.replace(/Bearer\s+\S+/gi, "Bearer [redacted]");
  return out;
}

function ensureDirs(root) {
  for (const dir of [
    root,
    path.join(root, "data"),
    path.join(root, "data", "blobs"),
    path.join(root, "data", "harness"),
    path.join(root, "data", "deliveries"),
    path.join(root, "logs"),
    path.join(root, "desktop-state"),
  ]) {
    fs.mkdirSync(dir, { recursive: true });
  }
}

function loadIdentity(root, options = {}) {
  const randomBytes = options.randomBytes || crypto.randomBytes;
  const hostname = options.hostname || os.hostname();
  const applyPassword = options.applyPassword || defaultApplyPassword;
  const python = options.python || process.env.OMNI_PYTHON || process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
  ensureDirs(root);
  const instanceId = exclusiveValue(path.join(root, INSTANCE_FILE), INSTANCE_ID, () => `desk_${randomBytes(16).toString("hex")}`);
  const deviceSecret = exclusiveValue(path.join(root, SECRET_FILE), SECRET_HEX, () => randomBytes(32).toString("hex"));
  const secretsFile = path.join(root, SECRETS_FILE);
  let secrets = readSecrets(secretsFile);
  let createdPassword = false;
  if (secrets == null) {
    secrets = emptySecrets(randomBytes);
    createdPassword = true;
  }
  for (const key of ["SECRET_KEY", "CALENDAR_TOKEN_KEY", "ERRAND_VAULT_KEY", "ADMIN_PASSWORD"]) {
    if (typeof secrets[key] !== "string" || !secrets[key]) {
      const fresh = emptySecrets(randomBytes);
      secrets[key] = fresh[key];
      if (key === "ADMIN_PASSWORD") createdPassword = true;
    }
  }
  if (typeof secrets.LLM_BASE_URL !== "string") secrets.LLM_BASE_URL = "";
  if (typeof secrets.LLM_API_KEY !== "string") secrets.LLM_API_KEY = "";

  const flag = path.join(root, RESET_FLAG);
  let rotated = false;
  if (fs.existsSync(flag)) {
    const next = adminPassword(randomBytes);
    const db = databasePath(root);
    if (fs.existsSync(db)) {
      const applied = applyPassword({
        python,
        runtime: options.runtime || "",
        databaseUrl: sqliteFileUrl(db),
        password: next,
        cwd: options.backendCwd || root,
      });
      if (!applied || applied.ok !== true) {
        throw new Error("admin password reset failed");
      }
    }
    secrets.ADMIN_PASSWORD = next;
    rotated = true;
    createdPassword = true;
  }

  writeAtomic(secretsFile, `${JSON.stringify(secrets, null, 2)}\n`);
  const marker = pendingPath(root);
  if (createdPassword) writeAtomic(marker, "1\n");
  if (rotated) {
    try {
      fs.unlinkSync(flag);
    } catch (error) {
      if (!error || error.code !== "ENOENT") throw error;
    }
  }
  const handoff = fs.existsSync(marker)
    ? { username: "admin", password: secrets.ADMIN_PASSWORD }
    : null;
  const label = String(hostname || instanceId).trim() || instanceId;
  return {
    root,
    instanceId,
    deviceSecret,
    label,
    secrets,
    handoff,
    rotated,
  };
}

function backendEnvironment(identity, options) {
  const dataDir = path.join(identity.root, "data");
  const env = {
    DESKTOP_LOCAL_MODE: "1",
    OMNI_LOCAL_DESKTOP_TOKEN: identity.deviceSecret,
    OMNI_LOCAL_DEVICE_LABEL: identity.label,
    OMNI_DESKTOP_INSTANCE_ID: identity.instanceId,
    OMNI_PORT: String(options.port),
    OMNI_DATA_DIR: dataDir,
    OMNI_AUDIT_DIR: path.join(dataDir, "harness"),
    OMNI_DELIVERY_DIR: path.join(dataDir, "deliveries"),
    LOCAL_BLOB_DIR: path.join(dataDir, "blobs"),
    DATABASE_URL: sqliteFileUrl(path.join(dataDir, "omni_butler.db")),
    STORAGE_BACKEND: "local",
    KB_ENABLED: "false",
    RAG_HYBRID_ENABLED: "false",
    RAG_RERANK_ENABLED: "false",
    VISION_OCR_ENABLED: "false",
    SANDBOX_ENABLED: "false",
    REDIS_ENABLED: "false",
    TASK_RUNNER_MODE: "inprocess",
    SECRET_KEY: identity.secrets.SECRET_KEY,
    ADMIN_USERNAME: "admin",
    ADMIN_PASSWORD: identity.secrets.ADMIN_PASSWORD,
    CALENDAR_TOKEN_KEY: identity.secrets.CALENDAR_TOKEN_KEY,
    ERRAND_VAULT_KEY: identity.secrets.ERRAND_VAULT_KEY,
    PYTHONUTF8: "1",
    PYTHONIOENCODING: "utf-8",
    PYTHONUNBUFFERED: "1",
    OMNI_PARENT_PID: String(options.parentPid),
    OMNI_DESKTOP_STATE: path.join(identity.root, "desktop-state"),
  };
  if (identity.secrets.LLM_BASE_URL) env.LLM_BASE_URL = identity.secrets.LLM_BASE_URL;
  if (identity.secrets.LLM_API_KEY) env.LLM_API_KEY = identity.secrets.LLM_API_KEY;
  if (options.frontendDist) env.FRONTEND_DIST_DIR = options.frontendDist;
  return env;
}

function workerEnvironment(identity, options) {
  const env = {
    DESKTOP_LOCAL_MODE: "1",
    OMNI_LOCAL_DESKTOP_TOKEN: identity.deviceSecret,
    OMNI_LOCAL_DEVICE_LABEL: identity.label,
    OMNI_DESKTOP_INSTANCE_ID: identity.instanceId,
    DESKTOP_API_URL: options.apiUrl,
    OMNI_DESKTOP_STATE: path.join(identity.root, "desktop-state"),
    PYTHONPATH: options.pythonPath,
    PYTHONUTF8: "1",
    PYTHONIOENCODING: "utf-8",
    PYTHONUNBUFFERED: "1",
    OMNI_PARENT_PID: String(options.parentPid),
  };
  if (options.gitBash) env.HERMES_GIT_BASH_PATH = options.gitBash;
  return env;
}

function secretValues(identity) {
  return [
    identity.deviceSecret,
    identity.secrets.SECRET_KEY,
    identity.secrets.ADMIN_PASSWORD,
    identity.secrets.CALENDAR_TOKEN_KEY,
    identity.secrets.ERRAND_VAULT_KEY,
    identity.secrets.LLM_API_KEY,
  ];
}

module.exports = {
  INSTANCE_FILE,
  SECRET_FILE,
  SECRETS_FILE,
  RESET_FLAG,
  loadIdentity,
  signAction,
  signRecreate,
  updateLlm,
  rotateAdminPassword,
  passwordResetCwd,
  sqliteDatabaseUrl,
  sqliteFileUrl,
  redactText,
  backendEnvironment,
  workerEnvironment,
  secretValues,
  adminPassword,
};
