import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { register } from "node:module";
import test from "node:test";
import { Window } from "happy-dom";

register(new URL("./resolve-ts.mjs", import.meta.url), import.meta.url);

const { parseLocalDeviceStatus, parseDesktopSettings, isDesktopShell, recreateLocalDevice } = await import(
  "../src/desktop/bridge.ts"
);

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

test("local device status keeps revoked and treats garbage as not enrolled", () => {
  assert.deepEqual(parseLocalDeviceStatus({ state: "revoked", label: "studio" }), {
    state: "revoked",
    label: "studio",
  });
  assert.deepEqual(parseLocalDeviceStatus({ state: "nope", label: 4 }), {
    state: "not_enrolled",
    label: null,
  });
  assert.deepEqual(parseLocalDeviceStatus(null), {
    state: "not_enrolled",
    label: null,
  });
});

test("desktop settings default login off and keep an explicit notifications false", () => {
  const missing = parseDesktopSettings({});
  assert.equal(missing.openAtLogin, false);
  assert.equal(missing.notifications, true);
  const silenced = parseDesktopSettings({ notifications: false });
  assert.equal(silenced.notifications, false);
  assert.equal(silenced.openAtLogin, false);
  assert.equal(parseDesktopSettings({ openAtLogin: "yes" }).openAtLogin, false);
  assert.equal(parseDesktopSettings({ notifications: false }).notifications, false);
  const withKey = parseDesktopSettings({ apiKey: "secret", apiKeySet: true });
  assert.equal(withKey.apiKeySet, true);
  assert.equal("apiKey" in withKey, false);
});

test("the web client reads local status and does not enroll or recreate over HTTP", () => {
  const client = read("../src/api/client.ts");
  assert.match(client, /\/api\/desktop\/local\/status/);
  assert.equal(client.includes("enrollDevice"), false);
  assert.equal(client.includes("/api/desktop/devices/local/recreate"), false);
});

test("the devices panel recreates through the bridge", () => {
  const panel = read("../src/components/DevicesPanel.tsx");
  const bridge = read("../src/desktop/bridge.ts");
  assert.match(panel, /本机设备已撤销，本地工具已停用/);
  assert.match(panel, /重新建立本机设备/);
  assert.match(panel, /recreateLocalDevice/);
  assert.equal(panel.includes("/api/desktop/devices/local/recreate"), false);
  assert.match(bridge, /desktop-recreate/);
});

test("desktop settings stay behind the desktop shell and default login off", () => {
  const panel = read("../src/components/DesktopSettingsPanel.tsx");
  const sidebar = read("../src/components/SessionSidebar.tsx");
  const center = read("../src/components/settings/SettingsCenter.tsx");
  const bridge = read("../src/desktop/bridge.ts");
  const buttonAt = sidebar.indexOf("桌面设置");
  const gateAt = sidebar.lastIndexOf("isDesktopShell", buttonAt);
  assert.ok(buttonAt > gateAt && gateAt >= 0);
  const mountAt = center.indexOf("<DesktopSettingsPanel");
  const mountGate = center.lastIndexOf("isDesktopShell", mountAt);
  assert.ok(mountAt > mountGate && mountGate >= 0);
  assert.match(panel, /开机自动启动/);
  assert.match(panel, /DEFAULT_DESKTOP_SETTINGS/);
  assert.doesNotMatch(panel, /<dialog/);
  assert.match(bridge, /openAtLogin: false/);
});

test("the shell flag is true only for an object bridge and a missing recreate stays in the click handler", async () => {
  const previous = globalThis.window;
  try {
    globalThis.window = { omniDesktop: null };
    assert.equal(isDesktopShell(), false);
    globalThis.window = {};
    assert.equal(isDesktopShell(), false);
    globalThis.window = { omniDesktop: { getSettings() { return Promise.resolve({}); } } };
    assert.equal(isDesktopShell(), true);
    globalThis.window = { omniDesktop: {} };
    assert.equal(isDesktopShell(), true);
    let thrown = null;
    function onClick() {
      void recreateLocalDevice().catch((err) => {
        thrown = err;
      });
    }
    assert.doesNotThrow(onClick);
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.ok(thrown instanceof Error);
    assert.match(thrown.message, /无法重新建立本机设备/);
  } finally {
    if (previous === undefined) delete globalThis.window;
    else globalThis.window = previous;
  }
});

test("bright cards, pills, and the upcoming strip use the daylight tokens", () => {
  const window = new Window({ width: 1280, height: 820 });
  const style = window.document.createElement("style");
  style.textContent = `${read("../src/styles/tokens.css")}\n${read("../src/styles.css")}`;
  window.document.head.appendChild(style);
  const upcoming = window.document.createElement("aside");
  upcoming.className = "upcoming-events";
  const primary = window.document.createElement("button");
  primary.className = "btn-primary";
  const danger = window.document.createElement("button");
  danger.className = "btn-danger";
  const command = window.document.createElement("code");
  command.className = "desktop-command";
  const dialog = window.document.createElement("dialog");
  dialog.className = "admin-card";
  window.document.body.append(upcoming, primary, danger, command, dialog);
  assert.equal(window.getComputedStyle(upcoming).borderRadius, "12px");
  assert.equal(window.getComputedStyle(upcoming).boxShadow, "none");
  const primaryStyle = window.getComputedStyle(primary);
  assert.equal(primaryStyle.backgroundColor, "#4D6BFE");
  assert.equal(primaryStyle.color, "#FFFFFF");
  assert.equal(primaryStyle.borderRadius, "999px");
  assert.equal(primaryStyle.borderTopStyle, "none");
  assert.equal(window.getComputedStyle(danger).backgroundColor, "#D11A2E");
  assert.equal(window.getComputedStyle(danger).color, "#FFFFFF");
  assert.equal(window.getComputedStyle(command).backgroundColor, "#F7F7F7");
  assert.match(window.getComputedStyle(command).fontFamily, /monospace|Cascadia|Consolas|Menlo/i);
  assert.equal(window.getComputedStyle(dialog).borderRadius, "16px");
  assert.match(read("../src/styles.css"), /dialog\.admin-card::backdrop\s*\{\s*background:\s*var\(--ob-scrim\)/);
});
