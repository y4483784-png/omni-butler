// Worker restarts reuse the backend supervisor's single-child backoff.
// stopForRestart never passes taskkill /t. stopAllForQuit does.

const fs = require("fs");
const path = require("path");
const { createLineBuffer } = require("./backendSupervisor");

function bundledGitBash(resourcesPath) {
  if (!resourcesPath) return "";
  const candidates = [
    path.join(resourcesPath, "mingit", "usr", "bin", "bash.exe"),
    path.join(resourcesPath, "mingit", "bin", "bash.exe"),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return "";
}

const BACKOFF_MS = [1000, 2000, 4000];
const STABLE_MS = 60_000;
const FAILURE_WINDOW_MS = 5 * 60_000;
const FAILURE_LIMIT = 3;

function createWorkerSupervisor(deps) {
  const now = deps.now || Date.now;
  const schedule = deps.schedule || ((fn, ms) => {
    const timer = setTimeout(fn, ms);
    timer.unref?.();
    return () => clearTimeout(timer);
  });
  let phase = "stopped";
  let child = null;
  let failures = [];
  let readyAt = null;
  let timer = null;
  let generation = 0;

  function clearTimer() {
    if (timer) timer();
    timer = null;
  }

  function publish(next) {
    phase = next;
    if (deps.onPhase) deps.onPhase(next);
  }

  function noteFailure(at) {
    if (phase === "pausedRevoked") return;
    failures = failures.filter((stamp) => at - stamp < FAILURE_WINDOW_MS);
    failures.push(at);
    readyAt = null;
    if (failures.length >= FAILURE_LIMIT) {
      publish("failed");
      return;
    }
    const delay = BACKOFF_MS[Math.min(failures.length - 1, BACKOFF_MS.length - 1)];
    publish("backingOff");
    clearTimer();
    timer = schedule(() => {
      timer = null;
      launch();
    }, delay);
  }

  function watch(thisChild, gen) {
    const lines = createLineBuffer((line) => {
      if (gen !== generation || !line) return;
      if (deps.log) deps.log(line);
      let message;
      try {
        message = JSON.parse(line);
      } catch {
        return;
      }
      if (!message || message.kind !== "device") return;
      if (message.state === "paused_revoked") {
        clearTimer();
        publish("pausedRevoked");
      }
    });
    if (thisChild.stdout) thisChild.stdout.on("data", (chunk) => lines.push(chunk));
    if (thisChild.stderr) thisChild.stderr.on("data", (chunk) => lines.push(chunk));
    let counted = false;
    const crash = () => {
      if (counted || gen !== generation || child !== thisChild) return;
      counted = true;
      lines.end();
      const paused = phase === "pausedRevoked";
      child = null;
      if (paused) {
        publish("pausedRevoked");
        return;
      }
      const at = now();
      if (readyAt != null && at - readyAt >= STABLE_MS) failures = [];
      noteFailure(at);
    };
    thisChild.on("exit", crash);
    thisChild.on("error", crash);
  }

  async function launch() {
    if (child || phase === "failed" || phase === "pausedRevoked") return;
    clearTimer();
    generation += 1;
    const gen = generation;
    publish("starting");
    const spec = deps.spec();
    let thisChild;
    try {
      thisChild = deps.spawn(spec.command, spec.args, { cwd: spec.cwd, env: spec.env });
    } catch {
      noteFailure(now());
      return;
    }
    if (gen !== generation) {
      await deps.terminate({ child: thisChild, tree: false, graceMs: 0 });
      return;
    }
    child = thisChild;
    readyAt = now();
    publish("running");
    watch(thisChild, gen);
  }

  async function stop(tree, graceMs) {
    generation += 1;
    clearTimer();
    const current = child;
    child = null;
    phase = "stopped";
    readyAt = null;
    if (current) await deps.terminate({ child: current, tree, graceMs });
  }

  return {
    start() {
      if (phase === "pausedRevoked" && child) return Promise.resolve();
      if (child) return Promise.resolve();
      failures = [];
      phase = "stopped";
      return launch();
    },
    stopForRestart() {
      failures = [];
      return stop(false, 2000);
    },
    stopAllForQuit() {
      return stop(true, 5000);
    },
    stdin() {
      return child && child.stdin ? child.stdin : null;
    },
    child() {
      return child;
    },
    phase() {
      return phase;
    },
  };
}

module.exports = { createWorkerSupervisor, bundledGitBash };
