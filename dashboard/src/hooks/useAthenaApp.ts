import { useCallback, useEffect, useRef, useState } from 'react';
import { withViewTransition } from '../lib/motion';
import type {
  ActivityEntry,
  AthenaApi,
  AthenaNotification,
  AuthDevice,
  Briefing,
  BriefingItem,
  CaptureSettings,
  CaptureStatusResponse,
  ChatStreamEvent,
  ChatToolCall,
  ChatToolSource,
  Conversation,
  CustomProviderConnectionCreateInput,
  CustomProviderConnectionUpdateInput,
  CustomProviderFetchModelsInput,
  CustomProviderFetchModelsResponse,
  CustomProviderInfo,
  CustomProviderInput,
  CustomProviderModelUpdateInput,
  CustomProviderModelsAddInput,
  DocumentAnalysisResponse,
  DocumentAnalyzeInput,
  DocumentSearchInput,
  DocumentSearchResponse,
  DocumentSummarizeInput,
  DocumentSummaryResponse,
  FileProcessInput,
  FileRootsResponse,
  FileListResponse,
  GoogleAuditAction,
  GoogleCheckResult,
  GoogleServiceId,
  GoogleStatusResponse,
  InboxItem,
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
  MessageContext,
  ModelTestResult,
  PermissionSummary,
  ProviderTestResult,
  PushNotificationStatusResponse,
  SearchCacheStats,
  SetupChecklist,
  SetupChecklistItem,
  UserPreferences,
  ProcessedDocument,
  ProcessedDocumentDetail,
  ReadyResponse,
  Reminder,
  ReminderCreateInput,
  ResearchAskInput,
  ResearchAskProgressEvent,
  ResearchAskResponse,
  ResearchMode,
  ResearchRunDetail,
  ResearchRunSummary,
  ResearchSearchInput,
  ResearchSearchResponse,
  ResearchSource,
  ResearchSourceStatus,
  ResearchStatusResponse,
  ResearchSynthesisResponse,
  SearchUsageResponse,
  RoutingMode,
  Space,
  SpaceInput,
  SystemStatusResponse,
  TaskCategory,
  ToolApproval,
  ToolPolicy,
  UiState,
  TaskCreateInput,
  TaskItem,
  TaskPriority,
  TaskStatus,
  TaskUpdateInput,
  UploadChunkSearchInput,
  UploadChunkSearchResponse,
  UploadLibraryUsage,
  VoiceState,
  VoiceStreamEvent,
  VoiceTimings,
} from '../api/types';
import { browserTimezone } from '../lib/timezone';
import {
  defaultPushSubscriptionLabel,
  getPushBrowserSupport,
  getPushPermissionState,
  requestPushPermission,
  subscribeBrowserToPush,
  unsubscribeBrowserFromPush,
  type PushBrowserSupport,
  type PushPermissionState,
} from '../lib/pushNotifications';
import { ConnectivityMonitor, formatReachability } from '../lib/connectivity';
import { consumeShareTarget } from '../lib/shareTarget';
import {
  MAX_IMAGE_ATTACHMENTS,
  prepareImageFile,
  type PendingImageAttachment,
} from '../lib/imageAttach';
import {
  InMemoryOutbox,
  createIdempotencyKey,
  type OutboxEntry,
} from '../lib/outbox';
import {
  ApiError,
  errorMessage,
  isAbortError,
  isPermissionDenied,
  permissionDeniedMessage,
} from '../api/errors';
import {
  DEFAULT_MAX_RECORDING_SECONDS,
  createVoiceRecorder,
  getVoiceCaptureSupport,
  voiceCaptureErrorMessage,
  type VoiceRecorder,
} from '../lib/voiceRecorder';
import { VoicePlayback } from '../lib/voicePlayback';
import { DeltaCoalescer } from '../lib/deltaCoalescer';

export type AuthStatus = 'checking' | 'authenticated' | 'unauthenticated' | 'error';
export type ConnectionStatus = 'checking' | 'online' | 'offline';
export type LoadStatus = 'idle' | 'loading' | 'ready' | 'error';
export type DashboardView =
  | 'today'
  | 'chat'
  | 'search'
  | 'tasks'
  | 'research'
  | 'files'
  | 'intelligence'
  | 'memory'
  | 'google'
  | 'workspace'
  | 'system'
  | 'permissions'
  | 'settings';

export interface MemoryFilters {
  query: string;
  category: MemoryCategory | '';
  source: MemorySource | '';
  status: MemoryStatus;
}

export interface TaskFilters {
  query: string;
  status: TaskStatus | '';
  priority: TaskPriority | '';
}

const EMPTY_TASK_FILTERS: TaskFilters = {
  query: '',
  status: '',
  priority: '',
};

export interface ModelTestState {
  status: 'testing' | 'success' | 'error';
  result?: ModelTestResult;
  error?: string;
}

