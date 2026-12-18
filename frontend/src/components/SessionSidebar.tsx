import { useEffect, useRef, useState } from "react";
import { useStore } from "../store/useStore";
import {
  logout,
  googleCalendarStatus,
  disconnectGoogleCalendar,
  connectGoogle,
  type AuthUser,
  type ChatMsg,
  type GoogleCalendarStatus,
} from "../api/client";
import { UserAdminPanel } from "./UserAdminPanel";
import { ChangePasswordPanel } from "./ChangePasswordPanel";
import { DevicesPanel } from "./DevicesPanel";
import { AuditPanel } from "./AuditPanel";
import { latestSessionId } from "../utils/sessionGroups";
import { isDesktopShell } from "../desktop/bridge";
import { DesktopSettingsPanel } from "./DesktopSettingsPanel";
import { BrandMark } from "./BrandMark";
import { PlugIcon, PlusIcon, SearchIcon } from "./icons";

type Props = {
  user: AuthUser;
  onLogout: () => void;
};

const EMPTY_PREVIEW = "随时可以开始";

function userInitial(user: AuthUser): string {
  const source = (user.name || user.username || "?").trim();
  return source.slice(0, 1).toUpperCase();
}

function botPreview(messages: ChatMsg[] | undefined): string {
  if (!messages) return EMPTY_PREVIEW;
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const text = messages[index]?.content.replace(/\s+/g, " ").trim();
    if (text) return text;
  }
  return EMPTY_PREVIEW;
}

