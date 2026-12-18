import { useEffect, useRef, useState } from "react";
import { useStore } from "../store/useStore";
import {
  logout,
  googleCalendarStatus,
  disconnectGoogleCalendar,
  connectGoogle,
  type AuthUser,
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

type Props = {
  user: AuthUser;
  onLogout: () => void;
};

function userInitial(user: AuthUser): string {
  const source = (user.name || user.username || "?").trim();
  return source.slice(0, 1).toUpperCase();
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
      <div className="sidebar-bots">
        <button type="button" className="sidebar-bot" onClick={openConversation}>
          <BrandMark decorative />
          <span className="brand">Omni-Butler</span>
        </button>
      </div>
      <div className="sidebar-foot">
        <div className="sidebar-account" ref={menuRef}>
          <button
            type="button"
            className="sidebar-account-trigger"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((open) => !open)}
          >
            <span className="sidebar-avatar" aria-hidden="true">
              {userInitial(user)}
            </span>
            <span className="sidebar-user" title={user.username}>
              {user.name || user.username}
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
          <>
            <span className="sidebar-calendar">
              {calendarStatus.connected ? (
                <>
                  <span className="sidebar-calendar-dot" aria-hidden="true" />
                  <span className="sidebar-calendar-email" title={calendarStatus.account_email}>
                    {calendarStatus.account_email}
                  </span>
                  <button type="button" className="sidebar-link" onClick={() => void onDisconnectCalendar()}>
                    断开
                  </button>
                </>
              ) : (
                <button type="button" className="sidebar-link" onClick={() => void onConnectCalendar()}>
                  连接 Google 日历
                </button>
              )}
            </span>
            {calendarStatus.connected &&
            (calendarStatus.mail_access === false || calendarStatus.drive_access === false) ? (
              <button type="button" className="sidebar-link sidebar-calendar-grant" onClick={() => void onConnectCalendar()}>
                {calendarStatus.mail_access === false && calendarStatus.drive_access === false
                  ? "授权读取 Gmail 和 Drive"
                  : calendarStatus.drive_access === false
                    ? "授权读取 Drive"
                    : "授权读取 Gmail"}
              </button>
            ) : null}
          </>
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
