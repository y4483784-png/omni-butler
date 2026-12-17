// Adapted from OpenMausBot electron/update-when-quiet.mjs and
// electron/update-when-quiet-main.mjs @ 0674580efe916bd6853dcaa52ec452f4b052f10b (Apache-2.0).
// WAIT_CEILING_MS follows OpenMausBot server/move-waits.ts @ the same commit. The Python busy
// probe already applies that ceiling. See desktop/THIRD_PARTY_NOTICES.md.

const fs = require("fs");
const path = require("path");

const AWAY_MS = 10 * 60_000;
const OUT_OF_SIGHT_MS = 2 * 60_000;
const LOOK_EVERY_MS = 30_000;
const QUIET_TRIES = 3;
const HOLD_TTL_MS = 60_000;
const REOPEN_MS = 5 * 60_000;
const WAIT_CEILING_MS = 30 * 60_000;

function text(value) {
  return typeof value === "string" && value ? value : null;
}

function parseRecord(value) {
  if (!value || typeof value !== "object" || value.v !== 1) return null;
  const updated = text(value.updated);
  const from = text(value.from);
  const to = text(value.to);
  if (from && to) {
    return {
      v: 1,
      from,
      to,
      tries: Number.isSafeInteger(value.tries) && value.tries > 0 ? value.tries : 1,
      ...(Number.isSafeInteger(value.at) ? { at: value.at } : {}),
      ...(typeof value.window === "boolean" ? { window: value.window } : {}),
      ...(value.silentBlocked === true ? { silentBlocked: true } : {}),
      ...(text(value.fallbackReason) ? { fallbackReason: value.fallbackReason } : {}),
    };
  }
  if (!updated) return null;
  return {
    v: 1,
    updated,
    ...(value.silentBlocked === true ? { silentBlocked: true } : {}),
    ...(text(value.fallbackReason) ? { fallbackReason: value.fallbackReason } : {}),
  };
}

function createQuietRecord(file, io = fs) {
  return {
    read() {
      try {
        return JSON.parse(io.readFileSync(file, "utf8"));
      } catch {
        return null;
      }
    },
    write(value) {
      const directory = path.dirname(file);
      io.mkdirSync(directory, { recursive: true });
      const tmp = `${file}.tmp`;
      io.writeFileSync(tmp, `${JSON.stringify(value ?? null)}\n`);
      io.renameSync(tmp, file);
    },
  };
}

function triesFor(record, version) {
  const was = parseRecord(record.read());
  return was && was.to === version ? was.tries : 0;
}

function launchAfter(record, { version, now = Date.now } = {}) {
  const was = parseRecord(record.read());
  if (!was) return { hidden: false, updated: null, silentBlocked: false };
  if (!was.to) {
    return {
      hidden: false,
      updated: was.updated === version ? version : null,
      silentBlocked: was.silentBlocked === true,
    };
  }
  const since = now() - (was.at ?? -Infinity);
  const hidden = since >= 0 && since <= REOPEN_MS && was.window === false;
  if (typeof version === "string" && version && version !== was.from) {
    record.write({ v: 1, updated: version, silentBlocked: was.silentBlocked === true });
    return { hidden, updated: version, silentBlocked: was.silentBlocked === true };
  }
  const blocked = was.silentBlocked === true || (was.at != null && since >= 0 && since <= REOPEN_MS);
  const next = {
    v: 1,
    from: was.from,
    to: was.to,
    tries: was.tries,
    ...(blocked ? { silentBlocked: true, fallbackReason: was.fallbackReason || "silent install did not replace the running version" } : {}),
  };
  record.write(next);
  return { hidden, updated: null, silentBlocked: blocked };
}

function reopenedOutOfSight(record, options) {
  return launchAfter(record, options).hidden === true;
}

function workerIdle(stateDir, io = fs) {
  if (typeof stateDir !== "string" || !stateDir) return false;
  for (const name of ["inflight", "pending-results"]) {
    const directory = path.join(stateDir, name);
    let entries;
    try {
      entries = io.readdirSync(directory);
    } catch (error) {
      if (error && error.code === "ENOENT") continue;
      return false;
    }
    if (Array.isArray(entries) && entries.length > 0) return false;
  }
  return true;
}

