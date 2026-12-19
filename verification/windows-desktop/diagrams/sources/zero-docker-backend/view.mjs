export const title = "零 Docker 本机后端";

export const colors = {
  Main: "blue",
  Aside: "orange",
  Ready: "teal",
};

export function state(v) {
  if (v.phase === "stopped") return "后端已停并做日志收尾";
  if (v.txn === "refused") return "已有普通事务时拒绝立刻写锁";
  if (v.blob === "rejected") return "越界文件键被拒绝";
  if (v.job === "held") return "更新占用期间新作业被拒";
  if (v.job === "running") return "进程内作业正在跑";
  if (v.blob === "stored") return "聊天图片已落到本机目录";
  if (v.txn === "immediate") return "写入口拿到立刻写锁";
  if (v.txn === "deferred") return "只读事务保持默认开启";
  if (v.phase === "serving") return "本机后端已对外服务";
  return "启动时先换代并清扫旧投递";
}

export function group(v) {
  if (v.txn === "refused" || v.blob === "rejected" || v.job === "held" || v.phase === "stopped") return "Aside";
  if (v.phase === "serving") return "Ready";
  return "Main";
}

export function step(action) {
  const name = String(action).split("(")[0];
  const labels = {
    Reconcile: "标记上一代未结束投递",
    OpenDeferred: "只读请求开普通事务",
    BeginImmediateOk: "写入口开立刻写锁",
    BeginImmediateRefuse: "已有事务时直接报错",
    CommitTxn: "事务结束并恢复",
    StoreBlob: "图片写入本机目录",
    RejectBlob: "路径穿越被拒绝",
    StartJob: "线程池领取后台作业",
    HoldJob: "更新占用挡住新作业",
    FinishJob: "作业结束并记下退出",
    ReleaseHold: "占用过期或释放",
    Shutdown: "停机等待短作业并收尾",
  };
  return labels[name] || null;
}
