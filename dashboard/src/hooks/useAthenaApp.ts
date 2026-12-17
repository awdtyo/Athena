import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  AthenaApi,
  ChatStreamEvent,
  Conversation,
  IntelligenceResponse,
  Memory,
  MemoryCategory,
  MemoryCreateInput,
  MemoryExport,
  MemoryHistoryEntry,
  MemorySource,
  MemoryStatus,
  MemoryUpdateInput,
  Message,
  ModelTestResult,
  ReadyResponse,
  RoutingMode,
  TaskCategory,
} from '../api/types';
import {
  ApiError,
  errorMessage,
  isAbortError,
  isPermissionDenied,
  permissionDeniedMessage,
} from '../api/errors';

export type AuthStatus = 'checking' | 'authenticated' | 'unauthenticated' | 'error';
export type ConnectionStatus = 'checking' | 'online' | 'offline';
export type LoadStatus = 'idle' | 'loading' | 'ready' | 'error';
export type DashboardView = 'chat' | 'intelligence' | 'memory';

export interface MemoryFilters {
  query: string;
  category: MemoryCategory | '';
  source: MemorySource | '';
  status: MemoryStatus;
}

export interface ModelTestState {
  status: 'testing' | 'success' | 'error';
  result?: ModelTestResult;
  error?: string;
}

export interface ChatErrorState {
  message: string;
  code?: string;
  retryContent?: string;
  canReload?: boolean;
}

export interface AccessErrorState {
  code: string;
  message: string;
}

function deriveConversationTitle(content: string): string {
  const compact = content.replace(/\s+/g, ' ').trim();
  if (!compact) {
    return 'New conversation';
  }
  if (compact.length <= 60) {
    return compact;
  }
  return `${compact.slice(0, 60).trimEnd()}...`;
}

