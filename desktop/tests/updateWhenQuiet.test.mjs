import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import {
  canDownloadUpdates,
  createDesktopUpdater,
  resolveFeed,
} from "../src/main/autoUpdater.js";
import { trayMenuTemplate } from "../src/main/trayManager.js";
import {
  HOLD_TTL_MS,
  QUIET_TRIES,
  WAIT_CEILING_MS,
  createQuietInstaller,
  createQuietRecord,
  reopenedOutOfSight,
  userAway,
  workerIdle,
} from "../src/main/updateWhenQuiet.js";

function tempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "omni-quiet-"));
}

function fakeClock(start = 1_000_000) {
  let now = start;
  return {
    now: () => now,
    advance(ms) {
      now += ms;
    },
  };
}

function busyBody({ hard = {}, waiting = [] } = {}) {
  const snapshot = {
    chat_streams: 0,
    running_tasks: 0,
    active_jobs: 0,
    maintenance_locked: false,
    desktop_work: 0,
    unknown_claims: 0,
    ...hard,
  };
  const hardBusy = (
    snapshot.chat_streams > 0 ||
    snapshot.running_tasks > 0 ||
    snapshot.active_jobs > 0 ||
    snapshot.maintenance_locked === true ||
    snapshot.desktop_work > 0 ||
    snapshot.unknown_claims > 0
  );
  const waitBusy = waiting.some((item) => item.blocks === true);
  return {
    busy: hardBusy || waitBusy,
    hard: snapshot,
    waiting,
    wait_ceiling_ms: WAIT_CEILING_MS,
  };
}

function harness(overrides = {}) {
  const clock = overrides.clock || fakeClock();
  const root = overrides.root || tempDir();
  const record = createQuietRecord(path.join(root, "update-when-quiet.json"));
  const calls = [];
  let busy = overrides.busy || busyBody();
  let holdCount = 0;
  const updater = {
    ready: () => ({ version: "0.1.1", sha512ok: true }),
    quitAndInstall(silent, force) {
      calls.push(["install", silent, force]);
      return true;
    },
    markSilentBlocked(reason) {
      calls.push(["fallback", reason]);
    },
  };
  const installer = createQuietInstaller({
    now: clock.now,
    record,
    updater,
    canInstall: () => true,
    currentVersion: () => "0.1.0",
    fetchBusy: async () => (typeof overrides.fetchBusy === "function" ? overrides.fetchBusy(clock) : busy),
    workerIdle: () => overrides.workerIdle !== false,
    hasDraft: async () => overrides.hasDraft === true,
    userAway: async () => overrides.userAway !== false,
    windowVisible: () => overrides.windowVisible === true,
    holdForUpdate: async () => {
      holdCount += 1;
      calls.push(["hold", holdCount]);
      if (typeof overrides.holdForUpdate === "function") return overrides.holdForUpdate(clock, holdCount);
      return { hold_token: `tok-${holdCount}`, ttl_seconds: 60 };
    },
    releaseHold: async (token) => {
      calls.push(["release", token]);
      if (typeof overrides.releaseHold === "function") return overrides.releaseHold(token);
      return true;
    },
    releaseLock: () => {
      calls.push(["unlock"]);
    },
    stopAllForQuit: async () => {
      calls.push(["stop"]);
    },
    silentBlocked: overrides.silentBlocked === true,
    ...overrides.deps,
  });
  return {
    clock,
    record,
    calls,
    installer,
    setBusy(next) {
      busy = next;
    },
  };
}

test("hard blockers defer a quiet install until the backend is idle", async () => {
  const run = harness({
    busy: busyBody({ hard: { running_tasks: 1 } }),
  });
  const deferred = await run.installer.look();
  assert.equal(deferred.started, false);
  assert.equal(deferred.reason, "busy");
  assert.equal(run.calls.some((item) => item[0] === "install"), false);
  run.setBusy(busyBody());
  const started = await run.installer.look();
  assert.equal(started.started, true);
  assert.deepEqual(run.calls.filter((item) => item[0] === "install"), [["install", true, true]]);
  assert.equal(run.calls.some((item) => item[0] === "unlock"), true);
  assert.equal(run.calls.some((item) => item[0] === "stop"), true);
});

test("waiting_person stops blocking after the 30 minute ceiling", async () => {
  const clock = fakeClock();
  const firstSeen = clock.now();
  const run = harness({
    clock,
    fetchBusy(fake) {
      const age = fake.now() - firstSeen;
      return busyBody({
        waiting: [{ kind: "waiting_person", id: 7, age_ms: age, blocks: age < WAIT_CEILING_MS }],
      });
    },
  });
  const early = await run.installer.look();
  assert.equal(early.started, false);
  assert.equal(early.reason, "busy");
  clock.advance(WAIT_CEILING_MS - 1);
  const still = await run.installer.look();
  assert.equal(still.started, false);
  clock.advance(1);
  const released = await run.installer.look();
  assert.equal(released.started, true);
});

