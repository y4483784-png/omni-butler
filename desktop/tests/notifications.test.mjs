import assert from "node:assert/strict";
import test from "node:test";

import {
  APP_USER_MODEL_ID,
  LIVE_TTL_MS,
  MAX_LIVE,
  SETTINGS_URL,
  classifyNotice,
  createNotifications,
  readWindowsNotificationsOff,
  refusedBySystem,
} from "../src/main/notifications.js";

const SCHEDULE_TOKEN = "11111111-2222-4333-8444-555555555555";

function notesFor(options = {}) {
  const created = [];
  class FakeNotification {
    constructor(payload) {
      this.payload = payload;
      this.handlers = {};
      this.closed = 0;
      created.push(this);
    }
    on(event, fn) {
      this.handlers[event] = fn;
    }
    show() {
      this.shown = true;
    }
    close() {
      this.closed += 1;
      if (this.handlers.close) this.handlers.close();
    }
    click() {
      if (this.handlers.click) this.handlers.click();
    }
    fail(error) {
      if (this.handlers.failed) this.handlers.failed({}, error);
    }
  }
  const pending = [];
  const guides = [];
  const notifications = createNotifications({
    Notification: FakeNotification,
    platform: "win32",
    windowsOff: () => (Object.hasOwn(options, "windowsOff") ? options.windowsOff : false),
    maxLive: options.maxLive,
    ttlMs: options.ttlMs,
    schedule(fn) {
      const item = { fn };
      pending.push(item);
      return () => {
        item.cancelled = true;
      };
    },
    openSettings(url) {
      guides.push(url);
    },
    log: { warn() {} },
  });
  return { created, pending, guides, notifications };
}

test("session events become confirmation, progress, finish, and schedule notices", () => {
  const card = classifyNotice({ kind: "confirm", body: "tok", sessionId: 4 });
  assert.equal(card.kind, "confirm");
  assert.equal(card.sessionId, 4);
  assert.equal(card.body.includes("确认卡"), true);
  const progress = classifyNotice({
    kind: "notice",
    body: "这一任务自 2026-12-17 起没有新的进展，仍在运行。",
    session_id: 8,
  });
  assert.equal(progress.kind, "progress");
  assert.equal(progress.sessionId, 8);
  const done = classifyNotice({ kind: "status", body: "completed", sessionId: 3 });
  assert.equal(done.kind, "finished");
  assert.equal(classifyNotice({ kind: "status", body: "running", sessionId: 3 }), null);
  const schedule = classifyNotice({ kind: "message", body: SCHEDULE_TOKEN, sessionId: 9 });
  assert.equal(schedule.kind, "schedule");
  assert.equal(classifyNotice({ kind: "message", body: "普通回复", sessionId: 9 }), null);
});

test("notifications stay quiet while the window is focused and still fire from the tray", () => {
  const desk = notesFor();
  const notice = { title: "任务已完成", body: "一个长时间任务已经结束。" };
  assert.equal(
    desk.notifications.show(notice, { enabled: true, inTray: false, focused: () => true }),
    false,
  );
  assert.equal(desk.created.length, 0);
  assert.equal(
    desk.notifications.show(notice, { enabled: true, inTray: true, focused: () => true }),
    true,
  );
  assert.equal(desk.created.length, 1);
  assert.equal(
    desk.notifications.show(notice, { enabled: true, inTray: false, focused: () => false }),
    true,
  );
  assert.equal(desk.created.length, 2);
});

test("turning notifications off does not show a banner", () => {
  const desk = notesFor();
  const shown = desk.notifications.show(
    { title: "日程提醒", body: "有一条日程提醒需要查看。" },
    { enabled: false, inTray: true, focused: () => false },
  );
  assert.equal(shown, false);
  assert.equal(desk.created.length, 0);
});

test("a click focuses the window once and a second click does nothing", () => {
  const desk = notesFor();
  let opened = 0;
  desk.notifications.show(
    { title: "日程提醒", body: "有一条日程提醒需要查看。", sessionId: 9 },
    { enabled: true, inTray: true, open: () => { opened += 1; } },
  );
  const note = desk.created[0];
  note.click();
  note.click();
  assert.equal(opened, 1);
  assert.equal(note.closed, 1);
});

test("the live set stays at 50 and banners expire after 10 minutes", () => {
  assert.equal(MAX_LIVE, 50);
  assert.equal(LIVE_TTL_MS, 10 * 60 * 1000);
  const desk = notesFor();
  for (let index = 0; index < 51; index += 1) {
    desk.notifications.show(
      { title: `提醒 ${index}`, body: "进展" },
      { enabled: true, inTray: true },
    );
  }
  assert.equal(desk.created.length, 51);
  assert.equal(desk.created[0].closed >= 1, true);
  const timed = notesFor({ ttlMs: LIVE_TTL_MS });
  let opened = 0;
  timed.notifications.show({ title: "任务进展", body: "仍在运行" }, {
    enabled: true,
    inTray: true,
    open: () => { opened += 1; },
  });
  assert.equal(timed.pending.length, 1);
  timed.pending[0].fn();
  timed.created[0].click();
  assert.equal(opened, 0);
  assert.equal(timed.created[0].closed >= 1, true);
});

test("Windows toast settings and a refused HRESULT block later banners", async () => {
  assert.equal(APP_USER_MODEL_ID, "com.omnibutler.desktop");
  assert.equal(SETTINGS_URL, "ms-settings:notifications");
  const off = await readWindowsNotificationsOff((_command, _args, _options, callback) => {
    callback(null, "    ToastEnabled    REG_DWORD    0x0\r\n");
  });
  assert.equal(off, true);
  const on = await readWindowsNotificationsOff((_command, _args, _options, callback) => {
    callback(null, "    ToastEnabled    REG_DWORD    0x1\r\n");
  });
  assert.equal(on, false);
  const unknown = await readWindowsNotificationsOff((_command, _args, _options, callback) => {
    callback(new Error("missing"));
  });
  assert.equal(unknown, null);

  const blocked = notesFor({ windowsOff: true });
  assert.equal(
    blocked.notifications.show({ title: "任务进展", body: "仍在运行" }, { enabled: true, inTray: true }),
    false,
  );
  assert.deepEqual(blocked.guides, [SETTINGS_URL]);
  assert.equal(
    blocked.notifications.show({ title: "任务进展", body: "仍在运行" }, { enabled: true, inTray: true }),
    false,
  );
  assert.deepEqual(blocked.guides, [SETTINGS_URL]);

  const refused = notesFor({ windowsOff: false });
  assert.equal(refusedBySystem("win32", new Error("toast (HRESULT: -2143420143)")), true);
  assert.equal(refusedBySystem("win32", new Error("other")), false);
  assert.equal(refusedBySystem("linux", new Error("toast (HRESULT: -2143420143)")), false);
  refused.notifications.show({ title: "任务进展", body: "仍在运行" }, { enabled: true, inTray: true });
  refused.created[0].fail(new Error("Settings prevent the notification (HRESULT: -2143420140)"));
  assert.equal(refused.notifications.status(), "blocked");
  assert.equal(
    refused.notifications.show({ title: "任务进展", body: "仍在运行" }, { enabled: true, inTray: true }),
    false,
  );
  assert.equal(refused.created.length, 1);
  assert.deepEqual(refused.guides, [SETTINGS_URL]);
});
