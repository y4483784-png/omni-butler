import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  RESET_FLAG,
  loadIdentity,
  passwordResetCwd,
  rotateAdminPassword,
  sqliteFileUrl,
} from "../src/main/desktopIdentity.js";
import {
  MINGIT_SHA256,
  findMinGitBash,
  setupMinGit,
} from "../scripts/setup-mingit.mjs";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const runtimeEntry = path.join(repo, "desktop", "runtime_entry.py");

function pythonBin() {
  return process.env.OMNI_PYTHON || process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
}

test("runtime_entry py -c runs a snippet", () => {
  const result = spawnSync(pythonBin(), [runtimeEntry, "py", "-c", "print(2 + 2)"], {
    encoding: "utf8",
  });
  assert.equal(result.status, 0, result.stderr);
  assert.equal(result.stdout.trim(), "4");
});

test("runtime_entry rejects an unknown command", () => {
  const result = spawnSync(pythonBin(), [runtimeEntry, "nope"], { encoding: "utf8" });
  assert.equal(result.status, 2);
});

test("a frozen runtime makes file_operations call omni-runtime py -c", () => {
  const script = [
    "import sys",
    "from pathlib import Path",
    `root = Path(${JSON.stringify(repo)})`,
    "sys.path[:0] = [",
    '    str(root / "packages" / "hermes_basic_tools" / "vendor"),',
    '    str(root / "packages" / "hermes_basic_tools" / "shims"),',
    "]",
    "from tools.file_operations import ShellFileOperations",
    'ops = ShellFileOperations(type("Env", (), {"cwd": "/"})())',
    "sys.frozen = True",
    'sys.executable = r"C:\\Program Files\\Omni-Butler\\omni-runtime.exe"',
    "cmd = ops._python_interpreter_cmd()",
    'assert cmd == \'"C:\\Program Files\\Omni-Butler\\omni-runtime.exe" py\', cmd',
    'built = f"{cmd} -c print(1)"',
    'assert \'omni-runtime.exe" py -c\' in built, built',
  ].join("\n");
  const result = spawnSync(pythonBin(), ["-c", script], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr + result.stdout);
});

function writeRuntimeWrapper(dir) {
  const wrapper = path.join(dir, process.platform === "win32" ? "omni-runtime.cmd" : "omni-runtime");
  if (process.platform === "win32") {
    fs.writeFileSync(wrapper, `@echo off\r\n"${pythonBin()}" "${runtimeEntry}" %*\r\n`);
  } else {
    fs.writeFileSync(wrapper, `#!/bin/sh\nexec "${pythonBin()}" "${runtimeEntry}" "$@"\n`);
    fs.chmodSync(wrapper, 0o755);
  }
  return wrapper;
}

function seedAdminDatabase(db, password) {
  const created = spawnSync(
    pythonBin(),
    [
      "-c",
      "import bcrypt,sys\nfrom sqlalchemy import create_engine, text\nurl, password = sys.argv[1], sys.argv[2]\nengine = create_engine(url)\nwith engine.begin() as conn:\n    conn.execute(text('CREATE TABLE users (id INTEGER PRIMARY KEY, external_id TEXT, name TEXT, password_hash TEXT, is_active INTEGER, is_admin INTEGER)'))\n    conn.execute(text('INSERT INTO users (id, external_id, name, password_hash, is_active, is_admin) VALUES (1, \\'admin\\', \\'管理员\\', :h, 1, 1)'), {'h': bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()})\n",
      sqliteFileUrl(db),
      password,
    ],
    { encoding: "utf8" },
  );
  assert.equal(created.status, 0, created.stderr);
}

function assertAdminPassword(db, password) {
  const checked = spawnSync(
    pythonBin(),
    [
      "-c",
      "import bcrypt,sys\nfrom sqlalchemy import create_engine, text\nurl, password = sys.argv[1], sys.argv[2]\nengine = create_engine(url)\nwith engine.connect() as conn:\n    hashed = conn.execute(text('SELECT password_hash FROM users WHERE id = 1')).scalar()\nraise SystemExit(0 if bcrypt.checkpw(password.encode(), hashed.encode()) else 1)\n",
      sqliteFileUrl(db),
      password,
    ],
    { encoding: "utf8" },
  );
  assert.equal(checked.status, 0, checked.stderr);
}

test("packaged password reset uses the runtime reset-admin-password command", () => {
  const probe = spawnSync(pythonBin(), ["-c", "import bcrypt, sqlalchemy"], { encoding: "utf8" });
  if (probe.status !== 0) return;

  const root = fs.mkdtempSync(path.join(os.tmpdir(), "omni-runtime-reset-"));
  const wrapper = writeRuntimeWrapper(root);

  loadIdentity(root, { applyPassword() { return { ok: true }; } });
  const db = path.join(root, "data", "omni_butler.db");
  seedAdminDatabase(db, "old-password-value");
  fs.writeFileSync(path.join(root, RESET_FLAG), "1");
  const identity = loadIdentity(root, { runtime: wrapper, python: pythonBin(), hostname: "studio" });
  assertAdminPassword(db, identity.handoff.password);
});

