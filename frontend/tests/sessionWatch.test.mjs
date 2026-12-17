import assert from "node:assert/strict";
import { register } from "node:module";
import test from "node:test";

register(new URL("./resolve-ts.mjs", import.meta.url), import.meta.url);

const { watchSession } = await import("../src/services/sessionWatch.ts");

function streamOf(chunks) {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
      controller.close();
    },
  });
}

function hangingStream() {
  return new ReadableStream({
    start() {},
  });
}

function depsFor(handlers) {
  const jobs = new Map();
  const patches = [];
  const messages = [];
  const fetches = [];
  let visible = "visible";
  let onVisible = () => {};
  const sleeps = [];
  return {
    jobs,
    patches,
    messages,
    fetches,
    sleeps,
    show() {
      visible = "visible";
      onVisible();
    },
    io: {
      loadJobs: async (sessionId) => {
        const row = jobs.get(sessionId) ?? { cursor: 0, jobs: [] };
        return { cursor: row.cursor, jobs: row.jobs.map((job) => ({ ...job })) };
      },
      readMessages: async (sessionId) => {
        messages.push(sessionId);
        return [];
      },
      applyMessages: () => {},
      patchJobs: (sessionId, next) => {
        patches.push({ sessionId, jobs: next });
      },
      fetchEvents: async (sessionId, after, signal) => {
        fetches.push({ sessionId, after });
        const response = await handlers.next(sessionId, after, signal);
        return response;
      },
      visibility: () => visible,
      listenVisibility: (fn) => {
        onVisible = fn;
        return () => {
          onVisible = () => {};
        };
      },
      sleep: (ms, signal) => {
        sleeps.push(ms);
        return new Promise((resolve, reject) => {
          if (signal.aborted) {
            reject(new DOMException("Aborted", "AbortError"));
            return;
          }
          const timer = setTimeout(resolve, ms);
          signal.addEventListener(
            "abort",
            () => {
              clearTimeout(timer);
              reject(new DOMException("Aborted", "AbortError"));
            },
            { once: true }
          );
        });
      },
    },
  };
}

function ok(body) {
  return new Response(streamOf([body]), { status: 200 });
}

test("a status event patches that session's jobs once and a repeat does not", async () => {
  const harness = depsFor({
    next: async () => {
      const row = harness.jobs.get(7);
      harness.jobs.set(7, { cursor: 1, jobs: row.jobs });
      return ok('data: {"seq":1,"kind":"status","body":"running"}\n\ndata: {"seq":1,"kind":"status","body":"running"}\n\n');
    },
  });
  harness.jobs.set(7, {
    cursor: 0,
    jobs: [{ id: 3, status: "running", goal: "alpha", generation: 1, kind: "job" }],
  });
  const stop = watchSession(7, harness.io);
  try {
    await new Promise((resolve) => setTimeout(resolve, 40));
    const own = harness.patches.filter((row) => row.sessionId === 7);
    assert.equal(own.length, 2);
    assert.deepEqual(own[1].jobs, harness.jobs.get(7).jobs);
  } finally {
    stop();
  }
});

test("two sessions apply their own events", async () => {
  const harness = depsFor({
    next: async (sessionId, after) => {
      if (after > 0) return ok("");
      const body = sessionId === 1 ? "one" : "two";
      return ok(`data: {"seq":1,"kind":"status","body":"${body}"}\n\n`);
    },
  });
  harness.jobs.set(1, { cursor: 0, jobs: [{ id: 11, status: "running", goal: "one", generation: 1, kind: "job" }] });
  harness.jobs.set(2, { cursor: 0, jobs: [{ id: 22, status: "waiting_person", goal: "two", generation: 1, kind: "job" }] });
  const stop1 = watchSession(1, harness.io);
  const stop2 = watchSession(2, harness.io);
  await new Promise((resolve) => setTimeout(resolve, 40));
  const first = harness.patches.filter((row) => row.sessionId === 1).at(-1);
  const second = harness.patches.filter((row) => row.sessionId === 2).at(-1);
  assert.equal(first.jobs[0].id, 11);
  assert.equal(second.jobs[0].id, 22);
  assert.equal(second.jobs[0].status, "waiting_person");
  stop1();
  stop2();
});

