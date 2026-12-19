export const title = "无签名空闲自动更新";

export const colors = {
  Main: "blue",
  Aside: "orange",
  Ready: "teal",
};

export function state(v) {
  if (v.download === "skipped") return "没有安装标记，跳过更新";
  if (v.download === "failed") return "校验失败，不进入安装";
  if (v.install === "reopened") return "下次启动安静回到托盘";
  if (v.install === "fallback") return "静默失败后改走交互安装";
  if (v.install === "stopped") return "同一版本静默尝试已满三次";
  if (v.install === "quiet") return "空闲时静默安装";
  if (v.hold === "expired") return "更新占用超时后放弃本轮";
  if (v.hold === "held") return "已拿到更新占用";
  if (v.busy === "hard") return "真实任务忙碌，推迟安装";
  if (v.busy === "waiting") return "待确认卡片未满三十分钟";
  if (v.away === "away" && v.download === "ready") return "用户已离开，可以尝试安装";
  if (v.download === "ready") return "更新包已下载并通过校验";
  if (v.channel === "present") return "安装版开始检查更新";
  return "尚未确认安装通道";
}

export function group(v) {
  if (v.download === "skipped" || v.download === "failed" || v.busy === "hard" || v.busy === "waiting" || v.hold === "expired" || v.install === "fallback" || v.install === "stopped") return "Aside";
  if (v.install === "quiet" || v.install === "reopened" || v.download === "ready") return "Ready";
  return "Main";
}

export function step(action) {
  const name = String(action).split("(")[0];
  const labels = {
    SkipNoChannel: "无安装标记则跳过",
    FindChannel: "发现安装通道标记",
    DownloadReady: "下载完成并记下校验通过",
    ChecksumFail: "校验失败",
    SeeBusy: "发现真实忙碌",
    SeeWaiting: "发现未到期确认卡",
    WaitExpires: "等待满三十分钟后不再挡住",
    BusyClears: "忙碌结束",
    GoAway: "锁屏、空闲或藏窗足够久",
    TakeHold: "拿到六十秒内的更新占用",
    HoldExpire: "占用超过六十秒，本轮放弃",
    QuietInstall: "静默安装并重启",
    QuietFail: "静默安装失败",
    TriesExhausted: "三次静默尝试用尽",
    HiddenReopen: "若先前藏窗则安静重开",
  };
  return labels[name] || null;
}
