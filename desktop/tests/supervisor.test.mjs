import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import {
  allocateLoopbackPort,
  appendCappedLog,
  createBackendSupervisor,
  createLineBuffer,
  healthLooksLikeOmni,
  terminateChild,
} from "../src/main/backendSupervisor.js";
import { bundledGitBash, createWorkerSupervisor } from "../src/main/workerSupervisor.js";
import { activateExistingWindow, createSingleInstance } from "../src/main/singleInstance.js";
import { startPresentation } from "../src/main/startWindow.js";

function createClock() {
  let now = 0;
  const queue = [];
  return {
    now: () => now,
    schedule(fn, ms) {
      const item = { at: now + ms, fn, cancelled: false };
      queue.push(item);
      return () => {
        item.cancelled = true;
      };
    },
    async advance(ms) {
      const target = now + ms;
      for (;;) {
        const pending = queue
          .filter((item) => !item.cancelled && item.at <= target)
          .sort((left, right) => left.at - right.at);
        if (pending.length === 0) break;
        const next = pending[0];
        now = next.at;
        next.cancelled = true;
        await next.fn();
      }
      now = target;
    },
  };
}

function fakeChild(pid) {
  const handlers = { exit: [], error: [], data: [] };
  return {
    pid,
    killed: false,
    exitCode: null,
    stdin: {
      writable: true,
      chunks: [],
      write(text) {
        this.chunks.push(text);
      },
      end() {
        this.writable = false;
      },
    },
    stdout: {
      on(event, fn) {
        if (event === "data") handlers.data.push(fn);
      },
    },
    stderr: { on() {} },
    on(event, fn) {
      handlers[event].push(fn);
    },
    once(event, fn) {
      const wrap = (...args) => {
        const list = handlers[event];
        const index = list.indexOf(wrap);
        if (index >= 0) list.splice(index, 1);
        fn(...args);
      };
      handlers[event].push(wrap);
    },
    emit(event, ...args) {
      if (event === "exit") this.exitCode = args[0];
      for (const fn of [...(handlers[event] || [])]) fn(...args);
    },
    push(chunk) {
      for (const fn of handlers.data) fn(chunk);
    },
  };
}

function backendHarness() {
  const clock = createClock();
  const spawned = [];
  const kills = [];
  let healthOk = false;
  const supervisor = createBackendSupervisor({
    now: () => clock.now(),
    schedule: clock.schedule,
    allocatePort: async () => 4311,
    health: async () => healthOk,
    commandFor: (port) => ({ command: "python3", args: ["-m", "uvicorn"], cwd: "/backend", env: { OMNI_PORT: String(port) } }),
    spawn() {
      const child = fakeChild(spawned.length + 1);
      spawned.push(child);
      return child;
    },
    terminate: async (options) => {
      kills.push({ tree: options.tree, graceMs: options.graceMs });
    },
    redact: (line) => line.replaceAll("secret-value", "[redacted]"),
  });
  return {
    clock,
    spawned,
    kills,
    supervisor,
    setHealth(value) {
      healthOk = value;
    },
  };
}

test("a slow start keeps the live backend", async () => {
  const harness = backendHarness();
  await harness.supervisor.start();
  await harness.clock.advance(50_000);
  assert.equal(harness.spawned.length, 1);
  assert.equal(harness.kills.length, 0);
  assert.equal(harness.supervisor.phase(), "starting");
});

test("three quick failures stop and a stable minute clears the count", async () => {
  const harness = backendHarness();
  harness.setHealth(true);
  await harness.supervisor.start();
  await harness.clock.advance(150);
  assert.equal(harness.supervisor.phase(), "ready");
  harness.spawned[0].emit("exit", 1);
  assert.equal(harness.supervisor.phase(), "backingOff");
  await harness.clock.advance(1000);
  await harness.clock.advance(150);
  harness.spawned[1].emit("exit", 1);
  await harness.clock.advance(2000);
  await harness.clock.advance(150);
  harness.spawned[2].emit("exit", 1);
  assert.equal(harness.supervisor.phase(), "failed");
  await harness.clock.advance(10_000);
  assert.equal(harness.spawned.length, 3);

  const stable = backendHarness();
  stable.setHealth(true);
  await stable.supervisor.start();
  await stable.clock.advance(150);
  await stable.clock.advance(60_000);
  stable.spawned[0].emit("exit", 1);
  await stable.clock.advance(999);
  assert.equal(stable.spawned.length, 1);
  await stable.clock.advance(1);
  assert.equal(stable.spawned.length, 2);
});