test("EOF and a failed fetch reconnect from the last applied seq", async () => {
  let calls = 0;
  const harness = depsFor({
    next: async (_sessionId, after) => {
      calls += 1;
      if (calls === 1) {
        const row = harness.jobs.get(4);
        harness.jobs.set(4, { cursor: 1, jobs: row.jobs });
        return ok('data: {"seq":1,"kind":"status","body":"running"}\n\n');
      }
      if (calls === 2) throw new Error("network");
      if (after === 1) return ok('data: {"seq":2,"kind":"status","body":"waiting_person"}\n\n');
      return new Response(hangingStream(), { status: 200 });
    },
  });
  harness.jobs.set(4, {
    cursor: 0,
    jobs: [{ id: 9, status: "running", goal: "stay", generation: 1, kind: "job" }],
  });
  const stop = watchSession(4, harness.io);
  await new Promise((resolve) => setTimeout(resolve, 200));
  assert.ok(harness.fetches.some((row) => row.after === 1));
  assert.ok(harness.sleeps.length >= 1);
  stop();
});

test("abort during reconnect does not open another stream", async () => {
  const harness = depsFor({
    next: async () => {
      throw new Error("down");
    },
  });
  harness.jobs.set(5, { cursor: 0, jobs: [] });
  const stop = watchSession(5, harness.io);
  await new Promise((resolve) => setTimeout(resolve, 20));
  const before = harness.fetches.length;
  stop();
  await new Promise((resolve) => setTimeout(resolve, 80));
  assert.equal(harness.fetches.length, before);
});

test("visibility reopens a dead stream and a live stream stays open", async () => {
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  let opened = 0;
  const harness = depsFor({
    next: async () => {
      opened += 1;
      if (opened === 1) throw new Error("eof");
      await gate;
      return new Response(hangingStream(), { status: 200 });
    },
  });
  harness.jobs.set(6, { cursor: 4, jobs: [{ id: 1, status: "running", goal: "g", generation: 1, kind: "job" }] });
  const stop = watchSession(6, harness.io);
  await new Promise((resolve) => setTimeout(resolve, 20));
  harness.show();
  await new Promise((resolve) => setTimeout(resolve, 40));
  const afterFirstShow = harness.fetches.length;
  harness.show();
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(harness.fetches.length, afterFirstShow);
  release();
  stop();
});

test("a gap reloads the snapshot and continues after the snapshot cursor", async () => {
  let loads = 0;
  const harness = depsFor({
    next: async (_sessionId, after) => {
      if (after === 0) return ok('data: {"seq":3,"kind":"status","body":"running"}\n\n');
      return new Response(hangingStream(), { status: 200 });
    },
  });
  harness.io.loadJobs = async () => {
    loads += 1;
    if (loads === 1) {
      return { cursor: 0, jobs: [{ id: 2, status: "running", goal: "old", generation: 1, kind: "job" }] };
    }
    return { cursor: 3, jobs: [{ id: 2, status: "running", goal: "gap", generation: 1, kind: "job" }] };
  };
  const stop = watchSession(8, harness.io);
  await new Promise((resolve) => setTimeout(resolve, 40));
  assert.ok(harness.fetches.some((row) => row.after === 3));
  assert.ok(harness.patches.some((row) => row.jobs[0] && row.jobs[0].goal === "gap"));
  stop();
});

test("a failed job load does not consume the seq and the stream reconnects", async () => {
  let jobs = 0;
  let fetches = 0;
  const harness = depsFor({
    next: async (_sessionId, after) => {
      fetches += 1;
      if (after === 0) return ok('data: {"seq":1,"kind":"status","body":"running"}\n\n');
      return new Response(hangingStream(), { status: 200 });
    },
  });
  harness.io.loadJobs = async () => {
    jobs += 1;
    if (jobs === 2) throw new Error("jobs down");
    return { cursor: jobs === 1 ? 0 : 1, jobs: [{ id: 3, status: "completed", goal: "done", generation: 1, kind: "job" }] };
  };
  harness.io.readMessages = async () => {
    throw new Error("messages down");
  };
  const stop = watchSession(9, harness.io);
  try {
    await new Promise((resolve) => setTimeout(resolve, 30));
    harness.io.readMessages = async () => [];
    await new Promise((resolve) => setTimeout(resolve, 250));
    assert.ok(fetches >= 2);
    assert.ok(harness.patches.some((row) => row.jobs[0] && row.jobs[0].status === "completed"));
  } finally {
    stop();
  }
});

