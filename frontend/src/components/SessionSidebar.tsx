import { useEffect, useRef, useState } from "react";
import { useStore } from "../store/useStore";
import {
  listSessions,
  createSession,
  deleteSession,
  renameSession,
  logout,
  googleCalendarStatus,
  disconnectGoogleCalendar,
  connectGoogle,
  type AuthUser,
  type GoogleCalendarStatus,
  type SessionSummary,
} from "../api/client";
import { isSessionBusy } from "../services/chatStream";
import { UserAdminPanel } from "./UserAdminPanel";
import { ChangePasswordPanel } from "./ChangePasswordPanel";
import { DevicesPanel } from "./DevicesPanel";
import { AuditPanel } from "./AuditPanel";
import { groupSessions } from "../utils/sessionGroups";
import { isDesktopShell } from "../desktop/bridge";
import { DesktopSettingsPanel } from "./DesktopSettingsPanel";
import { BrandMark } from "./BrandMark";
import { PencilIcon, PlusIcon, SearchIcon, TrashIcon } from "./icons";

type Props = {
  user: AuthUser;
  onLogout: () => void;
};

function userInitial(user: AuthUser): string {
  const source = (user.name || user.username || "?").trim();
  return source.slice(0, 1).toUpperCase();
}

export function SessionSidebar({ user, onLogout }: Props) {
  const {
    sessions,
    activeId,
    sessionChats,
    setSessions,
    setActive,
    updateSessionTitle,
    clearSessionChat,
  } = useStore();
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [adminOpen, setAdminOpen] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [devicesOpen, setDevicesOpen] = useState(false);
  const [desktopOpen, setDesktopOpen] = useState(false);
  const [auditOpen, setAuditOpen] = useState(false);
  const [calendarStatus, setCalendarStatus] = useState<GoogleCalendarStatus | null>(null);
  const [calendarNotice, setCalendarNotice] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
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
    if (editingId != null) inputRef.current?.focus();
  }, [editingId]);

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

  async function refresh() {
    setSessions(await listSessions());
  }

  async function onNew() {
    try {
      const s = await createSession();
      await refresh();
      setActive(s.id);
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "新建会话失败");
    }
  }

  async function onDelete(id: number, e: React.MouseEvent) {
    e.stopPropagation();
    if (!window.confirm("确定删除该会话吗？删除后内容将无法恢复。")) return;
    try {
      await deleteSession(id);
      clearSessionChat(id);
      await refresh();
      if (activeId === id) setActive(null);
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "删除失败");
    }
  }

  function startRename(id: number, title: string, e: React.MouseEvent) {
    e.stopPropagation();
    setEditingId(id);
    setDraft(title);
  }

  async function commitRename(id: number) {
    const title = draft.trim() || "新会话";
    setEditingId(null);
    try {
      const s = await renameSession(id, title);
      updateSessionTitle(id, s.title);
    } catch {
      window.alert("重命名失败");
      await refresh();
    }
  }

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

  const needle = query.trim().toLowerCase();
  const matched = needle
    ? sessions.filter((session) => session.title.toLowerCase().includes(needle))
    : sessions;
  const grouped = needle ? null : groupSessions(sessions);

  function renderSession(s: SessionSummary) {
    return (
      <li
        key={s.id}
        className={s.id === activeId ? "active" : ""}
        onClick={() => editingId !== s.id && setActive(s.id)}
      >
        {editingId === s.id ? (
          <input
            ref={inputRef}
            className="session-rename"
            value={draft}
            maxLength={40}
            onClick={(e) => e.stopPropagation()}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={() => commitRename(s.id)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                commitRename(s.id);
              } else if (e.key === "Escape") {
                setEditingId(null);
              }
            }}
          />
        ) : (
          <span
            className="session-title"
            title="双击重命名"
            onDoubleClick={(e) => startRename(s.id, s.title, e)}
          >
            {s.title}
            {sessionChats[s.id]?.busy || isSessionBusy(s.id) ? (
              <span className="session-generating" title="生成中">
                {" "}
                ·
              </span>
            ) : null}
          </span>
        )}
        <span className="session-row-actions">
          <button
            type="button"
            className="btn-icon"
            aria-label="重命名"
            onClick={(e) => startRename(s.id, s.title, e)}
          >
            <PencilIcon />
          </button>
          <button
            type="button"
            className="btn-icon"
            aria-label="删除"
            onClick={(e) => onDelete(s.id, e)}
          >
            <TrashIcon />
          </button>
        </span>
      </li>
    );
  }

  return (
    <aside className="sidebar session-sidebar">
      <div className="sidebar-head">
        <div className="sidebar-brand">
          <BrandMark decorative />
          <span className="brand">Omni-Butler</span>
        </div>
        <button type="button" className="btn-icon sidebar-new" aria-label="新建对话" onClick={onNew}>
          <PlusIcon />
        </button>
      </div>
      <label className="sidebar-search">
        <SearchIcon />
        <input
          type="search"
          aria-label="搜索会话"
          placeholder="搜索会话"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>
      <ul className="session-list">
        {needle && matched.length === 0 ? (
          <li className="session-search-empty">没有匹配的会话</li>
        ) : needle ? (
          <li className="session-group">
            <ul className="session-group-items">{matched.map(renderSession)}</ul>
          </li>
        ) : (
          grouped?.map((group) => (
            <li key={group.label} className="session-group">
              <div className="session-group-label">{group.label}</div>
              <ul className="session-group-items">{group.sessions.map(renderSession)}</ul>
            </li>
          ))
        )}
      </ul>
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