function hardBlocked(busy) {
  const hard = busy && typeof busy === "object" && busy.hard && typeof busy.hard === "object" ? busy.hard : null;
  if (!hard) return true;
  return (
    Number(hard.chat_streams) > 0 ||
    Number(hard.running_tasks) > 0 ||
    Number(hard.active_jobs) > 0 ||
    hard.maintenance_locked === true ||
    Number(hard.desktop_work) > 0 ||
    Number(hard.unknown_claims) > 0
  );
}

function waitingBlocks(busy) {
  if (!busy || typeof busy !== "object") return true;
  if (hardBlocked(busy)) return true;
  if (!Array.isArray(busy.waiting)) return busy.busy === true;
  const ceiling = Number(busy.wait_ceiling_ms) > 0 ? Number(busy.wait_ceiling_ms) : WAIT_CEILING_MS;
  return busy.waiting.some((item) => {
    if (!item || typeof item !== "object") return false;
    if (item.blocks === true) return true;
    if (item.blocks === false) return false;
    return Number(item.age_ms) < ceiling;
  });
}

function userAway({ hiddenForMs, locked, idleMs, hasDraft }) {
  if (hasDraft === true) return false;
  if (locked === true) return true;
  if (Number(idleMs) >= AWAY_MS) return true;
  if (Number(hiddenForMs) >= OUT_OF_SIGHT_MS) return true;
  return false;
}

