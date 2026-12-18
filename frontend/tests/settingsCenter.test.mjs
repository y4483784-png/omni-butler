import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { register } from "node:module";
import test from "node:test";
import { Window } from "happy-dom";

register(new URL("./resolve-ts.mjs", import.meta.url), import.meta.url);

const {
  resolveSettingsSection,
  visibleSettingsNav,
} = await import("../src/components/settings/sections.ts");
const { requestConfirm, settleConfirm, getConfirmRequest } = await import("../src/components/confirm.ts");
const { showToast, getToasts, dismissToast } = await import("../src/components/toast.ts");

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

test("settings nav hides desktop pages on the web and admin pages for a member", () => {
  const webMember = visibleSettingsNav({ desktop: false, admin: false }).flatMap((group) => group.items.map((item) => item.id));
  assert.deepEqual(webMember, ["devices", "security"]);
  const desktopAdmin = visibleSettingsNav({ desktop: true, admin: true }).flatMap((group) => group.items.map((item) => item.id));
  assert.deepEqual(desktopAdmin, ["general", "models", "updates", "devices", "users", "audit", "security"]);
  assert.equal(resolveSettingsSection("general", { desktop: false, admin: true }), "devices");
  assert.equal(resolveSettingsSection("users", { desktop: true, admin: false }), "devices");
  assert.equal(resolveSettingsSection("audit", { desktop: false, admin: true }), "audit");
});

test("the settings window is one admin-card dialog with DS-Bot geometry", () => {
  const center = read("../src/components/settings/SettingsCenter.tsx");
  const sections = read("../src/components/settings/sections.ts");
  const css = read("../src/styles.css");
  assert.match(center, /<dialog\s+className="settings-window admin-card"/);
  assert.match(center, /aria-label="关闭"/);
  assert.match(center, /useAdminDialog/);
  assert.match(sections, /label: "桌面"/);
  assert.match(sections, /label: "管理"/);
  assert.match(sections, /label: "账户"/);
  assert.match(css, /dialog\.settings-window\.admin-card\s*\{[^}]*width:\s*min\(960px,\s*calc\(100vw - 48px\)\)/);
  assert.match(css, /dialog\.settings-window\.admin-card\s*\{[^}]*height:\s*min\(640px,\s*calc\(100vh - 64px\)\)/);
  assert.match(css, /\.settings-nav\s*\{[^}]*width:\s*200px/);
  assert.match(css, /\.settings-content\s*\{[^}]*max-width:\s*720px/);
  const window = new Window({ width: 1280, height: 820 });
  const style = window.document.createElement("style");
  style.textContent = `${read("../src/styles/tokens.css")}\n${css}`;
  window.document.head.appendChild(style);
  const dialog = window.document.createElement("dialog");
  dialog.className = "settings-window admin-card";
  dialog.setAttribute("open", "");
  window.document.body.append(dialog);
  assert.equal(window.getComputedStyle(dialog).borderRadius, "16px");
});

