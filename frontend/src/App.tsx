import { useEffect, useState } from "react";
import { SessionSidebar } from "./components/SessionSidebar";
import { ChatWindow } from "./components/ChatWindow";
import { ArtifactsPanel } from "./components/ArtifactsPanel";
import { KnowledgeBasePanel } from "./components/KnowledgeBasePanel";
import { MemoryPanel } from "./components/MemoryPanel";
import { LoginPage } from "./components/LoginPage";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { ToastHost } from "./components/ToastHost";
import { useStore } from "./store/useStore";
import {
  fetchMe,
  getCapabilities,
  listSessions,
  setUnauthorizedHandler,
  type AuthUser,
} from "./api/client";
import { abortAllChatStreams } from "./services/chatStream";
import { createDesktopNoticeWatch } from "./services/sessionWatch";
import { latestSessionId } from "./utils/sessionGroups";

export default function App() {
  const { activeId, artifactOpen, kbPanelOpen, memoryPanelOpen, sidebarCollapsed, setSessions, resetWorkspace } =
    useStore();
  const [user, setUser] = useState<AuthUser | null | undefined>(undefined);

  useEffect(() => {
    getCapabilities()
      .then((c) => useStore.getState().setCapabilities(c))
      .catch(() => {});
  }, []);

  useEffect(() => {
    const focus = window.omniDesktop?.onFocusSession;
    if (typeof focus !== "function") return;
    return focus((sessionId) => {
      if (typeof sessionId === "number" && Number.isFinite(sessionId)) {
        useStore.getState().setActive(sessionId);
      }
    });
  }, []);

  useEffect(() => {
    if (user?.id == null) return;
    if (typeof window.omniDesktop?.reportSessionEvent !== "function") return;
    const watch = createDesktopNoticeWatch();
    const publish = () => {
      watch.sync(useStore.getState().sessions.map((row) => row.id));
    };
    publish();
    const unsubscribe = useStore.subscribe(publish);
    return () => {
      unsubscribe();
      watch.stop();
    };
  }, [user?.id]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      abortAllChatStreams();
      resetWorkspace();
      setUser(null);
    });
    fetchMe().then(setUser);
  }, [resetWorkspace]);

  useEffect(() => {
    if (!user) {
      abortAllChatStreams();
      resetWorkspace();
      return;
    }
    listSessions()
      .then((rows) => {
        setSessions(rows);
        const { activeId: current } = useStore.getState();
        if (current == null || !rows.some((s) => s.id === current)) {
          useStore.getState().setActive(latestSessionId(rows));
        }
      })
      .catch(() => {
        setSessions([]);
        useStore.getState().setActive(null);
      });
  }, [user?.id, setSessions, resetWorkspace]);

  const hosts = (
    <>
      <ConfirmDialog />
      <ToastHost />
    </>
  );

  if (user === undefined) {
    return (
      <>
        <div className="auth-loading">加载中…</div>
        {hosts}
      </>
    );
  }

  if (!user) {
    return (
      <>
        <LoginPage
          onLogin={(next) => {
            abortAllChatStreams();
            resetWorkspace();
            setUser(next);
          }}
        />
        {hosts}
      </>
    );
  }

  return (
    <>
      <div
        className={`app app-shell${artifactOpen ? " with-artifact" : ""}${kbPanelOpen || memoryPanelOpen ? " with-kb" : ""}${sidebarCollapsed ? " sidebar-collapsed" : ""}`}
      >
        <SessionSidebar
          user={user}
          onLogout={() => {
            abortAllChatStreams();
            resetWorkspace();
            setUser(null);
          }}
        />
        <div className="workspace">
          <main className="main chat-workspace">
            <ChatWindow sessionId={activeId} />
          </main>
          <KnowledgeBasePanel />
          <MemoryPanel />
          <ArtifactsPanel />
        </div>
      </div>
      {hosts}
    </>
  );
}
