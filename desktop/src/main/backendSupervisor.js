// Backoff and one-child ownership follow OpenMausBot server-supervisor.mjs @ 1ca63f8214f9c1f3d17ce75a3d0861cb17c9b0f3 (Apache-2.0).
// UTF-8 line buffering follows OpenSuperBot supervisor.ts @ d95990d326655718389ae34b9d4b202403f0e9f7 (MIT).
// Loopback port, windowsHide, and quit-time taskkill /t follow Goose gooseServe.ts @ 15bc94d1c883200e0a0443f3df7e9f7c948d017a (Apache-2.0).
// See desktop/THIRD_PARTY_NOTICES.md. Slow startup does not kill a live process.

const fs = require("fs");
const net = require("net");
const path = require("path");
const { StringDecoder } = require("string_decoder");

const BACKOFF_MS = [1000, 2000, 4000];
const STABLE_MS = 60_000;
const FAILURE_WINDOW_MS = 5 * 60_000;
const FAILURE_LIMIT = 3;
const HEALTH_MS = 150;
const LOG_MAX_BYTES = 5 * 1024 * 1024;
const LOG_KEEP = 3;

function healthLooksLikeOmni(body) {
  return Boolean(body && body.status === "ok" && body.app === "Omni-Butler");
}

function allocateLoopbackPort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = address && typeof address === "object" ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

function createLineBuffer(onLine) {
  const decoder = new StringDecoder("utf8");
  let pending = "";
  function take(text) {
    pending += text;
    let nl = pending.indexOf("\n");
    while (nl >= 0) {
      const line = pending.slice(0, nl).replace(/\r$/, "");
      pending = pending.slice(nl + 1);
      onLine(line);
      nl = pending.indexOf("\n");
    }
  }
  return {
    push(chunk) {
      take(decoder.write(chunk));
    },
    end() {
      take(decoder.end());
      if (pending) onLine(pending);
      pending = "";
    },
  };
}

function appendCappedLog(file, line, options = {}) {
  const maxBytes = options.maxBytes || LOG_MAX_BYTES;
  const keep = options.keep || LOG_KEEP;
  fs.mkdirSync(path.dirname(file), { recursive: true });
  let size = 0;
  try {
    size = fs.statSync(file).size;
  } catch (error) {
    if (!error || error.code !== "ENOENT") throw error;
  }
  const payload = `${line}\n`;
  if (size > 0 && size + Buffer.byteLength(payload) > maxBytes) {
    const oldest = `${file}.${keep - 1}`;
    fs.rmSync(oldest, { force: true });
    for (let index = keep - 2; index >= 1; index -= 1) {
      const from = `${file}.${index}`;
      const to = `${file}.${index + 1}`;
      if (fs.existsSync(from)) fs.renameSync(from, to);
    }
    if (fs.existsSync(file)) fs.renameSync(file, `${file}.1`);
  }
  fs.appendFileSync(file, payload);
}

function terminateChild({ child, tree, graceMs, platform, spawnImpl, wait }) {
  return new Promise((resolve) => {
    if (!child || child.exitCode != null || child.killed) {
      resolve({ killed: false, tree: Boolean(tree) });
      return;
    }
    let finished = false;
    const finish = (killed) => {
      if (finished) return;
      finished = true;
      resolve({ killed, tree: Boolean(tree) });
    };
    child.once("exit", () => finish(false));
    try {
      if (child.stdin && child.stdin.writable) {
        child.stdin.write(`${JSON.stringify({ cmd: "shutdown" })}\n`);
        child.stdin.end();
      }
    } catch {
      // The pipe can already be closed. The grace timer still kills the pid.
    }
    Promise.resolve(wait(graceMs)).then(() => {
      if (finished) return;
      const pid = child.pid;
      if (!pid) {
        finish(false);
        return;
      }
      if (platform === "win32") {
        const args = ["/pid", String(pid), "/f"];
        if (tree) args.push("/t");
        spawnImpl("taskkill", args, { windowsHide: true });
      } else {
        try {
          process.kill(pid, "SIGKILL");
        } catch {
          // The pid can exit between the check and the signal.
        }
      }
      finish(true);
    });
  });
}

