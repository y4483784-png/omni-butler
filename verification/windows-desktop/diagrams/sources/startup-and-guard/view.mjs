export const title = "启动守护与退出";

export const colors = {
  Main: "blue",
  Aside: "orange",
  Ready: "teal",
};

export function state(v) {
  if (v.lock === "refused") return "第二实例退出";
  if (v.parent === "lost") return "父进程消失后子进程自退";
  if (v.lock === "held" && v.window === "none" && v.backend === "down" && v.identity !== "none") return "托盘退出后已停干净";
  if (v.identity === "failed") return "本机身份加载失败";
  if (v.backend === "failed") return "连续失败后停在错误页";
  if (v.worker === "paused") return "本机设备已撤销，工人暂停";
  if (v.window === "tray") return "关窗后托盘常驻";
  if (v.worker === "down" && v.backend === "ready") return "工具工人崩溃，等待重拉";
  if (v.backend === "backoff") return "后端崩溃，退避重拉";
  if (v.window === "main" && v.backend === "ready") return "工作区可用";
  if (v.backend === "starting") return "正在等后端就绪";
  if (v.identity === "loaded") return "身份已就绪，准备拉起后端";
  if (v.window === "start") return "启动等待窗";
  if (v.lock === "held") return "已拿到单实例锁";
  return "进程刚启动";
}

export function group(v) {
  if (v.lock === "refused" || v.parent === "lost" || v.identity === "failed" || v.backend === "failed" || v.backend === "backoff" || v.worker === "paused" || v.worker === "down" && v.backend === "ready") return "Aside";
  if (v.window === "main" || v.window === "tray") return "Ready";
  return "Main";
}

export function step(action) {
  const name = String(action).split("(")[0];
  const labels = {
    AcquireLock: "拿到单实例锁",
    RefuseLock: "锁被占用，本进程退出",
    LoadIdentity: "加载本机身份和随机口令",
    IdentityFail: "身份加载失败",
    StartBackend: "拉起本机后端",
    BackendReady: "健康检查通过，拉起工具工人",
    BackendCrash: "后端退出",
    BackendRetry: "退避后再拉起",
    BackendGiveUp: "五分钟内失败三次",
    UserRetry: "用户点重试",
    WorkerCrash: "工具工人退出",
    WorkerRelaunch: "不带进程树地重拉工人",
    RevokeWorker: "设备撤销后工人暂停",
    CloseToTray: "关窗缩到托盘",
    ParentLost: "父进程消失满五秒",
    TrayExit: "托盘退出并结束进程树",
  };
  return labels[name] || null;
}