export interface ProviderTestState {
  status: 'testing' | 'success' | 'error';
  result?: ProviderTestResult;
  error?: string;
  retryAt?: number;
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

function mergeToolSources(
  existing: ChatToolSource[] | undefined,
  incoming: ChatToolSource[],
): ChatToolSource[] {
  const merged = new Map<string, ChatToolSource>();
  for (const source of [...(existing ?? []), ...incoming]) {
    merged.set(source.url || source.id, source);
  }
  return [...merged.values()];
}

function upsertStreamToolCall(
  message: Message,
  input: {
    conversation_id: string;
    assistant_message_id: string;
    tool_call_id: string;
    tool_name: string;
    status: string;
    summary?: string;
    error_code?: string;
    approval?: ToolApproval;
    label?: string;
  },
): Message {
  const timestamp = new Date().toISOString();
  const calls = message.tool_calls ?? [];
  const index = calls.findIndex(
    (call) =>
      call.tool_call_id === input.tool_call_id ||
      call.id === `stream-${input.tool_call_id}`,
  );
  const existing = index >= 0 ? calls[index] : undefined;
  const next: ChatToolCall = {
    id: existing?.id ?? `stream-${input.tool_call_id}`,
    conversation_id: existing?.conversation_id ?? input.conversation_id,
    user_message_id: existing?.user_message_id ?? '',
    assistant_message_id:
      existing?.assistant_message_id ?? input.assistant_message_id,
    tool_call_id: input.tool_call_id,
    round_index: existing?.round_index ?? 0,
    tool_name: input.tool_name,
    tier: existing?.tier ?? '',
    label: input.label ?? existing?.label ?? null,
    arguments: existing?.arguments ?? {},
    status: input.status,
    result: existing?.result,
    summary: input.summary ?? existing?.summary ?? null,
    error_code: input.error_code ?? existing?.error_code ?? null,
    approval_id: input.approval?.id ?? existing?.approval_id ?? null,
    approval: input.approval ?? existing?.approval ?? null,
    sources: existing?.sources,
    created_at: existing?.created_at ?? timestamp,
    updated_at: timestamp,
  };
  const updatedCalls = [...calls];
  if (index >= 0) {
    updatedCalls[index] = next;
  } else {
    updatedCalls.push(next);
  }
  return { ...message, tool_calls: updatedCalls, updated_at: timestamp };
}

function applyApprovalToMessages(
  messages: Message[],
  approval: ToolApproval,
): Message[] {
  return messages.map((message) => {
    if (!message.tool_calls?.length) {
      return message;
    }
    let changed = false;
    const toolCalls = message.tool_calls.map((call) => {
      if (call.approval_id !== approval.id && call.approval?.id !== approval.id) {
        return call;
      }
      changed = true;
      const status =
        approval.status === 'pending'
          ? 'pending_approval'
          : approval.status === 'executed'
            ? 'executed'
            : approval.status;
      return { ...call, approval_id: approval.id, approval, status };
    });
    return changed ? { ...message, tool_calls: toolCalls } : message;
  });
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
  const [jumpMessageId, setJumpMessageId] = useState<string | null>(null);
  const [composerDraft, setComposerDraft] = useState('');
  const [outboxEntries, setOutboxEntries] = useState<OutboxEntry[]>([]);
  const [lastSeenAt, setLastSeenAt] = useState<number | null>(null);
  const [messagesStatus, setMessagesStatus] = useState<LoadStatus>('idle');
  const [messagesError, setMessagesError] = useState<string | null>(null);

  const [isStreaming, setIsStreaming] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [chatError, setChatError] = useState<ChatErrorState | null>(null);
  const [accessError, setAccessError] = useState<AccessErrorState | null>(null);
  const [announcement, setAnnouncement] = useState('');

  const [spaces, setSpaces] = useState<Space[]>([]);
  const [spacesStatus, setSpacesStatus] = useState<LoadStatus>('idle');
  const [spacesError, setSpacesError] = useState<string | null>(null);
  const [activeSpaceId, setActiveSpaceId] = useState<string | null>(null);
  const activeSpaceRef = useRef<string | null>(null);
  const [workspaceActionError, setWorkspaceActionError] = useState<string | null>(null);
  const [isSavingSpace, setIsSavingSpace] = useState(false);
  const [spaceBusyId, setSpaceBusyId] = useState<string | null>(null);

  const [captureStatus, setCaptureStatus] = useState<CaptureStatusResponse | null>(null);
  const [captureLoadStatus, setCaptureLoadStatus] = useState<LoadStatus>('idle');
  const [captureError, setCaptureError] = useState<string | null>(null);
  const [captureNotice, setCaptureNotice] = useState<string | null>(null);
  const [isUpdatingCapture, setIsUpdatingCapture] = useState(false);
  const [isPollingCapture, setIsPollingCapture] = useState(false);

  const [inboxItems, setInboxItems] = useState<InboxItem[]>([]);
  const [inboxStatus, setInboxStatus] = useState<LoadStatus>('idle');
  const [inboxError, setInboxError] = useState<string | null>(null);
  const [inboxBusyId, setInboxBusyId] = useState<string | null>(null);

  const [briefingItems, setBriefingItems] = useState<BriefingItem[]>([]);
  const [briefingItemsStatus, setBriefingItemsStatus] = useState<LoadStatus>('idle');
  const [briefingItemsError, setBriefingItemsError] = useState<string | null>(null);
  const [isRefreshingBriefingItems, setIsRefreshingBriefingItems] = useState(false);
  const [briefingItemsBusyId, setBriefingItemsBusyId] = useState<string | null>(null);

  const [pendingImages, setPendingImages] = useState<PendingImageAttachment[]>([]);
  const [imageError, setImageError] = useState<string | null>(null);
  const [imageHint, setImageHint] = useState<string | null>(null);
  const [isPreparingImages, setIsPreparingImages] = useState(false);

  // Conversation tools toggle is component state only and is never persisted.
  const [toolsEnabled, setToolsEnabled] = useState(true);
  const [toolPolicy, setToolPolicy] = useState<ToolPolicy | null>(null);
  const [toolPolicyStatus, setToolPolicyStatus] = useState<LoadStatus>('idle');
  const [toolPolicyError, setToolPolicyError] = useState<string | null>(null);
  const [toolApprovals, setToolApprovals] = useState<ToolApproval[]>([]);
  const [reconnectNotice, setReconnectNotice] = useState<{
    code: string;
    message: string;
  } | null>(null);
  const dismissReconnectNotice = useCallback(
    () => setReconnectNotice(null),
    [],
  );
  const [toolApprovalsStatus, setToolApprovalsStatus] = useState<LoadStatus>('idle');
  const [toolApprovalsError, setToolApprovalsError] = useState<string | null>(null);
  const [approvalBusyId, setApprovalBusyId] = useState<string | null>(null);
  const [approvalActionError, setApprovalActionError] = useState<string | null>(null);

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [focusComposerNonce, setFocusComposerNonce] = useState(0);
  const [activeView, setActiveView] = useState<DashboardView>('today');
  const timezone = browserTimezone();

  const [intelligence, setIntelligence] = useState<IntelligenceResponse | null>(null);
  const [intelligenceStatus, setIntelligenceStatus] = useState<LoadStatus>('idle');
  const [intelligenceError, setIntelligenceError] = useState<string | null>(null);
  const [intelligenceErrorCode, setIntelligenceErrorCode] = useState<string | null>(null);
  const [intelligenceActionError, setIntelligenceActionError] = useState<string | null>(null);
  const [customProvider, setCustomProvider] = useState<CustomProviderInfo | null>(null);
  const [customProviderStatus, setCustomProviderStatus] = useState<LoadStatus>('idle');
  const [customProviderError, setCustomProviderError] = useState<string | null>(null);
  const [isSavingCustomProvider, setIsSavingCustomProvider] = useState(false);
  const [isFetchingCustomModels, setIsFetchingCustomModels] = useState(false);
  const [selectedTaskCategory, setSelectedTaskCategory] =
    useState<TaskCategory>('everyday_conversation');
  const [pendingModelKey, setPendingModelKey] = useState<string | null>(null);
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

  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [taskTotal, setTaskTotal] = useState(0);
  const [taskStatus, setTaskStatus] = useState<LoadStatus>('idle');
  const [taskError, setTaskError] = useState<string | null>(null);
  const [taskFilters, setTaskFilters] = useState<TaskFilters>({
    query: '',
    status: '',
    priority: '',
  });
  const [taskActionError, setTaskActionError] = useState<string | null>(null);
  const [isSavingTask, setIsSavingTask] = useState(false);
  const [taskBusyId, setTaskBusyId] = useState<string | null>(null);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [reminderTotal, setReminderTotal] = useState(0);
  const [reminderStatus, setReminderStatus] = useState<LoadStatus>('idle');
  const [reminderError, setReminderError] = useState<string | null>(null);
  const [isSavingReminder, setIsSavingReminder] = useState(false);
  const [reminderBusyId, setReminderBusyId] = useState<string | null>(null);
  const [dailyBriefing, setDailyBriefing] = useState<Briefing | null>(null);
  const [weeklyBriefing, setWeeklyBriefing] = useState<Briefing | null>(null);
  const [briefingStatus, setBriefingStatus] = useState<LoadStatus>('idle');
  const [briefingError, setBriefingError] = useState<string | null>(null);

  const [researchStatusInfo, setResearchStatusInfo] =
    useState<ResearchStatusResponse | null>(null);
  const [researchStatus, setResearchStatus] = useState<LoadStatus>('idle');
  const [researchStatusError, setResearchStatusError] = useState<string | null>(null);
  const [researchActionError, setResearchActionError] = useState<string | null>(null);
  const [researchSources, setResearchSources] = useState<ResearchSource[]>([]);
  const [researchSourcesTotal, setResearchSourcesTotal] = useState(0);
  const [researchSourcesStatus, setResearchSourcesStatus] =
    useState<LoadStatus>('idle');
  const [researchSourcesError, setResearchSourcesError] = useState<string | null>(null);
  const [researchFilter, setResearchFilter] = useState<ResearchSourceStatus | ''>('');
  const [researchSearchResult, setResearchSearchResult] =
    useState<ResearchSearchResponse | null>(null);
  const [isSearchingResearch, setIsSearchingResearch] = useState(false);
  const [readingResearchUrl, setReadingResearchUrl] = useState<string | null>(null);
  const [selectedResearchSource, setSelectedResearchSource] =
    useState<ResearchSource | null>(null);
  const [researchDetailStatus, setResearchDetailStatus] = useState<LoadStatus>('idle');
  const [researchDetailError, setResearchDetailError] = useState<string | null>(null);
  const [selectedResearchSourceIds, setSelectedResearchSourceIds] = useState<string[]>([]);
  const [researchSynthesis, setResearchSynthesis] =
    useState<ResearchSynthesisResponse | null>(null);
  const [isSynthesizing, setIsSynthesizing] = useState(false);
  const [researchMode, setResearchMode] = useState<ResearchMode>('standard');
  const [researchAskResult, setResearchAskResult] =
    useState<ResearchAskResponse | null>(null);
  const [researchAskProgress, setResearchAskProgress] =
    useState<ResearchAskProgressEvent | null>(null);
  const [researchAskError, setResearchAskError] = useState<string | null>(null);
  const [isAskingResearch, setIsAskingResearch] = useState(false);
  const [researchRuns, setResearchRuns] = useState<ResearchRunSummary[]>([]);
  const [researchRunsTotal, setResearchRunsTotal] = useState(0);
  const [researchRunsStatus, setResearchRunsStatus] = useState<LoadStatus>('idle');
  const [researchRunsError, setResearchRunsError] = useState<string | null>(null);
  const [openedResearchRun, setOpenedResearchRun] =
    useState<ResearchRunDetail | null>(null);
  const [openingResearchRunId, setOpeningResearchRunId] = useState<string | null>(
    null,
  );
  const [searchUsage, setSearchUsage] = useState<SearchUsageResponse | null>(null);
  const [searchUsageStatus, setSearchUsageStatus] = useState<LoadStatus>('idle');
  const [searchUsageError, setSearchUsageError] = useState<string | null>(null);

  const [fileRoots, setFileRoots] = useState<FileRootsResponse | null>(null);
  const [fileRootsStatus, setFileRootsStatus] = useState<LoadStatus>('idle');
  const [fileRootsError, setFileRootsError] = useState<string | null>(null);
  const [selectedFileRootId, setSelectedFileRootId] = useState('');
  const [fileRelativePath, setFileRelativePath] = useState('');
  const [fileDirectory, setFileDirectory] = useState<FileListResponse | null>(null);
  const [fileDirectoryStatus, setFileDirectoryStatus] = useState<LoadStatus>('idle');
  const [fileDirectoryError, setFileDirectoryError] = useState<string | null>(null);
  const [fileActionError, setFileActionError] = useState<string | null>(null);
  const [isProcessingFile, setIsProcessingFile] = useState(false);
  const [documents, setDocuments] = useState<ProcessedDocument[]>([]);
  const [documentTotal, setDocumentTotal] = useState(0);
  const [documentsStatus, setDocumentsStatus] = useState<LoadStatus>('idle');
  const [documentsError, setDocumentsError] = useState<string | null>(null);
  const [documentsRootFilter, setDocumentsRootFilter] = useState('');
  const [selectedDocument, setSelectedDocument] =
    useState<ProcessedDocumentDetail | null>(null);
  const [documentDetailStatus, setDocumentDetailStatus] = useState<LoadStatus>('idle');
  const [documentDetailError, setDocumentDetailError] = useState<string | null>(null);
  const [documentSearchResult, setDocumentSearchResult] =
    useState<DocumentSearchResponse | null>(null);
  const [isSearchingDocuments, setIsSearchingDocuments] = useState(false);
  const [documentAnalysis, setDocumentAnalysis] =
    useState<DocumentAnalysisResponse | null>(null);
  const [isAnalyzingDocument, setIsAnalyzingDocument] = useState(false);
  const [documentSummary, setDocumentSummary] = useState<DocumentSummaryResponse | null>(
    null,
  );
  const [isSummarizingDocument, setIsSummarizingDocument] = useState(false);
  const [isDeletingDocumentId, setIsDeletingDocumentId] = useState<string | null>(null);
  const [uploads, setUploads] = useState<ProcessedDocument[]>([]);
  const [uploadTotal, setUploadTotal] = useState(0);
  const [uploadsStatus, setUploadsStatus] = useState<LoadStatus>('idle');
  const [uploadsError, setUploadsError] = useState<string | null>(null);
  const [uploadLibrary, setUploadLibrary] = useState<UploadLibraryUsage | null>(null);
  const [isUploadingDocuments, setIsUploadingDocuments] = useState(false);
  const [composerUploadError, setComposerUploadError] = useState<string | null>(null);
  const [uploadSearchResult, setUploadSearchResult] =
    useState<UploadChunkSearchResponse | null>(null);
  const [isSearchingUploads, setIsSearchingUploads] = useState(false);

  const [googleStatusInfo, setGoogleStatusInfo] =
    useState<GoogleStatusResponse | null>(null);
  const [googleLoadStatus, setGoogleLoadStatus] = useState<LoadStatus>('idle');
  const [googleError, setGoogleError] = useState<string | null>(null);
  const [googleActionError, setGoogleActionError] = useState<string | null>(null);
  const [googleNotice, setGoogleNotice] = useState<string | null>(null);
  const [googleAudit, setGoogleAudit] = useState<GoogleAuditAction[]>([]);
  const [googleAuditTotal, setGoogleAuditTotal] = useState(0);
  const [googleAuditStatus, setGoogleAuditStatus] = useState<LoadStatus>('idle');
  const [googleAuditError, setGoogleAuditError] = useState<string | null>(null);
  const [isStartingGoogleOAuth, setIsStartingGoogleOAuth] = useState(false);
  const [isDisconnectingGoogle, setIsDisconnectingGoogle] = useState(false);
  const [googleConsentBusyService, setGoogleConsentBusyService] =
    useState<GoogleServiceId | null>(null);
  const [googleCheckBusyService, setGoogleCheckBusyService] =
    useState<GoogleServiceId | null>(null);
  const [googleCheckResults, setGoogleCheckResults] = useState<
    Partial<Record<GoogleServiceId, GoogleCheckResult>>
  >({});

  const [notifications, setNotifications] = useState<AthenaNotification[]>([]);
  const [notificationTotal, setNotificationTotal] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notificationsStatus, setNotificationsStatus] =
    useState<LoadStatus>('idle');
  const [notificationsError, setNotificationsError] = useState<string | null>(null);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notificationBusyId, setNotificationBusyId] = useState<string | null>(null);
  const [isMarkingAllNotificationsRead, setIsMarkingAllNotificationsRead] =
    useState(false);
  const [notificationActionError, setNotificationActionError] = useState<
    string | null
  >(null);

  const [activityToast, setActivityToast] = useState<ActivityEntry | null>(null);
  const [isUndoingActivity, setIsUndoingActivity] = useState(false);
  const [activityActionError, setActivityActionError] = useState<string | null>(
    null,
  );

  const [permissions, setPermissions] = useState<PermissionSummary | null>(null);
  const [permissionsStatus, setPermissionsStatus] =
    useState<LoadStatus>('idle');
  const [permissionsError, setPermissionsError] = useState<string | null>(null);
  const [trustBusyTool, setTrustBusyTool] = useState<string | null>(null);
  const [trustActionError, setTrustActionError] = useState<string | null>(null);

  const [settingsPreferences, setSettingsPreferences] = useState<UserPreferences>({
    default_view: 'today',
    compact_mode: false,
  });
  const [settingsStatus, setSettingsStatus] = useState<LoadStatus>('idle');
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [preferencesBusy, setPreferencesBusy] = useState(false);
  const [preferencesError, setPreferencesError] = useState<string | null>(null);
  const [styleNotes, setStyleNotes] = useState<string[]>([]);
  const [styleNotesBusy, setStyleNotesBusy] = useState(false);
  const [styleNotesError, setStyleNotesError] = useState<string | null>(null);
  const [checklist, setChecklist] = useState<SetupChecklist | null>(null);
  const [checklistBusy, setChecklistBusy] = useState(false);
  const [checklistError, setChecklistError] = useState<string | null>(null);
  const [settingsFocusSection, setSettingsFocusSection] = useState<string | null>(
    null,
  );
  const [settingsFocusNonce, setSettingsFocusNonce] = useState(0);
  const [taskFocusNonce, setTaskFocusNonce] = useState(0);
  const [searchCache, setSearchCache] = useState<SearchCacheStats | null>(null);
  const [isClearingSearchCache, setIsClearingSearchCache] = useState(false);
  const [maintenanceError, setMaintenanceError] = useState<string | null>(null);
  const [maintenanceNotice, setMaintenanceNotice] = useState<string | null>(null);
  const [devices, setDevices] = useState<AuthDevice[]>([]);
  const [devicesStatus, setDevicesStatus] = useState<LoadStatus>('idle');
  const [devicesError, setDevicesError] = useState<string | null>(null);
  const [devicesActionError, setDevicesActionError] = useState<string | null>(null);
  const [deviceBusyId, setDeviceBusyId] = useState<string | null>(null);
  const [isRevokingOtherDevices, setIsRevokingOtherDevices] = useState(false);
  const [providerTestStates, setProviderTestStates] = useState<
    Record<string, ProviderTestState>
  >({});
  const [pushStatus, setPushStatus] =
    useState<PushNotificationStatusResponse | null>(null);
  const [pushLoadStatus, setPushLoadStatus] = useState<LoadStatus>('idle');
  const [pushError, setPushError] = useState<string | null>(null);
  const [pushActionError, setPushActionError] = useState<string | null>(null);
  const [pushNotice, setPushNotice] = useState<string | null>(null);
  const [pushBusy, setPushBusy] = useState<
    'enabling' | 'disabling' | 'testing' | 'removing' | null
  >(null);
  const [pushRemovingId, setPushRemovingId] = useState<string | null>(null);
  const [pushPermission, setPushPermission] = useState<PushPermissionState>(
    () => getPushPermissionState(),
  );
  const [pushBrowser] = useState<PushBrowserSupport>(() =>
    getPushBrowserSupport(),
  );

  const [systemStatusInfo, setSystemStatusInfo] =
    useState<SystemStatusResponse | null>(null);
  const [systemLoadStatus, setSystemLoadStatus] = useState<LoadStatus>('idle');
  const [systemError, setSystemError] = useState<string | null>(null);

  const [isLoggingIn, setIsLoggingIn] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [isLoggingOut, setIsLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);

  const [voiceState, setVoiceState] = useState<VoiceState>('idle');
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [voiceTranscript, setVoiceTranscript] = useState<string | null>(null);
  const [voiceLevel, setVoiceLevel] = useState(0);
  const [voiceTtsMode, setVoiceTtsMode] = useState<'browser' | 'server' | null>(null);
  const [voiceTimings, setVoiceTimings] = useState<VoiceTimings | null>(null);

  const operationRef = useRef(0);
  const streamAbortRef = useRef<AbortController | null>(null);
  const activeStreamRef = useRef<{ conversationId: string; assistantId: string } | null>(null);
  const outboxRef = useRef(new InMemoryOutbox());
  const connectivityRef = useRef(new ConnectivityMonitor());
  const uiStateRef = useRef<UiState>({
    last_conversation_id: null,
    scroll_offsets: {},
  });
  const uiStateLoadedRef = useRef(false);
  const draftSaveTimerRef = useRef<number | null>(null);
  const scrollSaveTimerRef = useRef<number | null>(null);
  const busyRef = useRef(false);
  const messagesRequestRef = useRef(0);
  const spacesRequestRef = useRef(0);
  const inboxRequestRef = useRef(0);
  const briefingItemsRequestRef = useRef(0);
  const captureRequestRef = useRef(0);
  const intelligenceRequestRef = useRef(0);
  const customProviderRequestRef = useRef(0);
  const toolPolicyRequestRef = useRef(0);
  const toolApprovalsRequestRef = useRef(0);
  const approvalBusyRef = useRef<string | null>(null);
  const dismissedApprovalsRef = useRef<Set<string>>(new Set());
  const memoryRequestRef = useRef(0);
  const memoryDetailRequestRef = useRef(0);
  const selectedMemoryIdRef = useRef<string | null>(null);
  const tasksRequestRef = useRef(0);
  const remindersRequestRef = useRef(0);
  const briefingsRequestRef = useRef(0);
  const researchStatusRequestRef = useRef(0);
  const researchSourcesRequestRef = useRef(0);
  const researchDetailRequestRef = useRef(0);
  const searchUsageRequestRef = useRef(0);
  const researchAskAbortRef = useRef<AbortController | null>(null);
  const researchRunsRequestRef = useRef(0);
  const researchRunDetailRequestRef = useRef(0);
  const filesRequestRef = useRef(0);
  const fileDirectoryRequestRef = useRef(0);
  const documentsRequestRef = useRef(0);
  const uploadsRequestRef = useRef(0);
  const documentDetailRequestRef = useRef(0);
  const googleRequestRef = useRef(0);
  const googleAuditRequestRef = useRef(0);
  const notificationsRequestRef = useRef(0);
  const activityRequestRef = useRef(0);
  const lastActivityIdRef = useRef<string | null>(null);
  const permissionsRequestRef = useRef(0);
  const settingsRequestRef = useRef(0);
  const devicesRequestRef = useRef(0);
  const pushRequestRef = useRef(0);
  const defaultViewAppliedRef = useRef(false);
  const navigatedRef = useRef(false);
  const uiStateSessionRef = useRef(0);
  const [uiStateResolved, setUiStateResolved] = useState(false);
  const systemRequestRef = useRef(0);
  const researchSelectionInitializedRef = useRef(false);
  const selectedResearchSourceIdRef = useRef<string | null>(null);
  const selectedDocumentIdRef = useRef<string | null>(null);
  const voiceStateRef = useRef<VoiceState>('idle');
  const voiceRecorderRef = useRef<VoiceRecorder | null>(null);
  const voicePlaybackRef = useRef<VoicePlayback | null>(null);
  const voiceAbortRef = useRef<AbortController | null>(null);
  const voiceOperationRef = useRef(0);
  const voiceSessionIdRef = useRef<string | null>(null);
  const voiceAwaitingPlaybackRef = useRef(false);
  const voiceAssistantMessageRef = useRef<string | null>(null);
  const voiceDiscardOptimisticRef = useRef<(() => void) | null>(null);
  const bargeInTimerRef = useRef<number | null>(null);
  const finishVoiceCaptureRef = useRef<(operation: number) => Promise<void>>(
    async () => undefined,
  );
  const finishVoiceIfReadyRef = useRef<(operation?: number) => void>(() => undefined);

  const updateVoiceState = useCallback((next: VoiceState) => {
    voiceStateRef.current = next;
    setVoiceState(next);
  }, []);

  const stopVoiceResources = useCallback(
    (cancelRemote = true, discardOptimistic = true) => {
      if (bargeInTimerRef.current !== null) {
        window.clearTimeout(bargeInTimerRef.current);
        bargeInTimerRef.current = null;
      }
      voiceOperationRef.current += 1;
      if (discardOptimistic) {
        voiceDiscardOptimisticRef.current?.();
      }
      voiceDiscardOptimisticRef.current = null;
      voiceAwaitingPlaybackRef.current = false;
      voiceAssistantMessageRef.current = null;
      voiceAbortRef.current?.abort();
      voiceAbortRef.current = null;
      const sessionId = voiceSessionIdRef.current;
      voiceSessionIdRef.current = null;
      if (cancelRemote && sessionId) {
        void api.cancelVoiceSession(sessionId).catch(() => {
          // The session may already have finished or the session ended.
        });
      }
      voicePlaybackRef.current?.stop();
      const recorder = voiceRecorderRef.current;
      voiceRecorderRef.current = null;
      if (recorder) {
        void recorder.cancel();
      }
    },
    [api],
  );

  const resetVoiceUi = useCallback(() => {
    if (bargeInTimerRef.current !== null) {
      window.clearTimeout(bargeInTimerRef.current);
      bargeInTimerRef.current = null;
    }
    voiceStateRef.current = 'idle';
    setVoiceState('idle');
    setVoiceError(null);
    setVoiceNotice(null);
    setVoiceTranscript(null);
    setVoiceLevel(0);
    setVoiceTtsMode(null);
    setVoiceTimings(null);
  }, []);

  const markVoiceReplyInterrupted = useCallback(() => {
    const assistantMessageId = voiceAssistantMessageRef.current;
    if (!assistantMessageId) {
      return;
    }
    voiceAssistantMessageRef.current = null;
    const cancelledAt = new Date().toISOString();
    setMessages((previous) =>
      previous.map((message) =>
        message.id === assistantMessageId && message.status === 'streaming'
          ? { ...message, status: 'cancelled', updated_at: cancelledAt }
          : message,
      ),
    );
  }, []);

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

  const voiceCheck = readiness?.checks.voice;
  const voiceCaptureSupport =
    api.mode === 'demo' ? { supported: true, reason: null } : getVoiceCaptureSupport();
  let voiceUnavailableReasonBase: string | null = null;
  if (api.mode === 'live') {
    if (connectionStatus === 'checking') {
      voiceUnavailableReasonBase = 'Checking backend connection…';
    } else if (connectionStatus === 'offline') {
      voiceUnavailableReasonBase = 'The backend is unreachable.';
    } else if (!canChat) {
      voiceUnavailableReasonBase = 'Voice input requires chat to be available.';
    } else if (!voiceCheck) {
      voiceUnavailableReasonBase = 'The backend did not report voice readiness.';
    } else if (!voiceCheck.enabled) {
      voiceUnavailableReasonBase = 'Voice interaction is disabled on the backend.';
    } else if (!voiceCheck.ready) {
      if (!voiceCheck.stt.configured) {
        voiceUnavailableReasonBase =
          'Speech-to-text is not configured on the backend. Add a speech provider key and restart the backend.';
      } else if (!voiceCheck.tts.configured) {
        voiceUnavailableReasonBase = 'Text-to-speech is not configured on the backend.';
      } else {
        voiceUnavailableReasonBase = 'Voice interaction is unavailable right now.';
      }
    } else if (!voiceCaptureSupport.supported) {
      voiceUnavailableReasonBase =
        voiceCaptureSupport.reason ?? 'Microphone capture is unavailable in this browser.';
    }
  }
  const canVoice = api.mode === 'demo' || voiceUnavailableReasonBase === null;
  const canUseVoice = canVoice && !isStreaming && !isStarting;
  const voiceUnavailableReason =
    canVoice && (isStreaming || isStarting)
      ? 'Wait for the current reply to finish before using voice.'
      : voiceUnavailableReasonBase;

  const resetWorkspace = useCallback(() => {
    stopVoiceResources(true);
    resetVoiceUi();
    operationRef.current += 1;
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    busyRef.current = false;
    messagesRequestRef.current += 1;
    intelligenceRequestRef.current += 1;
    customProviderRequestRef.current += 1;
    toolPolicyRequestRef.current += 1;
    toolApprovalsRequestRef.current += 1;
    approvalBusyRef.current = null;
    memoryRequestRef.current += 1;
    memoryDetailRequestRef.current += 1;
    selectedMemoryIdRef.current = null;
    activeConversationRef.current = null;
    activeStreamRef.current = null;
    setActiveConversationId(null);
    setComposerDraft('');
    outboxRef.current.clear();
    setOutboxEntries([]);
    uiStateLoadedRef.current = false;
    uiStateRef.current = { last_conversation_id: null, scroll_offsets: {} };
    setMessages([]);
    setMessagesStatus('idle');
    setMessagesError(null);
    setIsStreaming(false);
    setIsStarting(false);
    setChatError(null);
    setToolsEnabled(true);
    setToolPolicy(null);
    setToolPolicyStatus('idle');
    setToolPolicyError(null);
    setToolApprovals([]);
    setToolApprovalsStatus('idle');
    setToolApprovalsError(null);
    setApprovalBusyId(null);
    setApprovalActionError(null);
    setConversations([]);
    setConversationsStatus('idle');
    setConversationsError(null);
    setSidebarOpen(false);
    setLogoutError(null);
    setFocusComposerNonce(0);
    setActiveView('today');
    setIntelligence(null);
    setIntelligenceStatus('idle');
    setIntelligenceError(null);
    setIntelligenceErrorCode(null);
    setIntelligenceActionError(null);
    setCustomProvider(null);
    setCustomProviderStatus('idle');
    setCustomProviderError(null);
    setIsSavingCustomProvider(false);
    setIsFetchingCustomModels(false);
    setSelectedTaskCategory('everyday_conversation');
    setPendingModelKey(null);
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
    tasksRequestRef.current += 1;
    remindersRequestRef.current += 1;
    briefingsRequestRef.current += 1;
    researchStatusRequestRef.current += 1;
    researchSourcesRequestRef.current += 1;
    researchDetailRequestRef.current += 1;
    searchUsageRequestRef.current += 1;
    researchAskAbortRef.current?.abort();
    researchAskAbortRef.current = null;
    researchRunsRequestRef.current += 1;
    researchRunDetailRequestRef.current += 1;
    filesRequestRef.current += 1;
    fileDirectoryRequestRef.current += 1;
    documentsRequestRef.current += 1;
    uploadsRequestRef.current += 1;
    documentDetailRequestRef.current += 1;
    googleRequestRef.current += 1;
    googleAuditRequestRef.current += 1;
    notificationsRequestRef.current += 1;
    systemRequestRef.current += 1;
    researchSelectionInitializedRef.current = false;
    selectedResearchSourceIdRef.current = null;
    selectedDocumentIdRef.current = null;
    setTasks([]);
    setTaskTotal(0);
    setTaskStatus('idle');
    setTaskError(null);
    setTaskFilters({ query: '', status: '', priority: '' });
    setTaskActionError(null);
    setIsSavingTask(false);
    setTaskBusyId(null);
    setReminders([]);
    setReminderTotal(0);
    setReminderStatus('idle');
    setReminderError(null);
    setIsSavingReminder(false);
    setReminderBusyId(null);
    setDailyBriefing(null);
    setWeeklyBriefing(null);
    setBriefingStatus('idle');
    setBriefingError(null);
    setResearchStatusInfo(null);
    setResearchStatus('idle');
    setResearchStatusError(null);
    setResearchActionError(null);
    setResearchSources([]);
    setResearchSourcesTotal(0);
    setResearchSourcesStatus('idle');
    setResearchSourcesError(null);
    setResearchFilter('');
    setResearchSearchResult(null);
    setIsSearchingResearch(false);
    setReadingResearchUrl(null);
    setSelectedResearchSource(null);
    setResearchDetailStatus('idle');
    setResearchDetailError(null);
    setSelectedResearchSourceIds([]);
    setResearchSynthesis(null);
    setIsSynthesizing(false);
    setResearchMode('standard');
    setResearchAskResult(null);
    setResearchAskProgress(null);
    setResearchAskError(null);
    setIsAskingResearch(false);
    setResearchRuns([]);
    setResearchRunsTotal(0);
    setResearchRunsStatus('idle');
    setResearchRunsError(null);
    setOpenedResearchRun(null);
    setOpeningResearchRunId(null);
    setSearchUsage(null);
    setSearchUsageStatus('idle');
    setSearchUsageError(null);
    setFileRoots(null);
    setFileRootsStatus('idle');
    setFileRootsError(null);
    setSelectedFileRootId('');
    setFileRelativePath('');
    setFileDirectory(null);
    setFileDirectoryStatus('idle');
    setFileDirectoryError(null);
    setFileActionError(null);
    setIsProcessingFile(false);
    setDocuments([]);
    setDocumentTotal(0);
    setDocumentsStatus('idle');
    setDocumentsError(null);
    setDocumentsRootFilter('');
    setSelectedDocument(null);
    setDocumentDetailStatus('idle');
    setDocumentDetailError(null);
    setDocumentSearchResult(null);
    setIsSearchingDocuments(false);
    setDocumentAnalysis(null);
    setIsAnalyzingDocument(false);
    setDocumentSummary(null);
    setIsSummarizingDocument(false);
    setIsDeletingDocumentId(null);
    setUploads([]);
    setUploadTotal(0);
    setUploadsStatus('idle');
    setUploadsError(null);
    setUploadLibrary(null);
    setIsUploadingDocuments(false);
    setComposerUploadError(null);
    setUploadSearchResult(null);
    setIsSearchingUploads(false);
    setGoogleStatusInfo(null);
    setGoogleLoadStatus('idle');
    setGoogleError(null);
    setGoogleActionError(null);
    setGoogleNotice(null);
    setGoogleAudit([]);
    setGoogleAuditTotal(0);
    setGoogleAuditStatus('idle');
    setGoogleAuditError(null);
    setIsStartingGoogleOAuth(false);
    setIsDisconnectingGoogle(false);
    setGoogleConsentBusyService(null);
    setGoogleCheckBusyService(null);
    setGoogleCheckResults({});
    setNotifications([]);
    setNotificationTotal(0);
    setUnreadCount(0);
    setNotificationsStatus('idle');
    setNotificationsError(null);
    setNotificationsOpen(false);
    setNotificationBusyId(null);
    setIsMarkingAllNotificationsRead(false);
    setNotificationActionError(null);
    setActivityToast(null);
    setIsUndoingActivity(false);
    setActivityActionError(null);
    activityRequestRef.current += 1;
    lastActivityIdRef.current = null;
    setPermissions(null);
    setPermissionsStatus('idle');
    setPermissionsError(null);
    setTrustBusyTool(null);
    setTrustActionError(null);
    permissionsRequestRef.current += 1;
    setSettingsPreferences({ default_view: 'today', compact_mode: false });
    setSettingsStatus('idle');
    setSettingsError(null);
    setPreferencesBusy(false);
    setPreferencesError(null);
    setStyleNotes([]);
    setStyleNotesBusy(false);
    setStyleNotesError(null);
    setChecklist(null);
    setChecklistBusy(false);
    setChecklistError(null);
    setSearchCache(null);
    setIsClearingSearchCache(false);
    setMaintenanceError(null);
    setMaintenanceNotice(null);
    setDevices([]);
    setDevicesStatus('idle');
    setDevicesError(null);
    setDevicesActionError(null);
    setDeviceBusyId(null);
    setIsRevokingOtherDevices(false);
    setProviderTestStates({});
    setPushStatus(null);
    setPushLoadStatus('idle');
    setPushError(null);
    setPushActionError(null);
    setPushNotice(null);
    setPushBusy(null);
    setPushRemovingId(null);
    setPushPermission(getPushPermissionState());
    settingsRequestRef.current += 1;
    devicesRequestRef.current += 1;
    pushRequestRef.current += 1;
    defaultViewAppliedRef.current = false;
    navigatedRef.current = false;
    uiStateSessionRef.current += 1;
    setUiStateResolved(false);
    setSystemStatusInfo(null);
    setSystemLoadStatus('idle');
    setSystemError(null);
    setSpaces([]);
    setSpacesStatus('idle');
    setSpacesError(null);
    setActiveSpaceId(null);
    activeSpaceRef.current = null;
    setWorkspaceActionError(null);
    setIsSavingSpace(false);
    setSpaceBusyId(null);
    setCaptureStatus(null);
    setCaptureLoadStatus('idle');
    setCaptureError(null);
    setCaptureNotice(null);
    setIsUpdatingCapture(false);
    setIsPollingCapture(false);
    setInboxItems([]);
    setInboxStatus('idle');
    setInboxError(null);
    setInboxBusyId(null);
    setBriefingItems([]);
    setBriefingItemsStatus('idle');
    setBriefingItemsError(null);
    setIsRefreshingBriefingItems(false);
    setBriefingItemsBusyId(null);
    setPendingImages([]);
    setImageError(null);
    setImageHint(null);
    setIsPreparingImages(false);
  }, [resetVoiceUi, stopVoiceResources]);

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

  const loadSettingsOverview = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      if (!api.getSettingsOverview) {
        return;
      }
      const { silent = false, signal } = options;
      const requestId = ++settingsRequestRef.current;
      if (!silent) {
        setSettingsStatus('loading');
        setSettingsError(null);
      }
      try {
        const payload = await api.getSettingsOverview({ signal });
        if (requestId !== settingsRequestRef.current || signal?.aborted) {
          return;
        }
        setSettingsPreferences(payload.preferences);
        setStyleNotes(payload.style_notes);
        setChecklist(payload.checklist);
        setSearchCache(payload.search_cache);
        setSettingsStatus('ready');
        setSettingsError(null);
      } catch (error) {
        if (
          requestId !== settingsRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!silent) {
          setSettingsError(errorMessage(error));
          setSettingsStatus('error');
        }
      }
    },
    [api, handleAccessError],
  );

  const loadGoogleStatus = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++googleRequestRef.current;
      if (!silent) {
        setGoogleLoadStatus('loading');
        setGoogleError(null);
      }
      try {
        const payload = await api.getGoogleStatus({ signal });
        if (requestId !== googleRequestRef.current || signal?.aborted) {
          return;
        }
        setGoogleStatusInfo(payload);
        setGoogleLoadStatus('ready');
        setGoogleError(null);
      } catch (error) {
        if (
          requestId !== googleRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setGoogleError(errorMessage(error));
        setGoogleLoadStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadGoogleAudit = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++googleAuditRequestRef.current;
      if (!silent) {
        setGoogleAuditStatus('loading');
        setGoogleAuditError(null);
      }
      try {
        const payload = await api.getGoogleAudit({ limit: 20, signal });
        if (requestId !== googleAuditRequestRef.current || signal?.aborted) {
          return;
        }
        setGoogleAudit(payload.actions);
        setGoogleAuditTotal(payload.total);
        setGoogleAuditStatus('ready');
        setGoogleAuditError(null);
      } catch (error) {
        if (
          requestId !== googleAuditRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setGoogleAuditError(errorMessage(error));
        setGoogleAuditStatus('error');
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'google') {
      return;
    }
    const controller = new AbortController();
    void loadGoogleStatus({ signal: controller.signal });
    void loadGoogleAudit({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, activeView, loadGoogleStatus, loadGoogleAudit]);

  const refreshGoogle = useCallback(() => {
    setGoogleActionError(null);
    setGoogleNotice(null);
    void loadGoogleStatus();
    void loadGoogleAudit();
  }, [loadGoogleAudit, loadGoogleStatus]);

  const clearGoogleActionError = useCallback(
    () => setGoogleActionError(null),
    [],
  );

  const dismissGoogleNotice = useCallback(() => setGoogleNotice(null), []);

  const connectGoogle = useCallback(async (): Promise<boolean> => {
    setIsStartingGoogleOAuth(true);
    setGoogleActionError(null);
    setGoogleNotice(null);
    try {
      const result = await api.startGoogleOAuth();
      if (api.mode === 'demo') {
        const message =
          'Demo mode: a synthetic Google authorization URL was generated; no network request or redirect was made.';
        setGoogleNotice(message);
        setAnnouncement(message);
        await loadGoogleStatus({ silent: true });
        await loadGoogleAudit({ silent: true });
        await loadSettingsOverview({ silent: true });
        return true;
      }
      let target: URL;
      try {
        target = new URL(result.authorization_url);
      } catch {
        setGoogleActionError(
          'The backend returned an invalid Google authorization URL.',
        );
        return false;
      }
      if (target.protocol !== 'https:') {
        setGoogleActionError(
          'The Google authorization URL must use HTTPS. Connection was not started.',
        );
        return false;
      }
      setAnnouncement('Redirecting to Google to authorize ATHENA.');
      window.location.assign(target.toString());
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setGoogleActionError(errorMessage(error));
      return false;
    } finally {
      setIsStartingGoogleOAuth(false);
    }
  }, [
    api,
    handleAccessError,
    loadGoogleAudit,
    loadGoogleStatus,
    loadSettingsOverview,
  ]);

  const disconnectGoogle = useCallback(async (): Promise<boolean> => {
    setIsDisconnectingGoogle(true);
    setGoogleActionError(null);
    setGoogleNotice(null);
    try {
      const result = await api.disconnectGoogle();
      setGoogleNotice(result.message);
      setAnnouncement(result.message);
      setGoogleCheckResults({});
      await loadGoogleStatus({ silent: true });
      await loadGoogleAudit({ silent: true });
      await loadSettingsOverview({ silent: true });
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setGoogleActionError(errorMessage(error));
      return false;
    } finally {
      setIsDisconnectingGoogle(false);
    }
  }, [
    api,
    handleAccessError,
    loadGoogleAudit,
    loadGoogleStatus,
    loadSettingsOverview,
  ]);

  const updateGoogleConsent = useCallback(
    async (service: GoogleServiceId, granted: boolean): Promise<boolean> => {
      setGoogleConsentBusyService(service);
      setGoogleActionError(null);
      setGoogleNotice(null);
      try {
        const result = await api.updateGoogleConsent(service, granted);
        const message = result.consent_granted
          ? `Data-sharing consent granted for ${result.service}.`
          : `Data-sharing consent withdrawn for ${result.service}.`;
        setGoogleNotice(message);
        setAnnouncement(message);
        await loadGoogleStatus({ silent: true });
        await loadGoogleAudit({ silent: true });
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setGoogleActionError(errorMessage(error));
        return false;
      } finally {
        setGoogleConsentBusyService(null);
      }
    },
    [api, handleAccessError, loadGoogleAudit, loadGoogleStatus],
  );

  const checkGoogleService = useCallback(
    async (service: GoogleServiceId): Promise<GoogleCheckResult | null> => {
      setGoogleCheckBusyService(service);
      setGoogleActionError(null);
      setGoogleNotice(null);
      try {
        const result = await api.checkGoogleService(service);
        setGoogleCheckResults((previous) => ({
          ...previous,
          [service]: result,
        }));
        setGoogleNotice(result.message);
        setAnnouncement(
          result.ok
            ? `Google service check succeeded for ${result.service}.`
            : `Google service check failed for ${result.service}: ${result.message}`,
        );
        await loadGoogleAudit({ silent: true });
        return result;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setGoogleActionError(errorMessage(error));
        return null;
      } finally {
        setGoogleCheckBusyService(null);
      }
    },
    [api, handleAccessError, loadGoogleAudit],
  );

  const loadSystemStatus = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++systemRequestRef.current;
      if (!silent) {
        setSystemLoadStatus('loading');
        setSystemError(null);
      }
      try {
        const payload = await api.getSystemStatus({ signal });
        if (requestId !== systemRequestRef.current || signal?.aborted) {
          return;
        }
        setSystemStatusInfo(payload);
        setSystemLoadStatus('ready');
        setSystemError(null);
      } catch (error) {
        if (
          requestId !== systemRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setSystemError(errorMessage(error));
        setSystemLoadStatus('error');
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'system') {
      return;
    }
    const controller = new AbortController();
    void loadSystemStatus({ signal: controller.signal });
    const timer = window.setInterval(() => {
      void loadSystemStatus({ silent: true });
    }, 10_000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [authStatus, activeView, loadSystemStatus]);

  const refreshSystem = useCallback(() => {
    void loadSystemStatus();
  }, [loadSystemStatus]);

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
        connectivityRef.current.recordSuccess();
        setLastSeenAt(Date.now());
      } catch (error) {
        if (signal?.aborted || isAbortError(error)) {
          return;
        }
        setReadiness(null);
        setConnectionStatus('offline');
        setStatusError(errorMessage(error));
        connectivityRef.current.recordFailure();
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
        connectivityRef.current.recordSuccess();
        setLastSeenAt(Date.now());
      } catch (error) {
        if (controller.signal.aborted || isAbortError(error)) {
          return;
        }
        setReadiness(null);
        setConnectionStatus('offline');
        setStatusError(errorMessage(error));
        connectivityRef.current.recordFailure();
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
    let timerId = 0;
    const scheduleNext = () => {
      const delay =
        connectivityRef.current.failures > 0
          ? connectivityRef.current.delayMs()
          : 30_000;
      timerId = window.setTimeout(() => {
        if (document.visibilityState === 'visible') {
          void refreshStatus({ silent: true }).finally(scheduleNext);
        } else {
          scheduleNext();
        }
      }, delay);
    };
    scheduleNext();

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      controller.abort();
      window.clearTimeout(timerId);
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

  const loadSpaces = useCallback(
    async (signal?: AbortSignal): Promise<void> => {
      if (!api.listSpaces) {
        return;
      }
      const requestId = ++spacesRequestRef.current;
      setSpacesStatus('loading');
      setSpacesError(null);
      try {
        const items = await api.listSpaces({ signal });
        if (requestId !== spacesRequestRef.current || signal?.aborted) {
          return;
        }
        setSpaces(items);
        setSpacesStatus('ready');
        setActiveSpaceId((current) => {
          const valid =
            current && items.some((space) => space.id === current) ? current : null;
          activeSpaceRef.current = valid;
          return valid;
        });
      } catch (error) {
        if (signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setSpacesError(errorMessage(error));
        setSpacesStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadCaptureStatus = useCallback(
    async (signal?: AbortSignal): Promise<void> => {
      if (!api.getCaptureStatus) {
        return;
      }
      const requestId = ++captureRequestRef.current;
      setCaptureLoadStatus('loading');
      setCaptureError(null);
      try {
        const status = await api.getCaptureStatus({ signal });
        if (requestId !== captureRequestRef.current || signal?.aborted) {
          return;
        }
        setCaptureStatus(status);
        setCaptureLoadStatus('ready');
      } catch (error) {
        if (signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setCaptureError(errorMessage(error));
        setCaptureLoadStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadInbox = useCallback(
    async (signal?: AbortSignal): Promise<void> => {
      if (!api.listInbox) {
        return;
      }
      const requestId = ++inboxRequestRef.current;
      setInboxStatus('loading');
      setInboxError(null);
      try {
        const response = await api.listInbox({ signal });
        if (requestId !== inboxRequestRef.current || signal?.aborted) {
          return;
        }
        setInboxItems(response.items);
        setInboxStatus('ready');
      } catch (error) {
        if (signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setInboxError(errorMessage(error));
        setInboxStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadBriefingItems = useCallback(
    async (signal?: AbortSignal): Promise<void> => {
      if (!api.listBriefingItems) {
        return;
      }
      const requestId = ++briefingItemsRequestRef.current;
      setBriefingItemsStatus('loading');
      setBriefingItemsError(null);
      try {
        const response = await api.listBriefingItems({ signal });
        if (requestId !== briefingItemsRequestRef.current || signal?.aborted) {
          return;
        }
        setBriefingItems(response.briefings);
        setBriefingItemsStatus('ready');
      } catch (error) {
        if (signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setBriefingItemsError(errorMessage(error));
        setBriefingItemsStatus('error');
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return;
    }
    const controller = new AbortController();
    void loadSpaces(controller.signal);
    void loadCaptureStatus(controller.signal);
    void loadInbox(controller.signal);
    void loadBriefingItems(controller.signal);
    return () => controller.abort();
  }, [authStatus, loadSpaces, loadCaptureStatus, loadInbox, loadBriefingItems]);

  const loadNotifications = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      if (!api.listNotifications) {
        return;
      }
      const { silent = false, signal } = options;
      const requestId = ++notificationsRequestRef.current;
      if (!silent) {
        setNotificationsStatus('loading');
        setNotificationsError(null);
      }
      try {
        const payload = await api.listNotifications({ limit: 50, signal });
        if (requestId !== notificationsRequestRef.current || signal?.aborted) {
          return;
        }
        setNotifications(payload.notifications);
        setNotificationTotal(payload.total);
        setUnreadCount(payload.unread_count);
        setNotificationsStatus('ready');
        setNotificationsError(null);
      } catch (error) {
        if (
          requestId !== notificationsRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setNotificationsError(errorMessage(error));
        if (!silent) {
          setNotificationsStatus('error');
        }
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || !api.listNotifications) {
      return;
    }
    const controller = new AbortController();
    void loadNotifications({ signal: controller.signal });
    return () => controller.abort();
  }, [api, authStatus, loadNotifications]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || !api.listNotifications) {
      return;
    }
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadNotifications({ silent: true });
      }
    }, 60_000);
    return () => window.clearInterval(timer);
  }, [api, authStatus, loadNotifications]);

  const presentActivity = useCallback(
    (entry: ActivityEntry | null | undefined): void => {
      if (!entry || !entry.undoable || entry.undo_state !== 'available') {
        return;
      }
      if (lastActivityIdRef.current === entry.id) {
        return;
      }
      lastActivityIdRef.current = entry.id;
      setActivityActionError(null);
      setActivityToast(entry);
    },
    [],
  );

  const syncActivity = useCallback(
    async (options: { prime?: boolean } = {}): Promise<void> => {
      if (!api.listActivity) {
        return;
      }
      const requestId = ++activityRequestRef.current;
      try {
        const payload = await api.listActivity({ limit: 1 });
        if (requestId !== activityRequestRef.current) {
          return;
        }
        const latest = payload.activity[0] ?? null;
        if (options.prime) {
          lastActivityIdRef.current = latest?.id ?? null;
          return;
        }
        if (!latest) {
          return;
        }
        presentActivity(latest);
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        handleAccessError(error);
      }
    },
    [api, handleAccessError, presentActivity],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || !api.listActivity) {
      return;
    }
    void syncActivity({ prime: true });
  }, [api, authStatus, syncActivity]);

  useEffect(() => {
    if (!activityToast) {
      return;
    }
    const expiresMs = activityToast.expires_at
      ? Date.parse(activityToast.expires_at)
      : Number.NaN;
    const delay = Number.isFinite(expiresMs)
      ? Math.max(0, Math.min(expiresMs - Date.now(), 10_000))
      : 10_000;
    const timer = window.setTimeout(() => {
      setActivityToast((current) =>
        current?.id === activityToast.id ? null : current,
      );
    }, Math.max(0, delay));
    return () => window.clearTimeout(timer);
  }, [activityToast]);

  const dismissActivityToast = useCallback(() => {
    setActivityToast(null);
    setActivityActionError(null);
  }, []);

  const loadPermissions = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      if (!api.getPermissions) {
        return;
      }
      const { silent = false, signal } = options;
      const requestId = ++permissionsRequestRef.current;
      if (!silent) {
        setPermissionsStatus('loading');
        setPermissionsError(null);
      }
      try {
        const payload = await api.getPermissions({ signal });
        if (requestId !== permissionsRequestRef.current || signal?.aborted) {
          return;
        }
        setPermissions(payload);
        setPermissionsStatus('ready');
        setPermissionsError(null);
      } catch (error) {
        if (
          requestId !== permissionsRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!silent) {
          setPermissionsError(errorMessage(error));
          setPermissionsStatus('error');
        }
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || !api.getPermissions) {
      return;
    }
    const controller = new AbortController();
    void loadPermissions({ signal: controller.signal });
    return () => controller.abort();
  }, [api, authStatus, loadPermissions]);

  const refreshPermissions = useCallback(() => {
    setPermissionsError(null);
    setTrustActionError(null);
    void loadPermissions();
  }, [loadPermissions]);

  const grantTrust = useCallback(
    async (toolName: string): Promise<void> => {
      if (!api.addTrustRule) {
        return;
      }
      setTrustBusyTool(toolName);
      setTrustActionError(null);
      try {
        const response = await api.addTrustRule(toolName);
        setToolPolicy((previous) =>
          previous
            ? {
                ...previous,
                trusted_tools: response.trusted_tools,
                trust_offers: response.trust_offers,
              }
            : previous,
        );
        setAnnouncement(`Trusted ${toolName} for automatic approval.`);
        await loadPermissions({ silent: true });
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setTrustActionError(errorMessage(error));
      } finally {
        setTrustBusyTool((current) => (current === toolName ? null : current));
      }
    },
    [api, handleAccessError, loadPermissions],
  );

  const revokeTrust = useCallback(
    async (toolName: string): Promise<void> => {
      if (!api.removeTrustRule) {
        return;
      }
      setTrustBusyTool(toolName);
      setTrustActionError(null);
      try {
        const response = await api.removeTrustRule(toolName);
        setToolPolicy((previous) =>
          previous
            ? {
                ...previous,
                trusted_tools: response.trusted_tools,
                trust_offers: response.trust_offers,
              }
            : previous,
        );
        setAnnouncement(`Removed trust for ${toolName}.`);
        await loadPermissions({ silent: true });
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setTrustActionError(errorMessage(error));
      } finally {
        setTrustBusyTool((current) => (current === toolName ? null : current));
      }
    },
    [api, handleAccessError, loadPermissions],
  );

  const loadDevices = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      if (!api.listDevices) {
        return;
      }
      const { silent = false, signal } = options;
      const requestId = ++devicesRequestRef.current;
      if (!silent) {
        setDevicesStatus('loading');
        setDevicesError(null);
      }
      try {
        const payload = await api.listDevices({ signal });
        if (requestId !== devicesRequestRef.current || signal?.aborted) {
          return;
        }
        setDevices(payload.devices);
        setDevicesStatus('ready');
        setDevicesError(null);
      } catch (error) {
        if (
          requestId !== devicesRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!silent) {
          setDevicesError(errorMessage(error));
          setDevicesStatus('error');
        }
      }
    },
    [api, handleAccessError],
  );

  const loadPushStatus = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      if (!api.getPushNotificationStatus) {
        return;
      }
      const { silent = false, signal } = options;
      const requestId = ++pushRequestRef.current;
      if (!silent) {
        setPushLoadStatus('loading');
        setPushError(null);
      }
      try {
        const payload = await api.getPushNotificationStatus({ signal });
        if (requestId !== pushRequestRef.current || signal?.aborted) {
          return;
        }
        setPushStatus(payload);
        setPushLoadStatus('ready');
        setPushError(null);
        setPushPermission(getPushPermissionState());
      } catch (error) {
        if (
          requestId !== pushRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!silent) {
          setPushError(errorMessage(error));
          setPushLoadStatus('error');
        }
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || !api.getSettingsOverview) {
      return;
    }
    const controller = new AbortController();
    void loadSettingsOverview({ signal: controller.signal });
    return () => controller.abort();
  }, [api, authStatus, loadSettingsOverview]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || !api.getSettingsOverview) {
      return;
    }
    const handleFocus = () => {
      void loadSettingsOverview({ silent: true });
    };
    window.addEventListener('focus', handleFocus);
    return () => window.removeEventListener('focus', handleFocus);
  }, [api, authStatus, loadSettingsOverview]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'settings') {
      return;
    }
    const controller = new AbortController();
    void loadSettingsOverview({ silent: true, signal: controller.signal });
    void loadDevices({ signal: controller.signal });
    void loadPushStatus({ silent: true, signal: controller.signal });
    return () => controller.abort();
  }, [
    api,
    activeView,
    authStatus,
    loadDevices,
    loadPushStatus,
    loadSettingsOverview,
  ]);

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return;
    }
    const handleFocus = () => {
      setPushPermission(getPushPermissionState());
      if (activeView === 'settings') {
        void loadPushStatus({ silent: true });
      }
    };
    window.addEventListener('focus', handleFocus);
    return () => window.removeEventListener('focus', handleFocus);
  }, [activeView, authStatus, loadPushStatus]);

  const refreshSettings = useCallback(() => {
    setSettingsError(null);
    setPreferencesError(null);
    setStyleNotesError(null);
    setChecklistError(null);
    setMaintenanceError(null);
    setMaintenanceNotice(null);
    void loadSettingsOverview();
    void loadDevices();
    void loadPushStatus();
  }, [loadDevices, loadPushStatus, loadSettingsOverview]);

  const clearPushActionError = useCallback(() => {
    setPushActionError(null);
  }, []);

  const clearPushNotice = useCallback(() => {
    setPushNotice(null);
  }, []);

  const enablePushNotifications = useCallback(async (): Promise<boolean> => {
    if (!api.getPushNotificationStatus || !api.registerPushSubscription) {
      return false;
    }
    setPushBusy('enabling');
    setPushActionError(null);
    setPushNotice(null);
    try {
      const support = getPushBrowserSupport();
      if (!support.supported) {
        setPushActionError(
          support.reason ?? 'Phone notifications are unavailable in this browser.',
        );
        return false;
      }
      const permission = await requestPushPermission();
      setPushPermission(permission);
      if (permission === 'denied') {
        setPushActionError(
          'Notifications are blocked for ATHENA in your browser or system settings. Allow them, then try again.',
        );
        return false;
      }
      if (permission !== 'granted') {
        setPushActionError(
          'Notification permission was not granted. Try again and allow notifications.',
        );
        return false;
      }
      const status =
        pushStatus ?? (await api.getPushNotificationStatus());
      setPushStatus(status);
      if (!status.configured || !status.public_key) {
        setPushActionError(
          'Phone notifications are not configured on the server yet.',
        );
        return false;
      }
      const subscription = await subscribeBrowserToPush(status.public_key);
      await api.registerPushSubscription({
        ...subscription,
        label: defaultPushSubscriptionLabel(),
      });
      await loadPushStatus({ silent: true });
      setPushNotice('Phone notifications enabled on this device.');
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setPushActionError(errorMessage(error));
      return false;
    } finally {
      setPushBusy(null);
    }
  }, [api, handleAccessError, loadPushStatus, pushStatus]);

  const disablePushNotifications = useCallback(async (): Promise<boolean> => {
    if (!api.getPushNotificationStatus || !api.removePushSubscription) {
      return false;
    }
    setPushBusy('disabling');
    setPushActionError(null);
    setPushNotice(null);
    try {
      const status = await api.getPushNotificationStatus();
      for (const subscription of status.subscriptions) {
        try {
          await api.removePushSubscription(subscription.id);
        } catch (error) {
          if (error instanceof ApiError && error.status === 404) {
            continue;
          }
          throw error;
        }
      }
      await unsubscribeBrowserFromPush();
      await loadPushStatus({ silent: true });
      setPushNotice('Phone notifications disabled on this device.');
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setPushActionError(errorMessage(error));
      return false;
    } finally {
      setPushBusy(null);
    }
  }, [api, handleAccessError, loadPushStatus]);

  const removePushSubscription = useCallback(
    async (subscriptionId: string): Promise<boolean> => {
      if (!api.removePushSubscription) {
        return false;
      }
      setPushBusy('removing');
      setPushRemovingId(subscriptionId);
      setPushActionError(null);
      setPushNotice(null);
      try {
        const remainingBefore = pushStatus?.subscriptions.length ?? 1;
        await api.removePushSubscription(subscriptionId);
        if (remainingBefore <= 1) {
          await unsubscribeBrowserFromPush();
        }
        await loadPushStatus({ silent: true });
        setPushNotice('Push subscription removed.');
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setPushActionError(errorMessage(error));
        return false;
      } finally {
        setPushBusy(null);
        setPushRemovingId(null);
      }
    },
    [api, handleAccessError, loadPushStatus, pushStatus],
  );

  const sendPushTest = useCallback(async (): Promise<boolean> => {
    if (!api.sendPushTestNotification) {
      return false;
    }
    setPushBusy('testing');
    setPushActionError(null);
    setPushNotice(null);
    try {
      const result = await api.sendPushTestNotification();
      if (result.delivered === 0) {
        setPushActionError('The test notification could not be delivered.');
        return false;
      }
      const parts = [
        `Test notification sent to ${result.delivered} subscription${
          result.delivered === 1 ? '' : 's'
        }.`,
      ];
      if (result.failed > 0) {
        parts.push(`${result.failed} failed.`);
      }
      if (result.removed > 0) {
        parts.push(`${result.removed} expired removed.`);
      }
      setPushNotice(parts.join(' '));
      await loadPushStatus({ silent: true });
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setPushActionError(errorMessage(error));
      return false;
    } finally {
      setPushBusy(null);
    }
  }, [api, handleAccessError, loadPushStatus]);

  const savePreferences = useCallback(
    async (preferences: UserPreferences): Promise<boolean> => {
      if (!api.updatePreferences) {
        return false;
      }
      setPreferencesBusy(true);
      setPreferencesError(null);
      try {
        const response = await api.updatePreferences(preferences);
        setSettingsPreferences(response.preferences);
        setAnnouncement('Preferences saved.');
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setPreferencesError(errorMessage(error));
        return false;
      } finally {
        setPreferencesBusy(false);
      }
    },
    [api, handleAccessError],
  );

  const saveStyleNotes = useCallback(
    async (notes: string[]): Promise<boolean> => {
      if (!api.saveStyleNotes) {
        return false;
      }
      setStyleNotesBusy(true);
      setStyleNotesError(null);
      try {
        const response = await api.saveStyleNotes(notes);
        setStyleNotes(response.notes);
        setAnnouncement('Answer style notes saved.');
        await loadSettingsOverview({ silent: true });
        await syncActivity();
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setStyleNotesError(errorMessage(error));
        return false;
      } finally {
        setStyleNotesBusy(false);
      }
    },
    [api, handleAccessError, loadSettingsOverview, syncActivity],
  );

  const dismissChecklist = useCallback(async (): Promise<boolean> => {
    if (!api.dismissChecklist) {
      return false;
    }
    const previousDismissed = checklist?.dismissed ?? false;
    setChecklist((previous) =>
      previous ? { ...previous, dismissed: true } : previous,
    );
    setChecklistBusy(true);
    setChecklistError(null);
    try {
      const response = await api.dismissChecklist();
      setChecklist(response.checklist);
      setAnnouncement('Setup checklist hidden from Today.');
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        setChecklist((previous) =>
          previous ? { ...previous, dismissed: previousDismissed } : previous,
        );
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setChecklist((previous) =>
        previous ? { ...previous, dismissed: previousDismissed } : previous,
      );
      setChecklistError(errorMessage(error));
      return false;
    } finally {
      setChecklistBusy(false);
    }
  }, [api, checklist, handleAccessError]);

  const restoreChecklist = useCallback(async (): Promise<boolean> => {
    if (!api.restoreChecklist) {
      return false;
    }
    const previousDismissed = checklist?.dismissed ?? true;
    setChecklist((previous) =>
      previous ? { ...previous, dismissed: false } : previous,
    );
    setChecklistBusy(true);
    setChecklistError(null);
    try {
      const response = await api.restoreChecklist();
      setChecklist(response.checklist);
      setAnnouncement('Setup checklist shown on Today.');
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        setChecklist((previous) =>
          previous ? { ...previous, dismissed: previousDismissed } : previous,
        );
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setChecklist((previous) =>
        previous ? { ...previous, dismissed: previousDismissed } : previous,
      );
      setChecklistError(errorMessage(error));
      return false;
    } finally {
      setChecklistBusy(false);
    }
  }, [api, checklist, handleAccessError]);

  const completeOnboarding = useCallback(async (): Promise<boolean> => {
    if (!api.completeOnboarding) {
      return false;
    }
    setChecklistBusy(true);
    setChecklistError(null);
    try {
      const response = await api.completeOnboarding();
      setChecklist(response.checklist);
      setAnnouncement('Setup complete. You are ready to use Athena.');
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setChecklistError(errorMessage(error));
      return false;
    } finally {
      setChecklistBusy(false);
    }
  }, [api, handleAccessError]);

  const confirmTimezone = useCallback(async (): Promise<boolean> => {
    if (!api.confirmTimezone) {
      return false;
    }
    setChecklistBusy(true);
    setChecklistError(null);
    try {
      const response = await api.confirmTimezone();
      setChecklist(response.checklist);
      setAnnouncement('Timezone confirmed.');
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setChecklistError(errorMessage(error));
      return false;
    } finally {
      setChecklistBusy(false);
    }
  }, [api, handleAccessError]);

  const clearSearchCache = useCallback(async (): Promise<boolean> => {
    if (!api.clearSearchCache) {
      return false;
    }
    setIsClearingSearchCache(true);
    setMaintenanceError(null);
    setMaintenanceNotice(null);
    try {
      const response = await api.clearSearchCache();
      setSearchCache(response.cache);
      const message = `Cleared ${response.cleared} cached search ${
        response.cleared === 1 ? 'entry' : 'entries'
      }.`;
      setMaintenanceNotice(message);
      setAnnouncement(message);
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setMaintenanceError(errorMessage(error));
      return false;
    } finally {
      setIsClearingSearchCache(false);
    }
  }, [api, handleAccessError]);

  const runProviderTestFromSettings = useCallback(
    async (modelKey: string): Promise<void> => {
      if (!api.testProviderFromSettings) {
        return;
      }
      setProviderTestStates((previous) => ({
        ...previous,
        [modelKey]: { status: 'testing' },
      }));
      try {
        const result = await api.testProviderFromSettings(modelKey);
        setProviderTestStates((previous) => ({
          ...previous,
          [modelKey]: {
            status: result.ok ? 'success' : 'error',
            result,
          },
        }));
        setAnnouncement(
          result.ok
            ? 'Provider test succeeded.'
            : `Provider test failed: ${result.message}`,
        );
        await loadSettingsOverview({ silent: true });
      } catch (error) {
        if (isAbortError(error)) {
          setProviderTestStates((previous) => {
            const next = { ...previous };
            delete next[modelKey];
            return next;
          });
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        const rateLimited =
          error instanceof ApiError && error.code === 'rate_limited';
        const message = rateLimited
          ? 'Rate limited: wait about a minute before testing this provider again.'
          : errorMessage(error);
        const retrySeconds =
          error instanceof ApiError && typeof error.retryAfter === 'number'
            ? error.retryAfter
            : rateLimited
              ? 60
              : undefined;
        setProviderTestStates((previous) => ({
          ...previous,
          [modelKey]: {
            status: 'error',
            error: message,
            retryAt:
              retrySeconds !== undefined
                ? Date.now() + retrySeconds * 1000
                : undefined,
          },
        }));
      }
    },
    [api, handleAccessError, loadSettingsOverview],
  );

  const renameDevice = useCallback(
    async (deviceId: string, deviceName: string): Promise<boolean> => {
      if (!api.renameDevice) {
        return false;
      }
      setDeviceBusyId(deviceId);
      setDevicesActionError(null);
      try {
        const response = await api.renameDevice(deviceId, deviceName);
        setDevices((previous) =>
          previous.map((device) =>
            device.id === deviceId ? response.device : device,
          ),
        );
        setAnnouncement('Device renamed.');
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setDevicesActionError(errorMessage(error));
        return false;
      } finally {
        setDeviceBusyId((current) => (current === deviceId ? null : current));
      }
    },
    [api, handleAccessError],
  );

  const revokeDevice = useCallback(
    async (deviceId: string): Promise<boolean> => {
      if (!api.revokeDevice) {
        return false;
      }
      setDeviceBusyId(deviceId);
      setDevicesActionError(null);
      try {
        const response = await api.revokeDevice(deviceId);
        if (response.current) {
          await unsubscribeBrowserFromPush();
          resetWorkspace();
          setAccessError(null);
          setSessionNotice('This device was signed out. Sign in again to continue.');
          setAuthStatus('unauthenticated');
          return true;
        }
        setDevices((previous) =>
          previous.filter((device) => device.id !== deviceId),
        );
        setAnnouncement('Device revoked.');
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setDevicesActionError(errorMessage(error));
        return false;
      } finally {
        setDeviceBusyId((current) => (current === deviceId ? null : current));
      }
    },
    [api, handleAccessError, resetWorkspace],
  );

  const revokeOtherDevices = useCallback(async (): Promise<boolean> => {
    if (!api.revokeOtherDevices) {
      return false;
    }
    setIsRevokingOtherDevices(true);
    setDevicesActionError(null);
    try {
      const response = await api.revokeOtherDevices();
      setDevices((previous) =>
        previous.filter(
          (device) => device.current || device.id === response.current_device_id,
        ),
      );
      const message = `Signed out ${response.revoked_count} other ${
        response.revoked_count === 1 ? 'device' : 'devices'
      }.`;
      setAnnouncement(message);
      return true;
    } catch (error) {
      if (isAbortError(error)) {
        return false;
      }
      if (handleAccessError(error)) {
        return false;
      }
      setDevicesActionError(errorMessage(error));
      return false;
    } finally {
      setIsRevokingOtherDevices(false);
    }
  }, [api, handleAccessError]);

  const getMessageContext = useCallback(
    async (
      conversationId: string,
      messageId: string,
    ): Promise<MessageContext | null> => {
      if (!api.getMessageContext) {
        return null;
      }
      try {
        return await api.getMessageContext(conversationId, messageId);
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        handleAccessError(error);
        return null;
      }
    },
    [api, handleAccessError],
  );

  const selectActiveSpace = useCallback(
    async (spaceId: string | null): Promise<void> => {
      const previous = activeSpaceRef.current;
      activeSpaceRef.current = spaceId;
      setActiveSpaceId(spaceId);
      setWorkspaceActionError(null);
      uiStateRef.current = { ...uiStateRef.current, active_space_id: spaceId };
      if (!api.saveUiState) {
        return;
      }
      try {
        await api.saveUiState(uiStateRef.current);
      } catch (error) {
        if (handleAccessError(error)) {
          return;
        }
        activeSpaceRef.current = previous;
        setActiveSpaceId(previous);
        uiStateRef.current = { ...uiStateRef.current, active_space_id: previous };
        setWorkspaceActionError(errorMessage(error));
      }
    },
    [api, handleAccessError],
  );

  const createSpace = useCallback(
    async (input: SpaceInput): Promise<boolean> => {
      if (!api.createSpace) {
        setWorkspaceActionError('Spaces are unavailable in this mode.');
        return false;
      }
      setIsSavingSpace(true);
      setWorkspaceActionError(null);
      try {
        const created = await api.createSpace(input);
        setSpaces((previous) =>
          [...previous.filter((item) => item.id !== created.id), created].sort((a, b) =>
            a.name.localeCompare(b.name),
          ),
        );
        setSpacesStatus('ready');
        setAnnouncement(`Space ${created.name} created.`);
        return true;
      } catch (error) {
        if (handleAccessError(error)) {
          return false;
        }
        setWorkspaceActionError(errorMessage(error));
        return false;
      } finally {
        setIsSavingSpace(false);
      }
    },
    [api, handleAccessError],
  );

  const updateSpace = useCallback(
    async (spaceId: string, input: Partial<SpaceInput>): Promise<boolean> => {
      if (!api.updateSpace) {
        setWorkspaceActionError('Spaces are unavailable in this mode.');
        return false;
      }
      setSpaceBusyId(spaceId);
      setWorkspaceActionError(null);
      try {
        const updated = await api.updateSpace(spaceId, input);
        setSpaces((previous) =>
          previous
            .map((item) => (item.id === updated.id ? updated : item))
            .sort((a, b) => a.name.localeCompare(b.name)),
        );
        setAnnouncement(`Space ${updated.name} updated.`);
        return true;
      } catch (error) {
        if (handleAccessError(error)) {
          return false;
        }
        setWorkspaceActionError(errorMessage(error));
        return false;
      } finally {
        setSpaceBusyId(null);
      }
    },
    [api, handleAccessError],
  );

  const deleteSpace = useCallback(
    async (spaceId: string): Promise<void> => {
      if (!api.deleteSpace) {
        setWorkspaceActionError('Spaces are unavailable in this mode.');
        return;
      }
      setSpaceBusyId(spaceId);
      setWorkspaceActionError(null);
      try {
        await api.deleteSpace(spaceId);
        setSpaces((previous) => previous.filter((item) => item.id !== spaceId));
        setConversations((previous) =>
          previous.map((conversation) =>
            conversation.space_id === spaceId
              ? { ...conversation, space_id: null }
              : conversation,
          ),
        );
        if (activeSpaceRef.current === spaceId) {
          activeSpaceRef.current = null;
          setActiveSpaceId(null);
          uiStateRef.current = { ...uiStateRef.current, active_space_id: null };
          if (api.saveUiState) {
            void api.saveUiState(uiStateRef.current).catch(() => undefined);
          }
        }
        setAnnouncement('Space deleted.');
      } catch (error) {
        if (handleAccessError(error)) {
          return;
        }
        setWorkspaceActionError(errorMessage(error));
      } finally {
        setSpaceBusyId(null);
      }
    },
    [api, handleAccessError],
  );

  const updateCaptureSettings = useCallback(
    async (input: Partial<CaptureSettings>): Promise<void> => {
      if (!api.updateCaptureSettings) {
        setCaptureError('Capture is unavailable in this mode.');
        return;
      }
      setIsUpdatingCapture(true);
      setCaptureError(null);
      try {
        const status = await api.updateCaptureSettings(input);
        setCaptureStatus(status);
        setCaptureLoadStatus('ready');
        setAnnouncement('Capture settings updated.');
      } catch (error) {
        if (handleAccessError(error)) {
          return;
        }
        setCaptureError(errorMessage(error));
      } finally {
        setIsUpdatingCapture(false);
      }
    },
    [api, handleAccessError],
  );

  const pollCapture = useCallback(
    async (source?: 'gmail' | 'drive'): Promise<void> => {
      if (!api.pollCapture) {
        setCaptureError('Capture is unavailable in this mode.');
        return;
      }
      setIsPollingCapture(true);
      setCaptureError(null);
      setCaptureNotice(null);
      try {
        const result = source
          ? await api.pollCapture({ source })
          : await api.pollCapture({});
        const parts = result.sources.map((entry) =>
          entry.error
            ? `${entry.source}: ${entry.error}`
            : `${entry.source}: ${entry.captured} captured`,
        );
        setCaptureNotice(
          `Capture finished — ${result.captured} new item${
            result.captured === 1 ? '' : 's'
          }${parts.length ? ` (${parts.join(' · ')})` : ''}.`,
        );
        await loadInbox();
        setAnnouncement(`Capture finished with ${result.captured} new items.`);
      } catch (error) {
        if (handleAccessError(error)) {
          return;
        }
        setCaptureError(errorMessage(error));
      } finally {
        setIsPollingCapture(false);
      }
    },
    [api, handleAccessError, loadInbox],
  );

  const updateInboxItem = useCallback(
    async (
      itemId: string,
      status: InboxItem['status'],
    ): Promise<void> => {
      if (!api.updateInboxItem) {
        return;
      }
      setInboxBusyId(itemId);
      setInboxError(null);
      try {
        const updated = await api.updateInboxItem(itemId, status);
        setInboxItems((previous) =>
          previous.map((item) => (item.id === updated.id ? updated : item)),
        );
        setAnnouncement(status === 'accepted' ? 'Inbox item accepted.' : 'Inbox item dismissed.');
      } catch (error) {
        if (handleAccessError(error)) {
          return;
        }
        setInboxError(errorMessage(error));
      } finally {
        setInboxBusyId(null);
      }
    },
    [api, handleAccessError],
  );

  const refreshBriefingItems = useCallback(async (): Promise<void> => {
    if (!api.refreshBriefingItems) {
      return;
    }
    setIsRefreshingBriefingItems(true);
    setBriefingItemsError(null);
    try {
      await api.refreshBriefingItems();
      await loadBriefingItems();
      setAnnouncement('Briefings refreshed.');
    } catch (error) {
      if (handleAccessError(error)) {
        return;
      }
      setBriefingItemsError(errorMessage(error));
    } finally {
      setIsRefreshingBriefingItems(false);
    }
  }, [api, handleAccessError, loadBriefingItems]);

  const dismissBriefingItem = useCallback(
    async (briefingId: string): Promise<void> => {
      if (!api.dismissBriefingItem) {
        return;
      }
      setBriefingItemsBusyId(briefingId);
      setBriefingItemsError(null);
      try {
        const updated = await api.dismissBriefingItem(briefingId);
        setBriefingItems((previous) =>
          previous.map((item) => (item.id === updated.id ? updated : item)),
        );
        setAnnouncement('Briefing dismissed.');
      } catch (error) {
        if (handleAccessError(error)) {
          return;
        }
        setBriefingItemsError(errorMessage(error));
      } finally {
        setBriefingItemsBusyId(null);
      }
    },
    [api, handleAccessError],
  );

  const clearWorkspaceActionError = useCallback(() => {
    setWorkspaceActionError(null);
  }, []);

  const clearCaptureNotice = useCallback(() => {
    setCaptureNotice(null);
  }, []);

  const addImages = useCallback(
    async (files: File[]): Promise<void> => {
      if (!api.uploadImage) {
        setImageError('Photo input is unavailable in this mode.');
        return;
      }
      setImageError(null);
      setImageHint(null);
      let currentCount = pendingImages.length;
      if (currentCount >= MAX_IMAGE_ATTACHMENTS) {
        setImageError('You can attach up to 3 images.');
        return;
      }
      const accepted = files.slice(0, MAX_IMAGE_ATTACHMENTS - currentCount);
      if (files.length > accepted.length) {
        setImageError('You can attach up to 3 images. Extra files were skipped.');
      }
      setIsPreparingImages(true);
      try {
        for (const file of accepted) {
          if (currentCount >= MAX_IMAGE_ATTACHMENTS) {
            break;
          }
          const localId = `pending-image-${Date.now()}-${Math.random()
            .toString(36)
            .slice(2, 8)}`;
          try {
            const prepared = await prepareImageFile(file);
            setPendingImages((previous) => [
              ...previous,
              {
                id: localId,
                name: file.name || 'image',
                mimeType: prepared.mimeType,
                status: 'uploading',
              },
            ]);
            currentCount += 1;
            const uploaded = await api.uploadImage(prepared.bytes, prepared.mimeType);
            if (!uploaded.vision_available) {
              setPendingImages((previous) =>
                previous.filter((item) => item.id !== localId),
              );
              currentCount = Math.max(0, currentCount - 1);
              setImageHint(
                uploaded.vision_hint ??
                  'No enabled model supports image input. Add vision capability to a model to use photos.',
              );
              continue;
            }
            setPendingImages((previous) =>
              previous.map((item) =>
                item.id === localId
                  ? { ...item, status: 'ready', imageId: uploaded.image.id }
                  : item,
              ),
            );
          } catch (error) {
            setPendingImages((previous) =>
              previous.filter((item) => item.id !== localId),
            );
            if (handleAccessError(error)) {
              return;
            }
            setImageError(errorMessage(error));
          }
        }
      } finally {
        setIsPreparingImages(false);
      }
    },
    [api, handleAccessError, pendingImages.length],
  );

  const removePendingImage = useCallback((imageId: string) => {
    setPendingImages((previous) => previous.filter((item) => item.id !== imageId));
  }, []);

  const clearImageMessages = useCallback(() => {
    setImageError(null);
    setImageHint(null);
  }, []);

  useEffect(() => {
    const shared = consumeShareTarget();
    if (!shared?.prefill) {
      return;
    }
    setComposerDraft((current) => current || shared.prefill);
    setAnnouncement('Shared content added to the message box.');
  }, []);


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
        setPendingModelKey((current) => {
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

  const loadCustomProvider = useCallback(
    async (options: { silent?: boolean; signal?: AbortSignal } = {}): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++customProviderRequestRef.current;
      if (!silent) {
        setCustomProviderStatus('loading');
        setCustomProviderError(null);
      }
      try {
        const payload = await api.getCustomProvider({ signal });
        if (requestId !== customProviderRequestRef.current || signal?.aborted) {
          return;
        }
        setCustomProvider(payload);
        setCustomProviderStatus('ready');
        setCustomProviderError(null);
      } catch (error) {
        if (
          requestId !== customProviderRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!silent) {
          setCustomProviderError(errorMessage(error));
          setCustomProviderStatus('error');
        }
      }
    },
    [api, handleAccessError],
  );

  const loadToolPolicy = useCallback(
    async (options: { silent?: boolean; signal?: AbortSignal } = {}): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++toolPolicyRequestRef.current;
      if (!silent) {
        setToolPolicyStatus('loading');
        setToolPolicyError(null);
      }
      try {
        const payload = await api.getToolPolicy({ signal });
        if (requestId !== toolPolicyRequestRef.current || signal?.aborted) {
          return;
        }
        setToolPolicy(payload);
        setToolPolicyStatus('ready');
        setToolPolicyError(null);
      } catch (error) {
        if (requestId !== toolPolicyRequestRef.current || signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!silent) {
          setToolPolicyError(errorMessage(error));
          setToolPolicyStatus('error');
        }
      }
    },
    [api, handleAccessError],
  );

  const retryToolPolicy = useCallback(() => {
    void loadToolPolicy();
  }, [loadToolPolicy]);

  const loadToolApprovals = useCallback(
    async (options: { silent?: boolean; signal?: AbortSignal } = {}): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++toolApprovalsRequestRef.current;
      if (!silent) {
        setToolApprovalsStatus('loading');
        setToolApprovalsError(null);
      }
      try {
        const payload = await api.listToolApprovals({ signal });
        if (requestId !== toolApprovalsRequestRef.current || signal?.aborted) {
          return;
        }
        setToolApprovals(
          payload.approvals.filter(
            (approval) => !dismissedApprovalsRef.current.has(approval.id),
          ),
        );
        setToolApprovalsStatus('ready');
        setToolApprovalsError(null);
      } catch (error) {
        if (requestId !== toolApprovalsRequestRef.current || signal?.aborted || isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        if (!silent) {
          setToolApprovalsError(errorMessage(error));
          setToolApprovalsStatus('error');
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
    void loadCustomProvider({ signal: controller.signal });
    void loadToolPolicy({ signal: controller.signal });
    void loadToolApprovals({ signal: controller.signal });
    return () => controller.abort();
  }, [api, authStatus, loadIntelligence, loadCustomProvider, loadToolApprovals, loadToolPolicy]);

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

  const retryCustomProvider = useCallback(() => {
    setCustomProviderError(null);
    void loadCustomProvider();
  }, [loadCustomProvider]);

  const applyCustomProviderMutation = useCallback(
    async (
      operation: () => Promise<CustomProviderInfo>,
      successMessage: string,
      options: { removedKeys?: string[]; refreshConversations?: boolean } = {},
    ): Promise<boolean> => {
      const { removedKeys = [], refreshConversations = false } = options;
      setIsSavingCustomProvider(true);
      setCustomProviderError(null);
      try {
        const saved = await operation();
        setCustomProvider(saved);
        setCustomProviderStatus('ready');
        setCustomProviderError(null);
        if (removedKeys.length > 0) {
          setModelTestStates((previous) => {
            if (removedKeys.every((key) => !(key in previous))) {
              return previous;
            }
            const next = { ...previous };
            for (const key of removedKeys) {
              delete next[key];
            }
            return next;
          });
        }
        if (saved.models) {
          const remainingKeys = new Set(saved.models.map((model) => model.key));
          setPendingModelKey((current) =>
            current && !remainingKeys.has(current) ? null : current,
          );
        }
        setAnnouncement(successMessage);
        await loadIntelligence({ silent: true });
        if (refreshConversations) {
          await loadConversations();
        }
        await refreshStatus({ silent: true });
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setCustomProviderError(errorMessage(error));
        return false;
      } finally {
        setIsSavingCustomProvider(false);
      }
    },
    [handleAccessError, loadConversations, loadIntelligence, refreshStatus],
  );

  const saveCustomProvider = useCallback(
    async (input: CustomProviderInput): Promise<boolean> =>
      applyCustomProviderMutation(() => api.saveCustomProvider(input), 'Custom provider saved.'),
    [api, applyCustomProviderMutation],
  );

  const removeCustomProvider = useCallback(
    async (): Promise<boolean> =>
      applyCustomProviderMutation(() => api.removeCustomProvider(), 'Custom provider removed.', {
        removedKeys: (customProvider?.models ?? []).map((model) => model.key),
        refreshConversations: true,
      }),
    [api, applyCustomProviderMutation, customProvider],
  );

  const createCustomProviderConnection = useCallback(
    async (input: CustomProviderConnectionCreateInput): Promise<boolean> =>
      applyCustomProviderMutation(
        () => api.createCustomProviderConnection(input),
        'Custom connection added.',
      ),
    [api, applyCustomProviderMutation],
  );

  const updateCustomProviderConnection = useCallback(
    async (
      connectionId: string,
      input: CustomProviderConnectionUpdateInput,
    ): Promise<boolean> =>
      applyCustomProviderMutation(
        () => api.updateCustomProviderConnection(connectionId, input),
        'Custom connection updated.',
      ),
    [api, applyCustomProviderMutation],
  );

  const removeCustomProviderConnection = useCallback(
    async (connectionId: string): Promise<boolean> => {
      const removedKeys = (customProvider?.models ?? [])
        .filter((model) => model.connection_id === connectionId)
        .map((model) => model.key);
      return applyCustomProviderMutation(
        () => api.removeCustomProviderConnection(connectionId),
        'Custom connection removed.',
        { removedKeys, refreshConversations: true },
      );
    },
    [api, applyCustomProviderMutation, customProvider],
  );

  const addCustomProviderModels = useCallback(
    async (
      connectionId: string,
      input: CustomProviderModelsAddInput,
    ): Promise<boolean> =>
      applyCustomProviderMutation(
        () => api.addCustomProviderModels(connectionId, input),
        'Custom models added.',
      ),
    [api, applyCustomProviderMutation],
  );

  const updateCustomProviderModel = useCallback(
    async (
      modelKey: string,
      input: CustomProviderModelUpdateInput,
    ): Promise<boolean> =>
      applyCustomProviderMutation(
        () => api.updateCustomProviderModel(modelKey, input),
        'Custom model updated.',
      ),
    [api, applyCustomProviderMutation],
  );

  const removeCustomProviderModel = useCallback(
    async (modelKey: string): Promise<boolean> =>
      applyCustomProviderMutation(
        () => api.removeCustomProviderModel(modelKey),
        'Custom model removed.',
        { removedKeys: [modelKey], refreshConversations: true },
      ),
    [api, applyCustomProviderMutation],
  );

  const fetchCustomProviderModels = useCallback(
    async (
      input: CustomProviderFetchModelsInput,
    ): Promise<CustomProviderFetchModelsResponse | null> => {
      setIsFetchingCustomModels(true);
      setCustomProviderError(null);
      try {
        const result = await api.fetchCustomProviderModels(input);
        return result;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setCustomProviderError(errorMessage(error));
        return null;
      } finally {
        setIsFetchingCustomModels(false);
      }
    },
    [api, handleAccessError],
  );

  const clearCustomProviderError = useCallback(
    () => setCustomProviderError(null),
    [],
  );

  const selectConversationModel = useCallback(
    async (modelKey: string | null): Promise<void> => {
      if (busyRef.current) {
        return;
      }
      const conversationId = activeConversationRef.current;
      if (!conversationId) {
        setPendingModelKey(modelKey);
        setOverrideError(null);
        return;
      }
      setIsUpdatingConversationOverride(true);
      setOverrideError(null);
      try {
        const updated = await api.setConversationOverride(conversationId, modelKey);
        if (activeConversationRef.current !== conversationId) {
          return;
        }
        setPendingModelKey(null);
        setConversations((previous) =>
          sortConversations(
            previous.map((conversation) =>
              conversation.id === conversationId ? updated : conversation,
            ),
          ),
        );
        setAnnouncement(
          modelKey
            ? 'Conversation model updated.'
            : 'Conversation model reset to the active route.',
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

  const navigateTo = useCallback((view: DashboardView) => {
    navigatedRef.current = true;
    withViewTransition(() => setActiveView(view));
  }, []);

  const showToday = useCallback(() => {
    navigateTo('today');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showChat = useCallback(() => {
    navigateTo('chat');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showSearch = useCallback(() => {
    navigateTo('search');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showIntelligence = useCallback(() => {
    navigateTo('intelligence');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showMemory = useCallback(() => {
    navigateTo('memory');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showTasks = useCallback(() => {
    navigateTo('tasks');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showResearch = useCallback(() => {
    navigateTo('research');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showFiles = useCallback(() => {
    navigateTo('files');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showGoogle = useCallback(() => {
    navigateTo('google');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showSystem = useCallback(() => {
    navigateTo('system');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showWorkspace = useCallback(() => {
    navigateTo('workspace');
    setSidebarOpen(false);
  }, [navigateTo]);

  const showPermissions = useCallback(() => {
    navigateTo('permissions');
    setSidebarOpen(false);
    if (api.getPermissions) {
      void loadPermissions({ silent: true });
    }
    void loadToolPolicy({ silent: true });
  }, [api, loadPermissions, loadToolPolicy, navigateTo]);

  const showSettings = useCallback(() => {
    navigateTo('settings');
    setSidebarOpen(false);
  }, [navigateTo]);

  const openSettingsSection = useCallback(
    (section: string) => {
      setSettingsFocusSection(section);
      setSettingsFocusNonce((nonce) => nonce + 1);
      showSettings();
    },
    [showSettings],
  );

  const clearSettingsFocus = useCallback(() => {
    setSettingsFocusSection(null);
  }, []);

  const focusTaskComposer = useCallback(() => {
    navigateTo('tasks');
    setSidebarOpen(false);
    setTaskFocusNonce((nonce) => nonce + 1);
  }, [navigateTo]);

  const runChecklistAction = useCallback(
    async (item: SetupChecklistItem): Promise<void> => {
      const { kind, target } = item.action;
      if (kind === 'command') {
        if (target === 'test-provider') {
          openSettingsSection('provider');
          const models = intelligence?.registry.models ?? [];
          const model = models.find(
            (candidate) => candidate.configured && candidate.available,
          );
          if (model) {
            await runProviderTestFromSettings(model.key);
          }
          return;
        }
        if (target === 'confirm-timezone') {
          await confirmTimezone();
          return;
        }
        if (target === 'connect-google') {
          await connectGoogle();
          return;
        }
      }
      if (kind === 'focus' && target.startsWith('settings:')) {
        openSettingsSection(target.slice('settings:'.length));
        return;
      }
      if (kind === 'navigate') {
        if (target === 'settings') {
          showSettings();
          return;
        }
        if (target === 'research') {
          showResearch();
          return;
        }
        if (target === 'tasks:new') {
          focusTaskComposer();
        }
      }
    },
    [
      connectGoogle,
      confirmTimezone,
      focusTaskComposer,
      intelligence,
      openSettingsSection,
      runProviderTestFromSettings,
      showResearch,
      showSettings,
    ],
  );

  const clearMaintenanceNotice = useCallback(() => {
    setMaintenanceNotice(null);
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
        await loadSettingsOverview({ silent: true });
        void syncActivity();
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
    [api, handleAccessError, loadMemories, loadSettingsOverview, syncActivity],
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
        void syncActivity();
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
    [api, handleAccessError, loadMemories, syncActivity],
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
        void syncActivity();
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
    [api, handleAccessError, loadMemories, syncActivity],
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

  const loadTasks = useCallback(
    async (
      options: {
        silent?: boolean;
        signal?: AbortSignal;
        filters?: TaskFilters;
      } = {},
    ): Promise<void> => {
      const { silent = false, signal, filters = taskFilters } = options;
      const requestId = ++tasksRequestRef.current;
      if (!silent) {
        setTaskStatus('loading');
        setTaskError(null);
      }
      try {
        const payload = await api.listTasks({
          query: filters.query || undefined,
          status: filters.status || undefined,
          priority: filters.priority || undefined,
          signal,
        });
        if (requestId !== tasksRequestRef.current || signal?.aborted) {
          return;
        }
        setTasks(payload.tasks);
        setTaskTotal(payload.total);
        setTaskStatus('ready');
        setTaskError(null);
      } catch (error) {
        if (
          requestId !== tasksRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setTaskError(errorMessage(error));
        setTaskStatus('error');
      }
    },
    [api, handleAccessError, taskFilters],
  );

  const loadReminders = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++remindersRequestRef.current;
      if (!silent) {
        setReminderStatus('loading');
        setReminderError(null);
      }
      try {
        const payload = await api.listReminders({ limit: 100, signal });
        if (requestId !== remindersRequestRef.current || signal?.aborted) {
          return;
        }
        setReminders(payload.reminders);
        setReminderTotal(payload.total);
        setReminderStatus('ready');
        setReminderError(null);
      } catch (error) {
        if (
          requestId !== remindersRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setReminderError(errorMessage(error));
        setReminderStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadBriefings = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++briefingsRequestRef.current;
      if (!silent) {
        setBriefingStatus('loading');
        setBriefingError(null);
      }
      try {
        const [daily, weekly] = await Promise.all([
          api.getDailyBriefing({ timezone, signal }),
          api.getWeeklyBriefing({ timezone, signal }),
        ]);
        if (requestId !== briefingsRequestRef.current || signal?.aborted) {
          return;
        }
        setDailyBriefing(daily);
        setWeeklyBriefing(weekly);
        setBriefingStatus('ready');
        setBriefingError(null);
      } catch (error) {
        if (
          requestId !== briefingsRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setBriefingError(errorMessage(error));
        setBriefingStatus('error');
      }
    },
    [api, handleAccessError, timezone],
  );

  useEffect(() => {
    if (
      authStatus !== 'authenticated' ||
      (activeView !== 'tasks' && activeView !== 'today')
    ) {
      return;
    }
    const controller = new AbortController();
    void loadTasks({
      signal: controller.signal,
      ...(activeView === 'today' ? { filters: EMPTY_TASK_FILTERS } : {}),
    });
    return () => controller.abort();
  }, [authStatus, activeView, loadTasks]);

  useEffect(() => {
    if (
      authStatus !== 'authenticated' ||
      (activeView !== 'tasks' && activeView !== 'today')
    ) {
      return;
    }
    const controller = new AbortController();
    void loadReminders({ signal: controller.signal });
    void loadBriefings({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, activeView, loadReminders, loadBriefings]);

  const updateTaskFilters = useCallback((patch: Partial<TaskFilters>): void => {
    setTaskActionError(null);
    setTaskFilters((previous) => ({ ...previous, ...patch }));
  }, []);

  const clearTaskActionError = useCallback(() => setTaskActionError(null), []);

  const refreshTasks = useCallback(() => {
    setTaskActionError(null);
    void loadTasks();
  }, [loadTasks]);

  const refreshTodayTasks = useCallback(() => {
    setTaskActionError(null);
    void loadTasks({ filters: EMPTY_TASK_FILTERS });
  }, [loadTasks]);

  const refreshReminders = useCallback(() => {
    setTaskActionError(null);
    void loadReminders();
  }, [loadReminders]);

  const refreshBriefings = useCallback(() => {
    setTaskActionError(null);
    void loadBriefings();
  }, [loadBriefings]);

  const createTask = useCallback(
    async (input: TaskCreateInput): Promise<TaskItem | null> => {
      setIsSavingTask(true);
      setTaskActionError(null);
      try {
        const created = await api.createTask(input);
        setAnnouncement('Task created.');
        await loadTasks({ silent: true });
        await loadSettingsOverview({ silent: true });
        void syncActivity();
        return created;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setTaskActionError(errorMessage(error));
        return null;
      } finally {
        setIsSavingTask(false);
      }
    },
    [api, handleAccessError, loadSettingsOverview, loadTasks, syncActivity],
  );

  const updateTask = useCallback(
    async (taskId: string, input: TaskUpdateInput): Promise<TaskItem | null> => {
      setIsSavingTask(true);
      setTaskActionError(null);
      try {
        const updated = await api.updateTask(taskId, input);
        setAnnouncement('Task updated.');
        await loadTasks({ silent: true });
        void syncActivity();
        return updated;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setTaskActionError(errorMessage(error));
        return null;
      } finally {
        setIsSavingTask(false);
      }
    },
    [api, handleAccessError, loadTasks, syncActivity],
  );

  const completeTask = useCallback(
    async (taskId: string): Promise<TaskItem | null> => {
      setTaskBusyId(taskId);
      setTaskActionError(null);
      try {
        const updated = await api.completeTask(taskId);
        setAnnouncement('Task marked done.');
        await loadTasks({ silent: true });
        await loadBriefings({ silent: true });
        void syncActivity();
        return updated;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setTaskActionError(errorMessage(error));
        return null;
      } finally {
        setTaskBusyId(null);
      }
    },
    [api, handleAccessError, loadBriefings, loadTasks, syncActivity],
  );

  const archiveTask = useCallback(
    async (taskId: string): Promise<TaskItem | null> => {
      setTaskBusyId(taskId);
      setTaskActionError(null);
      try {
        const updated = await api.archiveTask(taskId);
        setAnnouncement('Task archived.');
        await loadTasks({ silent: true });
        await loadBriefings({ silent: true });
        void syncActivity();
        return updated;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setTaskActionError(errorMessage(error));
        return null;
      } finally {
        setTaskBusyId(null);
      }
    },
    [api, handleAccessError, loadBriefings, loadTasks, syncActivity],
  );

  const createReminder = useCallback(
    async (input: ReminderCreateInput): Promise<Reminder | null> => {
      setIsSavingReminder(true);
      setTaskActionError(null);
      try {
        const created = await api.createReminder(input);
        setAnnouncement('Reminder created.');
        await loadReminders({ silent: true });
        await loadBriefings({ silent: true });
        await loadSettingsOverview({ silent: true });
        void syncActivity();
        return created;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setTaskActionError(errorMessage(error));
        return null;
      } finally {
        setIsSavingReminder(false);
      }
    },
    [
      api,
      handleAccessError,
      loadBriefings,
      loadReminders,
      loadSettingsOverview,
      syncActivity,
    ],
  );

  const cancelReminder = useCallback(
    async (reminderId: string): Promise<Reminder | null> => {
      setReminderBusyId(reminderId);
      setTaskActionError(null);
      try {
        const updated = await api.cancelReminder(reminderId);
        setAnnouncement('Reminder cancelled.');
        await loadReminders({ silent: true });
        await loadBriefings({ silent: true });
        void syncActivity();
        return updated;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setTaskActionError(errorMessage(error));
        return null;
      } finally {
        setReminderBusyId(null);
      }
    },
    [api, handleAccessError, loadBriefings, loadReminders, syncActivity],
  );

  const undoActivity = useCallback(async (): Promise<void> => {
    if (!activityToast || !api.undoActivity) {
      return;
    }
    const entry = activityToast;
    setIsUndoingActivity(true);
    setActivityActionError(null);
    try {
      const response = await api.undoActivity(entry.id);
      setActivityToast(null);
      setAnnouncement('Action undone.');
      const kind = response.activity.kind;
      if (kind === 'task') {
        await loadTasks({ silent: true });
        await loadBriefings({ silent: true });
      } else if (kind === 'reminder') {
        await loadReminders({ silent: true });
        await loadBriefings({ silent: true });
      } else if (kind === 'memory') {
        await loadMemories({ silent: true });
      }
      void syncActivity();
    } catch (error) {
      if (isAbortError(error)) {
        return;
      }
      if (handleAccessError(error)) {
        return;
      }
      setActivityActionError(errorMessage(error));
    } finally {
      setIsUndoingActivity(false);
    }
  }, [
    activityToast,
    api,
    handleAccessError,
    loadBriefings,
    loadMemories,
    loadReminders,
    loadTasks,
    syncActivity,
  ]);

  const loadResearchStatus = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++researchStatusRequestRef.current;
      if (!silent) {
        setResearchStatus('loading');
        setResearchStatusError(null);
      }
      try {
        const payload = await api.getResearchStatus({ signal });
        if (requestId !== researchStatusRequestRef.current || signal?.aborted) {
          return;
        }
        setResearchStatusInfo(payload);
        if (payload.search_usage) {
          setSearchUsage(payload.search_usage);
          setSearchUsageStatus('ready');
          setSearchUsageError(null);
        }
        setResearchStatus('ready');
        setResearchStatusError(null);
      } catch (error) {
        if (
          requestId !== researchStatusRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setResearchStatusError(errorMessage(error));
        setResearchStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadResearchSources = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++researchSourcesRequestRef.current;
      if (!silent) {
        setResearchSourcesStatus('loading');
        setResearchSourcesError(null);
      }
      try {
        const payload = await api.listResearchSources({
          status: researchFilter || undefined,
          signal,
        });
        if (requestId !== researchSourcesRequestRef.current || signal?.aborted) {
          return;
        }
        setResearchSources(payload.sources);
        setResearchSourcesTotal(payload.total);
        const fetchedIds = payload.sources
          .filter((source) => source.status === 'fetched')
          .map((source) => source.id);
        if (!researchSelectionInitializedRef.current) {
          researchSelectionInitializedRef.current = true;
          setSelectedResearchSourceIds(fetchedIds);
        } else if (!researchFilter) {
          const fetchedSet = new Set(fetchedIds);
          setSelectedResearchSourceIds((previous) =>
            previous.filter((id) => fetchedSet.has(id)),
          );
        }
        setResearchSourcesStatus('ready');
        setResearchSourcesError(null);
      } catch (error) {
        if (
          requestId !== researchSourcesRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setResearchSourcesError(errorMessage(error));
        setResearchSourcesStatus('error');
      }
    },
    [api, handleAccessError, researchFilter],
  );

  const loadResearchRuns = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++researchRunsRequestRef.current;
      if (!silent) {
        setResearchRunsStatus('loading');
        setResearchRunsError(null);
      }
      try {
        const payload = await api.listResearchRuns({
          limit: 20,
          offset: 0,
          signal,
        });
        if (requestId !== researchRunsRequestRef.current || signal?.aborted) {
          return;
        }
        setResearchRuns(payload.runs);
        setResearchRunsTotal(payload.total);
        setResearchRunsStatus('ready');
        setResearchRunsError(null);
      } catch (error) {
        if (
          requestId !== researchRunsRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setResearchRunsError(errorMessage(error));
        setResearchRunsStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadSearchUsage = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++searchUsageRequestRef.current;
      if (!silent) {
        setSearchUsageStatus('loading');
        setSearchUsageError(null);
      }
      try {
        const payload = await api.getSearchUsage({ signal });
        if (requestId !== searchUsageRequestRef.current || signal?.aborted) {
          return;
        }
        setSearchUsage(payload);
        setSearchUsageStatus('ready');
        setSearchUsageError(null);
      } catch (error) {
        if (
          requestId !== searchUsageRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setSearchUsageError(errorMessage(error));
        setSearchUsageStatus('error');
      }
    },
    [api, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'research') {
      return;
    }
    const controller = new AbortController();
    void loadResearchStatus({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, activeView, loadResearchStatus]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'research') {
      return;
    }
    const controller = new AbortController();
    void loadSearchUsage({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, activeView, loadSearchUsage]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'today') {
      return;
    }
    const controller = new AbortController();
    void loadGoogleStatus({ signal: controller.signal });
    void loadSystemStatus({ signal: controller.signal });
    void loadSearchUsage({ signal: controller.signal });
    return () => controller.abort();
  }, [
    authStatus,
    activeView,
    loadGoogleStatus,
    loadSystemStatus,
    loadSearchUsage,
  ]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'research') {
      return;
    }
    const controller = new AbortController();
    void loadResearchSources({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, activeView, loadResearchSources]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'research') {
      return;
    }
    const controller = new AbortController();
    void loadResearchRuns({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, activeView, loadResearchRuns]);

  const updateResearchFilter = useCallback(
    (status: ResearchSourceStatus | ''): void => {
      setResearchActionError(null);
      setResearchFilter(status);
    },
    [],
  );

  const clearResearchActionError = useCallback(
    () => setResearchActionError(null),
    [],
  );

  const refreshResearchStatus = useCallback(() => {
    setResearchActionError(null);
    void loadResearchStatus();
    void loadSearchUsage();
  }, [loadResearchStatus, loadSearchUsage]);

  const refreshSearchUsage = useCallback(() => {
    setResearchActionError(null);
    void loadSearchUsage();
  }, [loadSearchUsage]);

  const updateResearchMode = useCallback((mode: ResearchMode): void => {
    setResearchAskError(null);
    setResearchMode(mode);
  }, []);

  const clearResearchAskError = useCallback(
    () => setResearchAskError(null),
    [],
  );

  const refreshResearchSources = useCallback(() => {
    setResearchActionError(null);
    void loadResearchSources();
  }, [loadResearchSources]);

  const refreshResearchRuns = useCallback(() => {
    setResearchActionError(null);
    void loadResearchRuns();
  }, [loadResearchRuns]);

  const runResearchAsk = useCallback(
    async (input: ResearchAskInput): Promise<ResearchAskResponse | null> => {
      const question = input.question.trim();
      if (!question) {
        setResearchAskError('Enter a research question first.');
        return null;
      }
      researchAskAbortRef.current?.abort();
      const controller = new AbortController();
      researchAskAbortRef.current = controller;
      researchRunDetailRequestRef.current += 1;
      setOpenedResearchRun(null);
      setIsAskingResearch(true);
      setResearchAskError(null);
      setResearchAskProgress(null);
      setResearchAskResult(null);
      let finalResponse: ResearchAskResponse | null = null;
      let runFailed = false;
      try {
        await api.researchAsk(
          {
            ...input,
            question,
            mode: input.mode ?? researchMode,
          },
          {
            signal: controller.signal,
            onEvent: (event) => {
              if (event.type === 'progress') {
                setResearchAskProgress(event.progress);
              } else if (event.type === 'final') {
                finalResponse = event.response;
                setResearchAskResult(event.response);
                setResearchAskProgress(null);
                setResearchAskError(null);
                setAnnouncement('Research answer ready.');
              } else {
                runFailed = true;
                setResearchAskProgress(null);
                setResearchAskError(event.error.message);
              }
            },
          },
        );
        if (controller.signal.aborted) {
          return null;
        }
        if (finalResponse) {
          await loadResearchStatus({ silent: true });
          await loadResearchSources({ silent: true });
          await loadSearchUsage({ silent: true });
          await loadResearchRuns({ silent: true });
        } else if (runFailed) {
          await loadResearchRuns({ silent: true });
        }
        return finalResponse;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setResearchAskError(errorMessage(error));
        setResearchAskProgress(null);
        return null;
      } finally {
        if (researchAskAbortRef.current === controller) {
          researchAskAbortRef.current = null;
          setIsAskingResearch(false);
        }
      }
    },
    [
      api,
      handleAccessError,
      loadResearchRuns,
      loadResearchSources,
      loadResearchStatus,
      loadSearchUsage,
      researchMode,
    ],
  );

  const cancelResearchAsk = useCallback(() => {
    researchAskAbortRef.current?.abort();
    researchAskAbortRef.current = null;
    setIsAskingResearch(false);
    setResearchAskProgress(null);
    setAnnouncement('Research cancelled.');
  }, []);

  const openResearchRun = useCallback(
    async (runId: string): Promise<void> => {
      const requestId = ++researchRunDetailRequestRef.current;
      setOpeningResearchRunId(runId);
      setResearchActionError(null);
      try {
        const payload = await api.getResearchRun(runId);
        if (requestId !== researchRunDetailRequestRef.current) {
          return;
        }
        const run = payload.run;
        setOpenedResearchRun(run);
        setResearchAskProgress(null);
        setResearchAskError(null);
        if (run.status !== 'completed') {
          setResearchAskResult(null);
          return;
        }
        setResearchAskResult({
          run_id: run.id,
          question: run.question,
          mode: run.mode,
          answer: run.answer,
          sources: run.sources,
          citations: run.citations,
          invalid_citations: run.invalid_citations,
          warnings: run.warnings,
          attribution: {
            model_key: run.attribution.model_key ?? null,
            provider_id: run.attribution.provider_id ?? null,
            model_id: run.attribution.model_id ?? null,
            route_mode: run.attribution.route_mode ?? '',
            task_category: run.attribution.task_category ?? '',
            fallback_used: run.attribution.fallback_used ?? false,
          },
          usage: run.usage as unknown as ResearchAskResponse['usage'],
          plan: {
            queries: run.plan.queries ?? run.queries,
            recency: run.plan.recency ?? false,
          },
          grounding: {
            only_fetched_sources_used:
              run.grounding.only_fetched_sources_used ?? true,
            untrusted_source_content:
              run.grounding.untrusted_source_content ?? true,
            snippet_only: run.grounding.snippet_only,
            links_only: run.grounding.links_only,
            mode: run.mode,
            searches_used: run.grounding.searches_used,
            pages_attempted: run.grounding.pages_attempted,
            gap_rounds_used: run.grounding.gap_rounds_used,
            elapsed_seconds: run.grounding.elapsed_seconds,
          },
        });
        setAnnouncement('Saved research run opened.');
      } catch (error) {
        if (
          requestId !== researchRunDetailRequestRef.current ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setResearchActionError(errorMessage(error));
      } finally {
        if (requestId === researchRunDetailRequestRef.current) {
          setOpeningResearchRunId(null);
        }
      }
    },
    [api, handleAccessError],
  );

  const searchResearch = useCallback(
    async (input: ResearchSearchInput): Promise<ResearchSearchResponse | null> => {
      setIsSearchingResearch(true);
      setResearchActionError(null);
      try {
        const payload = await api.researchSearch(input);
        setResearchSearchResult(payload);
        setAnnouncement(
          `Search returned ${payload.result_count} result(s).`,
        );
        await loadResearchStatus({ silent: true });
        return payload;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setResearchActionError(errorMessage(error));
        return null;
      } finally {
        setIsSearchingResearch(false);
      }
    },
    [api, handleAccessError, loadResearchStatus],
  );

  const readResearchUrl = useCallback(
    async (url: string): Promise<ResearchSource | null> => {
      setReadingResearchUrl(url);
      setResearchActionError(null);
      try {
        const payload = await api.researchRead(url);
        const source = payload.source;
        setResearchSources((previous) => {
          const exists = previous.some((item) => item.id === source.id);
          return exists
            ? previous.map((item) => (item.id === source.id ? source : item))
            : [source, ...previous];
        });
        setResearchSearchResult((previous) =>
          previous
            ? {
                ...previous,
                results: previous.results.map((item) =>
                  item.id === source.id ? source : item,
                ),
              }
            : previous,
        );
        selectedResearchSourceIdRef.current = source.id;
        setSelectedResearchSource(source);
        setResearchDetailStatus('ready');
        setResearchDetailError(null);
        if (source.status === 'fetched') {
          setSelectedResearchSourceIds((previous) =>
            previous.includes(source.id) ? previous : [...previous, source.id],
          );
        }
        setAnnouncement('Source fetched and extracted.');
        await loadResearchStatus({ silent: true });
        await loadResearchSources({ silent: true });
        return source;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setResearchActionError(errorMessage(error));
        if (error instanceof ApiError) {
          await loadResearchStatus({ silent: true });
          await loadResearchSources({ silent: true });
        }
        return null;
      } finally {
        setReadingResearchUrl(null);
      }
    },
    [api, handleAccessError, loadResearchSources, loadResearchStatus],
  );

  const selectResearchSource = useCallback(
    async (sourceId: string): Promise<void> => {
      const requestId = ++researchDetailRequestRef.current;
      selectedResearchSourceIdRef.current = sourceId;
      setResearchDetailStatus('loading');
      setResearchDetailError(null);
      setResearchActionError(null);
      try {
        const payload = await api.getResearchSource(sourceId);
        if (
          requestId !== researchDetailRequestRef.current ||
          selectedResearchSourceIdRef.current !== sourceId
        ) {
          return;
        }
        setSelectedResearchSource(payload.source);
        setResearchDetailStatus('ready');
        if (payload.source.status === 'fetched') {
          setSelectedResearchSourceIds((previous) =>
            previous.includes(sourceId)
              ? previous
              : [...previous, sourceId],
          );
        }
      } catch (error) {
        if (
          requestId !== researchDetailRequestRef.current ||
          selectedResearchSourceIdRef.current !== sourceId
        ) {
          return;
        }
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setResearchDetailError(errorMessage(error));
        setResearchDetailStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const clearSelectedResearchSource = useCallback(() => {
    researchDetailRequestRef.current += 1;
    selectedResearchSourceIdRef.current = null;
    setSelectedResearchSource(null);
    setResearchDetailStatus('idle');
    setResearchDetailError(null);
  }, []);

  const toggleResearchSourceSelection = useCallback(
    (sourceId: string): void => {
      const source =
        researchSources.find((item) => item.id === sourceId) ??
        researchSearchResult?.results.find((item) => item.id === sourceId) ??
        (selectedResearchSource?.id === sourceId
          ? selectedResearchSource
          : null);
      if (!source || source.status !== 'fetched') {
        return;
      }
      setSelectedResearchSourceIds((previous) =>
        previous.includes(sourceId)
          ? previous.filter((id) => id !== sourceId)
          : [...previous, sourceId],
      );
    },
    [researchSources, researchSearchResult, selectedResearchSource],
  );

  const synthesizeResearch = useCallback(
    async (question: string): Promise<ResearchSynthesisResponse | null> => {
      if (selectedResearchSourceIds.length === 0) {
        setResearchActionError(
          'Select at least one fetched source to synthesize.',
        );
        return null;
      }
      setIsSynthesizing(true);
      setResearchActionError(null);
      try {
        const payload = await api.synthesizeResearch({
          question: question.trim() ? question.trim() : null,
          source_ids: selectedResearchSourceIds,
        });
        setResearchSynthesis(payload);
        setAnnouncement('Research synthesis ready.');
        return payload;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setResearchActionError(errorMessage(error));
        return null;
      } finally {
        setIsSynthesizing(false);
      }
    },
    [api, handleAccessError, selectedResearchSourceIds],
  );

  const loadFileRoots = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++filesRequestRef.current;
      if (!silent) {
        setFileRootsStatus('loading');
        setFileRootsError(null);
      }
      try {
        const payload = await api.listFileRoots({ signal });
        if (requestId !== filesRequestRef.current || signal?.aborted) {
          return;
        }
        setFileRoots(payload);
        const preferred =
          payload.roots.find((root) => root.available) ?? payload.roots[0];
        setSelectedFileRootId((previous) => {
          if (previous && payload.roots.some((root) => root.id === previous)) {
            return previous;
          }
          return preferred?.id ?? '';
        });
        setFileRootsStatus('ready');
        setFileRootsError(null);
      } catch (error) {
        if (
          requestId !== filesRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setFileRootsError(errorMessage(error));
        setFileRootsStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadFileDirectory = useCallback(
    async (
      rootId: string,
      relativePath: string,
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++fileDirectoryRequestRef.current;
      if (!silent) {
        setFileDirectoryStatus('loading');
        setFileDirectoryError(null);
      }
      try {
        const payload = await api.listFiles({
          rootId,
          relativePath: relativePath || undefined,
          signal,
        });
        if (
          requestId !== fileDirectoryRequestRef.current ||
          signal?.aborted
        ) {
          return;
        }
        setFileDirectory(payload);
        setFileDirectoryStatus('ready');
        setFileDirectoryError(null);
      } catch (error) {
        if (
          requestId !== fileDirectoryRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setFileDirectoryError(errorMessage(error));
        setFileDirectoryStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const loadUploads = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++uploadsRequestRef.current;
      if (!silent) {
        setUploadsStatus('loading');
        setUploadsError(null);
      }
      try {
        const payload = await api.listUploads({ signal });
        if (requestId !== uploadsRequestRef.current || signal?.aborted) {
          return;
        }
        setUploads(payload.documents);
        setUploadTotal(payload.total);
        setUploadLibrary(payload.library);
        setUploadsStatus('ready');
        setUploadsError(null);
      } catch (error) {
        if (
          requestId !== uploadsRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setUploadsError(errorMessage(error));
        setUploadsStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const refreshSelectedUpload = useCallback(
    async (documentId: string): Promise<void> => {
      try {
        const payload = await api.getUpload(documentId);
        if (selectedDocumentIdRef.current === documentId) {
          setSelectedDocument(payload.document);
        }
      } catch {
        // Polling refreshes are best-effort; transient errors are ignored.
      }
    },
    [api],
  );

  const loadDocuments = useCallback(
    async (
      options: { silent?: boolean; signal?: AbortSignal } = {},
    ): Promise<void> => {
      const { silent = false, signal } = options;
      const requestId = ++documentsRequestRef.current;
      if (!silent) {
        setDocumentsStatus('loading');
        setDocumentsError(null);
      }
      try {
        const payload = await api.listDocuments({
          rootId: documentsRootFilter || undefined,
          signal,
        });
        if (requestId !== documentsRequestRef.current || signal?.aborted) {
          return;
        }
        setDocuments(payload.documents);
        setDocumentTotal(payload.total);
        setDocumentsStatus('ready');
        setDocumentsError(null);
      } catch (error) {
        if (
          requestId !== documentsRequestRef.current ||
          signal?.aborted ||
          isAbortError(error)
        ) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setDocumentsError(errorMessage(error));
        setDocumentsStatus('error');
      }
    },
    [api, documentsRootFilter, handleAccessError],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'files') {
      return;
    }
    const controller = new AbortController();
    void loadFileRoots({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, activeView, loadFileRoots]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'files') {
      return;
    }
    if (!selectedFileRootId) {
      return;
    }
    const controller = new AbortController();
    void loadFileDirectory(selectedFileRootId, fileRelativePath, {
      signal: controller.signal,
    });
    return () => controller.abort();
  }, [
    authStatus,
    activeView,
    selectedFileRootId,
    fileRelativePath,
    loadFileDirectory,
  ]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || activeView !== 'files') {
      return;
    }
    const controller = new AbortController();
    void loadDocuments({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, activeView, loadDocuments]);

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return;
    }
    const controller = new AbortController();
    void loadUploads({ signal: controller.signal });
    return () => controller.abort();
  }, [authStatus, loadUploads]);

  const hasPendingUploads = uploads.some(
    (item) => item.status === 'uploading' || item.status === 'processing',
  );
  const selectedUploadPending =
    selectedDocument?.source === 'upload' &&
    (selectedDocument.status === 'uploading' ||
      selectedDocument.status === 'processing');

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return;
    }
    if (!hasPendingUploads && !selectedUploadPending) {
      return;
    }
    const timer = window.setInterval(() => {
      void loadUploads({ silent: true });
      const selectedId = selectedDocumentIdRef.current;
      if (selectedUploadPending && selectedId) {
        void refreshSelectedUpload(selectedId);
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [
    authStatus,
    hasPendingUploads,
    selectedUploadPending,
    loadUploads,
    refreshSelectedUpload,
  ]);

  const clearFileActionError = useCallback(
    () => setFileActionError(null),
    [],
  );

  const refreshFileRoots = useCallback(() => {
    setFileActionError(null);
    void loadFileRoots();
  }, [loadFileRoots]);

  const refreshFileDirectory = useCallback(() => {
    setFileActionError(null);
    if (selectedFileRootId) {
      void loadFileDirectory(selectedFileRootId, fileRelativePath);
    }
  }, [fileRelativePath, loadFileDirectory, selectedFileRootId]);

  const selectFileRoot = useCallback((rootId: string): void => {
    setFileActionError(null);
    setSelectedFileRootId(rootId);
    setFileRelativePath('');
  }, []);

  const openFileDirectory = useCallback((relativePath: string): void => {
    setFileActionError(null);
    setFileRelativePath(relativePath);
  }, []);

  const refreshDocuments = useCallback(() => {
    setFileActionError(null);
    void loadDocuments();
  }, [loadDocuments]);

  const updateDocumentsRootFilter = useCallback((rootId: string): void => {
    setFileActionError(null);
    setDocumentsRootFilter(rootId);
  }, []);

  const processFile = useCallback(
    async (input: FileProcessInput): Promise<ProcessedDocument | null> => {
      setIsProcessingFile(true);
      setFileActionError(null);
      try {
        const payload = await api.processFile(input);
        setAnnouncement('File processed locally.');
        await loadDocuments({ silent: true });
        return payload.document;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setFileActionError(errorMessage(error));
        return null;
      } finally {
        setIsProcessingFile(false);
      }
    },
    [api, handleAccessError, loadDocuments],
  );

  const clearSelectedDocument = useCallback(() => {
    documentDetailRequestRef.current += 1;
    selectedDocumentIdRef.current = null;
    setSelectedDocument(null);
    setDocumentDetailStatus('idle');
    setDocumentDetailError(null);
    setDocumentAnalysis(null);
    setDocumentSummary(null);
  }, []);

  const selectDocument = useCallback(
    async (documentId: string): Promise<void> => {
      const requestId = ++documentDetailRequestRef.current;
      selectedDocumentIdRef.current = documentId;
      setDocumentDetailStatus('loading');
      setDocumentDetailError(null);
      setDocumentAnalysis(null);
      setDocumentSummary(null);
      setFileActionError(null);
      try {
        const payload = await api.getDocument(documentId);
        if (
          requestId !== documentDetailRequestRef.current ||
          selectedDocumentIdRef.current !== documentId
        ) {
          return;
        }
        setSelectedDocument(payload.document);
        setDocumentDetailStatus('ready');
      } catch (error) {
        if (
          requestId !== documentDetailRequestRef.current ||
          selectedDocumentIdRef.current !== documentId
        ) {
          return;
        }
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setDocumentDetailError(errorMessage(error));
        setDocumentDetailStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const searchDocuments = useCallback(
    async (input: DocumentSearchInput): Promise<DocumentSearchResponse | null> => {
      setIsSearchingDocuments(true);
      setFileActionError(null);
      try {
        const payload = await api.searchDocuments(input);
        setDocumentSearchResult(payload);
        setAnnouncement(`Found ${payload.count} matching processed document passage(s).`);
        return payload;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setFileActionError(errorMessage(error));
        return null;
      } finally {
        setIsSearchingDocuments(false);
      }
    },
    [api, handleAccessError],
  );

  const clearDocumentSearch = useCallback(() => {
    setDocumentSearchResult(null);
  }, []);

  const analyzeDocument = useCallback(
    async (
      input: DocumentAnalyzeInput,
    ): Promise<DocumentAnalysisResponse | null> => {
      setIsAnalyzingDocument(true);
      setFileActionError(null);
      try {
        const payload = await api.analyzeDocument(input);
        setDocumentAnalysis(payload);
        return payload;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setFileActionError(errorMessage(error));
        return null;
      } finally {
        setIsAnalyzingDocument(false);
      }
    },
    [api, handleAccessError],
  );

  const summarizeDocument = useCallback(
    async (
      input: DocumentSummarizeInput,
    ): Promise<DocumentSummaryResponse | null> => {
      setIsSummarizingDocument(true);
      setFileActionError(null);
      try {
        const payload = await api.summarizeDocument(input);
        setDocumentSummary(payload);
        setAnnouncement(
          payload.mode === 'external'
            ? 'External document summary ready.'
            : 'Local extractive summary ready.',
        );
        return payload;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setFileActionError(errorMessage(error));
        return null;
      } finally {
        setIsSummarizingDocument(false);
      }
    },
    [api, handleAccessError],
  );

  const deleteDocument = useCallback(
    async (documentId: string): Promise<boolean> => {
      setIsDeletingDocumentId(documentId);
      setFileActionError(null);
      try {
        const response = await api.deleteDocument(documentId, true);
        if (selectedDocumentIdRef.current === documentId) {
          clearSelectedDocument();
        }
        setAnnouncement(
          response.source === 'upload' || response.stored_original_removed
            ? 'Uploaded document deleted, including the stored original and search index.'
            : 'Processed document record deleted. The original file was not modified.',
        );
        await Promise.all([
          loadDocuments({ silent: true }),
          loadUploads({ silent: true }),
        ]);
        return true;
      } catch (error) {
        if (isAbortError(error)) {
          return false;
        }
        if (handleAccessError(error)) {
          return false;
        }
        setFileActionError(errorMessage(error));
        return false;
      } finally {
        setIsDeletingDocumentId(null);
      }
    },
    [api, clearSelectedDocument, handleAccessError, loadDocuments, loadUploads],
  );

  const uploadDocument = useCallback(
    async (file: File): Promise<ProcessedDocumentDetail | null> => {
      setIsUploadingDocuments(true);
      setFileActionError(null);
      setComposerUploadError(null);
      try {
        const payload = await api.uploadDocument(file);
        setUploads((current) => [
          payload.document,
          ...current.filter((item) => item.id !== payload.document.id),
        ]);
        setUploadsStatus('ready');
        setSelectedDocument(payload.document);
        selectedDocumentIdRef.current = payload.document.id;
        setDocumentDetailStatus('ready');
        setDocumentDetailError(null);
        setDocumentAnalysis(null);
        setDocumentSummary(null);
        setAnnouncement(
          payload.deduplicated
            ? 'This file is already in your document library.'
            : 'Document uploaded. Local processing has started.',
        );
        await Promise.all([
          loadUploads({ silent: true }),
          loadDocuments({ silent: true }),
        ]);
        return payload.document;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        const message = errorMessage(error);
        setFileActionError(message);
        setComposerUploadError(message);
        return null;
      } finally {
        setIsUploadingDocuments(false);
      }
    },
    [api, handleAccessError, loadDocuments, loadUploads],
  );

  const selectUpload = useCallback(
    async (documentId: string): Promise<void> => {
      const requestId = ++documentDetailRequestRef.current;
      selectedDocumentIdRef.current = documentId;
      setDocumentDetailStatus('loading');
      setDocumentDetailError(null);
      setDocumentAnalysis(null);
      setDocumentSummary(null);
      setFileActionError(null);
      try {
        const payload = await api.getUpload(documentId);
        if (
          requestId !== documentDetailRequestRef.current ||
          selectedDocumentIdRef.current !== documentId
        ) {
          return;
        }
        setSelectedDocument(payload.document);
        setDocumentDetailStatus('ready');
      } catch (error) {
        if (
          requestId !== documentDetailRequestRef.current ||
          selectedDocumentIdRef.current !== documentId
        ) {
          return;
        }
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        setDocumentDetailError(errorMessage(error));
        setDocumentDetailStatus('error');
      }
    },
    [api, handleAccessError],
  );

  const refreshUploads = useCallback(() => {
    setFileActionError(null);
    void loadUploads();
  }, [loadUploads]);

  const searchUploads = useCallback(
    async (
      input: UploadChunkSearchInput,
    ): Promise<UploadChunkSearchResponse | null> => {
      setIsSearchingUploads(true);
      setFileActionError(null);
      try {
        if (!api.searchUploads) {
          throw new Error('Upload search is not available.');
        }
        const payload = await api.searchUploads(input);
        setUploadSearchResult(payload);
        setAnnouncement(
          `Found ${payload.count} matching uploaded document passage(s).`,
        );
        return payload;
      } catch (error) {
        if (isAbortError(error)) {
          return null;
        }
        if (handleAccessError(error)) {
          return null;
        }
        setFileActionError(errorMessage(error));
        return null;
      } finally {
        setIsSearchingUploads(false);
      }
    },
    [api, handleAccessError],
  );

  const clearUploadSearch = useCallback(() => {
    setUploadSearchResult(null);
  }, []);

  const updateComposerDraft = useCallback((value: string) => {
    setComposerDraft(value);
  }, []);

  useEffect(() => {
    if (!activeConversationId || !api.saveDraft) {
      return;
    }
    if (draftSaveTimerRef.current !== null) {
      window.clearTimeout(draftSaveTimerRef.current);
    }
    const conversationId = activeConversationId;
    draftSaveTimerRef.current = window.setTimeout(() => {
      draftSaveTimerRef.current = null;
      if (activeConversationRef.current !== conversationId) {
        return;
      }
      void api.saveDraft?.(conversationId, composerDraft).catch(() => undefined);
    }, 500);
    return () => {
      if (draftSaveTimerRef.current !== null) {
        window.clearTimeout(draftSaveTimerRef.current);
        draftSaveTimerRef.current = null;
      }
    };
  }, [api, activeConversationId, composerDraft]);

  useEffect(() => {
    if (!activeConversationId || !api.getDraft) {
      return;
    }
    let cancelled = false;
    const conversationId = activeConversationId;
    void api
      .getDraft(conversationId)
      .then((draft) => {
        if (cancelled || activeConversationRef.current !== conversationId) {
          return;
        }
        setComposerDraft(draft?.content ?? '');
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [api, activeConversationId]);

  const saveScrollOffset = useCallback(
    (offset: number) => {
      const conversationId = activeConversationRef.current;
      if (!conversationId || !api.saveUiState) {
        return;
      }
      const bounded = Math.max(0, Math.min(Math.round(offset), 5_000_000));
      uiStateRef.current = {
        ...uiStateRef.current,
        last_conversation_id: conversationId,
        scroll_offsets: {
          ...uiStateRef.current.scroll_offsets,
          [conversationId]: bounded,
        },
      };
      if (scrollSaveTimerRef.current !== null) {
        window.clearTimeout(scrollSaveTimerRef.current);
      }
      scrollSaveTimerRef.current = window.setTimeout(() => {
        scrollSaveTimerRef.current = null;
        void api.saveUiState?.(uiStateRef.current).catch(() => undefined);
      }, 800);
    },
    [api],
  );

  const followStreamingMessage = useCallback(
    async (conversationId: string, assistantId: string): Promise<void> => {
      if (!api.reattachMessageEvents) {
        return;
      }
      const controller = new AbortController();
      streamAbortRef.current = controller;
      activeStreamRef.current = { conversationId, assistantId };
      busyRef.current = true;
      setIsStreaming(true);
      setMessages((previous) =>
        previous.map((message) =>
          message.id === assistantId
            ? { ...message, content: '', status: 'streaming' }
            : message,
        ),
      );
      const deltaCoalescer = new DeltaCoalescer((delta) => {
        if (activeConversationRef.current !== conversationId) {
          return;
        }
        const updatedAt = new Date().toISOString();
        setMessages((previous) =>
          previous.map((message) =>
            message.id === assistantId
              ? {
                  ...message,
                  content: message.content + delta,
                  updated_at: updatedAt,
                }
              : message,
          ),
        );
      });
      try {
        await api.reattachMessageEvents(conversationId, assistantId, {
          signal: controller.signal,
          onEvent: (event) => {
            if (activeConversationRef.current !== conversationId) {
              return;
            }
            if (event.type !== 'delta') {
              deltaCoalescer.flush();
            }
            switch (event.type) {
              case 'start':
                activeStreamRef.current = {
                  conversationId,
                  assistantId: event.assistant_message_id,
                };
                break;
              case 'delta':
                deltaCoalescer.push(event.text);
                break;
              case 'sources':
                setMessages((previous) =>
                  previous.map((message) =>
                    message.id === assistantId
                      ? {
                          ...message,
                          sources: mergeToolSources(message.sources, event.sources),
                        }
                      : message,
                  ),
                );
                break;
              case 'notice':
                setMessages((previous) =>
                  previous.map((message) =>
                    message.id === assistantId
                      ? { ...message, notice: event.message }
                      : message,
                  ),
                );
                break;
              case 'done':
                setMessages((previous) =>
                  previous.map((message) =>
                    message.id === assistantId
                      ? event.assistant_message
                      : message,
                  ),
                );
                setAnnouncement('Response complete.');
                break;
              case 'error':
                setMessages((previous) =>
                  previous.map((message) =>
                    message.id === assistantId
                      ? { ...event.assistant_message, notice: event.message }
                      : message,
                  ),
                );
                setChatError({
                  message: event.message,
                  code: event.code,
                  canReload: true,
                });
                break;
              case 'cancelled':
                setMessages((previous) =>
                  previous.map((message) =>
                    message.id === assistantId
                      ? event.assistant_message
                      : message,
                  ),
                );
                setAnnouncement('Generation stopped.');
                break;
              default:
                break;
            }
          },
        });
        deltaCoalescer.flush();
      } catch (error) {
        deltaCoalescer.flush();
        if (!isAbortError(error) && !handleAccessError(error)) {
          void api
            .getMessages(conversationId)
            .then((result) => {
              if (activeConversationRef.current === conversationId) {
                setMessages(result.messages);
              }
            })
            .catch(() => undefined);
        }
      } finally {
        deltaCoalescer.flush();
        if (streamAbortRef.current === controller) {
          streamAbortRef.current = null;
          activeStreamRef.current = null;
          busyRef.current = false;
          setIsStreaming(false);
        }
      }
    },
    [api, handleAccessError],
  );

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
        const running = result.messages.find(
          (message) =>
            message.role === 'assistant' && message.status === 'streaming',
        );
        if (running && api.reattachMessageEvents) {
          void followStreamingMessage(conversationId, running.id);
        }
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
    [api, handleAccessError, followStreamingMessage],
  );

  const resolveToolApproval = useCallback(
    async (
      approvalId: string,
      action: 'approve' | 'reject' | 'execute',
    ): Promise<void> => {
      if (approvalBusyRef.current) {
        return;
      }
      approvalBusyRef.current = approvalId;
      setApprovalBusyId(approvalId);
      setApprovalActionError(null);
      try {
        const response =
          action === 'approve'
            ? await api.approveToolApproval(approvalId)
            : action === 'reject'
              ? await api.rejectToolApproval(approvalId)
              : await api.executeToolApproval(approvalId);
        const approval = response.approval;
        setToolApprovals((previous) => {
          const exists = previous.some((item) => item.id === approval.id);
          return exists
            ? previous.map((item) => (item.id === approval.id ? approval : item))
            : [approval, ...previous];
        });
        setMessages((previous) => applyApprovalToMessages(previous, approval));
        setAnnouncement(
          action === 'approve'
            ? 'Tool action approved.'
            : action === 'reject'
              ? 'Tool action rejected.'
              : 'Approved tool action executed.',
        );
        if (action !== 'approve') {
          const conversationId = activeConversationRef.current;
          if (conversationId) {
            await loadMessages(conversationId, false);
          }
        }
        if (action === 'execute') {
          if (response.activity) {
            presentActivity(response.activity);
          } else {
            void syncActivity();
          }
        }
        await loadToolApprovals({ silent: true });
      } catch (error) {
        if (isAbortError(error)) {
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        const message = errorMessage(error);
        setApprovalActionError(message);
        setAnnouncement(`Tool approval action failed: ${message}`);
      } finally {
        approvalBusyRef.current = null;
        setApprovalBusyId(null);
      }
    },
    [api, handleAccessError, loadMessages, loadToolApprovals, presentActivity, syncActivity],
  );

  const expireToolApproval = useCallback(
    async (approvalId: string): Promise<void> => {
      dismissedApprovalsRef.current.add(approvalId);
      setToolApprovals((previous) =>
        previous.filter((item) => item.id !== approvalId),
      );

      const approval = toolApprovals.find((item) => item.id === approvalId);
      if (
        !approval ||
        (approval.status !== 'pending' && approval.status !== 'failed')
      ) {
        return;
      }

      try {
        await api.rejectToolApproval(approvalId);
        const conversationId = activeConversationRef.current;
        if (conversationId) {
          await loadMessages(conversationId, false);
        }
        await loadToolApprovals({ silent: true });
      } catch (error) {
        if (isAbortError(error) || handleAccessError(error)) {
          return;
        }
      }
    },
    [
      api,
      activeConversationRef,
      loadMessages,
      loadToolApprovals,
      handleAccessError,
      toolApprovals,
    ],
  );

  const toggleToolsEnabled = useCallback(() => {
    setToolsEnabled((previous) => !previous);
  }, []);

  const abortActiveStream = useCallback(() => {
    operationRef.current += 1;
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    busyRef.current = false;
    setIsStreaming(false);
    setIsStarting(false);
    stopVoiceResources(true);
    resetVoiceUi();
  }, [resetVoiceUi, stopVoiceResources]);

  const ensureVoicePlayback = useCallback((): VoicePlayback => {
    if (!voicePlaybackRef.current) {
      voicePlaybackRef.current = new VoicePlayback({
        onIdle: () => {
          finishVoiceIfReadyRef.current();
        },
        onError: () => {
          setVoiceNotice(
            'Some spoken audio could not be played. The assistant reply is shown in the conversation.',
          );
        },
      });
    }
    return voicePlaybackRef.current;
  }, []);

  const finishVoiceIfReady = useCallback(
    (operation?: number) => {
      const currentOperation = operation ?? voiceOperationRef.current;
      if (currentOperation !== voiceOperationRef.current) {
        return;
      }
      if (!voiceAwaitingPlaybackRef.current) {
        return;
      }
      const playback = voicePlaybackRef.current;
      if (playback && !playback.isIdle) {
        return;
      }
      voiceAwaitingPlaybackRef.current = false;
      voiceSessionIdRef.current = null;
      setVoiceLevel(0);
      setVoiceTranscript(null);
      updateVoiceState('idle');
      setAnnouncement('Voice response complete.');
    },
    [updateVoiceState],
  );
  finishVoiceIfReadyRef.current = finishVoiceIfReady;

  const sendVoiceAudio = useCallback(
    async (operation: number, audio: Blob): Promise<void> => {
      if (operation !== voiceOperationRef.current) {
        return;
      }
      const controller = new AbortController();
      voiceAbortRef.current = controller;
      const playback = ensureVoicePlayback();
      if (!playback.isIdle) {
        playback.stop();
      }
      let terminal = false;
      let completed = false;
      let turnStarted = false;
      let optimisticUserId: string | null = null;
      let assistantId: string | null = null;
      const targetConversation = activeConversationRef.current;
      const taskCategory = selectedTaskCategory;
      voiceAwaitingPlaybackRef.current = false;
      voiceAssistantMessageRef.current = null;

      const discardOptimistic = () => {
        if (!turnStarted && optimisticUserId) {
          const id = optimisticUserId;
          optimisticUserId = null;
          setMessages((previous) => previous.filter((message) => message.id !== id));
        }
      };
      voiceDiscardOptimisticRef.current = discardOptimistic;

      const ensureConversation = (conversationId: string, transcriptText: string) => {
        if (activeConversationRef.current !== conversationId) {
          activeConversationRef.current = conversationId;
          setActiveConversationId(conversationId);
          setPendingModelKey(null);
          setMessages([]);
          setMessagesStatus('ready');
          setMessagesError(null);
        }
        setConversations((previous) => {
          if (previous.some((conversation) => conversation.id === conversationId)) {
            return previous;
          }
          const nowIso = new Date().toISOString();
          return sortConversations([
            {
              id: conversationId,
              title: deriveConversationTitle(transcriptText),
              override_model_key: null,
              created_at: nowIso,
              updated_at: nowIso,
            },
            ...previous,
          ]);
        });
      };

      const deltaCoalescer = new DeltaCoalescer((delta) => {
        if (operation !== voiceOperationRef.current || !assistantId) {
          return;
        }
        const id = assistantId;
        const updatedAt = new Date().toISOString();
        setMessages((previous) =>
          previous.map((message) =>
            message.id === id
              ? {
                  ...message,
                  content: message.content + delta,
                  updated_at: updatedAt,
                }
              : message,
          ),
        );
      });

      const handleEvent = (event: VoiceStreamEvent): void => {
        if (operation !== voiceOperationRef.current) {
          return;
        }
        if (event.type !== 'assistant') {
          deltaCoalescer.flush();
        }
        switch (event.type) {
          case 'session':
            voiceSessionIdRef.current = event.session_id;
            setVoiceTtsMode(event.tts.mode);
            break;
          case 'state':
            if (event.state === 'transcribing') {
              updateVoiceState('transcribing');
            } else if (event.state === 'thinking') {
              updateVoiceState('thinking');
            } else if (event.state === 'speaking') {
              updateVoiceState('speaking');
            }
            break;
          case 'transcript': {
            setVoiceTranscript(event.text);
            ensureConversation(event.conversation_id, event.text);
            if (!turnStarted && !optimisticUserId) {
              optimisticUserId = `local-voice-user-${operation}`;
              const timestamp = new Date().toISOString();
              const optimisticMessage: Message = {
                id: optimisticUserId,
                conversation_id: event.conversation_id,
                role: 'user',
                content: event.text,
                status: 'complete',
                created_at: timestamp,
                updated_at: timestamp,
              };
              setMessages((previous) =>
                previous.some((message) => message.id === optimisticUserId)
                  ? previous
                  : [...previous, optimisticMessage],
              );
            }
            setAnnouncement('Voice transcript ready.');
            break;
          }
          case 'turn': {
            ensureConversation(event.conversation_id, event.user_message.content);
            const temporaryId = optimisticUserId;
            optimisticUserId = null;
            turnStarted = true;
            assistantId = event.assistant_message.id;
            voiceAssistantMessageRef.current = assistantId;
            setMessages((previous) => {
              let next = previous;
              if (temporaryId && next.some((message) => message.id === temporaryId)) {
                next = next.map((message) =>
                  message.id === temporaryId ? event.user_message : message,
                );
              } else if (
                !next.some((message) => message.id === event.user_message.id)
              ) {
                next = [...next, event.user_message];
              }
              if (
                !next.some((message) => message.id === event.assistant_message.id)
              ) {
                next = [...next, event.assistant_message];
              }
              return next;
            });
            updateConversationAfterSend(event.conversation_id, event.user_message.content);
            break;
          }
          case 'assistant': {
            assistantId = event.assistant_message_id;
            voiceAssistantMessageRef.current = assistantId;
            deltaCoalescer.push(event.delta);
            break;
          }
          case 'speech':
            if (voiceStateRef.current !== 'speaking') {
              updateVoiceState('speaking');
            }
            if (event.kind === 'browser') {
              playback.enqueue({
                kind: 'browser',
                text: event.text,
                voice: event.voice,
              });
            } else {
              playback.enqueue({
                kind: 'server',
                mediaType: event.media_type,
                audioBase64: event.audio_base64,
              });
            }
            break;
          case 'done': {
            terminal = true;
            completed = true;
            voiceSessionIdRef.current = null;
            voiceAssistantMessageRef.current = null;
            voiceAwaitingPlaybackRef.current = true;
            if (event.timings) {
              setVoiceTimings(event.timings);
            }
            if (event.speech_error) {
              setVoiceNotice(
                'Spoken audio was unavailable; the assistant reply is shown in the conversation.',
              );
            }
            setMessages((previous) => {
              if (previous.some((message) => message.id === event.assistant_message.id)) {
                return previous.map((message) =>
                  message.id === event.assistant_message.id
                    ? event.assistant_message
                    : message,
                );
              }
              return [...previous, event.assistant_message];
            });
            setAnnouncement('Reply complete.');
            finishVoiceIfReady(operation);
            break;
          }
          case 'error': {
            terminal = true;
            voiceAwaitingPlaybackRef.current = false;
            voiceSessionIdRef.current = null;
            voiceAssistantMessageRef.current = null;
            discardOptimistic();
            if (event.assistant_message) {
              const failedMessage = { ...event.assistant_message, notice: event.message };
              setMessages((previous) =>
                previous.some((message) => message.id === failedMessage.id)
                  ? previous.map((message) =>
                      message.id === failedMessage.id ? failedMessage : message,
                    )
                  : [...previous, failedMessage],
              );
            } else if (assistantId) {
              const id = assistantId;
              setMessages((previous) =>
                previous.map((message) =>
                  message.id === id
                    ? { ...message, status: 'error', notice: event.message }
                    : message,
                ),
              );
            }
            setVoiceError(event.message);
            setVoiceTranscript(null);
            setVoiceLevel(0);
            updateVoiceState('error');
            setAnnouncement(`Voice request failed: ${event.message}`);
            voiceDiscardOptimisticRef.current = null;
            break;
          }
          case 'cancelled': {
            terminal = true;
            voiceAwaitingPlaybackRef.current = false;
            voiceSessionIdRef.current = null;
            voiceAssistantMessageRef.current = null;
            discardOptimistic();
            if (event.assistant_message) {
              const cancelledMessage = event.assistant_message;
              setMessages((previous) =>
                previous.some((message) => message.id === cancelledMessage.id)
                  ? previous.map((message) =>
                      message.id === cancelledMessage.id ? cancelledMessage : message,
                    )
                  : [...previous, cancelledMessage],
              );
            }
            const reason = event.reason ?? 'cancelled';
            const notice =
              reason === 'timeout'
                ? 'Voice turn timed out.'
                : 'Voice turn cancelled.';
            playback.stop();
            setVoiceNotice(notice);
            setVoiceError(null);
            setVoiceTranscript(null);
            setVoiceLevel(0);
            updateVoiceState('idle');
            setAnnouncement(notice);
            voiceDiscardOptimisticRef.current = null;
            break;
          }
        }
      };

      try {
        await api.streamVoiceTurn({
          audio,
          conversationId: targetConversation,
          taskCategory,
          signal: controller.signal,
          onEvent: handleEvent,
        });
        deltaCoalescer.flush();
        if (operation !== voiceOperationRef.current) {
          return;
        }
        if (!terminal) {
          const message =
            'The voice response stream ended before the reply was complete.';
          discardOptimistic();
          if (assistantId) {
            const id = assistantId;
            setMessages((previous) =>
              previous.map((item) =>
                item.id === id
                  ? { ...item, status: 'error', notice: message }
                  : item,
              ),
            );
          }
          setVoiceError(message);
          setVoiceTranscript(null);
          setVoiceLevel(0);
          updateVoiceState('error');
          setAnnouncement(`Voice request failed: ${message}`);
        }
      } catch (error) {
        deltaCoalescer.flush();
        if (operation !== voiceOperationRef.current) {
          return;
        }
        if (isAbortError(error)) {
          discardOptimistic();
          voiceAssistantMessageRef.current = null;
          voiceAwaitingPlaybackRef.current = false;
          setVoiceTranscript(null);
          setVoiceLevel(0);
          updateVoiceState('idle');
          setAnnouncement('Voice turn cancelled.');
          return;
        }
        if (handleAccessError(error)) {
          return;
        }
        const message = errorMessage(error);
        discardOptimistic();
        voiceAssistantMessageRef.current = null;
        if (assistantId) {
          const id = assistantId;
          setMessages((previous) =>
            previous.map((item) =>
              item.id === id
                ? { ...item, status: 'error', notice: message }
                : item,
            ),
          );
        }
        setVoiceError(message);
        setVoiceTranscript(null);
        setVoiceLevel(0);
        updateVoiceState('error');
        setAnnouncement(`Voice request failed: ${message}`);
      } finally {
        deltaCoalescer.flush();
        if (voiceAbortRef.current === controller) {
          voiceAbortRef.current = null;
        }
        if (operation === voiceOperationRef.current) {
          voiceDiscardOptimisticRef.current = null;
          if (terminal && !completed) {
            voiceAwaitingPlaybackRef.current = false;
          }
          void loadIntelligence({ silent: true });
        }
      }
    },
    [
      api,
      ensureVoicePlayback,
      finishVoiceIfReady,
      handleAccessError,
      loadIntelligence,
      selectedTaskCategory,
      updateConversationAfterSend,
      updateVoiceState,
    ],
  );

  const finishVoiceCapture = useCallback(
    async (operation: number): Promise<void> => {
      if (operation !== voiceOperationRef.current) {
        return;
      }
      if (voiceStateRef.current !== 'listening') {
        return;
      }
      const recorder = voiceRecorderRef.current;
      if (!recorder) {
        return;
      }
      voiceRecorderRef.current = null;
      updateVoiceState('transcribing');
      setVoiceLevel(0);
      setVoiceTranscript(null);
      setAnnouncement('Transcribing voice input.');
      let blob: Blob;
      try {
        blob = await recorder.stop();
      } catch (error) {
        recorder.dispose();
        if (operation !== voiceOperationRef.current) {
          return;
        }
        const message =
          error instanceof Error
            ? error.message
            : 'No audio was recorded. Try speaking again.';
        setVoiceError(message);
        setVoiceTranscript(null);
        setVoiceLevel(0);
        updateVoiceState('error');
        setAnnouncement(`Voice input failed: ${message}`);
        return;
      }
      recorder.dispose();
      if (operation !== voiceOperationRef.current) {
        return;
      }
      await sendVoiceAudio(operation, blob);
    },
    [sendVoiceAudio, updateVoiceState],
  );
  finishVoiceCaptureRef.current = finishVoiceCapture;

  const beginVoiceCapture = useCallback(async (): Promise<void> => {
    if (!canUseVoice) {
      return;
    }
    const operation = ++voiceOperationRef.current;
    if (bargeInTimerRef.current !== null) {
      window.clearTimeout(bargeInTimerRef.current);
      bargeInTimerRef.current = null;
    }
    setVoiceError(null);
    setVoiceNotice(null);
    setVoiceTranscript(null);
    setVoiceLevel(0);
    setVoiceTtsMode(null);
    setVoiceTimings(null);
    voiceAwaitingPlaybackRef.current = false;
    voiceSessionIdRef.current = null;

    if (api.mode === 'live') {
      const support = getVoiceCaptureSupport();
      if (!support.supported) {
        const message =
          support.reason ?? 'Microphone capture is unavailable in this browser.';
        setVoiceError(message);
        updateVoiceState('error');
        setAnnouncement(`Voice input failed: ${message}`);
        return;
      }
    }

    updateVoiceState('permission_request');
    setAnnouncement(
      api.mode === 'demo'
        ? 'Preparing synthetic voice input.'
        : 'Requesting microphone permission.',
    );

    let recorder: VoiceRecorder;
    try {
      recorder = createVoiceRecorder(api.mode, {
        maxDurationMs: DEFAULT_MAX_RECORDING_SECONDS * 1000,
        callbacks: {
          onLevel: (level) => {
            if (voiceOperationRef.current === operation) {
              setVoiceLevel(level);
            }
          },
          onAutoStop: () => {
            void finishVoiceCaptureRef.current(operation);
          },
        },
      });
      voiceRecorderRef.current = recorder;
      await recorder.start();
    } catch (error) {
      if (voiceOperationRef.current !== operation) {
        return;
      }
      const current = voiceRecorderRef.current;
      voiceRecorderRef.current = null;
      if (current) {
        void current.cancel();
      }
      if (isAbortError(error)) {
        updateVoiceState('idle');
        return;
      }
      const message = voiceCaptureErrorMessage(error);
      setVoiceError(message);
      setVoiceTranscript(null);
      setVoiceLevel(0);
      updateVoiceState('error');
      setAnnouncement(`Voice input failed: ${message}`);
      return;
    }

    if (voiceOperationRef.current !== operation) {
      void recorder.cancel();
      return;
    }
    updateVoiceState('listening');
    setAnnouncement(
      api.mode === 'demo'
        ? 'Synthetic voice recording started. Press the button again to send.'
        : 'Listening. Press the microphone button again to send.',
    );
  }, [api.mode, canUseVoice, updateVoiceState]);

  const cancelVoiceInput = useCallback(() => {
    const state = voiceStateRef.current;
    const wasActive = state !== 'idle' && state !== 'error';
    markVoiceReplyInterrupted();
    stopVoiceResources(true);
    updateVoiceState('idle');
    setVoiceLevel(0);
    setVoiceTranscript(null);
    if (wasActive) {
      setVoiceError(null);
      setVoiceNotice('Voice turn cancelled.');
      setAnnouncement('Voice turn cancelled.');
    } else {
      setVoiceError(null);
      setVoiceNotice(null);
      setAnnouncement('Voice error dismissed.');
    }
  }, [markVoiceReplyInterrupted, stopVoiceResources, updateVoiceState]);

  const dismissVoiceError = useCallback(() => {
    setVoiceError(null);
    if (voiceStateRef.current === 'error') {
      updateVoiceState('idle');
    }
  }, [updateVoiceState]);

  const onVoicePress = useCallback(() => {
    const state = voiceStateRef.current;
    if (state === 'listening') {
      void finishVoiceCaptureRef.current(voiceOperationRef.current);
      return;
    }
    if (state === 'permission_request') {
      cancelVoiceInput();
      return;
    }
    if (
      state === 'transcribing' ||
      state === 'thinking' ||
      state === 'speaking'
    ) {
      const canBargeIn = canUseVoice;
      markVoiceReplyInterrupted();
      stopVoiceResources(true);
      setVoiceLevel(0);
      setVoiceTranscript(null);
      setVoiceNotice('Interrupted ATHENA.');
      if (canBargeIn) {
        updateVoiceState('interrupted');
        setAnnouncement('Interrupted. Starting a new voice recording.');
        bargeInTimerRef.current = window.setTimeout(() => {
          bargeInTimerRef.current = null;
          if (voiceStateRef.current === 'interrupted') {
            void beginVoiceCapture();
          }
        }, 0);
      } else {
        updateVoiceState('idle');
        setAnnouncement('Voice response interrupted.');
      }
      return;
    }
    if (state === 'idle' || state === 'error' || state === 'interrupted') {
      if (!canUseVoice) {
        return;
      }
      void beginVoiceCapture();
    }
  }, [
    beginVoiceCapture,
    cancelVoiceInput,
    canUseVoice,
    markVoiceReplyInterrupted,
    stopVoiceResources,
    updateVoiceState,
  ]);

  useEffect(() => {
    return () => {
      streamAbortRef.current?.abort();
      stopVoiceResources(true, false);
      voicePlaybackRef.current?.dispose();
    };
  }, [stopVoiceResources]);

  const selectConversation = useCallback(
    (conversationId: string, options: { messageId?: string } = {}) => {
      setSidebarOpen(false);
      setActiveView('chat');
      setJumpMessageId(options.messageId ?? null);
      if (activeConversationRef.current === conversationId) {
        return;
      }
      abortActiveStream();
      activeConversationRef.current = conversationId;
      setActiveConversationId(conversationId);
      setComposerDraft('');
      setMessages([]);
      setMessagesStatus('loading');
      setMessagesError(null);
      setChatError(null);
      setPendingModelKey(null);
      setOverrideError(null);
      uiStateRef.current = {
        ...uiStateRef.current,
        last_conversation_id: conversationId,
      };
      if (uiStateLoadedRef.current && api.saveUiState) {
        void api.saveUiState(uiStateRef.current).catch(() => undefined);
      }
      void loadMessages(conversationId, true);
    },
    [abortActiveStream, api, loadMessages],
  );

  const openConversationAtMessage = useCallback(
    (conversationId: string, messageId: string) => {
      selectConversation(conversationId, { messageId });
    },
    [selectConversation],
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
    setJumpMessageId(null);
    setActiveConversationId(null);
    setComposerDraft('');
    setPendingImages([]);
    setImageError(null);
    setImageHint(null);
    setMessages([]);
    setMessagesStatus('idle');
    uiStateRef.current = { ...uiStateRef.current, last_conversation_id: null };
    if (uiStateLoadedRef.current && api.saveUiState) {
      void api.saveUiState(uiStateRef.current).catch(() => undefined);
    }
    setMessagesError(null);
    setChatError(null);
    setPendingModelKey(null);
    setOverrideError(null);
    setSidebarOpen(false);
    setActiveView('chat');
    setFocusComposerNonce((nonce) => nonce + 1);
  }, [abortActiveStream, api]);

  // Restore handoff state from the server (never localStorage).
  useEffect(() => {
    if (
      authStatus !== 'authenticated' ||
      conversationsStatus !== 'ready' ||
      uiStateLoadedRef.current ||
      !api.getUiState
    ) {
      return;
    }
    uiStateLoadedRef.current = true;
    let cancelled = false;
    const uiStateSession = uiStateSessionRef.current;
    void api
      .getUiState()
      .then((state) => {
        if (cancelled) {
          return;
        }
        uiStateRef.current = state;
        if (state.active_space_id) {
          activeSpaceRef.current = state.active_space_id;
          setActiveSpaceId(state.active_space_id);
        }
        const lastId = state.last_conversation_id;
        if (
          lastId &&
          !activeConversationRef.current &&
          conversations.some((conversation) => conversation.id === lastId)
        ) {
          selectConversation(lastId);
        }
      })
      .catch(() => undefined)
      .finally(() => {
        if (uiStateSessionRef.current === uiStateSession) {
          setUiStateResolved(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [api, authStatus, conversations, conversationsStatus, selectConversation]);

  useEffect(() => {
    if (
      authStatus !== 'authenticated' ||
      settingsStatus !== 'ready' ||
      defaultViewAppliedRef.current
    ) {
      return;
    }
    if (api.getUiState && !uiStateResolved) {
      return;
    }
    defaultViewAppliedRef.current = true;
    if (navigatedRef.current) {
      return;
    }
    if (
      settingsPreferences.default_view === 'chat' &&
      !activeConversationRef.current
    ) {
      setActiveView('chat');
    }
  }, [
    api,
    authStatus,
    settingsPreferences.default_view,
    settingsStatus,
    uiStateResolved,
  ]);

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
      await unsubscribeBrowserFromPush();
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
        await unsubscribeBrowserFromPush();
        resetWorkspace();
        setAuthStatus('unauthenticated');
        return;
      }
      setLogoutError(errorMessage(error));
    } finally {
      setIsLoggingOut(false);
    }
  }, [api, resetWorkspace]);
  const sendMessage = useCallback(
    async (rawContent: string): Promise<void> => {
      const content = rawContent.trim();
      if (
        !content ||
        busyRef.current ||
        !canChat ||
        (voiceStateRef.current !== 'idle' && voiceStateRef.current !== 'error')
      ) {
        return;
      }

      busyRef.current = true;
      const operation = ++operationRef.current;
      const taskCategory = selectedTaskCategory;
      const pendingOverride = pendingModelKey;
      const requestKey = createIdempotencyKey();
      const pendingImageIds = pendingImages
        .filter((item) => item.status === 'ready' && item.imageId)
        .map((item) => item.imageId as string);
      setChatError(null);
      setLogoutError(null);
      setComposerDraft('');
      if (pendingImageIds.length > 0) {
        setPendingImages([]);
        setImageError(null);
        setImageHint(null);
      }
      if (draftSaveTimerRef.current !== null) {
        window.clearTimeout(draftSaveTimerRef.current);
        draftSaveTimerRef.current = null;
      }

      let conversationId = activeConversationRef.current;
      let createdConversation = false;

      setIsStarting(true);
      try {
        if (!conversationId) {
          const created = activeSpaceRef.current
            ? await api.createConversation(undefined, {
                spaceId: activeSpaceRef.current,
              })
            : await api.createConversation();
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

      if (pendingOverride) {
        try {
          const updated = await api.setConversationOverride(
            conversationId,
            pendingOverride,
          );
          if (operationRef.current !== operation) {
            return;
          }
          setConversations((previous) =>
            sortConversations(
              previous.map((conversation) =>
                conversation.id === conversationId ? updated : conversation,
              ),
            ),
          );
          setPendingModelKey((current) =>
            current === pendingOverride ? null : current,
          );
          setOverrideError(null);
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
          const message = errorMessage(error);
          setOverrideError(message);
          setAnnouncement('Message was not sent.');
          return;
        }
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
      activeStreamRef.current = {
        conversationId: targetConversationId,
        assistantId: localAssistantId,
      };
      updateConversationAfterSend(targetConversationId, content);
      setAnnouncement(
        createdConversation ? 'New conversation started. ATHENA is responding.' : 'ATHENA is responding.',
      );

      let started = false;
      let terminal = false;
      let completed = false;
      let toolNotice: string | null = null;
      let sawToolActivity = false;

      const deltaCoalescer = new DeltaCoalescer((delta) => {
        if (
          operationRef.current !== operation ||
          activeConversationRef.current !== targetConversationId
        ) {
          return;
        }
        const id = assistantId;
        const updatedAt = new Date().toISOString();
        setMessages((previous) =>
          previous.map((message) =>
            message.id === id
              ? {
                  ...message,
                  content: message.content + delta,
                  updated_at: updatedAt,
                }
              : message,
          ),
        );
      });

      const handleEvent = (event: ChatStreamEvent): void => {
        if (
          operationRef.current !== operation ||
          activeConversationRef.current !== targetConversationId
        ) {
          return;
        }
        if (event.type !== 'delta') {
          deltaCoalescer.flush();
        }
        switch (event.type) {
          case 'start':
            started = true;
            assistantId = event.assistant_message_id;
            activeStreamRef.current = {
              conversationId: targetConversationId,
              assistantId: event.assistant_message_id,
            };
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
            deltaCoalescer.push(event.text);
            break;
          case 'tool_started':
            sawToolActivity = true;
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId
                  ? upsertStreamToolCall(message, {
                      conversation_id: event.conversation_id,
                      assistant_message_id: event.assistant_message_id,
                      tool_call_id: event.tool_call_id,
                      tool_name: event.tool_name,
                      label: event.label,
                      status: event.status ?? 'running',
                      summary: event.summary,
                      error_code: event.error_code,
                    })
                  : message,
              ),
            );
            break;
          case 'tool_finished':
            sawToolActivity = true;
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId
                  ? upsertStreamToolCall(message, {
                      conversation_id: event.conversation_id,
                      assistant_message_id: event.assistant_message_id,
                      tool_call_id: event.tool_call_id,
                      tool_name: event.tool_name,
                      label: event.label,
                      status: event.status ?? 'completed',
                      summary: event.summary,
                      error_code: event.error_code,
                    })
                  : message,
              ),
            );
            break;
          case 'approval_required': {
            const approval = event.approval;
            if (dismissedApprovalsRef.current.has(approval.id)) {
              break;
            }
            sawToolActivity = true;
            setToolApprovals((previous) => {
              const exists = previous.some((item) => item.id === approval.id);
              return exists
                ? previous.map((item) =>
                    item.id === approval.id ? approval : item,
                  )
                : [approval, ...previous];
            });
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId
                  ? upsertStreamToolCall(message, {
                      conversation_id: event.conversation_id,
                      assistant_message_id: event.assistant_message_id,
                      tool_call_id: event.tool_call_id,
                      tool_name: event.tool_name,
                      label: event.label,
                      status: event.status ?? 'pending_approval',
                      summary: event.summary,
                      error_code: event.error_code,
                      approval,
                    })
                  : message,
              ),
            );
            if (approval.details_redacted) {
              void api
                .getToolApproval(approval.id)
                .then((fullApproval) => {
                  if (dismissedApprovalsRef.current.has(fullApproval.id)) {
                    return;
                  }
                  setToolApprovals((previous) =>
                    previous.map((item) =>
                      item.id === fullApproval.id ? fullApproval : item,
                    ),
                  );
                  setMessages((previous) =>
                    applyApprovalToMessages(previous, fullApproval),
                  );
                })
                .catch(() => {
                  // Keep the redacted preview if the detail fetch fails.
                });
            }
            setAnnouncement('Tool approval is required before continuing.');
            break;
          }
          case 'sources':
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId
                  ? {
                      ...message,
                      sources: mergeToolSources(message.sources, event.sources),
                    }
                  : message,
              ),
            );
            break;
          case 'notice':
            toolNotice = event.message;
            if (event.reconnect_google) {
              setReconnectNotice({ code: event.code, message: event.message });
            }
            setAnnouncement(event.message);
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId
                  ? { ...message, notice: event.message }
                  : message,
              ),
            );
            break;
          case 'done':
            terminal = true;
            completed = true;
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId
                  ? {
                      ...event.assistant_message,
                      notice:
                        event.assistant_message.notice ?? toolNotice ?? undefined,
                    }
                  : message,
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
          case 'cancelled':
            terminal = true;
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId ? event.assistant_message : message,
              ),
            );
            setIsStreaming(false);
            streamAbortRef.current = null;
            setAnnouncement('Generation stopped.');
            break;
        }
      };

      try {
        await api.streamMessage(targetConversationId, content, {
          signal: controller.signal,
          onEvent: handleEvent,
          taskCategory,
          toolsEnabled,
          idempotencyKey: requestKey,
          ...(pendingImageIds.length > 0 ? { imageIds: pendingImageIds } : {}),
        });
        deltaCoalescer.flush();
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
        deltaCoalescer.flush();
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
          const isNetworkFailure =
            !(error instanceof ApiError) || error.status >= 500;
          if (isNetworkFailure) {
            outboxRef.current.enqueue(
              {
                conversationId: targetConversationId,
                content,
                taskCategory,
                toolsEnabled,
                idempotencyKey: requestKey,
              },
              Date.now(),
            );
            setOutboxEntries(outboxRef.current.list());
          }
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
        deltaCoalescer.flush();
        if (operationRef.current === operation) {
          streamAbortRef.current = null;
          activeStreamRef.current = null;
          busyRef.current = false;
          setIsStreaming(false);
          setIsStarting(false);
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
          if (sawToolActivity) {
            void loadToolApprovals({ silent: true });
          }
        }
      }
    },
    [
      api,
      canChat,
      handleAccessError,
      loadIntelligence,
      loadToolApprovals,
      selectedTaskCategory,
      pendingModelKey,
      toolsEnabled,
      pendingImages,
      updateConversationAfterSend,
    ],
  );

  const stopGeneration = useCallback(() => {
    const controller = streamAbortRef.current;
    if (!controller) {
      return;
    }
    const active = activeStreamRef.current;
    if (active && api.cancelMessageGeneration) {
      void api
        .cancelMessageGeneration(active.conversationId, active.assistantId)
        .catch(() => undefined);
    }
    setAnnouncement('Stopping generation.');
    controller.abort();
  }, [api]);

  const dismissChatError = useCallback(() => setChatError(null), []);

  const dismissOutboxEntry = useCallback((id: string) => {
    outboxRef.current.remove(id);
    setOutboxEntries(outboxRef.current.list());
  }, []);

  const retryOutboxEntry = useCallback(async (id: string): Promise<void> => {
    const entry = outboxRef.current.list().find((item) => item.id === id);
    if (!entry) {
      return;
    }
    outboxRef.current.markQueued(id);
    setOutboxEntries(outboxRef.current.list());
    if (
      entry.conversationId &&
      entry.conversationId !== activeConversationRef.current &&
      conversations.some((item) => item.id === entry.conversationId)
    ) {
      selectConversation(entry.conversationId);
    }
    outboxRef.current.remove(id);
    setOutboxEntries(outboxRef.current.list());
    await sendMessage(entry.content);
  }, [conversations, selectConversation, sendMessage]);

  const retryChatMessage = useCallback(() => {
    if (chatError?.retryContent) {
      void sendMessage(chatError.retryContent);
    }
  }, [chatError, sendMessage]);

  const openNotifications = useCallback(() => {
    setNotificationsOpen(true);
    setNotificationActionError(null);
    if (api.listNotifications) {
      void loadNotifications({ silent: true });
    }
  }, [api, loadNotifications]);

  const closeNotifications = useCallback(() => {
    setNotificationsOpen(false);
  }, []);

  const toggleNotifications = useCallback(() => {
    if (notificationsOpen) {
      setNotificationsOpen(false);
      return;
    }
    setNotificationsOpen(true);
    setNotificationActionError(null);
    if (api.listNotifications) {
      void loadNotifications({ silent: true });
    }
  }, [api, loadNotifications, notificationsOpen]);

  const refreshNotifications = useCallback(() => {
    setNotificationActionError(null);
    void loadNotifications();
  }, [loadNotifications]);

  const markNotificationRead = useCallback(
    async (notificationId: string): Promise<void> => {
      if (!api.markNotificationRead) {
        return;
      }
      const target = notifications.find((item) => item.id === notificationId);
      setNotificationBusyId(notificationId);
      setNotificationActionError(null);
      try {
        const updated = await api.markNotificationRead(notificationId);
        setNotifications((previous) =>
          previous.map((item) => (item.id === updated.id ? updated : item)),
        );
        if (target?.status === 'unread' && updated.status === 'read') {
          setUnreadCount((count) => Math.max(0, count - 1));
        }
      } catch (error) {
        if (handleAccessError(error)) {
          return;
        }
        setNotificationActionError(errorMessage(error));
      } finally {
        setNotificationBusyId((current) =>
          current === notificationId ? null : current,
        );
      }
    },
    [api, handleAccessError, notifications],
  );

  const dismissNotification = useCallback(
    async (notificationId: string): Promise<void> => {
      if (!api.dismissNotification) {
        return;
      }
      const target = notifications.find((item) => item.id === notificationId);
      setNotificationBusyId(notificationId);
      setNotificationActionError(null);
      try {
        const updated = await api.dismissNotification(notificationId);
        setNotifications((previous) =>
          previous.filter((item) => item.id !== updated.id),
        );
        setNotificationTotal((total) => Math.max(0, total - 1));
        if (target?.status === 'unread') {
          setUnreadCount((count) => Math.max(0, count - 1));
        }
      } catch (error) {
        if (handleAccessError(error)) {
          return;
        }
        setNotificationActionError(errorMessage(error));
      } finally {
        setNotificationBusyId((current) =>
          current === notificationId ? null : current,
        );
      }
    },
    [api, handleAccessError, notifications],
  );

  const markAllNotificationsRead = useCallback(async (): Promise<void> => {
    if (!api.markAllNotificationsRead) {
      return;
    }
    setIsMarkingAllNotificationsRead(true);
    setNotificationActionError(null);
    try {
      await api.markAllNotificationsRead();
      const timestamp = new Date().toISOString();
      setNotifications((previous) =>
        previous.map((item) =>
          item.status === 'unread'
            ? {
                ...item,
                status: 'read',
                read_at: item.read_at ?? timestamp,
                updated_at: timestamp,
              }
            : item,
        ),
      );
      setUnreadCount(0);
    } catch (error) {
      if (handleAccessError(error)) {
        return;
      }
      setNotificationActionError(errorMessage(error));
    } finally {
      setIsMarkingAllNotificationsRead(false);
    }
  }, [api, handleAccessError]);

  const handleNotificationAction = useCallback(
    (notification: AthenaNotification): void => {
      setNotificationsOpen(false);
      if (notification.status === 'unread' && api.markNotificationRead) {
        void markNotificationRead(notification.id);
      }
      switch (notification.action_target) {
        case 'google':
          showGoogle();
          break;
        case 'workspace':
          showWorkspace();
          break;
        case 'tasks':
          showTasks();
          break;
        case 'today':
          showToday();
          break;
        case 'chat':
          showChat();
          break;
        case 'research':
          showResearch();
          break;
        case 'files':
          showFiles();
          break;
        case 'memory':
          showMemory();
          break;
        case 'intelligence':
          showIntelligence();
          break;
        case 'system':
          showSystem();
          break;
        default:
          break;
      }
    },
    [
      api,
      markNotificationRead,
      showChat,
      showFiles,
      showGoogle,
      showIntelligence,
      showMemory,
      showResearch,
      showSystem,
      showTasks,
      showToday,
      showWorkspace,
    ],
  );

  const dismissAccessErrorAndRetry = useCallback(() => {
    setAccessError(null);
    void refreshStatus({ silent: false });
    if (authStatus === 'authenticated') {
      void loadConversations();
      void loadIntelligence();
      void loadToolPolicy({ silent: true });
      void loadToolApprovals({ silent: true });
    }
  }, [
    authStatus,
    loadConversations,
    loadIntelligence,
    loadToolApprovals,
    loadToolPolicy,
    refreshStatus,
  ]);

  const activeConversation =
    conversations.find((conversation) => conversation.id === activeConversationId) ?? null;
  const selectedModelKey = activeConversation
    ? (activeConversation.override_model_key ?? pendingModelKey)
    : pendingModelKey;

  const reachabilityMessage = formatReachability(
    connectionStatus === 'online',
    lastSeenAt,
  );
  const restoredScrollTop = activeConversationId
    ? (uiStateRef.current.scroll_offsets[activeConversationId] ?? 0)
    : 0;

  return {
    mode: api.mode,
    authStatus,
    composerDraft,
    updateComposerDraft,
    spaces,
    spacesStatus,
    spacesError,
    activeSpaceId,
    workspaceActionError,
    clearWorkspaceActionError,
    isSavingSpace,
    spaceBusyId,
    refreshSpaces: loadSpaces,
    selectActiveSpace,
    createSpace,
    updateSpace,
    deleteSpace,
    captureStatus,
    captureLoadStatus,
    captureError,
    captureNotice,
    clearCaptureNotice,
    isUpdatingCapture,
    isPollingCapture,
    refreshCaptureStatus: loadCaptureStatus,
    updateCaptureSettings,
    pollCapture,
    inboxItems,
    inboxStatus,
    inboxError,
    inboxBusyId,
    refreshInbox: loadInbox,
    updateInboxItem,
    briefingItems,
    briefingItemsStatus,
    briefingItemsError,
    isRefreshingBriefingItems,
    briefingItemsBusyId,
    refreshBriefingItems,
    dismissBriefingItem,
    notifications,
    notificationTotal,
    unreadCount,
    notificationsStatus,
    notificationsError,
    notificationsOpen,
    notificationBusyId,
    isMarkingAllNotificationsRead,
    notificationActionError,
    notificationsSupported: typeof api.listNotifications === 'function',
    openNotifications,
    closeNotifications,
    toggleNotifications,
    refreshNotifications,
    markNotificationRead,
    dismissNotification,
    markAllNotificationsRead,
    handleNotificationAction,
    activityToast,
    isUndoingActivity,
    activityActionError,
    undoActivity,
    dismissActivityToast,
    permissions,
    permissionsStatus,
    permissionsError,
    trustBusyTool,
    trustActionError,
    refreshPermissions,
    grantTrust,
    revokeTrust,
    getMessageContext,
    settingsSupported: typeof api.getSettingsOverview === 'function',
    settingsPreferences,
    settingsStatus,
    settingsError,
    preferencesBusy,
    preferencesError,
    styleNotes,
    styleNotesBusy,
    styleNotesError,
    checklist,
    checklistBusy,
    checklistError,
    settingsFocusSection,
    settingsFocusNonce,
    taskFocusNonce,
    clearSettingsFocus,
    searchCache,
    isClearingSearchCache,
    maintenanceError,
    maintenanceNotice,
    clearMaintenanceNotice,
    devices,
    devicesStatus,
    devicesError,
    devicesActionError,
    deviceBusyId,
    isRevokingOtherDevices,
    providerTestStates,
    pushSupported: typeof api.getPushNotificationStatus === 'function',
    pushStatus,
    pushLoadStatus,
    pushError,
    pushActionError,
    pushNotice,
    pushBusy,
    pushRemovingId,
    pushPermission,
    pushBrowser,
    pushEnableSupported:
      typeof api.registerPushSubscription === 'function' &&
      typeof api.removePushSubscription === 'function' &&
      typeof api.sendPushTestNotification === 'function',
    refreshPushStatus: loadPushStatus,
    clearPushActionError,
    clearPushNotice,
    enablePushNotifications,
    disablePushNotifications,
    removePushSubscription,
    sendPushTest,
    refreshSettings,
    refreshDevices: loadDevices,
    savePreferences,
    saveStyleNotes,
    dismissChecklist,
    restoreChecklist,
    completeOnboarding,
    confirmTimezone,
    runChecklistAction,
    openSettingsSection,
    clearSearchCache,
    runProviderTestFromSettings,
    renameDevice,
    revokeDevice,
    revokeOtherDevices,
    pendingImages,
    imageError,
    imageHint,
    isPreparingImages,
    addImages,
    removePendingImage,
    clearImageMessages,
    outboxEntries,
    dismissOutboxEntry,
    retryOutboxEntry,
    reachabilityMessage,
    lastSeenAt,
    restoredScrollTop,
    saveScrollOffset,
    sessionNotice,
    reconnectNotice,
    dismissReconnectNotice,
    bootError,
    connectionStatus,
    readiness,
    statusError,
    conversations,
    conversationsStatus,
    conversationsError,
    activeConversationId,
    activeConversation,
    jumpMessageId,
    openConversationAtMessage,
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
    customProvider,
    customProviderStatus,
    customProviderError,
    isSavingCustomProvider,
    isFetchingCustomModels,
    selectedTaskCategory,
    pendingModelKey,
    selectedModelKey,
    toolsEnabled,
    toggleToolsEnabled,
    toolPolicy,
    toolPolicyStatus,
    toolPolicyError,
    retryToolPolicy,
    toolApprovals,
    toolApprovalsStatus,
    toolApprovalsError,
    approvalBusyId,
    approvalActionError,
    resolveToolApproval,
    expireToolApproval,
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
    tasks,
    taskTotal,
    taskStatus,
    taskError,
    taskFilters,
    taskActionError,
    isSavingTask,
    taskBusyId,
    reminders,
    reminderTotal,
    reminderStatus,
    reminderError,
    isSavingReminder,
    reminderBusyId,
    dailyBriefing,
    weeklyBriefing,
    briefingStatus,
    briefingError,
    timezone,
    researchStatusInfo,
    researchStatus,
    researchStatusError,
    researchActionError,
    researchSources,
    researchSourcesTotal,
    researchSourcesStatus,
    researchSourcesError,
    researchFilter,
    researchSearchResult,
    isSearchingResearch,
    readingResearchUrl,
    selectedResearchSource,
    researchDetailStatus,
    researchDetailError,
    selectedResearchSourceIds,
    researchSynthesis,
    isSynthesizing,
    researchMode,
    researchAskResult,
    researchAskProgress,
    researchAskError,
    isAskingResearch,
    researchRuns,
    researchRunsTotal,
    researchRunsStatus,
    researchRunsError,
    openedResearchRun,
    openingResearchRunId,
    searchUsage,
    searchUsageStatus,
    searchUsageError,
    fileRoots,
    fileRootsStatus,
    fileRootsError,
    selectedFileRootId,
    fileRelativePath,
    fileDirectory,
    fileDirectoryStatus,
    fileDirectoryError,
    fileActionError,
    isProcessingFile,
    documents,
    documentTotal,
    documentsStatus,
    documentsError,
    documentsRootFilter,
    selectedDocument,
    documentDetailStatus,
    documentDetailError,
    documentSearchResult,
    isSearchingDocuments,
    documentAnalysis,
    isAnalyzingDocument,
    documentSummary,
    isSummarizingDocument,
    isDeletingDocumentId,
    uploads,
    uploadTotal,
    uploadsStatus,
    uploadsError,
    uploadLibrary,
    isUploadingDocuments,
    composerUploadError,
    uploadSearchResult,
    isSearchingUploads,
    googleStatusInfo,
    googleLoadStatus,
    googleError,
    googleActionError,
    googleNotice,
    googleAudit,
    googleAuditTotal,
    googleAuditStatus,
    googleAuditError,
    isStartingGoogleOAuth,
    isDisconnectingGoogle,
    googleConsentBusyService,
    googleCheckBusyService,
    googleCheckResults,
    systemStatusInfo,
    systemLoadStatus,
    systemError,
    providerReady,
    databaseReady,
    authConfigured,
    canChat,
    chatUnavailableReason,
    voiceState,
    voiceError,
    voiceNotice,
    voiceTranscript,
    voiceLevel,
    voiceTtsMode,
    voiceTimings,
    canUseVoice,
    voiceUnavailableReason,
    onVoicePress,
    cancelVoiceInput,
    dismissVoiceError,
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
    retryCustomProvider,
    saveCustomProvider,
    removeCustomProvider,
    createCustomProviderConnection,
    updateCustomProviderConnection,
    removeCustomProviderConnection,
    addCustomProviderModels,
    updateCustomProviderModel,
    removeCustomProviderModel,
    fetchCustomProviderModels,
    clearCustomProviderError,
    reloadActiveConversation,
    selectConversation,
    startNewConversation,
    openSidebar,
    closeSidebar,
    showToday,
    showChat,
    showSearch,
    showIntelligence,
    showMemory,
    showTasks,
    showResearch,
    showFiles,
    showGoogle,
    showWorkspace,
    showSystem,
    showPermissions,
    showSettings,
    setSelectedTaskCategory,
    selectConversationModel,
    updateRoutingMode,
    updateTaskRoute,
    runModelTest,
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
    updateTaskFilters,
    refreshTasks,
    refreshTodayTasks,
    refreshReminders,
    refreshBriefings,
    clearTaskActionError,
    createTask,
    updateTask,
    completeTask,
    archiveTask,
    createReminder,
    cancelReminder,
    updateResearchFilter,
    clearResearchActionError,
    refreshResearchStatus,
    refreshResearchSources,
    refreshSearchUsage,
    updateResearchMode,
    clearResearchAskError,
    runResearchAsk,
    cancelResearchAsk,
    searchResearch,
    readResearchUrl,
    selectResearchSource,
    clearSelectedResearchSource,
    toggleResearchSourceSelection,
    synthesizeResearch,
    refreshResearchRuns,
    openResearchRun,
    clearFileActionError,
    refreshFileRoots,
    refreshFileDirectory,
    selectFileRoot,
    openFileDirectory,
    refreshDocuments,
    updateDocumentsRootFilter,
    processFile,
    selectDocument,
    clearSelectedDocument,
    searchDocuments,
    clearDocumentSearch,
    analyzeDocument,
    summarizeDocument,
    deleteDocument,
    uploadDocument,
    refreshUploads,
    selectUpload,
    searchUploads,
    clearUploadSearch,
    refreshGoogle,
    clearGoogleActionError,
    dismissGoogleNotice,
    connectGoogle,
    disconnectGoogle,
    updateGoogleConsent,
    checkGoogleService,
    refreshSystem,
    sendMessage,
    stopGeneration,
    dismissChatError,
    retryChatMessage,
    dismissAccessErrorAndRetry,
  };
}

export type AthenaAppController = ReturnType<typeof useAthenaApp>;
