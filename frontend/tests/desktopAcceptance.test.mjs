import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { register } from "node:module";
import test from "node:test";
import { Window } from "happy-dom";

register(new URL("./resolve-ts.mjs", import.meta.url), import.meta.url);

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

test("unconfigured Google connect stays in the app and returns a Chinese notice", async () => {
  const window = new Window({ url: "http://127.0.0.1:8765/" });
  const previousWindow = globalThis.window;
  const previousFetch = globalThis.fetch;
  const assigned = [];
  try {
    globalThis.window = window;
    window.location.assign = (url) => {
      assigned.push(String(url));
    };
    globalThis.fetch = async (input) => {
      const url = String(input);
      assert.match(url, /\/api\/calendar\/google\/status/);
      return new Response(
        JSON.stringify({
          connected: false,
          account_email: "",
          configured: false,
          config_error: "还没有配置 Google 日历，暂时不能连接。",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    };
    const { connectGoogle } = await import("../src/api/client.ts");
    const notice = await connectGoogle();
    assert.equal(assigned.length, 0);
    assert.equal(window.location.pathname, "/");
    assert.match(String(notice), /Google 日历/);
    assert.doesNotMatch(String(notice), /GOOGLE_OAUTH/);
  } finally {
    globalThis.fetch = previousFetch;
    if (previousWindow === undefined) delete globalThis.window;
    else globalThis.window = previousWindow;
  }
});

test("configured Google connect still navigates to the connect route", async () => {
  const window = new Window({ url: "http://127.0.0.1:8765/" });
  const previousWindow = globalThis.window;
  const previousFetch = globalThis.fetch;
  const assigned = [];
  try {
    globalThis.window = window;
    window.location.assign = (url) => {
      assigned.push(String(url));
    };
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({
          connected: false,
          account_email: "",
          configured: true,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    const { connectGoogle } = await import("../src/api/client.ts");
    const notice = await connectGoogle();
    assert.deepEqual(assigned, ["/api/calendar/google/connect"]);
    assert.equal(notice, "");
  } finally {
    globalThis.fetch = previousFetch;
    if (previousWindow === undefined) delete globalThis.window;
    else globalThis.window = previousWindow;
  }
});

test("calendar connect callers keep the notice inside the page", () => {
  for (const path of [
    "../src/components/SessionSidebar.tsx",
    "../src/components/FollowupCard.tsx",
    "../src/components/MeetingBriefCard.tsx",
  ]) {
    const source = read(path);
    assert.match(source, /connectGoogle/);
    assert.match(source, /config_error|calendarNotice|connectNotice|googleNotice/);
  }
});

test("desktop cards expose status so a finished card is not pending", () => {
  const source = read("../src/components/ChatWindow.tsx");
  assert.match(source, /data-mode="desktop"/);
  assert.match(source, /data-status=\{/);
});

test("background job status renders short Chinese labels", async () => {
  const { jobStatusLabel, jobGoalLabel } = await import("../src/utils/jobStatus.ts");
  assert.equal(jobStatusLabel("waiting_person"), "等待确认");
  assert.equal(jobStatusLabel("running"), "进行中");
  assert.equal(jobGoalLabel("desktop io"), "本机操作");
  const line = `${jobStatusLabel("waiting_person")} ${jobGoalLabel("desktop io")}`;
  assert.equal(line, "等待确认 本机操作");
  assert.doesNotMatch(line, /waiting_person|desktop io/);
  const chat = read("../src/components/ChatWindow.tsx");
  assert.match(chat, /jobStatusLabel/);
  assert.doesNotMatch(chat, /\{job\.status\} \{job\.goal\}/);
});

test("device timestamps render in the local timezone", async () => {
  const { formatLocalDateTime } = await import("../src/utils/localTime.ts");
  const stamp = "2026-06-01T00:00:00+00:00";
  const formatted = formatLocalDateTime(stamp);
  const local = new Date(stamp);
  const pad = (value) => String(value).padStart(2, "0");
  const expected = `${local.getFullYear()}-${pad(local.getMonth() + 1)}-${pad(local.getDate())} ${pad(local.getHours())}:${pad(local.getMinutes())}:${pad(local.getSeconds())}`;
  assert.equal(formatted, expected);
  assert.notEqual(formatted, "2026-06-01 00:00:00");
  const panel = read("../src/components/DevicesPanel.tsx");
  assert.match(panel, /formatLocalDateTime/);
  assert.doesNotMatch(panel, /created_at\.replace\("T", " "\)\.slice\(0, 19\)/);
});
