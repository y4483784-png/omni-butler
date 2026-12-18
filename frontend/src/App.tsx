import { useEffect, useRef, useState } from "react";
import { SessionSidebar } from "./components/SessionSidebar";
import { ChatWindow } from "./components/ChatWindow";
import { ArtifactsPanel } from "./components/ArtifactsPanel";
import { KnowledgeBasePanel } from "./components/KnowledgeBasePanel";
import { MemoryPanel } from "./components/MemoryPanel";
import { LoginPage } from "./components/LoginPage";
import { EmptyState } from "./components/EmptyState";
import { useStore } from "./store/useStore";
import {
  createSession,
  fetchMe,
  getCapabilities,
  listSessions,
  setUnauthorizedHandler,
  type AuthUser,
} from "./api/client";
import { abortAllChatStreams } from "./services/chatStream";
import { createDesktopNoticeWatch } from "./services/sessionWatch";

export default function App() {
  const { activeId, artifactOpen, kbPanelOpen, memoryPanelOpen, sidebarCollapsed, pendingSend, setSessions, resetWorkspace } =
    useStore();
  const [user, setUser] = useState<AuthUser | null | undefined>(undefined);
  const [creating, setCreating] = useState(false);
  const creatingRef = useRef(false);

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
        if (current != null && !rows.some((s) => s.id === current)) {
          useStore.getState().setActive(null);
        }
      })
      .catch(() => {
        setSessions([]);
        useStore.getState().setActive(null);
      });
  }, [user?.id, setSessions, resetWorkspace]);

  async function startFromPrompt(text: string) {
    if (creatingRef.current || useStore.getState().pendingSend) return;
    creatingRef.current = true;
    setCreating(true);
    try {
      const session = await createSession();
      setSessions(await listSessions());
      useStore.getState().setActive(session.id);
      useStore.getState().setPendingSend({ text });
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "新建会话失败");
    } finally {
      creatingRef.current = false;
      setCreating(false);
    }
  }

  if (user === undefined) {
    return <div className="auth-loading">加载中…</div>;
  }

  if (!user) {
    return (
      <LoginPage
        onLogin={(next) => {
          abortAllChatStreams();
          resetWorkspace();
          setUser(next);
        }}
      />
    );
  }

  return (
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
          {activeId ? (
            <ChatWindow sessionId={activeId} />
          ) : (
            <EmptyState
              hint
              disabled={creating || pendingSend != null}
              onPick={(text) => void startFromPrompt(text)}
            />
          )}
        </main>
        <KnowledgeBasePanel />
        <MemoryPanel />
        <ArtifactsPanel />
      </div>
    </div>
  );
}
