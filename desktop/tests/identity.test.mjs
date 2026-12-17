import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { spawnSync } from "node:child_process";

import {
  RESET_FLAG,
  adminPassword,
  backendEnvironment,
  loadIdentity,
  redactText,
  rotateAdminPassword,
  signRecreate,
  sqliteDatabaseUrl,
  sqliteFileUrl,
  updateLlm,
  workerEnvironment,
} from "../src/main/desktopIdentity.js";
import { publicDesktopSettings } from "../src/main/settingsStore.js";

function tempRoot() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "omni-identity-"));
}

test("the first load creates a stable id, secret, and 20 character password", () => {
  const root = tempRoot();
  const first = loadIdentity(root, { hostname: "studio", applyPassword() { throw new Error("no reset"); } });
  assert.match(first.instanceId, /^desk_[0-9a-f]{32}$/);
  assert.match(first.deviceSecret, /^[0-9a-f]{64}$/);
  assert.equal(first.handoff.username, "admin");
  assert.match(first.handoff.password, /^[A-Za-z0-9_-]{20}$/);
  assert.equal(adminPassword(crypto.randomBytes).length, 20);
  const mode = fs.statSync(path.join(root, "local-device-secret")).mode & 0o777;
  if (process.platform !== "win32") assert.equal(mode, 0o600);
  const second = loadIdentity(root, { hostname: "studio", applyPassword() { throw new Error("no reset"); } });
  assert.equal(second.instanceId, first.instanceId);
  assert.equal(second.deviceSecret, first.deviceSecret);
  assert.equal(second.handoff.password, first.handoff.password);
  fs.rmSync(path.join(root, "data", "bootstrap_password_pending"));
  const afterLogin = loadIdentity(root, { hostname: "studio", applyPassword() { throw new Error("no reset"); } });
  assert.equal(afterLogin.handoff, null);
});

test("a reset flag rotates the password and updates an existing database", () => {
  const root = tempRoot();
  const first = loadIdentity(root, { applyPassword() { return { ok: true }; } });
  fs.writeFileSync(path.join(root, RESET_FLAG), "1");
  fs.writeFileSync(path.join(root, "data", "omni_butler.db"), "");
  const seen = [];
  const rotated = loadIdentity(root, {
    applyPassword(input) {
      seen.push(input.password);
      return { ok: true };
    },
  });
  assert.equal(seen.length, 1);
  assert.equal(seen[0], rotated.handoff.password);
  assert.notEqual(rotated.handoff.password, first.handoff.password);
  assert.equal(fs.existsSync(path.join(root, RESET_FLAG)), false);
  assert.equal(rotated.rotated, true);
});

test("a failed reset leaves the flag in place", () => {
  const root = tempRoot();
  loadIdentity(root, { applyPassword() { return { ok: true }; } });
  fs.writeFileSync(path.join(root, RESET_FLAG), "1");
  fs.writeFileSync(path.join(root, "data", "omni_butler.db"), "");
  assert.throws(
    () => loadIdentity(root, { applyPassword() { return { ok: false, status: 2 }; } }),
    /admin password reset failed/,
  );
  assert.equal(fs.existsSync(path.join(root, RESET_FLAG)), true);
});

test("sqlite urls round trip the same characters SQLAlchemy quotes", () => {
  assert.equal(
    sqliteFileUrl("/tmp/omni data/中文/omni_butler.db"),
    "sqlite:////tmp/omni data/%E4%B8%AD%E6%96%87/omni_butler.db",
  );
  const windows = "C:\\Users\\张三\\Omni Butler\\omni_butler.db";
  assert.equal(
    sqliteDatabaseUrl(windows),
    "sqlite:///C%3A%5CUsers%5C%E5%BC%A0%E4%B8%89%5COmni Butler%5Comni_butler.db",
  );
});

test("the recreate signature matches the backend HMAC and logs hide secrets", () => {
  assert.equal(signRecreate("secret", "100"), "a97bd1c16eaef061e11d68b31f91ec797864e06419ea00a83f6e4bb9eb83a151");
  const hidden = redactText("pw secret sk-abcdefghijklmnopqrstuvwxyz Bearer tok", ["secret"]);
  assert.equal(hidden.includes("secret"), false);
  assert.match(hidden, /\[redacted\]/);
  assert.equal(hidden.includes("sk-abcdefghijklmnopqrstuvwxyz"), false);
});

