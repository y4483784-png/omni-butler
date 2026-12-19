export const title = "Windows 桌面版总流程";

export const colors = {
  Main: "blue",
  Aside: "orange",
  End: "teal",
};

export function state(v) {
  if (v.lock === "refused") return "第二实例退出";
  if (v.shell === "quit") return "已退出";
  if (v.shell === "quitting") return "正在退出";
  if (v.update === "installing") return "空闲时安装更新";
  if (v.shell === "failed") return "启动失败";
  if (v.window === "tray") return "托盘常驻";
  if (v.shell === "ready" && v.update === "done") return "更新后继续使用";
  if (v.shell === "ready") return "工作区可用";
  if (v.shell === "booting" && v.children === "down" && v.window === "main") return "子进程崩溃后重拉";
  if (v.shell === "booting") return "启动等待";
  if (v.lock === "held") return "已拿到单实例锁";
  return "进程刚启动";
}

export function group(v) {
  if (v.lock === "refused" || v.shell === "failed" || v.shell === "quitting" || v.shell === "quit") return "Aside";
  if (v.shell === "ready" || v.window === "tray" || v.update === "done") return "End";
  return "Main";
}

export function step(action) {
  const name = String(action).split("(")[0];
  const labels = {
    AcquireLock: "拿到单实例锁",
    RefuseLock: "锁被占用，本进程退出",
    StartBoot: "显示启动等待窗",
    BootFail: "启动失败",
    RetryBoot: "用户点重试",
    BackendReady: "后端就绪，打开工作区",
    CloseToTray: "关窗缩到托盘",
    ReopenMain: "从托盘打开窗口",
    ChildCrash: "子进程崩溃，监督器重拉",
    ParentLost: "父进程消失，子进程自退",
    QuietInstall: "空闲时静默安装更新",
    InstallDone: "更新后重新进入工作区",
    TrayExit: "托盘退出",
    QuitDone: "停掉后端和工具工人",
  };
  return labels[name] || null;
}
