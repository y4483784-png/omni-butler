import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import { BACKGROUND_ARG, setLoginItem } from "../src/main/loginItem.js";
import { createSettingsStore, publicDesktopSettings } from "../src/main/settingsStore.js";

function tempFile() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "omni-settings-"));
  return path.join(root, "settings.json");
}

function appDouble() {
  let launch = false;
  const calls = [];
  return {
    calls,
    launch: () => launch,
    setLoginItemSettings(options) {
      calls.push(options);
      launch = options.openAtLogin === true;
    },
    getLoginItemSettings() {
      return { executableWillLaunchAtLogin: launch };
    },
  };
}

test("desktop settings default to login off and notifications on", () => {
  const store = createSettingsStore(tempFile());
  assert.deepEqual(store.read(), { openAtLogin: false, notifications: true, trayHintShown: false });
  const broken = tempFile();
  fs.writeFileSync(broken, "{");
  assert.equal(createSettingsStore(broken).read().notifications, true);
});

test("enabling login at startup writes --background and reads it back", () => {
  const store = createSettingsStore(tempFile());
  const app = appDouble();
  const saved = setLoginItem({ app, store, packaged: true, openAtLogin: true });
  assert.equal(saved.openAtLogin, true);
  assert.deepEqual(app.calls, [{ openAtLogin: true, args: [BACKGROUND_ARG] }]);
  assert.equal(app.launch(), true);
  const cleared = setLoginItem({ app, store, packaged: true, openAtLogin: false });
  assert.equal(cleared.openAtLogin, false);
  assert.deepEqual(app.calls[1], { openAtLogin: false, args: [BACKGROUND_ARG] });
  assert.equal(store.read().openAtLogin, false);
});

test("a failed login item write rolls the setting and the launch entry back", () => {
  const store = createSettingsStore(tempFile());
  const calls = [];
  let launch = false;
  const app = {
    setLoginItemSettings(options) {
      calls.push(options);
      launch = options.openAtLogin === true;
    },
    getLoginItemSettings() {
      return { executableWillLaunchAtLogin: launch ? false : launch };
    },
  };
  assert.throws(
    () => setLoginItem({ app, store, packaged: true, openAtLogin: true }),
    /无法设置开机启动/,
  );
  assert.equal(store.read().openAtLogin, false);
  assert.deepEqual(calls[0], { openAtLogin: true, args: [BACKGROUND_ARG] });
  assert.deepEqual(calls[1], { openAtLogin: false, args: [BACKGROUND_ARG] });
  assert.equal(launch, false);
});

test("a settings write failure restores the previous launch entry", () => {
  const file = tempFile();
  const store = createSettingsStore(file);
  const app = appDouble();
  const realWrite = store.write.bind(store);
  store.write = (patch) => {
    if (patch.openAtLogin === true) throw new Error("disk");
    return realWrite(patch);
  };
  assert.throws(
    () => setLoginItem({ app, store, packaged: true, openAtLogin: true }),
    /无法设置开机启动/,
  );
  assert.equal(store.read().openAtLogin, false);
  assert.equal(app.launch(), false);
  assert.deepEqual(app.calls.at(-1), { openAtLogin: false, args: [BACKGROUND_ARG] });
});

test("an unpackaged shell stores the preference without touching login items", () => {
  const store = createSettingsStore(tempFile());
  const app = appDouble();
  const saved = setLoginItem({ app, store, packaged: false, openAtLogin: true });
  assert.equal(saved.openAtLogin, true);
  assert.deepEqual(app.calls, []);
});

test("the settings view tells the page a key exists and does not include the key", () => {
  const secret = "sk-live-secret-value";
  const view = publicDesktopSettings({
    stored: { openAtLogin: false, notifications: true },
    secrets: { LLM_BASE_URL: "https://llm.example/v1", LLM_API_KEY: secret },
    version: "0.1.0",
  });
  assert.equal(view.apiKeySet, true);
  assert.equal(view.llmBaseUrl, "https://llm.example/v1");
  assert.equal(view.version, "0.1.0");
  assert.equal(view.updateState, "unknown");
  assert.equal(JSON.stringify(view).includes(secret), false);
  assert.equal("LLM_API_KEY" in view, false);
});