test("the worker environment does not receive the admin password", () => {
  const root = tempRoot();
  const identity = loadIdentity(root, { applyPassword() { return { ok: true }; } });
  const backend = backendEnvironment(identity, { port: 4311, parentPid: 9 });
  assert.equal(backend.DESKTOP_LOCAL_MODE, "1");
  assert.equal(backend.OMNI_PORT, "4311");
  assert.equal(backend.ADMIN_PASSWORD, identity.secrets.ADMIN_PASSWORD);
  assert.equal(backend.STORAGE_BACKEND, "local");
  assert.equal(backend.KB_ENABLED, "false");
  assert.equal(JSON.stringify(backend).includes("5173"), false);
  assert.equal(JSON.stringify(backend).includes("8001"), false);
  const worker = workerEnvironment(identity, {
    apiUrl: "http://127.0.0.1:4311",
    parentPid: 9,
    pythonPath: "/repo",
  });
  assert.equal(worker.OMNI_LOCAL_DESKTOP_TOKEN, identity.deviceSecret);
  assert.equal("ADMIN_PASSWORD" in worker, false);
  assert.equal("SECRET_KEY" in worker, false);
  assert.equal(worker.DESKTOP_API_URL, "http://127.0.0.1:4311");
});

test("an existing database password is replaced by the flag path", () => {
  const probe = spawnSync("python3", ["-c", "import bcrypt, sqlalchemy"], { encoding: "utf8" });
  if (probe.status !== 0) {
    return;
  }
  const root = tempRoot();
  const db = path.join(root, "data", "omni_butler.db");
  fs.mkdirSync(path.dirname(db), { recursive: true });
  const created = spawnSync(
    "python3",
    [
      "-c",
      "import bcrypt,sys\nfrom sqlalchemy import create_engine, text\nurl, password = sys.argv[1], sys.argv[2]\nengine = create_engine(url)\nwith engine.begin() as conn:\n    conn.execute(text('CREATE TABLE users (id INTEGER PRIMARY KEY, external_id TEXT, name TEXT, password_hash TEXT, is_active INTEGER, is_admin INTEGER)'))\n    conn.execute(text('INSERT INTO users (id, external_id, name, password_hash, is_active, is_admin) VALUES (1, \\'admin\\', \\'管理员\\', :h, 1, 1)'), {'h': bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()})\n",
      sqliteFileUrl(db),
      "old-password-value",
    ],
    { encoding: "utf8" },
  );
  assert.equal(created.status, 0, created.stderr);
  fs.writeFileSync(path.join(root, RESET_FLAG), "1");
  const identity = loadIdentity(root, { python: "python3", hostname: "studio" });
  const checked = spawnSync(
    "python3",
    [
      "-c",
      "import bcrypt,sys\nfrom sqlalchemy import create_engine, text\nurl, password = sys.argv[1], sys.argv[2]\nengine = create_engine(url)\nwith engine.connect() as conn:\n    hashed = conn.execute(text('SELECT password_hash FROM users WHERE id = 1')).scalar()\nraise SystemExit(0 if bcrypt.checkpw(password.encode(), hashed.encode()) else 1)\n",
      sqliteFileUrl(db),
      identity.handoff.password,
    ],
    { encoding: "utf8" },
  );
  assert.equal(checked.status, 0, checked.stderr);
});

test("llm settings stay in the secrets file and out of the page view", () => {
  const root = tempRoot();
  const identity = loadIdentity(root, { applyPassword() { return { ok: true }; } });
  const secret = "sk-settings-only-value";
  const saved = updateLlm(identity, { baseUrl: " https://llm.example/v1 ", apiKey: secret });
  assert.equal(saved.llmBaseUrl, "https://llm.example/v1");
  assert.equal(saved.apiKeySet, true);
  assert.equal(JSON.stringify(saved).includes(secret), false);
  const kept = updateLlm(identity, { baseUrl: "https://llm.example/v1", apiKey: "" });
  assert.equal(kept.apiKeySet, true);
  const file = fs.readFileSync(path.join(root, "runtime-secrets.json"), "utf8");
  assert.equal(file.includes(secret), true);
  const view = publicDesktopSettings({
    stored: { openAtLogin: false, notifications: true },
    secrets: identity.secrets,
    version: "0.1.0",
  });
  assert.equal(JSON.stringify(view).includes(secret), false);
  const env = backendEnvironment(identity, { port: 9, parentPid: 1 });
  assert.equal(env.LLM_BASE_URL, "https://llm.example/v1");
  assert.equal(env.LLM_API_KEY, secret);
});

test("tray password reset rotates the stored password and keeps the old one when apply fails", () => {
  const root = tempRoot();
  const identity = loadIdentity(root, { applyPassword() { return { ok: true }; } });
  fs.writeFileSync(path.join(root, "data", "omni_butler.db"), "");
  const original = identity.secrets.ADMIN_PASSWORD;
  assert.throws(
    () => rotateAdminPassword(identity, { applyPassword() { return { ok: false }; } }),
    /admin password reset failed/,
  );
  assert.equal(identity.secrets.ADMIN_PASSWORD, original);
  const seen = [];
  const next = rotateAdminPassword(identity, {
    applyPassword(input) {
      seen.push(input.password);
      return { ok: true };
    },
  });
  assert.equal(seen[0], next);
  assert.notEqual(next, original);
  assert.equal(identity.secrets.ADMIN_PASSWORD, next);
  assert.match(next, /^[A-Za-z0-9_-]{20}$/);
});