test("a delayed older snapshot does not rewind a newer status", async () => {
  let releaseOld;
  const oldGate = new Promise((resolve) => {
    releaseOld = resolve;
  });
  let loads = 0;
  const harness = depsFor({
    next: async (_sessionId, after) => {
      if (after >= 1) return new Response(hangingStream(), { status: 200 });
      return ok('data: {"seq":1,"kind":"status","body":"completed"}\n\n');
    },
  });
  harness.io.loadJobs = async () => {
    loads += 1;
    if (loads === 1) return { cursor: 0, jobs: [{ id: 4, status: "running", goal: "late", generation: 1, kind: "job" }] };
    if (loads === 2) {
      await oldGate;
      return { cursor: 0, jobs: [{ id: 4, status: "running", goal: "stale", generation: 1, kind: "job" }] };
    }
    return { cursor: 1, jobs: [{ id: 4, status: "completed", goal: "fresh", generation: 1, kind: "job" }] };
  };
  const stop = watchSession(10, harness.io);
  try {
    await new Promise((resolve) => setTimeout(resolve, 20));
    harness.show();
    await new Promise((resolve) => setTimeout(resolve, 30));
    releaseOld();
    await new Promise((resolve) => setTimeout(resolve, 40));
    const last = harness.patches.at(-1);
    assert.equal(last.jobs[0].status, "completed");
    assert.equal(last.jobs[0].goal, "fresh");
  } finally {
    stop();
  }
});

test("a failed gap reload reconnects without skipping the seq", async () => {
  let loads = 0;
  const harness = depsFor({
    next: async (_sessionId, after) => {
      if (after === 0) return ok('data: {"seq":4,"kind":"status","body":"running"}\n\n');
      if (after === 4) return new Response(hangingStream(), { status: 200 });
      return ok("");
    },
  });
  harness.io.loadJobs = async () => {
    loads += 1;
    if (loads === 1) return { cursor: 0, jobs: [{ id: 5, status: "running", goal: "a", generation: 1, kind: "job" }] };
    if (loads === 2) throw new Error("gap down");
    return { cursor: 4, jobs: [{ id: 5, status: "completed", goal: "back", generation: 1, kind: "job" }] };
  };
  const stop = watchSession(11, harness.io);
  try {
    await new Promise((resolve) => setTimeout(resolve, 250));
    assert.ok(harness.fetches.some((row) => row.after === 4));
    assert.ok(harness.patches.some((row) => row.jobs[0] && row.jobs[0].goal === "back"));
  } finally {
    stop();
  }
});

test("stop during a pending load does not open a stream", async () => {
  let release;
  const gate = new Promise((resolve) => {
    release = resolve;
  });
  const harness = depsFor({
    next: async () => ok('data: {"seq":1,"kind":"status","body":"running"}\n\n'),
  });
  harness.io.loadJobs = () => gate.then(() => ({ cursor: 1, jobs: [{ id: 6, status: "running", goal: "x", generation: 1, kind: "job" }] }));
  const stop = watchSession(12, harness.io);
  await new Promise((resolve) => setTimeout(resolve, 20));
  stop();
  release();
  await new Promise((resolve) => setTimeout(resolve, 40));
  assert.equal(harness.fetches.length, 0);
});

test("a desktop shell hears the session event the hidden window already received", async () => {
  const seen = [];
  const previous = globalThis.window;
  globalThis.window = {
    omniDesktop: {
      reportSessionEvent(event) {
        seen.push(event);
        return Promise.resolve({ shown: false });
      },
    },
  };
  const harness = depsFor({
    next: async () => ok('data: {"seq":1,"kind":"confirm","body":"card-token"}\n\n'),
  });
  harness.jobs.set(13, { cursor: 0, jobs: [] });
  const stop = watchSession(13, harness.io);
  try {
    await new Promise((resolve) => setTimeout(resolve, 30));
    assert.deepEqual(seen, [{ sessionId: 13, seq: 1, kind: "confirm", body: "card-token" }]);
  } finally {
    stop();
    if (previous === undefined) delete globalThis.window;
    else globalThis.window = previous;
  }
});