function createBackendSupervisor(deps) {
  const now = deps.now || Date.now;
  const schedule = deps.schedule || ((fn, ms) => {
    const timer = setTimeout(fn, ms);
    timer.unref?.();
    return () => clearTimeout(timer);
  });
  let phase = "idle";
  let child = null;
  let port = 0;
  let failures = [];
  let readyAt = null;
  let timer = null;
  let generation = 0;
  const tail = [];

  function clearTimer() {
    if (timer) timer();
    timer = null;
  }

  function publish(next, detail) {
    phase = next;
    if (deps.onPhase) deps.onPhase(next, detail || {});
  }

  function remember(line) {
    const clean = deps.redact ? deps.redact(line) : line;
    tail.push(clean);
    if (tail.length > 40) tail.shift();
    if (deps.logFile) appendCappedLog(deps.logFile, clean, deps.logOptions);
  }

  function noteFailure(at) {
    failures = failures.filter((stamp) => at - stamp < FAILURE_WINDOW_MS);
    failures.push(at);
    readyAt = null;
    if (failures.length >= FAILURE_LIMIT) {
      publish("failed", { tail: tail.slice() });
      return;
    }
    const delay = BACKOFF_MS[Math.min(failures.length - 1, BACKOFF_MS.length - 1)];
    publish("backingOff", { delay, tail: tail.slice() });
    clearTimer();
    timer = schedule(() => {
      timer = null;
      launch();
    }, delay);
  }

  function watch(thisChild, gen) {
    const lines = createLineBuffer((line) => {
      if (gen !== generation) return;
      if (line) remember(line);
    });
    if (thisChild.stdout) thisChild.stdout.on("data", (chunk) => lines.push(chunk));
    if (thisChild.stderr) thisChild.stderr.on("data", (chunk) => lines.push(chunk));
    let counted = false;
    const crash = () => {
      if (counted || gen !== generation || child !== thisChild) return;
      counted = true;
      lines.end();
      child = null;
      const at = now();
      if (readyAt != null && at - readyAt >= STABLE_MS) failures = [];
      remember("backend exited");
      noteFailure(at);
    };
    thisChild.on("exit", crash);
    thisChild.on("error", crash);
  }

  function poll(gen, currentPort) {
    timer = schedule(async () => {
      timer = null;
      if (gen !== generation || phase !== "starting") return;
      let ok = false;
      try {
        ok = await deps.health(currentPort);
      } catch {
        ok = false;
      }
      if (gen !== generation || phase !== "starting") return;
      if (ok) {
        readyAt = now();
        publish("ready", { port: currentPort });
        return;
      }
      poll(gen, currentPort);
    }, HEALTH_MS);
  }

  async function launch() {
    if (phase === "failed" || phase === "stopping") return;
    if (child) return;
    clearTimer();
    generation += 1;
    const gen = generation;
    publish("starting", { port: 0 });
    readyAt = null;
    const currentPort = await deps.allocatePort();
    if (gen !== generation || phase === "stopping" || phase === "failed") return;
    port = currentPort;
    const spec = deps.commandFor(currentPort);
    let thisChild;
    try {
      thisChild = deps.spawn(spec.command, spec.args, {
        cwd: spec.cwd,
        env: spec.env,
      });
    } catch {
      noteFailure(now());
      return;
    }
    if (gen !== generation) {
      await deps.terminate({ child: thisChild, tree: false, graceMs: 0 });
      return;
    }
    child = thisChild;
    watch(thisChild, gen);
    poll(gen, currentPort);
  }

  async function stop(tree, graceMs) {
    generation += 1;
    clearTimer();
    const current = child;
    child = null;
    phase = "stopping";
    readyAt = null;
    if (current) await deps.terminate({ child: current, tree, graceMs });
    phase = "stopped";
  }

  return {
    start() {
      if (phase === "starting" || phase === "ready" || phase === "backingOff") return Promise.resolve();
      failures = [];
      phase = "idle";
      return launch();
    },
    async retry() {
      const current = child;
      generation += 1;
      clearTimer();
      child = null;
      failures = [];
      readyAt = null;
      phase = "idle";
      if (current) await deps.terminate({ child: current, tree: false, graceMs: 0 });
      return launch();
    },
    stopAllForQuit() {
      return stop(true, 5000);
    },
    phase() {
      return phase;
    },
    port() {
      return port;
    },
    child() {
      return child;
    },
    tail() {
      return tail.slice();
    },
  };
}

module.exports = {
  BACKOFF_MS,
  STABLE_MS,
  FAILURE_LIMIT,
  healthLooksLikeOmni,
  allocateLoopbackPort,
  createLineBuffer,
  appendCappedLog,
  terminateChild,
  createBackendSupervisor,
};