function sortConversations(items: Conversation[]): Conversation[] {
  return [...items].sort(
    (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
  );
}

export function useAthenaApp(api: AthenaApi) {
  const [authStatus, setAuthStatus] = useState<AuthStatus>(
    api.mode === 'demo' ? 'authenticated' : 'checking',
  );
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);
  const [sessionAttempt, setSessionAttempt] = useState(0);

  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>('checking');
  const [readiness, setReadiness] = useState<ReadyResponse | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);

  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationsStatus, setConversationsStatus] = useState<LoadStatus>('loading');
  const [conversationsError, setConversationsError] = useState<string | null>(null);

  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const activeConversationRef = useRef<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [messagesStatus, setMessagesStatus] = useState<LoadStatus>('idle');
  const [messagesError, setMessagesError] = useState<string | null>(null);

  const [isStreaming, setIsStreaming] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [chatError, setChatError] = useState<ChatErrorState | null>(null);
  const [accessError, setAccessError] = useState<AccessErrorState | null>(null);
  const [announcement, setAnnouncement] = useState('');

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [focusComposerNonce, setFocusComposerNonce] = useState(0);
  const [activeView, setActiveView] = useState<DashboardView>('chat');

  const [intelligence, setIntelligence] = useState<IntelligenceResponse | null>(null);
  const [intelligenceStatus, setIntelligenceStatus] = useState<LoadStatus>('idle');
  const [intelligenceError, setIntelligenceError] = useState<string | null>(null);
  const [intelligenceErrorCode, setIntelligenceErrorCode] = useState<string | null>(null);
  const [intelligenceActionError, setIntelligenceActionError] = useState<string | null>(null);
  const [selectedTaskCategory, setSelectedTaskCategory] =
    useState<TaskCategory>('everyday_conversation');
  const [temporaryModelKey, setTemporaryModelKey] = useState<string | null>(null);
  const [isUpdatingMode, setIsUpdatingMode] = useState(false);
  const [isUpdatingTaskRoute, setIsUpdatingTaskRoute] = useState(false);
  const [isUpdatingConversationOverride, setIsUpdatingConversationOverride] =
    useState(false);
  const [modelTestStates, setModelTestStates] = useState<Record<string, ModelTestState>>({});
  const [overrideError, setOverrideError] = useState<string | null>(null);

  const [memories, setMemories] = useState<Memory[]>([]);
  const [memoryTotal, setMemoryTotal] = useState(0);
  const [memoryStatus, setMemoryStatus] = useState<LoadStatus>('idle');
  const [memoryError, setMemoryError] = useState<string | null>(null);
  const [memoryFilters, setMemoryFilters] = useState<MemoryFilters>({
    query: '',
    category: '',
    source: '',
    status: 'active',
  });
  const [memoryActionError, setMemoryActionError] = useState<string | null>(null);
  const [selectedMemory, setSelectedMemory] = useState<Memory | null>(null);
  const [memoryHistory, setMemoryHistory] = useState<MemoryHistoryEntry[]>([]);
  const [memoryDetailStatus, setMemoryDetailStatus] = useState<LoadStatus>('idle');
  const [memoryDetailError, setMemoryDetailError] = useState<string | null>(null);
  const [isSavingMemory, setIsSavingMemory] = useState(false);
  const [isDeletingMemoryId, setIsDeletingMemoryId] = useState<string | null>(null);
  const [isExportingMemory, setIsExportingMemory] = useState(false);

  const [isLoggingIn, setIsLoggingIn] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);

  const operationRef = useRef(0);
  const streamAbortRef = useRef<AbortController | null>(null);
  const busyRef = useRef(false);
  const messagesRequestRef = useRef(0);
  const intelligenceRequestRef = useRef(0);
  const memoryRequestRef = useRef(0);
  const memoryDetailRequestRef = useRef(0);
  const selectedMemoryIdRef = useRef<string | null>(null);

  const resetWorkspace = useCallback(() => {
    operationRef.current += 1;
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    busyRef.current = false;
    messagesRequestRef.current += 1;
    intelligenceRequestRef.current += 1;
    memoryRequestRef.current += 1;
    memoryDetailRequestRef.current += 1;
    selectedMemoryIdRef.current = null;
    activeConversationRef.current = null;
    setActiveConversationId(null);
    setMessages([]);
    setMessagesStatus('idle');
    setMessagesError(null);
    setIsStreaming(false);
    setIsStarting(false);
    setChatError(null);
    setConversations([]);
    setConversationsStatus('idle');
    setConversationsError(null);
    setSidebarOpen(false);
    setLogoutError(null);
    setFocusComposerNonce(0);
    setActiveView('chat');
    setIntelligence(null);
    setIntelligenceStatus('idle');
    setIntelligenceError(null);
    setIntelligenceErrorCode(null);
    setIntelligenceActionError(null);
    setSelectedTaskCategory('everyday_conversation');
    setTemporaryModelKey(null);
    setIsUpdatingMode(false);
    setIsUpdatingTaskRoute(false);
    setIsUpdatingConversationOverride(false);
    setModelTestStates({});
    setOverrideError(null);
    setMemories([]);
    setMemoryTotal(0);
    setMemoryStatus('idle');
    setMemoryError(null);
    setMemoryFilters({
      query: '',
      category: '',
      source: '',
      status: 'active',
    });
    setMemoryActionError(null);
    setSelectedMemory(null);
    setMemoryHistory([]);
    setMemoryDetailStatus('idle');
    setMemoryDetailError(null);
    setIsSavingMemory(false);
    setIsDeletingMemoryId(null);
    setIsExportingMemory(false);
  }, []);

  const handleAccessError = useCallback(
    (error: unknown): boolean => {
      if (isAbortError(error)) {
        return false;
      }
      if (error instanceof ApiError && error.status === 401) {
        resetWorkspace();
        setAccessError(null);
        setSessionNotice('Your session has ended. Sign in again to continue.');
        setAuthStatus('unauthenticated');
        return true;
      }
      if (isPermissionDenied(error)) {
        resetWorkspace();
        setAccessError({
          code: error instanceof ApiError ? error.code : 'forbidden',
          message: permissionDeniedMessage(error),
        });
        return true;
      }
      return false;
    },
    [resetWorkspace],
  );

  const fetchStatusSnapshot = useCallback(
    async (signal?: AbortSignal): Promise<ReadyResponse> => {
      const [, readyResponse] = await Promise.all([
        api.getHealth({ signal }),
        api.getReadiness({ signal }),
      ]);
      return readyResponse;
    },
    [api],
  );

  const refreshStatus = useCallback(
    async (options: { silent?: boolean; signal?: AbortSignal } = {}): Promise<void> => {
      const { silent = false, signal } = options;
      if (!silent) {
        setConnectionStatus('checking');
        setStatusError(null);
      }
      try {
        const readyResponse = await fetchStatusSnapshot(signal);
        if (signal?.aborted) {
          return;
        }
        setReadiness(readyResponse);
        setConnectionStatus('online');
        setStatusError(null);
      } catch (error) {
        if (signal?.aborted || isAbortError(error)) {
          return;
        }
        setReadiness(null);
        setConnectionStatus('offline');
        setStatusError(errorMessage(error));
      }
    },
    [fetchStatusSnapshot],
  );

  useEffect(() => {
    const controller = new AbortController();
    const syncStatus = async () => {
      try {
        const readyResponse = await fetchStatusSnapshot(controller.signal);
        if (controller.signal.aborted) {
          return;
        }
        setReadiness(readyResponse);
        setConnectionStatus('online');
        setStatusError(null);
      } catch (error) {
        if (controller.signal.aborted || isAbortError(error)) {
          return;
        }
        setReadiness(null);
        setConnectionStatus('offline');
        setStatusError(errorMessage(error));
      }
    };
    void syncStatus();

    const handleOnline = () => {
      void refreshStatus({ silent: true });
    };
    const handleOffline = () => {
      setConnectionStatus('offline');
      setReadiness(null);
      setStatusError('This device appears to be offline.');
    };
    const handleInterval = () => {
      if (document.visibilityState === 'visible') {
        void refreshStatus({ silent: true });
      }
    };

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    const intervalId = window.setInterval(handleInterval, 30_000);
    return () => {
      controller.abort();
      window.clearInterval(intervalId);
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, [fetchStatusSnapshot, refreshStatus]);

  useEffect(() => {
    if (api.mode === 'demo' || authStatus !== 'checking') {
      return;
    }
    const controller = new AbortController();
    let cancelled = false;

    const checkSession = async () => {
      try {
        const session = await api.getSession({ signal: controller.signal });
        if (cancelled) {
          return;
        }
        setSessionNotice(null);
        setBootError(null);
        setAuthStatus(session.authenticated ? 'authenticated' : 'unauthenticated');
      } catch (error) {
        if (cancelled || isAbortError(error)) {
          return;
        }
        if (error instanceof ApiError && error.status === 401) {
          setBootError(null);
          setAuthStatus('unauthenticated');
          return;
        }
        setBootError(
          isPermissionDenied(error) ? permissionDeniedMessage(error) : errorMessage(error),
        );
        setAuthStatus('error');
      }
    };

    void checkSession();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [api, authStatus, sessionAttempt]);

  const retrySessionCheck = useCallback(() => {
    setBootError(null);
    setAuthStatus('checking');
    setSessionAttempt((attempt) => attempt + 1);
    void refreshStatus({ silent: true });
  }, [refreshStatus]);

  const retryStatus = useCallback(() => {
    void refreshStatus({ silent: false });
  }, [refreshStatus]);

  const loadConversations = useCallback(
    async (signal?: AbortSignal): Promise<void> => {
      setConversationsStatus('loading');
      setConversationsError(null);
      try {
        const items = await api.listConversations({ signal });
        if (signal?.aborted) {
          return;
        }
        setConversations(items);
        setConversationsStatus('ready');
      } catch (error) {
        if (signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setConversationsError(errorMessage(error));
        setConversationsStatus('error');
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return;
    }
    const controller = new AbortController();
    const loadInitial = async () => {
      try {
        const items = await api.listConversations({ signal: controller.signal });
        if (controller.signal.aborted) {
          return;
        }
        setConversations(items);
        setConversationsStatus('ready');
        setConversationsError(null);
      } catch (error) {
        if (controller.signal.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setConversationsError(errorMessage(error));
        setConversationsStatus('error');
      }
    };
    void loadInitial();
    return () => controller.abort();
  }, [api, authStatus, handleAccessError]);

  const retryConversations = useCallback(() => {
    void loadConversations();
  }, [loadConversations]);

  const loadIntelligence = useCallback(
    async (options: { silent?: boolean; signal?: AbortSignal } = {}): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++intelligenceRequestRef.current;
      if (!silent) {
        setIntelligenceStatus('loading');
        setIntelligenceError(null);
        setIntelligenceErrorCode(null);
      }
      try {
        const payload = await api.getIntelligence({ signal });
        if (requestId !== intelligenceRequestRef.current || signal?.aborted) {
          return;
        }
        setIntelligence(payload);
        setIntelligenceStatus('ready');
        setIntelligenceError(null);
        setIntelligenceErrorCode(null);
        setTemporaryModelKey((current) => {
          if (!current) {
            return null;
          }
          return payload.registry.models.some((model) => model.key === current)
            ? current
            : null;
        });
      } catch (error) {
        if (requestId !== intelligenceRequestRef.current || signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!silent) {
          setIntelligenceError(errorMessage(error));
          setIntelligenceErrorCode(error instanceof ApiError ? error.code : null);
          setIntelligenceStatus('error');
        }
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return;
    }
    const controller = new AbortController();
    void loadIntelligence({ signal: controller.signal });
    return () => controller.abort();
  }, [api, authStatus, loadIntelligence]);

  const retryIntelligence = useCallback(() => {
    setIntelligenceActionError(null);
    void loadIntelligence();
  }, [loadIntelligence]);

  const updateRoutingMode = useCallback(
    async (mode: RoutingMode, manualModelKey: string | null): Promise<boolean> => {
      setIsUpdatingMode(true);
      setIntelligenceActionError(null);
      try {
        const updated = await api.setRoutingMode(mode, manualModelKey);
        setIntelligence((previous) =>
          previous ? { ...previous, mode: updated } : previous,
        );
        setAnnouncement(
          mode === 'manual'
            ? 'Routing mode set to manual.'
            : 'Routing mode set to auto.',
        );
        await loadIntelligence({ silent: true });
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setIntelligenceActionError(errorMessage(error));
        return false;
      } finally {
        setIsUpdatingMode(false);
      }
    },
    [api, handleAccessError, loadIntelligence],
  );

  const updateTaskRoute = useCallback(
    async (taskCategory: string, modelKeys: string[]): Promise<boolean> => {
      setIsUpdatingTaskRoute(true);
      setIntelligenceActionError(null);
      try {
        const updated = await api.setTaskRoute(taskCategory, modelKeys);
        setIntelligence((previous) =>
          previous
            ? {
                ...previous,
                task_routes: {
                  ...previous.task_routes,
                  [taskCategory]: updated,
                },
              }
            : previous,
        );
        setAnnouncement('Task fallback order updated.');
        await loadIntelligence({ silent: true });
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setIntelligenceActionError(errorMessage(error));
        return false;
      } finally {
        setIsUpdatingTaskRoute(false);
      }
    },
    [api, handleAccessError, loadIntelligence],
  );

  const runModelTest = useCallback(
    async (modelKey: string): Promise<void> => {
      setIntelligenceActionError(null);
      setModelTestStates((previous) => ({
        ...previous,
        [modelKey]: { status: 'testing' },
      }));
      try {
        const result = await api.testModel(modelKey);
        setModelTestStates((previous) => ({
          ...previous,
          [modelKey]: {
            status: result.ok ? 'success' : 'error',
            result,
          },
        }));
        setAnnouncement(
          result.ok
            ? 'Model test succeeded.'
            : `Model test failed: ${result.message}`,
        );
        await loadIntelligence({ silent: true });
      } catch (error) {
        if (isAbortError(error)) {
          setModelTestStates((previous) => {
            const next = { ...previous };
            delete next[modelKey];
            return next;
          });
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setModelTestStates((previous) => ({
          ...previous,
          [modelKey]: { status: 'error', error: errorMessage(error) },
        }));
      }
    },
    [api, handleAccessError, loadIntelligence],
  );

  const updateConversationOverride = useCallback(
    async (modelKey: string | null): Promise<void> => {
      const conversationId = activeConversationRef.current;
      if (!conversationId) {
        return;
      }
      setIsUpdatingConversationOverride(true);
      setOverrideError(null);
      try {
        const updated = await api.setConversationOverride(conversationId, modelKey);
        if (activeConversationRef.current !== conversationId) {
          return;
        }
        setConversations((previous) =>
          sortConversations(
            previous.map((conversation) =>
              conversation.id === conversationId ? updated : conversation,
            ),
          ),
        );
        setAnnouncement(
          modelKey
            ? 'Conversation model override updated.'
            : 'Conversation model override cleared.',
        );
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setOverrideError(errorMessage(error));
      } finally {
        setIsUpdatingConversationOverride(false);
      }
    },
    [api, handleAccessError],
  );

  const selectTemporaryModel = useCallback((modelKey: string | null) => {
    setTemporaryModelKey(modelKey);
  }, []);

  const showChat = useCallback(() => {
    setActiveView('chat');
    setSidebarOpen(false);
  }, []);

  const showIntelligence = useCallback(() => {
    setActiveView('intelligence');
    setSidebarOpen(false);
  }, []);

  const showMemory = useCallback(() => {
    setActiveView('memory');
    setSidebarOpen(false);
  }, []);

  const clearIntelligenceActionError = useCallback(
    () => setIntelligenceActionError(null),
    [],
  );

  const loadMemories = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++memoryRequestRef.current;
      if (!silent) {
        setMemoryStatus('loading');
        setMemoryError(null);
      }
      try {
        const payload = await api.listMemories({
          query: memoryFilters.query || undefined,
          category: memoryFilters.category || undefined,
          source: memoryFilters.source || undefined,
          status: memoryFilters.status,
          signal,
        });
        if (requestId !== memoryRequestRef.current || signal?.aborted) {
          return;
        }
        setMemories(payload.memories);
        setMemoryTotal(payload.total);
        setMemoryStatus('ready');
        setMemoryError(null);
      } catch (error) {
        if (requestId !== memoryRequestRef.current || signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setMemoryError(errorMessage(error));
        setMemoryStatus('error');
      }
    },
    [api, handleAccessError, memoryFilters],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'memory') {
      return;
    }
    const controller = new AbortController();
    void loadMemories({ signal: controller.signal });
    return () => controller.abort();
  }, [api, authStatus, activeView, loadMemories]);

  const updateMemoryFilters = useCallback(
    (patch: Partial<MemoryFilters>): void => {
      setMemoryActionError(null);
      setMemoryFilters((previous) => ({ ...previous, ...patch }));
    },
    [],
  );

  const refreshMemories = useCallback(() => {
    setMemoryActionError(null);
    void loadMemories();
  }, [loadMemories]);

  const clearMemoryActionError = useCallback(
    () => setMemoryActionError(null),
    [],
  );

  const clearSelectedMemory = useCallback(() => {
    memoryDetailRequestRef.current += 1;
    selectedMemoryIdRef.current = null;
    setSelectedMemory(null);
    setMemoryHistory([]);
    setMemoryDetailStatus('idle');
    setMemoryDetailError(null);
  }, []);

  const selectMemory = useCallback(
    async (memory: Memory): Promise<void> => {
      const requestId = ++memoryDetailRequestRef.current;
      selectedMemoryIdRef.current = memory.id;
      setSelectedMemory(memory);
      setMemoryHistory([]);
      setMemoryDetailStatus('loading');
      setMemoryDetailError(null);
      setMemoryActionError(null);
      try {
        const detail = await api.getMemory(memory.id);
        if (
          requestId !== memoryDetailRequestRef.current ||
          selectedMemoryIdRef.current !== memory.id
        ) {
          return;
        }
        setSelectedMemory(detail.memory);
        setMemoryHistory(detail.history);
        setMemoryDetailStatus('ready');
      } catch (error) {
        if (
          requestId !== memoryDetailRequestRef.current ||
          selectedMemoryIdRef.current !== memory.id
        ) {
          return;
        }
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setMemoryDetailError(errorMessage(error));
        setMemoryDetailStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const createMemory = useCallback(
    async (input: MemoryCreateInput): Promise<Memory | null> => {
      setIsSavingMemory(true);
      setMemoryActionError(null);
      try {
        const created = await api.createMemory(input);
        setAnnouncement('Memory saved.');
        await loadMemories({ silent: true });
        return created;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setMemoryActionError(errorMessage(error));
        return null;
      } finally {
        setIsSavingMemory(false);
      }
    },
    [api, handleAccessError, loadMemories],
  );

  const updateMemory = useCallback(
    async (
      memoryId: string,
      input: MemoryUpdateInput,
    ): Promise<Memory | null> => {
      setIsSavingMemory(true);
      setMemoryActionError(null);
      try {
        const updated = await api.updateMemory(memoryId, input);
        setMemories((previous) =>
          previous.map((item) => (item.id === memoryId ? updated : item)),
        );
        setAnnouncement('Memory updated.');
        if (selectedMemoryIdRef.current === memoryId) {
          selectedMemoryIdRef.current = memoryId;
          setSelectedMemory(updated);
          try {
            const detail = await api.getMemory(memoryId);
            if (selectedMemoryIdRef.current === memoryId) {
              setSelectedMemory(detail.memory);
              setMemoryHistory(detail.history);
              setMemoryDetailStatus('ready');
              setMemoryDetailError(null);
            }
          } catch {
            // The list update already succeeded; detail can be refreshed later.
          }
        }
        await loadMemories({ silent: true });
        return updated;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setMemoryActionError(errorMessage(error));
        return null;
      } finally {
        setIsSavingMemory(false);
      }
    },
    [api, handleAccessError, loadMemories],
  );

  const deleteMemory = useCallback(
    async (memoryId: string): Promise<boolean> => {
      setIsDeletingMemoryId(memoryId);
      setMemoryActionError(null);
      try {
        await api.deleteMemory(memoryId);
        if (selectedMemoryIdRef.current === memoryId) {
          memoryDetailRequestRef.current += 1;
          selectedMemoryIdRef.current = null;
          setSelectedMemory(null);
          setMemoryHistory([]);
          setMemoryDetailStatus('idle');
          setMemoryDetailError(null);
        }
        setMemories((previous) => previous.filter((item) => item.id !== memoryId));
        setMemoryTotal((previous) => Math.max(0, previous - 1));
        setAnnouncement('Stored memory deleted. Conversation history was not changed.');
        await loadMemories({ silent: true });
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setMemoryActionError(errorMessage(error));
        return false;
      } finally {
        setIsDeletingMemoryId(null);
      }
    },
    [api, handleAccessError, loadMemories],
  );

  const exportMemories = useCallback(async (): Promise<MemoryExport | null> => {
    setIsExportingMemory(true);
    setMemoryActionError(null);
    try {
      const payload = await api.exportMemories();
      setAnnouncement('Stored memories exported.');
      return payload;
    } catch (error) {
      if (isAbortError(error)) {
        return null;
      }
      if (handleAccessError(error)) {
        return null;
      }
      setMemoryActionError(errorMessage(error));
      return null;
    } finally {
      setIsExportingMemory(false);
    }
  }, [api, handleAccessError]);

  const loadMessages = useCallback(
    async (conversationId: string, showLoading = true): Promise<void> => {
      const requestId = ++messagesRequestRef.current;
      if (showLoading) {
        setMessagesStatus('loading');
        setMessagesError(null);
      }
      try {
        const result = await api.getMessages(conversationId);
        if (
          requestId !== messagesRequestRef.current ||
          activeConversationRef.current !== conversationId
        ) {
          return;
        }
        setMessages(result.messages);
        setMessagesStatus('ready');
        setMessagesError(null);
        setConversations((previous) =>
          sortConversations(
            previous.map((conversation) =>
              conversation.id === conversationId ? result.conversation : conversation,
            ),
          ),
        );
      } catch (error) {
        if (
          requestId !== messagesRequestRef.current ||
          activeConversationRef.current !== conversationId
        ) {
          return;
        }
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setMessagesError(errorMessage(error));
        setMessagesStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const abortActiveStream = useCallback(() => {
    operationRef.current += 1;
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    busyRef.current = false;
    setIsStreaming(false);
    setIsStarting(false);
    setTemporaryModelKey(null);
  }, []);

  useEffect(() => {
    return () => {
      streamAbortRef.current?.abort();
    };
  }, []);

  const selectConversation = useCallback(
    (conversationId: string) => {
      setSidebarOpen(false);
      setActiveView('chat');
      if (activeConversationRef.current === conversationId) {
        return;
      }
      abortActiveStream();
      activeConversationRef.current = conversationId;
      setActiveConversationId(conversationId);
      setMessages([]);
      setMessagesStatus('loading');
      setMessagesError(null);
      setChatError(null);
      void loadMessages(conversationId, true);
    },
    [abortActiveStream, loadMessages],
  );

  const reloadActiveConversation = useCallback(() => {
    const conversationId = activeConversationRef.current;
    if (!conversationId) {
      return;
    }
    setChatError(null);
    void loadMessages(conversationId, true);
  }, [loadMessages]);

  const startNewConversation = useCallback(() => {
    abortActiveStream();
    messagesRequestRef.current += 1;
    activeConversationRef.current = null;
    setActiveConversationId(null);
    setMessages([]);
    setMessagesStatus('idle');
    setMessagesError(null);
    setChatError(null);
    setOverrideError(null);
    setSidebarOpen(false);
    setActiveView('chat');
    setFocusComposerNonce((nonce) => nonce + 1);
  }, [abortActiveStream]);

  const openSidebar = useCallback(() => setSidebarOpen(true), []);
  const closeSidebar = useCallback(() => setSidebarOpen(false), []);

  const clearLoginError = useCallback(() => setLoginError(null), []);

  const login = useCallback(
    async (password: string): Promise<void> => {
      setIsLoggingIn(true);
      setLoginError(null);
      try {
        const session = await api.login(password);
        if (!session.authenticated) {
          setLoginError('Sign in did not complete. Please try again.');
          return;
        }
        setSessionNotice(null);
        setBootError(null);
        setAccessError(null);
        setConversationsStatus('loading');
        setAuthStatus('authenticated');
        void refreshStatus({ silent: true });
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        if (isPermissionDenied(error)) {
          setLoginError(permissionDeniedMessage(error));
        } else if (error instanceof ApiError && error.code === 'invalid_credentials') {
          setLoginError('That password did not match. Check it and try again.');
        } else if (error instanceof ApiError && error.code === 'auth_not_configured') {
          setLoginError(
            'Authentication is not configured on the backend yet. Set ATHENA_AUTH_PASSWORD_HASH and restart the backend.',
          );
        } else {
          setLoginError(errorMessage(error));
        }
      } finally {
        setIsLoggingIn(false);
      }
    },
    [api, refreshStatus],
  );

  const logout = useCallback(async (): Promise<void> => {
    if (api.mode === 'demo') {
      return;
    }
    setIsLoggingOut(true);
    setLogoutError(null);
    try {
      await api.logout();
      resetWorkspace();
      setAccessError(null);
      setSessionNotice(null);
      setLoginError(null);
      setAuthStatus('unauthenticated');
    } catch (error) {
      if (isAbortError(error)) {
        return;
      }
      if (error instanceof ApiError && error.status === 401) {
        resetWorkspace();
        setAuthStatus('unauthenticated');
        return;
      }
      setLogoutError(errorMessage(error));
    } finally {
      setIsLoggingOut(false);
    }
  }, [api, resetWorkspace]);

  const updateConversationAfterSend = useCallback(
    (conversationId: string, content: string) => {
      const nowIso = new Date().toISOString();
      setConversations((previous) =>
        sortConversations(
          previous.map((conversation) =>
            conversation.id === conversationId
              ? {
                  ...conversation,
                  title:
                    conversation.title === 'New conversation'
                      ? deriveConversationTitle(content)
                      : conversation.title,
                  updated_at: nowIso,
                }
              : conversation,
          ),
        ),
      );
    },
    [],
  );

  const providerReady = readiness?.checks.llm_provider.configured === true;
  const databaseReady = readiness?.checks.database.ok === true;
  const authConfigured =
    readiness === null ? null : readiness.checks.auth.configured;
  const providerReason = readiness?.checks.llm_provider.reason ?? null;
  const canChat =
    api.mode === 'demo' ||
    (connectionStatus === 'online' && providerReady && databaseReady);

  let chatUnavailableReason: string | null = null;
  if (!canChat) {
    if (connectionStatus === 'checking') {
      chatUnavailableReason = 'Checking backend connection…';
    } else if (connectionStatus === 'offline') {
      chatUnavailableReason = 'The backend is unreachable. Retry the connection to continue.';
    } else if (!databaseReady) {
      chatUnavailableReason = 'Backend storage is unavailable. Retry shortly.';
    } else if (!providerReady) {
      if (providerReason === 'invalid_model_registry') {
        chatUnavailableReason =
          'The backend model registry is invalid. Fix config/models.yaml and restart the backend to chat.';
      } else if (providerReason === 'no_enabled_model') {
        chatUnavailableReason =
          'No enabled model is available in the backend registry. Enable a model and restart the backend to chat.';
      } else if (providerReason === 'missing_provider_credentials') {
        chatUnavailableReason =
          'No LLM provider is configured on the backend. Add a provider key and restart it to chat.';
      } else {
        chatUnavailableReason =
          'No LLM provider is configured on the backend. Add a provider key and restart it to chat.';
      }
    } else {
      chatUnavailableReason = 'Chat is unavailable right now.';
    }
  }

  const sendMessage = useCallback(
    async (rawContent: string): Promise<void> => {
      const content = rawContent.trim();
      if (!content || busyRef.current || !canChat) {
        return;
      }

      busyRef.current = true;
      const operation = ++operationRef.current;
      const taskCategory = selectedTaskCategory;
      const temporaryOverride = temporaryModelKey;
      setChatError(null);
      setLogoutError(null);

      let conversationId = activeConversationRef.current;
      let createdConversation = false;

      setIsStarting(true);
      try {
        if (!conversationId) {
          const created = await api.createConversation();
          if (operationRef.current !== operation) {
            return;
          }
          conversationId = created.id;
          createdConversation = true;
          activeConversationRef.current = conversationId;
          setActiveConversationId(conversationId);
          setMessages([]);
          setMessagesStatus('ready');
          setMessagesError(null);
          setConversations((previous) =>
            sortConversations([
              created,
              ...previous.filter((item) => item.id !== created.id),
            ]),
          );
        }
      } catch (error) {
        if (operationRef.current === operation) {
          setIsStarting(false);
          busyRef.current = false;
        }
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setChatError({
          message: errorMessage(error),
          code: error instanceof ApiError ? error.code : undefined,
          retryContent: content,
        });
        setAnnouncement('Message was not sent.');
        return;
      }

      if (operationRef.current !== operation) {
        return;
      }
      setIsStarting(false);

      const targetConversationId = conversationId;
      const controller = new AbortController();
      streamAbortRef.current = controller;

      const localUserId = `local-user-${operation}`;
      const localAssistantId = `local-assistant-${operation}`;
      let assistantId = localAssistantId;
      const timestamp = new Date().toISOString();
      const userMessage: Message = {
        id: localUserId,
        conversation_id: targetConversationId,
        role: 'user',
        content,
        status: 'complete',
        created_at: timestamp,
        updated_at: timestamp,
      };
      const assistantMessage: Message = {
        id: localAssistantId,
        conversation_id: targetConversationId,
        role: 'assistant',
        content: '',
        status: 'streaming',
        created_at: timestamp,
        updated_at: timestamp,
      };

      setMessages((previous) => [...previous, userMessage, assistantMessage]);
      setMessagesStatus('ready');
      setMessagesError(null);
      setIsStreaming(true);
      updateConversationAfterSend(targetConversationId, content);
      setAnnouncement(
        createdConversation ? 'New conversation started. ATHENA is responding.' : 'ATHENA is responding.',
      );

      let started = false;
      let terminal = false;
      let completed = false;

      const handleEvent = (event: ChatStreamEvent): void => {
        if (
          operationRef.current !== operation ||
          activeConversationRef.current !== targetConversationId
        ) {
          return;
        }
        switch (event.type) {
          case 'start':
            started = true;
            assistantId = event.assistant_message_id;
            setMessages((previous) =>
              previous.map((message) => {
                if (message.id === localUserId) {
                  return { ...message, id: event.user_message_id };
                }
                if (message.id === localAssistantId) {
                  return { ...message, id: event.assistant_message_id };
                }
                return message;
              }),
            );
            break;
          case 'delta':
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId
                  ? {
                      ...message,
                      content: message.content + event.text,
                      updated_at: new Date().toISOString(),
                    }
                  : message,
              ),
            );
            break;
          case 'done':
            terminal = true;
            completed = true;
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId ? event.assistant_message : message,
              ),
            );
            setIsStreaming(false);
            streamAbortRef.current = null;
            setAnnouncement('Response complete.');
            break;
          case 'error':
            terminal = true;
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId
                  ? { ...event.assistant_message, notice: event.message }
                  : message,
              ),
            );
            setChatError({ message: event.message, code: event.code, canReload: true });
            setIsStreaming(false);
            streamAbortRef.current = null;
            setAnnouncement(`Response failed: ${event.message}`);
            break;
        }
      };

      try {
        await api.streamMessage(targetConversationId, content, {
          signal: controller.signal,
          onEvent: handleEvent,
          taskCategory,
          temporaryModelKey: temporaryOverride,
        });
        if (operationRef.current !== operation) {
          return;
        }
        if (!terminal) {
          const message = 'The response stream ended before the reply was complete.';
          setMessages((previous) =>
            previous.map((item) =>
              item.id === assistantId
                ? { ...item, status: 'error', notice: message }
                : item,
            ),
          );
          setChatError({ message, code: 'incomplete_stream', canReload: true });
          setAnnouncement(`Response failed: ${message}`);
        }
      } catch (error) {
        if (operationRef.current !== operation) {
          return;
        }
        if (isAbortError(error)) {
          setMessages((previous) =>
            previous.map((item) =>
              item.id === assistantId
                ? {
                    ...item,
                    status: 'cancelled',
                    updated_at: new Date().toISOString(),
                  }
                : item,
            ),
          );
          setAnnouncement('Generation stopped.');
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!started) {
          setMessages((previous) =>
            previous.filter(
              (item) =>
                item.id !== localUserId &&
                item.id !== localAssistantId &&
                item.id !== assistantId,
            ),
          );
          setChatError({
            message: errorMessage(error),
            code: error instanceof ApiError ? error.code : undefined,
            retryContent: content,
          });
          setAnnouncement('Message was not sent.');
        } else {
          const message = errorMessage(error);
          setMessages((previous) =>
            previous.map((item) =>
              item.id === assistantId
                ? {
                    ...item,
                    status: 'error',
                    notice: message,
                    updated_at: new Date().toISOString(),
                  }
                : item,
            ),
          );
          setChatError({
            message,
            code: error instanceof ApiError ? error.code : undefined,
            canReload: true,
          });
          setAnnouncement(`Response failed: ${message}`);
        }
      } finally {
        if (operationRef.current === operation) {
          streamAbortRef.current = null;
          busyRef.current = false;
          setIsStreaming(false);
          setIsStarting(false);
          setTemporaryModelKey(null);
          if (completed) {
            const doneAt = new Date().toISOString();
            setConversations((previous) =>
              sortConversations(
                previous.map((conversation) =>
                  conversation.id === targetConversationId
                    ? { ...conversation, updated_at: doneAt }
                    : conversation,
                ),
              ),
            );
          }
          void loadIntelligence({ silent: true });
        }
      }
    },
    [
      api,
      canChat,
      handleAccessError,
      loadIntelligence,
      selectedTaskCategory,
      temporaryModelKey,
      updateConversationAfterSend,
    ],
  );

  const stopGeneration = useCallback(() => {
    const controller = streamAbortRef.current;
    if (!controller) {
      return;
    }
    setAnnouncement('Stopping generation.');
    controller.abort();
  }, []);

  const dismissChatError = useCallback(() => setChatError(null), []);

  const retryChatMessage = useCallback(() => {
    if (chatError?.retryContent) {
      void sendMessage(chatError.retryContent);
    }
  }, [chatError, sendMessage]);

  const dismissAccessErrorAndRetry = useCallback(() => {
    setAccessError(null);
    void refreshStatus({ silent: false });
    if (authStatus === 'authenticated') {
      void loadConversations();
      void loadIntelligence();
    }
  }, [authStatus, loadConversations, loadIntelligence, refreshStatus]);

  const activeConversation =
    conversations.find((conversation) => conversation.id === activeConversationId) ?? null;

  return {
    mode: api.mode,
    authStatus,
    sessionNotice,
    bootError,
    connectionStatus,
    readiness,
    statusError,
    conversations,
    conversationsStatus,
    conversationsError,
    activeConversationId,
    activeConversation,
    messages,
    messagesStatus,
    messagesError,
    isStreaming,
    isStarting,
    chatError,
    accessError,
    announcement,
    sidebarOpen,
    focusComposerNonce,
    activeView,
    intelligence,
    intelligenceStatus,
    intelligenceError,
    intelligenceErrorCode,
    intelligenceActionError,
    selectedTaskCategory,
    temporaryModelKey,
    isUpdatingMode,
    isUpdatingTaskRoute,
    isUpdatingConversationOverride,
    modelTestStates,
    overrideError,
    memories,
    memoryTotal,
    memoryStatus,
    memoryError,
    memoryFilters,
    memoryActionError,
    selectedMemory,
    memoryHistory,
    memoryDetailStatus,
    memoryDetailError,
    isSavingMemory,
    isDeletingMemoryId,
    isExportingMemory,
    providerReady,
    databaseReady,
    authConfigured,
    canChat,
    chatUnavailableReason,
    isLoggingIn,
    loginError,
    isLoggingOut,
    logoutError,
    login,
    clearLoginError,
    logout,
    retrySessionCheck,
    retryStatus,
    retryConversations,
    retryIntelligence,
    reloadActiveConversation,
    selectConversation,
    startNewConversation,
    openSidebar,
    closeSidebar,
    showChat,
    showIntelligence,
    showMemory,
    setSelectedTaskCategory,
    selectTemporaryModel,
    updateRoutingMode,
    updateTaskRoute,
    runModelTest,
    updateConversationOverride,
    clearIntelligenceActionError,
    updateMemoryFilters,
    refreshMemories,
    clearMemoryActionError,
    selectMemory,
    clearSelectedMemory,
    createMemory,
    updateMemory,
    deleteMemory,
    exportMemories,
    sendMessage,
    stopGeneration,
    dismissChatError,
    retryChatMessage,
    dismissAccessErrorAndRetry,
  };
}

export type AthenaAppController = ReturnType<typeof useAthenaApp>;
