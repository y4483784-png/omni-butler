// Adapted from Nod desktop/main/login-item.mjs @ 3a2c01f8d7101f592db0ff71318df503e2b82759
// and the saveRendererSettings read-back in desktop/main/main.mjs @ a59f5896ff60193346475b3844e03ab08455c726 (Apache-2.0).
// See desktop/THIRD_PARTY_NOTICES.md.
// NSIS keeps one install path, so this does not use a Squirrel stub.

const BACKGROUND_ARG = "--background";

function readLaunch(app) {
  const current = app.getLoginItemSettings({ args: [BACKGROUND_ARG] });
  return current.executableWillLaunchAtLogin === true;
}

function writeLaunch(app, openAtLogin) {
  app.setLoginItemSettings({
    openAtLogin: openAtLogin === true,
    args: [BACKGROUND_ARG],
  });
}

function setLoginItem({ app, store, packaged, openAtLogin }) {
  const desired = openAtLogin === true;
  const previousStored = store.read().openAtLogin === true;
  if (packaged !== true) {
    return store.write({ openAtLogin: desired });
  }
  const previousLaunch = readLaunch(app);
  let wroteLaunch = false;
  try {
    writeLaunch(app, desired);
    wroteLaunch = true;
    if (readLaunch(app) !== desired) {
      throw new Error("login item readback failed");
    }
    return store.write({ openAtLogin: desired });
  } catch (error) {
    if (wroteLaunch) {
      try {
        writeLaunch(app, previousLaunch);
      } catch {
        // The settings file stays on the previous value either way.
      }
    }
    store.write({ openAtLogin: previousStored });
    const failed = new Error("无法设置开机启动");
    failed.cause = error;
    throw failed;
  }
}

module.exports = {
  BACKGROUND_ARG,
  setLoginItem,
};