test("packaged tray and startup reset use a cwd that exists without resources/backend", () => {
  const probe = spawnSync(pythonBin(), ["-c", "import bcrypt, sqlalchemy"], { encoding: "utf8" });
  if (probe.status !== 0) return;

  const packagedRoot = fs.mkdtempSync(path.join(os.tmpdir(), "omni-packaged-layout-"));
  const resources = path.join(packagedRoot, "resources");
  const runtimeDir = path.join(resources, "runtime");
  fs.mkdirSync(runtimeDir, { recursive: true });
  const missingBackend = path.join(resources, "backend");
  assert.equal(fs.existsSync(missingBackend), false);
  const wrapper = writeRuntimeWrapper(runtimeDir);
  const repoRoot = resources;
  const cwd = passwordResetCwd({ runtime: wrapper, repoRoot });
  assert.equal(fs.existsSync(cwd), true);
  assert.notEqual(cwd, missingBackend);
  assert.equal(passwordResetCwd({ runtime: "", repoRoot: "/repo" }), path.join("/repo", "backend"));

  const main = fs.readFileSync(path.join(repo, "desktop", "main.js"), "utf8");
  const tray = main.slice(main.indexOf("onResetPassword()"), main.indexOf("onExit()"));
  const boot = main.slice(main.indexOf("identity = loadIdentity"), main.indexOf("publishStart();", main.indexOf("identity = loadIdentity")));
  assert.match(tray, /passwordResetCwd\(/);
  assert.match(boot, /passwordResetCwd\(/);
  assert.equal(tray.includes('path.join(repoRoot, "backend")'), false);
  assert.equal(boot.includes('path.join(repoRoot, "backend")'), false);

  const root = fs.mkdtempSync(path.join(os.tmpdir(), "omni-packaged-reset-"));
  loadIdentity(root, { applyPassword() { return { ok: true }; } });
  const db = path.join(root, "data", "omni_butler.db");
  seedAdminDatabase(db, "old-password-value");

  fs.writeFileSync(path.join(root, RESET_FLAG), "1");
  const started = loadIdentity(root, {
    runtime: wrapper,
    python: pythonBin(),
    hostname: "studio",
    backendCwd: cwd,
  });
  assertAdminPassword(db, started.handoff.password);

  const rotated = rotateAdminPassword(started, {
    runtime: wrapper,
    python: pythonBin(),
    backendCwd: cwd,
  });
  assertAdminPassword(db, rotated);

  assert.throws(
    () => rotateAdminPassword(started, {
      runtime: wrapper,
      python: pythonBin(),
      backendCwd: missingBackend,
    }),
    /admin password reset failed/,
  );
});

test("setup-mingit verifies the pinned archive and prepares bash.exe", async (t) => {
  const archive = process.env.OMNI_MINGIT_ARCHIVE || "/tmp/mingit-check/MinGit-2.55.0.3-64-bit.zip";
  if (!fs.existsSync(archive)) {
    t.skip("MinGit archive is not available in this environment");
    return;
  }
  const outputDir = fs.mkdtempSync(path.join(os.tmpdir(), "omni-mingit-"));
  const previous = process.env.OMNI_MINGIT_ARCHIVE;
  process.env.OMNI_MINGIT_ARCHIVE = archive;
  try {
    const result = await setupMinGit({ required: true, outputDir });
    assert.equal(result.skipped, false);
    assert.ok(result.bashPath);
    assert.equal(fs.existsSync(result.bashPath), true);
    assert.equal(fs.existsSync(path.join(outputDir, "cmd", "git.exe")), true);
    assert.equal(fs.existsSync(path.join(outputDir, "dev", "shm")), true);
    assert.equal(fs.existsSync(path.join(outputDir, "usr", "share", "man")), false);
    assert.equal(findMinGitBash(outputDir), result.bashPath);
    const marker = fs.readFileSync(path.join(outputDir, ".omni-mingit-version"), "utf8").trim();
    assert.equal(marker, "2.55.0.3");
    const again = await setupMinGit({ required: true, outputDir });
    assert.equal(again.bashPath, result.bashPath);
  } finally {
    if (previous == null) delete process.env.OMNI_MINGIT_ARCHIVE;
    else process.env.OMNI_MINGIT_ARCHIVE = previous;
  }
});

test("setup-mingit rejects a checksum mismatch", async () => {
  const outputDir = fs.mkdtempSync(path.join(os.tmpdir(), "omni-mingit-bad-"));
  const archive = path.join(outputDir, "bad.zip");
  fs.writeFileSync(archive, "not-mingit");
  const previous = process.env.OMNI_MINGIT_ARCHIVE;
  process.env.OMNI_MINGIT_ARCHIVE = archive;
  try {
    await assert.rejects(() => setupMinGit({ required: true, outputDir }), /checksum mismatch/);
  } finally {
    if (previous == null) delete process.env.OMNI_MINGIT_ARCHIVE;
    else process.env.OMNI_MINGIT_ARCHIVE = previous;
  }
  assert.equal(MINGIT_SHA256.length, 64);
});

test("the packaging contract script accepts the win-9 files", () => {
  const result = spawnSync(process.execPath, [path.join(repo, "desktop", "scripts", "check-desktop-packaging.mjs")], {
    encoding: "utf8",
  });
  assert.equal(result.status, 0, result.stderr + result.stdout);
});