test("restart and update asks before interrupting active work, and interrupt installs now", async () => {
  const run = harness({
    busy: busyBody({ hard: { chat_streams: 1 } }),
    userAway: false,
  });
  const asked = await run.installer.restartAndUpdate({ interrupt: false });
  assert.equal(asked.started, false);
  assert.equal(asked.needsConfirm, true);
  assert.equal(run.calls.some((item) => item[0] === "install"), false);
  const forced = await run.installer.restartAndUpdate({ interrupt: true });
  assert.equal(forced.started, true);
  assert.deepEqual(run.calls.filter((item) => item[0] === "install"), [["install", true, true]]);
});

test("a hold older than 60 seconds is released and does not install", async () => {
  const clock = fakeClock();
  let granted = false;
  const run = harness({
    clock,
    fetchBusy() {
      if (granted) clock.advance(HOLD_TTL_MS);
      return busyBody();
    },
    holdForUpdate() {
      granted = true;
      return { hold_token: "stale", ttl_seconds: 60 };
    },
  });
  const result = await run.installer.look();
  assert.equal(result.started, false);
  assert.equal(result.reason, "hold-ttl");
  assert.deepEqual(run.calls.filter((item) => item[0] === "release"), [["release", "stale"]]);
  assert.equal(run.calls.some((item) => item[0] === "install"), false);
});

test("hold contention rolls back without installing", async () => {
  const run = harness({
    holdForUpdate: async () => null,
  });
  const missed = await run.installer.look();
  assert.equal(missed.started, false);
  assert.equal(missed.reason, "hold-contention");
  assert.equal(run.calls.some((item) => item[0] === "install"), false);
  assert.equal(run.calls.some((item) => item[0] === "release"), false);

  let held = false;
  const raced = harness({
    fetchBusy() {
      if (held) return busyBody({ hard: { unknown_claims: 1 } });
      return busyBody();
    },
    holdForUpdate() {
      held = true;
      return { hold_token: "tok-1", ttl_seconds: 60 };
    },
  });
  const rolled = await raced.installer.look();
  assert.equal(rolled.started, false);
  assert.equal(rolled.reason, "busy");
  assert.deepEqual(raced.calls.filter((item) => item[0] === "release"), [["release", "tok-1"]]);
  assert.equal(raced.calls.some((item) => item[0] === "install"), false);
});

test("three failed quiet tries stop automatic installs of that version", async () => {
  const run = harness({
    deps: {
      updater: {
        ready: () => ({ version: "0.1.1", sha512ok: true }),
        quitAndInstall() {
          throw new Error("nsis blocked");
        },
        markSilentBlocked() {},
      },
    },
  });
  for (let i = 0; i < QUIET_TRIES; i += 1) {
    const attempt = await run.installer.look();
    assert.equal(attempt.started, false);
  }
  assert.equal(run.record.read().tries, QUIET_TRIES);
  const blocked = await run.installer.look();
  assert.equal(blocked.started, false);
  assert.equal(blocked.reason, "tried-enough");
  const ready = harness();
  ready.record.write({ v: 1, from: "0.1.0", to: "0.1.1", tries: QUIET_TRIES });
  const manual = await ready.installer.restartAndUpdate({ interrupt: true });
  assert.equal(manual.started, true);
});

test("unpackaged and ZIP builds without .installer-channel do not download or install", async () => {
  const exe = path.join(tempDir(), "Omni-Butler.exe");
  fs.writeFileSync(exe, "");
  assert.equal(canDownloadUpdates({ packaged: false, execPath: exe, existsSync: fs.existsSync }), false);
  assert.equal(canDownloadUpdates({ packaged: true, execPath: exe, existsSync: fs.existsSync }), false);
  fs.writeFileSync(path.join(path.dirname(exe), ".installer-channel"), "nsis");
  assert.equal(canDownloadUpdates({ packaged: true, execPath: exe, existsSync: fs.existsSync }), true);

  const checks = [];
  const updater = createDesktopUpdater({
    packaged: false,
    execPath: exe,
    skipElectron: true,
    autoUpdater: {
      checkForUpdates() {
        checks.push("check");
      },
      setFeedURL() {},
      on() {},
    },
    now: () => 1,
    schedule: () => () => {},
  });
  const status = await updater.check({ manual: true });
  assert.equal(status.updateState, "idle");
  assert.equal(checks.length, 0);
  assert.equal(updater.quitAndInstall(true, true), false);

  const zip = createDesktopUpdater({
    packaged: true,
    execPath: path.join(tempDir(), "Omni-Butler.exe"),
    existsSync: () => false,
    skipElectron: true,
    autoUpdater: {
      checkForUpdates() {
        checks.push("zip");
      },
      setFeedURL() {},
      on() {},
    },
    schedule: () => () => {},
  });
  zip.start();
  await zip.check({ manual: true });
  assert.equal(checks.includes("zip"), false);
});