export function SessionSidebar({ user, onLogout }: Props) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [devicesOpen, setDevicesOpen] = useState(false);
  const [desktopOpen, setDesktopOpen] = useState(false);
  const [auditOpen, setAuditOpen] = useState(false);
  const [calendarStatus, setCalendarStatus] = useState<GoogleCalendarStatus | null>(null);
  const [calendarNotice, setCalendarNotice] = useState("");
  const menuRef = useRef<HTMLDivElement>(null);
  const preview = useStore((state) => {
    const id = state.activeId;
    if (id == null) return EMPTY_PREVIEW;
    return botPreview(state.sessionChats[id]?.messages);
  });

  useEffect(() => {
    let cancelled = false;
    googleCalendarStatus()
      .then((status) => {
        if (!cancelled) setCalendarStatus(status);
      })
      .catch(() => {
        if (!cancelled) setCalendarStatus({ connected: false, account_email: "" });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!menuOpen) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setMenuOpen(false);
    }
    function onPointer(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    }
    window.addEventListener("keydown", onKey);
    window.addEventListener("mousedown", onPointer);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("mousedown", onPointer);
    };
  }, [menuOpen]);

  async function onConnectCalendar() {
    setCalendarNotice("");
    const notice = await connectGoogle();
    if (notice) setCalendarNotice(notice);
  }

  async function onDisconnectCalendar() {
    try {
      setCalendarStatus(await disconnectGoogleCalendar());
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "断开失败");
    }
  }

  async function handleLogout() {
    try {
      await logout();
    } finally {
      onLogout();
    }
  }

  function openMenuItem(open: () => void) {
    setMenuOpen(false);
    open();
  }

  function openConversation() {
    const { sessions, activeId, setActive } = useStore.getState();
    if (activeId != null && sessions.some((session) => session.id === activeId)) return;
    const latest = latestSessionId(sessions);
    if (latest != null) setActive(latest);
  }

  return (
    <aside className="sidebar session-sidebar">
      <div className="sidebar-top">
        <span className="sidebar-brand">
          <BrandMark decorative size={24} />
          <span>Omni-Butler</span>
        </span>
        <span className="sidebar-round-wrap" title="目前只有一个机器人，没有可搜索的会话">
          <button type="button" className="sidebar-round" aria-label="搜索" disabled>
            <SearchIcon />
          </button>
        </span>
        <span className="sidebar-round-wrap" title="暂时还不能添加更多机器人">
          <button type="button" className="sidebar-round" aria-label="添加机器人" disabled>
            <PlusIcon />
          </button>
        </span>
      </div>
      <div className="sidebar-bots">
        <div className="sidebar-tile-wrap">
          <button
            type="button"
            className="sidebar-bot"
            aria-current="page"
            title={preview}
            onClick={openConversation}
          >
            <BrandMark decorative size={60} />
            <span className="sidebar-bot-name">Omni-Butler</span>
            <span className="sidebar-bot-preview">{preview}</span>
          </button>
        </div>
      </div>
      <div className="sidebar-foot">
        <div className="sidebar-account" ref={menuRef}>
          <button
            type="button"
            className="sidebar-account-trigger"
            aria-label="账户"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            <span className="sidebar-avatar" aria-hidden="true">
              {userInitial(user)}
            </span>
          </button>
          {menuOpen ? (
            <div className="sidebar-account-menu" role="menu">
              {isDesktopShell() ? (
                <button
                  type="button"
                  className="sidebar-account-item"
                  role="menuitem"
                  onClick={() => openMenuItem(() => setDesktopOpen(true))}
                >
                  桌面设置
                </button>
              ) : null}
              <button
                type="button"
                className="sidebar-account-item"
                role="menuitem"
                onClick={() => openMenuItem(() => setDevicesOpen(true))}
              >
                设备
              </button>
              {user.is_admin ? (
                <button
                  type="button"
                  className="sidebar-account-item"
                  role="menuitem"
                  onClick={() => openMenuItem(() => setAdminOpen(true))}
                >
                  用户
                </button>
              ) : null}
              {user.is_admin ? (
                <button
                  type="button"
                  className="sidebar-account-item"
                  role="menuitem"
                  onClick={() => openMenuItem(() => setAuditOpen(true))}
                >
                  审计
                </button>
              ) : null}
              <button
                type="button"
                className="sidebar-account-item"
                role="menuitem"
                onClick={() => openMenuItem(() => setPasswordOpen(true))}
              >
                修改密码
              </button>
              <button
                type="button"
                className="sidebar-account-item"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  void handleLogout();
                }}
              >
                退出
              </button>
            </div>
          ) : null}
        </div>
        {calendarStatus ? (
          <span className="sidebar-calendar">
            {calendarStatus.connected ? (
              <>
                <span className="sidebar-calendar-pill is-connected" title={calendarStatus.account_email}>
                  <PlugIcon />
                  <span className="sidebar-calendar-email">{calendarStatus.account_email}</span>
                </span>
                <button type="button" className="sidebar-link" onClick={() => void onDisconnectCalendar()}>
                  断开
                </button>
              </>
            ) : (
              <button type="button" className="sidebar-calendar-pill" onClick={() => void onConnectCalendar()}>
                <PlugIcon />
                <span>连接 Google 日历</span>
              </button>
            )}
          </span>
        ) : null}
        {calendarStatus?.connected &&
        (calendarStatus.mail_access === false || calendarStatus.drive_access === false) ? (
          <button type="button" className="sidebar-link sidebar-calendar-grant" onClick={() => void onConnectCalendar()}>
            {calendarStatus.mail_access === false && calendarStatus.drive_access === false
              ? "授权读取 Gmail 和 Drive"
              : calendarStatus.drive_access === false
                ? "授权读取 Drive"
                : "授权读取 Gmail"}
          </button>
        ) : null}
        {calendarNotice ? <p className="sidebar-calendar-notice">{calendarNotice}</p> : null}
      </div>
      {adminOpen ? <UserAdminPanel onClose={() => setAdminOpen(false)} /> : null}
      {passwordOpen ? <ChangePasswordPanel onClose={() => setPasswordOpen(false)} /> : null}
      {devicesOpen ? <DevicesPanel onClose={() => setDevicesOpen(false)} /> : null}
      {desktopOpen && isDesktopShell() ? (
        <DesktopSettingsPanel
          onClose={() => setDesktopOpen(false)}
          onOpenDevices={() => {
            setDesktopOpen(false);
            setDevicesOpen(true);
          }}
        />
      ) : null}
      {auditOpen ? <AuditPanel onClose={() => setAuditOpen(false)} /> : null}
    </aside>
  );
}