test("health requires the Omni-Butler app field", () => {
  assert.equal(healthLooksLikeOmni({ status: "ok", app: "Omni-Butler" }), true);
  assert.equal(healthLooksLikeOmni({ status: "ok", app: "other" }), false);
  assert.equal(healthLooksLikeOmni(null), false);
});

test("log lines survive a split utf-8 character and drop secrets", () => {
  const lines = [];
  const buffer = createLineBuffer((line) => lines.push(line));
  const bytes = Buffer.from("中文 secret-value\n", "utf8");
  buffer.push(bytes.subarray(0, 1));
  buffer.push(bytes.subarray(1));
  assert.deepEqual(lines, ["中文 secret-value"]);
  const file = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "omni-log-")), "backend.log");
  appendCappedLog(file, "secret-value", { maxBytes: 8, keep: 3 });
  appendCappedLog(file, "next-line", { maxBytes: 8, keep: 3 });
  assert.equal(fs.readFileSync(file, "utf8").includes("next-line"), true);
  assert.equal(fs.existsSync(`${file}.1`), true);
});

test("restart kills one pid and quit kills the tree on Windows", async () => {
  const child = fakeChild(4);
  const calls = [];
  const restarted = await terminateChild({
    child,
    tree: false,
    graceMs: 2000,
    platform: "win32",
    spawnImpl(command, args) {
      calls.push([command, args]);
    },
    wait: async () => {},
  });
  assert.equal(restarted.killed, true);
  assert.deepEqual(calls[0], ["taskkill", ["/pid", "4", "/f"]]);

  const quitting = fakeChild(5);
  const quitCalls = [];
  await terminateChild({
    child: quitting,
    tree: true,
    graceMs: 5000,
    platform: "win32",
    spawnImpl(command, args) {
      quitCalls.push([command, args]);
    },
    wait: async () => {},
  });
  assert.deepEqual(quitCalls[0], ["taskkill", ["/pid", "5", "/f", "/t"]]);

  const polite = fakeChild(6);
  polite.stdin.end = function end() {
    this.writable = false;
    polite.emit("exit", 0);
  };
  const politeCalls = [];
  const result = await terminateChild({
    child: polite,
    tree: true,
    graceMs: 5000,
    platform: "win32",
    spawnImpl() {
      politeCalls.push("kill");
    },
    wait: async () => {},
  });
  assert.equal(result.killed, false);
  assert.deepEqual(politeCalls, []);
});

test("a revoked worker stays up and is not restarted", async () => {
  const clock = createClock();
  const spawned = [];
  const kills = [];
  const supervisor = createWorkerSupervisor({
    now: () => clock.now(),
    schedule: clock.schedule,
    spec: () => ({ command: "python3", args: ["-m", "desktop.tool_worker"], cwd: "/repo", env: {} }),
    spawn() {
      const child = fakeChild(spawned.length + 1);
      spawned.push(child);
      return child;
    },
    terminate: async (options) => {
      kills.push({ tree: options.tree, graceMs: options.graceMs });
    },
  });
  await supervisor.start();
  spawned[0].push(Buffer.from(`${JSON.stringify({ kind: "device", state: "paused_revoked" })}\n`));
  assert.equal(supervisor.phase(), "pausedRevoked");
  await supervisor.stopForRestart();
  assert.equal(kills.at(-1).tree, false);
  assert.equal(kills.at(-1).graceMs, 2000);
  await supervisor.start();
  spawned[1].push(Buffer.from(`${JSON.stringify({ kind: "device", state: "paused_revoked" })}\n`));
  spawned[1].emit("exit", 1);
  await clock.advance(10_000);
  assert.equal(spawned.length, 2);
  await supervisor.start();
  await supervisor.stopAllForQuit();
  assert.equal(kills.at(-1).tree, true);
  assert.equal(kills.at(-1).graceMs, 5000);
});

test("worker failures back off and then stop", async () => {
  const clock = createClock();
  const spawned = [];
  const supervisor = createWorkerSupervisor({
    now: () => clock.now(),
    schedule: clock.schedule,
    spec: () => ({ command: "python3", args: ["-m", "desktop.tool_worker"], cwd: "/repo", env: {} }),
    spawn() {
      const child = fakeChild(spawned.length + 1);
      spawned.push(child);
      return child;
    },
    terminate: async () => {},
  });
  await supervisor.start();
  spawned[0].emit("exit", 1);
  await clock.advance(1000);
  spawned[1].emit("exit", 1);
  await clock.advance(2000);
  spawned[2].emit("exit", 1);
  assert.equal(supervisor.phase(), "failed");
  await clock.advance(10_000);
  assert.equal(spawned.length, 3);
});

