export const title = "确认卡与常驻工具工人";

export const colors = {
  Main: "blue",
  Aside: "orange",
  Ready: "teal",
};

export function state(v) {
  if (v.result === "denied") return "网页无法确认本机操作";
  if (v.result === "lost") return "崩溃后回报结果丢失";
  if (v.result === "redo") return "只读任务崩溃后重做一次";
  if (v.worker === "down" && v.kind === "confirm") return "确认执行中工人崩溃";
  if (v.worker === "down") return "只读领取中工人崩溃";
  if (v.result === "done" && v.kind === "confirm") return "确认后执行并续跑";
  if (v.result === "done") return "只读任务直接完成";
  if (v.claim === "armed") return "确认已武装，准备执行";
  if (v.card === "open") return "确认卡等待用户";
  if (v.claim === "claimed") return "工人已领取只读任务";
  if (v.kind === "readonly") return "只读任务已排队";
  return "工人待命";
}

export function group(v) {
  if (v.result === "lost" || v.result === "denied" || v.result === "redo" || v.worker === "down") return "Aside";
  if (v.result === "done") return "Ready";
  return "Main";
}

export function step(action) {
  const name = String(action).split("(")[0];
  const labels = {
    ParkReadonly: "只读工具直接排队",
    OpenCard: "写改终端等操作弹出确认卡",
    ClaimReadonly: "工人领取只读任务",
    FinishReadonly: "只读任务执行并回报",
    ConfirmCard: "用户确认后武装执行",
    FinishConfirm: "确认任务执行并续跑",
    CrashAfterArm: "武装后工人崩溃",
    RecoverLost: "重启后不重做，回报丢失",
    CrashReadonly: "只读执行中工人崩溃",
    RedoReadonly: "只读任务允许重做一次",
    WebConfirm: "网页没有确认按钮和包头",
  };
  return labels[name] || null;
}
