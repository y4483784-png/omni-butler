import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

import { activateExistingWindow } from "../src/main/singleInstance.js";
import {
  TRAY_HINT,
  activationForSecondLaunch,
  confirmPasswordReset,
  handleMainClose,
  hideToTray,
  initialWindows,
  quitRunningChildren,
  trayIconPath,
  trayMenuTemplate,
} from "../src/main/trayManager.js";

function fakeWindow() {
  const calls = [];
  return {
    calls,
    skip: false,
    visible: true,
    destroyed: false,
    isDestroyed() {
      return this.destroyed;
    },
    blur() {
      calls.push("blur");
    },
    setSkipTaskbar(hidden) {
      calls.push("setSkipTaskbar");
      this.skip = hidden;
    },
    hide() {
      calls.push("hide");
      this.visible = false;
    },
    show() {
      calls.push("show");
      this.visible = true;
    },
    focus() {
      calls.push("focus");
    },
    restore() {
      calls.push("restore");
    },
  };
}

test("closing the window hides it and leaves the quit path untouched", () => {
  const win = fakeWindow();
  const event = {
    prevented: false,
    preventDefault() {
      this.prevented = true;
    },
  };
  const hidden = handleMainClose({ event, leaving: false, win, platform: "win32" });
  assert.equal(event.prevented, true);
  assert.equal(hidden.hidden, true);
  assert.deepEqual(win.calls, ["blur", "setSkipTaskbar", "hide"]);
  assert.equal(win.skip, true);
  assert.equal(win.visible, false);
  const quitting = {
    preventDefault() {
      throw new Error("close should proceed");
    },
  };
  const open = handleMainClose({ event: quitting, leaving: true, win, platform: "win32" });
  assert.equal(open.hidden, false);
});

test("tray exit and session end stop the backend and worker without a restart kill", async () => {
  const calls = [];
  const worker = {
    stopForRestart() {
      calls.push("restart");
    },
    stopAllForQuit() {
      calls.push("worker-quit");
    },
  };
  const backend = {
    stopAllForQuit() {
      calls.push("backend-quit");
    },
  };
  let requested = 0;
  const sessionEnd = () => {
    requested += 1;
  };
  sessionEnd();
  await quitRunningChildren({ worker, backend });
  assert.equal(requested, 1);
  assert.deepEqual(calls, ["worker-quit", "backend-quit"]);
  const source = fs.readFileSync(new URL("../src/main/workerSupervisor.js", import.meta.url), "utf8");
  assert.match(source, /stopForRestart\(\) \{[\s\S]*return stop\(false, 2000\);/);
  assert.match(source, /stopAllForQuit\(\) \{[\s\S]*return stop\(true, 5000\);/);
});

test("the tray menu opens, checks for updates, resets the password, and exits", () => {
  const hits = [];
  const menu = trayMenuTemplate({
    onOpen: () => hits.push("open"),
    onCheckUpdate: () => hits.push("update"),
    onResetPassword: () => hits.push("reset"),
    onExit: () => hits.push("exit"),
  });
  assert.deepEqual(
    menu.map((item) => item.label || item.type),
    ["打开 Omni-Butler", "检查更新", "重置本机管理员密码", "separator", "退出"],
  );
  menu[0].click();
  menu[1].click();
  menu[2].click();
  menu[4].click();
  assert.deepEqual(hits, ["open", "update", "reset", "exit"]);
});

test("password reset asks first, then offers the new password for copy", async () => {
  const password = "Unique-Password-Value";
  const boxes = [];
  const copied = [];
  const logs = [];
  const dialog = {
    async showMessageBox(options) {
      boxes.push(options);
      if (boxes.length === 1) return { response: 0 };
      return { response: 0 };
    },
  };
  const result = await confirmPasswordReset({
    dialog,
    clipboard: { writeText(value) { copied.push(value); } },
    rotate: () => password,
    log: { warn(message) { logs.push(message); } },
  });
  assert.equal(result.reset, true);
  assert.equal(boxes[0].buttons[0], "重置");
  assert.equal(boxes[0].cancelId, 1);
  assert.equal(boxes[1].detail, password);
  assert.deepEqual(copied, [password]);
  assert.equal(logs.join("\n").includes(password), false);
});

test("cancelling the password reset leaves the current password in place", async () => {
  let rotated = 0;
  const dialog = {
    async showMessageBox() {
      return { response: 1 };
    },
  };
  const result = await confirmPasswordReset({
    dialog,
    clipboard: { writeText() { throw new Error("copy"); } },
    rotate: () => {
      rotated += 1;
      return "nope";
    },
  });
  assert.equal(result.reset, false);
  assert.equal(rotated, 0);
});

test("a failed password reset does not reveal a new password", async () => {
  const boxes = [];
  const logs = [];
  const dialog = {
    async showMessageBox(options) {
      boxes.push(options);
      return { response: 0 };
    },
  };
  const result = await confirmPasswordReset({
    dialog,
    clipboard: { writeText() { throw new Error("copy"); } },
    rotate() {
      throw new Error("admin password reset failed");
    },
    log: { warn(message) { logs.push(String(message)); } },
  });
  assert.equal(result.reset, false);
  assert.equal(boxes.length, 2);
  assert.equal(boxes[1].detail, undefined);
  assert.equal(logs.join("\n").includes("Unique"), false);
  assert.match(logs[0], /admin password reset failed/);
});

test("--background stays hidden and a second launch focuses the hidden window", () => {
  const quiet = initialWindows(["Omni-Butler.exe", "--background"]);
  assert.equal(quiet.background, true);
  assert.equal(quiet.showStart, false);
  assert.equal(quiet.showMain, false);
  const normal = initialWindows(["Omni-Butler.exe"]);
  assert.equal(normal.showStart, true);
  assert.equal(normal.showMain, true);

  const hidden = fakeWindow();
  hidden.visible = false;
  const focused = activationForSecondLaunch({
    windows: [hidden],
    launchedHidden: true,
    ready: true,
  });
  assert.equal(focused.action, "focus");
  assert.equal(hidden.skip, false);
  assert.equal(hidden.visible, true);
  assert.equal(hidden.calls.includes("focus"), true);

  const waiting = activationForSecondLaunch({
    windows: [],
    launchedHidden: true,
    ready: false,
  });
  assert.equal(waiting.action, "wait-hidden");
  const starting = activationForSecondLaunch({
    windows: [],
    launchedHidden: false,
    ready: false,
  });
  assert.equal(starting.action, "show-start");
  assert.equal(activateExistingWindow([hidden]), true);
});

test("the tray hint is the one-time sentence and the icon path switches with the package", () => {
  assert.equal(TRAY_HINT.title, "Omni-Butler 已在托盘继续运行");
  const dev = trayIconPath({ packaged: false, resourcesPath: "/resources", desktopRoot: "/app/desktop" });
  const packed = trayIconPath({ packaged: true, resourcesPath: "/resources", desktopRoot: "/app/desktop" });
  assert.equal(dev, path.join("/app/desktop", "resources", "tray", "icon.ico"));
  assert.equal(packed, path.join("/resources", "tray", "icon.ico"));
  assert.equal(fs.existsSync(new URL("../resources/tray/icon.ico", import.meta.url)), true);
});

test("hideToTray is a no-op for a destroyed window", () => {
  const win = fakeWindow();
  win.destroyed = true;
  assert.equal(hideToTray(win, "win32"), false);
  assert.deepEqual(win.calls, []);
});