test("SHA512 readiness is required before a download counts as ready", async () => {
  const root = tempDir();
  const exe = path.join(root, "Omni-Butler.exe");
  fs.writeFileSync(exe, "");
  fs.writeFileSync(path.join(root, ".installer-channel"), "nsis");
  const listeners = {};
  const fake = {
    autoDownload: false,
    autoInstallOnAppQuit: true,
    setFeedURL() {},
    on(event, handler) {
      listeners[event] = handler;
    },
    async checkForUpdates() {
      listeners["update-available"]?.({ version: "0.1.1" });
    },
    quitAndInstall() {},
  };
  const updater = createDesktopUpdater({
    packaged: true,
    execPath: exe,
    skipElectron: true,
    autoUpdater: fake,
    now: () => Date.parse("2026-12-17T00:00:00.000Z"),
    schedule: () => () => {},
  });
  updater.start();
  await updater.check();
  assert.equal(updater.status().updateState, "available");
  assert.equal(updater.ready(), null);
  listeners["update-downloaded"]({ version: "0.1.1" });
  assert.equal(updater.status().updateState, "ready");
  assert.deepEqual(updater.ready(), { version: "0.1.1", sha512ok: true });
  listeners["update-available"]({ version: "0.1.1" });
  assert.equal(updater.status().updateState, "ready");
  assert.equal(fake.autoDownload, true);
  assert.equal(fake.autoInstallOnAppQuit, false);
});

test("the default feed is GitHub Releases and OMNI_UPDATE_FEED_URL switches to generic HTTP", () => {
  assert.deepEqual(resolveFeed({ env: {}, settings: {} }), {
    provider: "github",
    owner: "y4483784-png",
    repo: "omni-butler",
  });
  assert.deepEqual(resolveFeed({ env: { OMNI_UPDATE_FEED_URL: "http://127.0.0.1:9/feed" } }), {
    provider: "generic",
    url: "http://127.0.0.1:9/feed",
  });
});

test("tool worker files, drafts, and a hidden window decide quietness", () => {
  const root = tempDir();
  assert.equal(workerIdle(root), true);
  fs.mkdirSync(path.join(root, "inflight"));
  fs.writeFileSync(path.join(root, "inflight", "job.json"), "{}");
  assert.equal(workerIdle(root), false);
  assert.equal(userAway({ hiddenForMs: 120_000, locked: false, idleMs: 0, hasDraft: false }), true);
  assert.equal(userAway({ hiddenForMs: 120_000, locked: false, idleMs: 0, hasDraft: true }), false);
  assert.equal(userAway({ hiddenForMs: 0, locked: true, idleMs: 0, hasDraft: false }), true);
  assert.equal(userAway({ hiddenForMs: 0, locked: false, idleMs: 600_000, hasDraft: false }), true);
});

test("a quiet install that hid the window reopens out of sight", () => {
  const root = tempDir();
  const record = createQuietRecord(path.join(root, "update-when-quiet.json"));
  const clock = fakeClock();
  record.write({
    v: 1,
    from: "0.1.0",
    to: "0.1.1",
    tries: 1,
    at: clock.now(),
    window: false,
  });
  assert.equal(reopenedOutOfSight(record, { version: "0.1.1", now: clock.now }), true);
  clock.advance(6 * 60_000);
  record.write({
    v: 1,
    from: "0.1.0",
    to: "0.1.1",
    tries: 1,
    at: clock.now() - 6 * 60_000,
    window: false,
  });
  assert.equal(reopenedOutOfSight(record, { version: "0.1.1", now: clock.now }), false);
});

test("the tray can offer restart and update without changing the default menu", () => {
  const hits = [];
  const menu = trayMenuTemplate({
    onOpen() {},
    onCheckUpdate() {},
    onResetPassword() {},
    onRestartAndUpdate() {
      hits.push("restart");
    },
    onExit() {},
    updateReady: true,
  });
  assert.equal(menu.some((item) => item.label === "立即重启并更新"), true);
  menu.find((item) => item.label === "立即重启并更新").click();
  assert.deepEqual(hits, ["restart"]);
});
