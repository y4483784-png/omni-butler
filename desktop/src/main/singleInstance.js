// Adapted from OpenMausBot electron/single-instance.mjs @ 1ca63f8214f9c1f3d17ce75a3d0861cb17c9b0f3 (Apache-2.0). See desktop/THIRD_PARTY_NOTICES.md.

function createSingleInstance(app) {
  let held = false;
  return {
    acquire() {
      held = app.requestSingleInstanceLock() === true;
      return held;
    },
    release() {
      if (!held) return false;
      if (typeof app.hasSingleInstanceLock === "function" && app.hasSingleInstanceLock() === false) {
        held = false;
        return false;
      }
      app.releaseSingleInstanceLock();
      held = false;
      return true;
    },
  };
}

function activateExistingWindow(windows) {
  const alive = [];
  for (const win of windows) {
    if (win && typeof win.isDestroyed === "function" && !win.isDestroyed()) alive.push(win);
  }
  if (alive.length === 0) return false;
  let target = alive[0];
  for (const win of alive) {
    if (typeof win.isFocused === "function" && win.isFocused()) target = win;
  }
  if (typeof target.setSkipTaskbar === "function") target.setSkipTaskbar(false);
  if (typeof target.restore === "function") target.restore();
  target.show();
  target.focus();
  return true;
}

module.exports = { createSingleInstance, activateExistingWindow };
