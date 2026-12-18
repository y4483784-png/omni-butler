import { create } from "zustand";
import type { SessionSummary, ChatMsg, SessionJobRow, Capabilities } from "../api/client";
import type { ChatImagePayload, LocalImagePreview } from "../chatImage";
import { previewUrls, releasePreviewUrls } from "../composerImages";

import type { ChartPoint } from "../utils/chartPoints";

export interface Artifact {
  id: string;
  title: string;
  language: string;
  content: string;
  kind?: "code" | "image" | "document";
  imageUrl?: string;
  svg?: string;
  chartPoints?: ChartPoint[];
}

export interface SessionChatState {
  messages: ChatMsg[];
  busy: boolean;
  thinking: boolean;
  thinkingSteps: string[];
  routeHint: string;
  phaseHint: string;
  jobs: SessionJobRow[];
  /** true after loadMessages or first send in this tab session */
  hydrated: boolean;
}

export const DEFAULT_BOT_ID = "default";

export type PendingSend = {
  text: string;
  images?: ChatImagePayload[];
  localImages?: LocalImagePreview[];
};

interface StoreState {
  sessions: SessionSummary[];
  activeId: number | null;
  activeBotId: string;
  sessionChats: Record<number, SessionChatState>;
  artifact: Artifact | null;
  artifactOpen: boolean;
  useKb: boolean;
  kbEnabled: boolean;
  kbPanelOpen: boolean;
  memoryPanelOpen: boolean;
  kbFocusIds: number[];
  sidebarCollapsed: boolean;
  pendingSend: PendingSend | null;
  setSessions: (s: SessionSummary[]) => void;
  setActive: (id: number | null) => void;
  updateSessionTitle: (id: number, title: string) => void;
  touchSession: (id: number) => void;
  patchSessionChat: (id: number, patch: Partial<SessionChatState>) => void;
  setSessionMessages: (id: number, messages: ChatMsg[]) => void;
  clearSessionChat: (id: number) => void;
  openArtifact: (a: Artifact) => void;
  closeArtifact: () => void;
  setUseKb: (v: boolean) => void;
  setCapabilities: (c: Capabilities) => void;
  setKbPanelOpen: (v: boolean) => void;
  setMemoryPanelOpen: (v: boolean) => void;
  toggleSidebar: () => void;
  toggleKbFocus: (id: number) => void;
  clearKbFocus: () => void;
  setPendingSend: (pending: PendingSend | null) => void;
  resetWorkspace: () => void;
}

const emptyChat = (): SessionChatState => ({
  messages: [],
  busy: false,
  thinking: false,
  thinkingSteps: [],
  routeHint: "",
  phaseHint: "",
  jobs: [],
  hydrated: false,
});

export const useStore = create<StoreState>((set) => ({
  sessions: [],
  activeId: null,
  activeBotId: DEFAULT_BOT_ID,
  sessionChats: {},
  artifact: null,
  artifactOpen: false,
  useKb: false,
  kbEnabled: true,
  kbPanelOpen: false,
  memoryPanelOpen: false,
  kbFocusIds: [],
  sidebarCollapsed: false,
  pendingSend: null,
  setSessions: (s) => set({ sessions: s }),
  setActive: (id) => set({ activeId: id, artifactOpen: false, artifact: null }),
  updateSessionTitle: (id, title) =>
    set((state) => ({
      sessions: state.sessions.map((s) => (s.id === id ? { ...s, title } : s)),
    })),
  touchSession: (id) =>
    set((state) => ({
      sessions: state.sessions.map((s) =>
        s.id === id ? { ...s, updated_at: new Date().toISOString() } : s
      ),
    })),
  patchSessionChat: (id, patch) =>
    set((state) => ({
      sessionChats: {
        ...state.sessionChats,
        [id]: { ...(state.sessionChats[id] ?? emptyChat()), ...patch },
      },
    })),
  setSessionMessages: (id, messages) =>
    set((state) => ({
      sessionChats: {
        ...state.sessionChats,
        [id]: { ...(state.sessionChats[id] ?? emptyChat()), messages, hydrated: true },
      },
    })),
  clearSessionChat: (id) =>
    set((state) => {
      releasePreviewUrls(previewUrls(state.sessionChats[id]?.messages ?? []), revokeStoredPreview);
      const next = { ...state.sessionChats };
      delete next[id];
      return { sessionChats: next };
    }),
  openArtifact: (a) =>
    set({ artifact: a, artifactOpen: true, kbPanelOpen: false, memoryPanelOpen: false }),
  closeArtifact: () => set({ artifactOpen: false }),
  setUseKb: (v) => set({ useKb: v }),
  setCapabilities: (c) =>
    set(
      c.kb_enabled
        ? { kbEnabled: true }
        : { kbEnabled: false, useKb: false, kbPanelOpen: false }
    ),
  setKbPanelOpen: (v) =>
    set(
      v
        ? { kbPanelOpen: true, memoryPanelOpen: false, artifactOpen: false }
        : { kbPanelOpen: false }
    ),
  setMemoryPanelOpen: (v) =>
    set(
      v
        ? { memoryPanelOpen: true, kbPanelOpen: false, artifactOpen: false }
        : { memoryPanelOpen: false }
    ),
  toggleKbFocus: (id) =>
    set((state) => ({
      kbFocusIds: state.kbFocusIds.includes(id)
        ? state.kbFocusIds.filter((x) => x !== id)
        : [...state.kbFocusIds, id],
    })),
  clearKbFocus: () => set({ kbFocusIds: [] }),
  toggleSidebar: () => set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),
  setPendingSend: (pending) => set({ pendingSend: pending }),
  resetWorkspace: () =>
    set((state) => {
      const urls = Object.values(state.sessionChats).flatMap((chat) => previewUrls(chat.messages));
      releasePreviewUrls(urls, revokeStoredPreview);
      return {
        sessions: [],
        activeId: null,
        sessionChats: {},
        artifact: null,
        artifactOpen: false,
        useKb: false,
        kbPanelOpen: false,
        memoryPanelOpen: false,
        kbFocusIds: [],
        pendingSend: null,
      };
    }),
}));

function revokeStoredPreview(url: string) {
  URL.revokeObjectURL(url);
}