test("the loopback allocator returns a free port", async () => {
  const port = await allocateLoopbackPort();
  assert.equal(typeof port, "number");
  assert.ok(port > 0);
});

test("single instance release is idempotent and focuses the live window", () => {
  let releases = 0;
  const held = createSingleInstance({
    requestSingleInstanceLock: () => false,
    releaseSingleInstanceLock() {
      releases += 1;
    },
  });
  assert.equal(held.acquire(), false);
  assert.equal(held.release(), false);
  assert.equal(releases, 0);
  const owned = createSingleInstance({
    requestSingleInstanceLock: () => true,
    hasSingleInstanceLock: () => releases === 0,
    releaseSingleInstanceLock() {
      releases += 1;
    },
  });
  assert.equal(owned.acquire(), true);
  assert.equal(owned.release(), true);
  assert.equal(owned.release(), false);
  assert.equal(releases, 1);
  const calls = [];
  const win = {
    isDestroyed: () => false,
    isFocused: () => false,
    setSkipTaskbar() {
      calls.push("skip");
    },
    restore() {
      calls.push("restore");
    },
    show() {
      calls.push("show");
    },
    focus() {
      calls.push("focus");
    },
  };
  assert.equal(activateExistingWindow([null, win]), true);
  assert.deepEqual(calls, ["skip", "restore", "show", "focus"]);
  assert.equal(activateExistingWindow([{ isDestroyed: () => true }]), false);
});

test("a 50 second wait does not ask to kill the backend", () => {
  const slow = startPresentation({ elapsedMs: 50_000, failed: false, dismissedSlow: false });
  assert.equal(slow.killBackend, false);
  assert.equal(slow.mode, "slow");
  assert.ok(slow.actions.includes("wait"));
  const hint = startPresentation({ elapsedMs: 8_000, failed: false, dismissedSlow: false });
  assert.equal(hint.hint, "首次启动耗时较长，正在继续初始化...");
  const failed = startPresentation({ elapsedMs: 1_000, failed: true, dismissedSlow: false });
  assert.deepEqual(failed.actions, ["retry", "logs", "quit"]);
  assert.equal(failed.killBackend, false);
});

test("bundled git bash prefers the usr bin path", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "omni-bash-"));
  const preferred = path.join(root, "mingit", "usr", "bin", "bash.exe");
  fs.mkdirSync(path.dirname(preferred), { recursive: true });
  fs.writeFileSync(preferred, "");
  assert.equal(bundledGitBash(root), preferred);
  assert.equal(bundledGitBash(path.join(root, "missing")), "");
});

test("the shell source keeps the confirm path and drops enrollment", () => {
  const desktop = path.join(import.meta.dirname, "..");
  const main = fs.readFileSync(path.join(desktop, "main.js"), "utf8");
  const preload = fs.readFileSync(path.join(desktop, "preload.js"), "utf8");
  const handler = main.indexOf('ipcMain.handle("desktop-confirm"');
  const call = main.indexOf("confirmViaWorker(parsed)", handler);
  assert.ok(handler >= 0 && call > handler);
  assert.match(main, /desktop\.tool_worker/);
  assert.match(main, /stdin\.write/);
  assert.equal(main.includes("os.kill"), false);
  assert.match(main, /width: 1280/);
  assert.match(main, /height: 820/);
  assert.match(main, /minWidth: 860/);
  assert.match(main, /minHeight: 580/);
  assert.equal(main.includes("taskkill"), false);
  assert.equal(main.includes("5173"), false);
  assert.equal(main.includes("8001"), false);
  assert.equal(main.includes("enrollOnce"), false);
  assert.equal(main.includes("enrollIfNeeded"), false);
  assert.equal(main.includes("package-token"), false);
  assert.equal(main.includes("process.env.DESKTOP_PACKAGE_TOKEN"), false);
  assert.ok(main.indexOf("desktop-propose") < main.indexOf('ipcMain.handle("desktop-confirm"'));
  assert.match(preload, /\[data-mode='desktop'\]/);
  assert.match(preload, /recreateLocalDevice/);
  assert.match(preload, /desktop-recreate/);
  assert.match(preload, /contextBridge/);
  for (const secret of ["OMNI_LOCAL_DESKTOP_TOKEN", "ADMIN_PASSWORD", "runtime-secrets", "local-device-secret"]) {
    assert.equal(preload.includes(secret), false, secret);
  }
  assert.equal(preload.includes("shell.openPath"), false);
});