test("account menu items open SettingsCenter and the home screen stays lazy", () => {
  const sidebar = read("../src/components/SessionSidebar.tsx");
  const app = read("../src/App.tsx");
  const devices = read("../src/components/DevicesPanel.tsx");
  const users = read("../src/components/UserAdminPanel.tsx");
  const audit = read("../src/components/AuditPanel.tsx");
  assert.match(sidebar, /openSettings\("general"\)/);
  assert.match(sidebar, /openSettings\("devices"\)/);
  assert.match(sidebar, /openSettings\("users"\)/);
  assert.match(sidebar, /openSettings\("audit"\)/);
  assert.match(sidebar, /openSettings\("security"\)/);
  assert.match(sidebar, /aria-label="账户"/);
  assert.match(sidebar, /<SettingsCenter/);
  assert.doesNotMatch(sidebar, /listDevices|listToolAudits|getLocalDeviceStatus|\/api\/auth\/users|\/api\/audit\/tools|\/api\/desktop\/devices/);
  assert.doesNotMatch(app, /listDevices|listToolAudits|getLocalDeviceStatus|\/api\/auth\/users|\/api\/audit\/tools|\/api\/desktop\/devices/);
  assert.match(app, /<ConfirmDialog/);
  assert.match(app, /<ToastHost/);
  assert.match(devices, /名称/);
  assert.match(devices, /建立时间/);
  assert.match(devices, /操作/);
  assert.match(devices, /btn-secondary danger/);
  assert.match(devices, /if \(isDesktopShell\(\)\) \{\s*getLocalDeviceStatus/);
  assert.match(users, /这里只能创建用户。目前没有用户列表接口。/);
  assert.match(users, /已创建用户「/);
  assert.doesNotMatch(audit, /容器重建后仍保留在数据库。/);
  assert.match(audit, /decision-pill/);
  assert.match(audit, /row\.decision/);
  assert.match(audit, /row\.user_id/);
});

test("desktop model and update pages use Chinese labels and right-aligned actions", () => {
  const panel = read("../src/components/DesktopSettingsPanel.tsx");
  assert.match(panel, /模型地址/);
  assert.match(panel, /密钥/);
  assert.match(panel, /已保存/);
  assert.match(panel, /当前版本/);
  assert.match(panel, /检查更新/);
  assert.match(panel, /立即重启并更新/);
  assert.match(panel, /打开设备/);
  assert.match(panel, /打开日志目录/);
  assert.match(panel, /本机工具已就绪/);
  assert.doesNotMatch(panel, /desktop-llm-save/);
  assert.doesNotMatch(panel, /LLM Base URL/);
  assert.doesNotMatch(panel, /API Key/);
});

test("login, artifacts, acknowledge, and markdown copy are Chinese", () => {
  const login = read("../src/components/LoginPage.tsx");
  const artifacts = read("../src/components/ArtifactsPanel.tsx");
  const markdown = read("../src/components/Markdown.tsx");
  const acknowledge = read("../src/components/AcknowledgeCard.tsx");
  const client = read("../src/api/client.ts");
  const css = read("../src/styles.css");
  assert.match(login, /<BrandMark size=\{40\} \/>/);
  assert.match(login, /className="auth-error"/);
  assert.match(css, /\.auth-card\s*\{[^}]*box-shadow:\s*var\(--ob-shadow-3\)/);
  assert.match(css, /\.auth-error\s*\{[^}]*background:\s*var\(--ob-danger-bg\)/);
  assert.match(artifacts, /aria-label="产物面板"/);
  assert.match(artifacts, /图表/);
  assert.match(artifacts, /文档/);
  assert.match(artifacts, /代码/);
  assert.doesNotMatch(artifacts, />Artifact</);
  assert.match(markdown, /在产物中打开/);
  assert.match(acknowledge, /确认并允许再试一次/);
  assert.match(acknowledge, /已确认/);
  assert.match(acknowledge, /暂时无法确认这次未完成的调用/);
  assert.match(client, /暂时无法确认这次未完成的调用/);
  assert.doesNotMatch(acknowledge, /Acknowledge and allow one new attempt/);
  assert.match(css, /\.bubble table\s*\{[^}]*tabular-nums/);
  assert.match(css, /\.bubble th\s*\{[^}]*background:\s*var\(--ob-bg-sidebar\)/);
  assert.match(css, /\.bubble th,\s*\n\.bubble td\s*\{[^}]*padding:\s*12px/);
});

test("confirm and toast replace window dialogs", async () => {
  const previous = globalThis.window;
  const window = new Window();
  globalThis.window = window;
  try {
    const pending = requestConfirm("确定删除这条记忆？删除后新会话将不再使用它。");
    assert.equal(getConfirmRequest()?.message, "确定删除这条记忆？删除后新会话将不再使用它。");
    settleConfirm(true);
    assert.equal(await pending, true);
    showToast("断开失败");
    assert.equal(getToasts()[0]?.message, "断开失败");
    dismissToast(getToasts()[0].id);
    assert.equal(getToasts().length, 0);
  } finally {
    if (previous === undefined) delete globalThis.window;
    else globalThis.window = previous;
  }
});

test("frontend source no longer calls window.confirm or window.alert", () => {
  const root = new URL("../src/", import.meta.url);
  const files = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const next = new URL(`${entry.name}${entry.isDirectory() ? "/" : ""}`, dir);
      if (entry.isDirectory()) walk(next);
      else if (/\.(ts|tsx)$/.test(entry.name)) files.push(next);
    }
  };
  walk(root);
  for (const file of files) {
    const source = readFileSync(file, "utf8");
    assert.doesNotMatch(source, /window\.(confirm|alert)/, file.pathname);
  }
});