function createQuietInstaller(deps) {
  const now = deps.now || Date.now;
  const schedule = deps.schedule || ((fn, ms) => {
    const timer = setTimeout(fn, ms);
    timer.unref?.();
    return () => clearTimeout(timer);
  });
  const log = deps.log || (() => {});
  const record = deps.record;
  let looking = null;
  let holdToken = null;
  let holdAt = 0;
  let holdTimer = null;
  let phase = "idle";

  function target() {
    if (typeof deps.canInstall === "function" && deps.canInstall() !== true) return null;
    const ready = deps.updater && typeof deps.updater.ready === "function" ? deps.updater.ready() : null;
    if (!ready || ready.sha512ok !== true || typeof ready.version !== "string" || !ready.version) return null;
    return ready;
  }

  function clearHoldTimer() {
    if (holdTimer) holdTimer();
    holdTimer = null;
  }

  async function releaseHold() {
    const token = holdToken;
    holdToken = null;
    holdAt = 0;
    clearHoldTimer();
    if (!token || typeof deps.releaseHold !== "function") return;
    try {
      await deps.releaseHold(token);
    } catch {
      // The backend expires the hold after 60 seconds.
    }
  }

  function armHoldTtl(token) {
    clearHoldTimer();
    holdTimer = schedule(() => {
      holdTimer = null;
      if (holdToken !== token) return;
      log("update hold expired after 60s");
      void releaseHold();
    }, HOLD_TTL_MS);
  }

  async function takeHold() {
    if (typeof deps.holdForUpdate !== "function") return null;
    try {
      const granted = await deps.holdForUpdate();
      if (!granted || typeof granted.hold_token !== "string" || !granted.hold_token) return null;
      holdToken = granted.hold_token;
      holdAt = now();
      armHoldTtl(holdToken);
      return granted;
    } catch {
      return null;
    }
  }

  async function installNow({ silent, windowVisible }) {
    const ready = target();
    if (!ready) return { started: false, reason: "not-ready" };
    const current = typeof deps.currentVersion === "function" ? deps.currentVersion() : "";
    const tries = triesFor(record, ready.version) + 1;
    record.write({
      v: 1,
      from: current || "unknown",
      to: ready.version,
      tries,
      at: now(),
      window: windowVisible === true,
      ...(deps.silentBlocked === true ? { silentBlocked: true } : {}),
    });
    phase = "installing";
    if (typeof deps.releaseLock === "function") deps.releaseLock();
    if (typeof deps.stopAllForQuit === "function") await deps.stopAllForQuit();
    try {
      const useSilent = silent !== false && deps.silentBlocked !== true;
      const started = deps.updater.quitAndInstall(useSilent, true);
      if (started === false) throw new Error("install refused");
      return { started: true, silent: useSilent };
    } catch (error) {
      const reason = error && error.message ? String(error.message) : "silent install blocked";
      log(reason);
      if (typeof deps.updater.markSilentBlocked === "function") deps.updater.markSilentBlocked(reason);
      record.write({
        v: 1,
        from: current || "unknown",
        to: ready.version,
        tries,
        silentBlocked: true,
        fallbackReason: reason,
      });
      try {
        deps.updater.quitAndInstall(false, true);
        return { started: true, silent: false, fallback: reason };
      } catch (fallbackError) {
        await releaseHold();
        phase = "idle";
        return {
          started: false,
          reason: fallbackError && fallbackError.message ? String(fallbackError.message) : reason,
        };
      }
    }
  }

  async function quietGates() {
    const busy = typeof deps.fetchBusy === "function" ? await deps.fetchBusy() : { busy: true };
    if (waitingBlocks(busy)) return "busy";
    if (typeof deps.workerIdle === "function" && deps.workerIdle() !== true) return "worker";
    const draft = typeof deps.hasDraft === "function" ? await deps.hasDraft() : false;
    const away = typeof deps.userAway === "function" ? await deps.userAway() : false;
    if (draft === true || away !== true) return "here";
    return null;
  }

  function look() {
    looking ??= (async () => {
      const ready = target();
      if (!ready) return { started: false, reason: "not-ready" };
      if (triesFor(record, ready.version) >= QUIET_TRIES) return { started: false, reason: "tried-enough" };
      const blocked = await quietGates();
      if (blocked) {
        phase = "waiting";
        return { started: false, reason: blocked };
      }
      const again = target();
      if (!again || again.version !== ready.version) return { started: false, reason: "not-ready" };
      phase = "holding";
      const granted = await takeHold();
      if (!granted) {
        phase = "waiting";
        return { started: false, reason: "hold-contention" };
      }
      try {
        if (!holdToken || now() - holdAt >= HOLD_TTL_MS) {
          await releaseHold();
          phase = "waiting";
          return { started: false, reason: "hold-ttl" };
        }
        const recheck = typeof deps.fetchBusy === "function" ? await deps.fetchBusy() : { busy: true };
        const expired = !holdToken || now() - holdAt >= HOLD_TTL_MS;
        if (expired || hardBlocked(recheck)) {
          await releaseHold();
          phase = "waiting";
          return { started: false, reason: expired ? "hold-ttl" : "busy" };
        }
        const windowVisible = typeof deps.windowVisible === "function" ? deps.windowVisible() === true : false;
        const result = await installNow({ silent: true, windowVisible });
        if (!result.started) await releaseHold();
        return result;
      } catch (error) {
        await releaseHold();
        phase = "idle";
        log(error && error.message ? error.message : "quiet install failed");
        return { started: false, reason: "error" };
      }
    })().finally(() => {
      looking = null;
    });
    return looking;
  }

  async function restartAndUpdate({ interrupt } = {}) {
    const ready = target();
    if (!ready) return { started: false, reason: "not-ready" };
    if (interrupt !== true) {
      const busy = typeof deps.fetchBusy === "function" ? await deps.fetchBusy() : { busy: true };
      if (waitingBlocks(busy) || (typeof deps.workerIdle === "function" && deps.workerIdle() !== true)) {
        return { started: false, needsConfirm: true, reason: "busy" };
      }
    }
    const granted = await takeHold();
    if (!granted && interrupt !== true) {
      return { started: false, reason: "hold-contention" };
    }
    if (granted && interrupt !== true) {
      const recheck = typeof deps.fetchBusy === "function" ? await deps.fetchBusy() : { busy: true };
      if (hardBlocked(recheck)) {
        await releaseHold();
        return { started: false, needsConfirm: true, reason: "busy" };
      }
    }
    const windowVisible = typeof deps.windowVisible === "function" ? deps.windowVisible() === true : true;
    const result = await installNow({ silent: true, windowVisible });
    if (!result.started) await releaseHold();
    return result;
  }

  return {
    look,
    restartAndUpdate,
    releaseHold,
    phase: () => phase,
    holdToken: () => holdToken,
  };
}

module.exports = {
  AWAY_MS,
  OUT_OF_SIGHT_MS,
  LOOK_EVERY_MS,
  QUIET_TRIES,
  HOLD_TTL_MS,
  REOPEN_MS,
  WAIT_CEILING_MS,
  parseRecord,
  createQuietRecord,
  triesFor,
  launchAfter,
  reopenedOutOfSight,
  workerIdle,
  hardBlocked,
  waitingBlocks,
  userAway,
  createQuietInstaller,
};
