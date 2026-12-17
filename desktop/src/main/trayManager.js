// Adapted from LobsterAI src/main/trayManager.ts @ 487e224a1f28633f541716083082aab6af40956a (MIT).
// Close-to-tray and session-end follow DS-Bot app/src/shell.mjs @ 8f6705615c64f4d4ff4c163d569c853658af1bd1 (Apache-2.0).
// Windows hide uses blur and setSkipTaskbar from Hermes apps/desktop/electron/minimize-to-tray.ts @ 786b952eb72e0e94f1c398cc790cfb69393fd15b (MIT).
// See desktop/THIRD_PARTY_NOTICES.md.

const path = require("path");

const { activateExistingWindow } = require("./singleInstance");

const TRAY_HINT = {
  kind: "tray",
  title: "Omni-Butler 已在托盘继续运行",
  body: "关闭窗口后，后台任务仍会继续。",
  sessionId: null,
};

function trayIconPath({ packaged, resourcesPath, desktopRoot }) {
  if (packaged) return path.join(resourcesPath, "tray", "icon.ico");
  return path.join(desktopRoot, "resources", "tray", "icon.ico");
}

function launchedInBackground(argv) {
  return Array.isArray(argv) && argv.includes("--background");
}

function initialWindows(argv) {
  const background = launchedInBackground(argv);
  return {
    background,
    showStart: !background,
    showMain: !background,
  };
}

function hideToTray(win, platform) {
  if (!win || (typeof win.isDestroyed === "function" && win.isDestroyed())) return false;
  if (platform === "win32") {
    if (typeof win.blur === "function") win.blur();
    if (typeof win.setSkipTaskbar === "function") win.setSkipTaskbar(true);
  }
  if (typeof win.hide === "function") win.hide();
  return true;
}

function handleMainClose({ event, leaving, win, platform }) {
  if (leaving) return { hidden: false };
  if (event && typeof event.preventDefault === "function") event.preventDefault();
  return { hidden: hideToTray(win, platform) };
}

function activationForSecondLaunch({ windows, launchedHidden, ready }) {
  if (activateExistingWindow(windows)) return { action: "focus" };
  if (ready) return { action: "open-main" };
  if (launchedHidden) return { action: "wait-hidden" };
  return { action: "show-start" };
}

function trayMenuTemplate({ onOpen, onCheckUpdate, onResetPassword, onRestartAndUpdate, onExit, updateReady }) {
  const items = [
    { label: "打开 Omni-Butler", click: onOpen },
    { label: "检查更新", click: onCheckUpdate },
  ];
  if (updateReady === true && typeof onRestartAndUpdate === "function") {
    items.push({ label: "立即重启并更新", click: onRestartAndUpdate });
  }
  items.push(
    { label: "重置本机管理员密码", click: onResetPassword },
    { type: "separator" },
    { label: "退出", click: onExit },
  );
  return items;
}

async function quitRunningChildren({ worker, backend }) {
  if (worker && typeof worker.stopAllForQuit === "function") await worker.stopAllForQuit();
  if (backend && typeof backend.stopAllForQuit === "function") await backend.stopAllForQuit();
}

async function confirmPasswordReset({ dialog, clipboard, rotate, log = console }) {
  const confirm = await dialog.showMessageBox({
    type: "warning",
    buttons: ["重置", "取消"],
    defaultId: 1,
    cancelId: 1,
    noLink: true,
    title: "重置本机管理员密码",
    message: "将为管理员生成一个新密码。当前密码会立即失效。",
  });
  if (!confirm || confirm.response !== 0) return { reset: false };
  let password;
  try {
    password = rotate();
  } catch (error) {
    log.warn?.("omni-butler: admin password reset failed");
    await dialog.showMessageBox({
      type: "error",
      buttons: ["关闭"],
      title: "重置本机管理员密码",
      message: "密码没有重置。",
    });
    return { reset: false };
  }
  const shown = await dialog.showMessageBox({
    type: "info",
    buttons: ["复制", "关闭"],
    defaultId: 0,
    cancelId: 1,
    noLink: true,
    title: "新的管理员密码",
    message: "请复制并妥善保存。此密码不会再次显示。",
    detail: password,
  });
  if (shown && shown.response === 0 && clipboard && typeof clipboard.writeText === "function") {
    clipboard.writeText(password);
  }
  return { reset: true };
}

function createTray({ iconPath, onOpen, onCheckUpdate, onResetPassword, onRestartAndUpdate, onExit, updateReady }) {
  const { Menu, Tray, nativeImage } = require("electron");
  const tray = new Tray(nativeImage.createFromPath(iconPath));
  tray.setToolTip("Omni-Butler");
  function menu() {
    return Menu.buildFromTemplate(
      trayMenuTemplate({
        onOpen,
        onCheckUpdate,
        onResetPassword,
        onRestartAndUpdate,
        onExit,
        updateReady: typeof updateReady === "function" ? updateReady() === true : updateReady === true,
      }),
    );
  }
  tray.on("click", () => onOpen());
  tray.on("right-click", () => tray.popUpContextMenu(menu()));
  return {
    destroy() {
      tray.removeAllListeners();
      tray.destroy();
    },
  };
}

module.exports = {
  TRAY_HINT,
  trayIconPath,
  launchedInBackground,
  initialWindows,
  hideToTray,
  handleMainClose,
  activationForSecondLaunch,
  trayMenuTemplate,
  quitRunningChildren,
  confirmPasswordReset,
  createTray,
};