test("a tray watch hears a session that is not on screen and reports that event once", async () => {
  const seen = [];
  const previous = globalThis.window;
  globalThis.window = {
    omniDesktop: {
      reportSessionEvent(event) {
        seen.push(event);
        return Promise.resolve({ shown: true });
      },
    },
  };
  const { createDesktopNoticeWatch } = await import("../src/services/sessionWatch.ts");
  assert.equal(typeof createDesktopNoticeWatch, "function");
  const harness = depsFor({
    next: async (sessionId, after) => {
      if (after > 0) return ok("");
      if (sessionId === 42) {
        return ok(
          'data: {"seq":1,"kind":"message","body":"11111111-1111-4111-8111-111111111111"}\n\n',
        );
      }
      return ok('data: {"seq":1,"kind":"notice","body":"the file is ready"}\n\n');
    },
  });
  harness.jobs.set(41, { cursor: 0, jobs: [] });
  harness.jobs.set(42, { cursor: 0, jobs: [] });
  const chat = watchSession(41, harness.io);
  const notices = createDesktopNoticeWatch(harness.io);
  notices.sync([41, 42]);
  try {
    await new Promise((resolve) => setTimeout(resolve, 80));
    const schedule = seen.filter((event) => event.sessionId === 42);
    const progress = seen.filter((event) => event.sessionId === 41);
    assert.equal(schedule.length, 1);
    assert.equal(schedule[0].kind, "message");
    assert.equal(schedule[0].seq, 1);
    assert.equal(progress.length, 1);
    assert.equal(progress[0].kind, "notice");
    assert.equal(harness.messages.includes(42), false);
    assert.equal(
      harness.patches.some((row) => row.sessionId === 42),
      false,
    );
  } finally {
    notices.stop();
    chat();
    if (previous === undefined) delete globalThis.window;
    else globalThis.window = previous;
  }
});

test("several sessions do not leave one open event stream each", async () => {
  let open = 0;
  let maxOpen = 0;
  const harness = depsFor({
    next: (sessionId, after, signal) => {
      let settled = false;
      const stream = new ReadableStream({
        start(controller) {
          open += 1;
          maxOpen = Math.max(maxOpen, open);
          const release = () => {
            if (settled) return;
            settled = true;
            open -= 1;
            try {
              controller.close();
            } catch {
              // The reader already cancelled this stream.
            }
          };
          if (signal.aborted) {
            release();
            return;
          }
          signal.addEventListener("abort", release, { once: true });
        },
        cancel() {
          if (settled) return;
          settled = true;
          open -= 1;
        },
      });
      return new Response(stream, { status: 200 });
    },
  });
  for (const id of [51, 52, 53, 54, 55, 56, 57]) {
    harness.jobs.set(id, { cursor: 4, jobs: [] });
  }
  const { createDesktopNoticeWatch } = await import("../src/services/sessionWatch.ts");
  const notices = createDesktopNoticeWatch(harness.io);
  notices.sync([51, 52, 53, 54, 55, 56, 57]);
  try {
    await new Promise((resolve) => setTimeout(resolve, 400));
    assert.ok(harness.fetches.length >= 2);
    assert.ok(maxOpen <= 1);
    assert.ok(open <= 1);
  } finally {
    notices.stop();
  }
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(open, 0);
});

test("a failed starting snapshot does not replay old events", async () => {
  const seen = [];
  const previous = globalThis.window;
  globalThis.window = {
    omniDesktop: {
      reportSessionEvent(event) {
        seen.push(event);
        return Promise.resolve({ shown: true });
      },
    },
  };
  const harness = depsFor({
    next: async () => ok('data: {"seq":1,"kind":"notice","body":"old reminder"}\n\n'),
  });
  harness.io.loadJobs = async () => {
    throw new Error("snapshot down");
  };
  const { createDesktopNoticeWatch } = await import("../src/services/sessionWatch.ts");
  const notices = createDesktopNoticeWatch(harness.io);
  notices.sync([58]);
  try {
    await new Promise((resolve) => setTimeout(resolve, 80));
    assert.equal(seen.length, 0);
    assert.equal(
      harness.fetches.some((row) => row.after === 0),
      false,
    );
  } finally {
    notices.stop();
    if (previous === undefined) delete globalThis.window;
    else globalThis.window = previous;
  }
});
