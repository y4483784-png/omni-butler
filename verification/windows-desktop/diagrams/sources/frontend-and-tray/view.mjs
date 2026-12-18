export const title = "明亮三栏界面与托盘提醒";

export const colors = {
  Main: "blue",
  Aside: "orange",
  Ready: "teal",
};

export function state(v) {
  if (v.notice === "suppressed") return "前台聚焦时不弹通知";
  if (v.notice === "shown") return "顺序轮询后弹出托盘提醒";
  if (v.login === "on") return "开机启动已打开";
  if (v.drawer === "hidden") return "窄于九百八十像素时抽屉隐藏";
  if (v.drawer === "open" && v.width === "wide") return "右侧抽屉打开";
  if (v.screen === "shell") return "三栏工作区，左侧空列";
  return "登录页";
}

export function group(v) {
  if (v.notice === "suppressed" || v.drawer === "hidden") return "Aside";
  if (v.screen === "shell") return "Ready";
  return "Main";
}

export function step(action) {
  const name = String(action).split("(")[0];
  const labels = {
    EnterShell: "登录后进入三栏工作区",
    OpenDrawer: "打开右侧抽屉",
    NarrowHide: "窗口变窄后抽屉隐藏",
    WidenShow: "窗口变宽后抽屉再显示",
    ShowNotice: "后台会话事件触发通知",
    SuppressNotice: "窗口聚焦时压住通知",
    EnableLogin: "设置里打开开机启动",
  };
  return labels[name] || null;
}
