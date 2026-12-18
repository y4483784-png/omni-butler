export const title = "本机设备与改绑";

export const colors = {
  Main: "blue",
  Aside: "orange",
  Ready: "teal",
};

export function state(v) {
  if (v.work === "refused") return "工作接口拒绝无包头请求";
  if (v.recreate === "refused" && v.device === "revoked") return "浏览器重建被拒绝";
  if (v.recreate === "refused") return "过期或错误签名被拒绝";
  if (v.device === "revoked") return "本机设备已撤销";
  if (v.device === "active" && v.owner === "b" && v.recreate === "signed") return "签名重建后设备恢复";
  if (v.device === "active" && v.owner === "b") return "第二账号已改绑同一设备";
  if (v.device === "active") return "首次登录后设备可用";
  return "尚未登记本机设备";
}

export function group(v) {
  if (v.work === "refused" || v.recreate === "refused" || v.device === "revoked") return "Aside";
  if (v.device === "active") return "Ready";
  return "Main";
}

export function step(action) {
  const name = String(action).split("(")[0];
  const labels = {
    FirstLogin: "首次登录自动建立设备",
    WorkRefuse: "六个工作接口因缺包头拒绝",
    Rebind: "换账号登录后改绑并取消旧工单",
    Revoke: "用户撤销本机设备",
    LoginKeepsRevoked: "再登录仍保持撤销",
    BrowserRecreate: "浏览器直接重建被拒绝",
    SignedRecreate: "桌面签名后重建本机设备",
    StaleSignature: "过期签名被拒绝",
  };
  return labels[name] || null;
}
