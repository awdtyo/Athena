import type {
  ActivityEntry,
  ActivityListOptions,
  ActivityListResponse,
  ActivityUndoResponse,
  AthenaApi,
  AggregateFunction,
  AthenaNotification,
  Briefing,
  BriefingOptions,
  BriefingItem,
  BriefingItemsResponse,
  CapturePollInput,
  CapturePollResponse,
  CaptureSettings,
  CaptureStatusResponse,
  Conversation,
  ConversationSearchOptions,
  ConversationSearchResponse,
  ConversationSearchResult,
  DevicesResponse,
  CreateConversationOptions,
  CustomProviderConnectionCreateInput,
  CustomProviderConnectionInfo,
  CustomProviderConnectionUpdateInput,
  CustomProviderFetchModelsInput,
  CustomProviderFetchModelsResponse,
  CustomProviderInfo,
  CustomProviderInput,
  CustomProviderModelInfo,
  CustomProviderModelUpdateInput,
  CustomProviderModelsAddInput,
  DocumentAnalysisResponse,
  DocumentAnalyzeInput,
  DocumentChunkSummary,
  DocumentColumnDescription,
  DocumentDeleteResponse,
  DocumentDetailResponse,
  DocumentSearchInput,
  DocumentSearchResponse,
  DocumentsListOptions,
  DocumentsResponse,
  DocumentSummarizeInput,
  DocumentSummaryResponse,
  FileListOptions,
  FileListResponse,
  FileProcessInput,
  FileRoot,
  FileRootsResponse,
  FileEntry,
  GoogleAuditAction,
  GoogleAuditOptions,
  GoogleAuditResponse,
  GoogleCheckResult,
  GoogleConsentResponse,
  GoogleDisconnectResponse,
  GoogleOAuthStartResponse,
  GoogleServiceId,
  GoogleServiceState,
  GoogleServiceStatus,
  GoogleServiceWriteFeature,
  GoogleStatusResponse,
  GoogleWriteFeature,
  GoogleWriteFeatureId,
  HealthResponse,
  ImageUploadResponse,
  InboxItem,
  InboxListOptions,
  InboxListResponse,
  IntelligenceResponse,
  LogoutResponse,
  Memory,
  MemoryCategory,
  MemoryCreateInput,
  MemoryDetailResponse,
  MemoryExport,
  MemoryHistoryEntry,
  MemoryListOptions,
  MemoryListResponse,
  MemorySource,
  MemoryUpdateInput,
  Message,
  MessageContext,
  ModelHealth,
  ModelInfo,
  ModelTestResult,
  NotificationListOptions,
  NotificationListResponse,
  NotificationReadAllResponse,
  PermissionSummary,
  PushNotificationStatusResponse,
  PushNotificationTestResponse,
  PushSubscriptionInput,
  PushSubscriptionRegisterResponse,
  PushSubscriptionRemoveResponse,
  PushSubscriptionSummary,
  ProcessedDocument,
  ProcessedDocumentDetail,
  ProcessFileResponse,
  ProviderInfo,
  UploadChunkSearchInput,
  UploadChunkSearchResponse,
  UploadDetailResponse,
  UploadOutlineResponse,
  UploadsListOptions,
  UploadsResponse,
  ReadyResponse,
  Reminder,
  ReminderCreateInput,
  ReminderListOptions,
  ReminderListResponse,
  RequestOptions,
  ProviderTestResult,
  PreferencesResponse,
  ChecklistResponse,
  ResearchAskInput,
  ResearchAskOptions,
  ResearchFilterInput,
  ResearchFilters,
  ResearchReadResponse,
  ResearchRunDetail,
  ResearchRunResponse,
  ResearchRunsOptions,
  ResearchRunsResponse,
  ResearchRunSummary,
  ResearchSearchInput,
  ResearchSearchResponse,
  ResearchSource,
  ResearchSourceResponse,
  ResearchSourcesOptions,
  ResearchSourcesResponse,
  ResearchStatusResponse,
  ResearchSynthesizeInput,
  RenameDeviceResponse,
  ResearchSynthesisResponse,
  RevokeDeviceResponse,
  RevokeOtherDevicesResponse,
  RoutingMode,
  RoutingModeState,
  SearchCacheClearResponse,
  SearchCacheStats,
  SearchProviderCapabilities,
  SearchProviderUsage,
  SearchUsageResponse,
  SettingsOverviewResponse,
  SetupChecklist,
  StyleNotesResponse,
  TimezoneConfirmResponse,
  UserPreferences,
  SessionResponse,
  Space,
  SpaceInput,
  StreamMessageOptions,
  StreamVoiceTurnOptions,
  SupportedFileFormat,
  SystemStatusResponse,
  TaskCreateInput,
  TaskItem,
  TaskListOptions,
  TaskListResponse,
  TaskRouteInfo,
  TaskUpdateInput,
  ToolApproval,
  ToolApprovalActionResponse,
  ToolApprovalListResponse,
  ToolPolicy,
  TrustRevokeResponse,
  TrustRuleResponse,
  VoiceCancelResponse,
  VoiceStreamEvent,
  UiState,
} from './types';
import { ApiError, createAbortError } from './errors';

export const DEMO_TASK_CATEGORIES = [
  'everyday_conversation',
  'reasoning',
  'coding',
  'research_analysis',
  'summarization',
  'tool_action_planning',
] as const;

const DEMO_PROVIDER_ID = 'demo-provider';

const MOCK_GOOGLE_SERVICE_ORDER: readonly GoogleServiceId[] = [
  'gmail',
  'calendar',
  'classroom',
  'drive',
  'tasks',
];

const MOCK_GOOGLE_BASE_SCOPES = [
  'openid',
  'https://www.googleapis.com/auth/userinfo.email',
];

const MOCK_GOOGLE_READ_SCOPES: Record<GoogleServiceId, string[]> = {
  gmail: ['https://www.googleapis.com/auth/gmail.readonly'],
  calendar: [
    'https://www.googleapis.com/auth/calendar.calendarlist.readonly',
    'https://www.googleapis.com/auth/calendar.events.readonly',
  ],
  classroom: [
    'https://www.googleapis.com/auth/classroom.courses.readonly',
    'https://www.googleapis.com/auth/classroom.announcements.readonly',
    'https://www.googleapis.com/auth/classroom.coursework.me.readonly',
    'https://www.googleapis.com/auth/classroom.courseworkmaterials.readonly',
    'https://www.googleapis.com/auth/classroom.student-submissions.me.readonly',
  ],
  drive: [
    'https://www.googleapis.com/auth/drive.metadata.readonly',
    'https://www.googleapis.com/auth/drive.readonly',
  ],
  tasks: ['https://www.googleapis.com/auth/tasks.readonly'],
};

const MOCK_GOOGLE_SCOPE_DESCRIPTIONS: Record<string, string> = {
  '#openid': 'Confirm your Google account identity.',
  'https://www.googleapis.com/auth/userinfo.email':
    'View your primary Google Account email address.',
  'https://www.googleapis.com/auth/gmail.readonly':
    'Read Gmail messages and settings (restricted scope).',
  'https://www.googleapis.com/auth/calendar.calendarlist.readonly':
    'View your list of Google calendars.',
  'https://www.googleapis.com/auth/calendar.events.readonly':
    'View events on your Google calendars.',
  'https://www.googleapis.com/auth/classroom.courses.readonly':
    'View your Google Classroom courses.',
  'https://www.googleapis.com/auth/classroom.announcements.readonly':
    'View Classroom announcements.',
  'https://www.googleapis.com/auth/classroom.coursework.me.readonly':
    'View your Classroom coursework and grades.',
  'https://www.googleapis.com/auth/classroom.courseworkmaterials.readonly':
    'View Classroom classwork materials.',
  'https://www.googleapis.com/auth/classroom.student-submissions.me.readonly':
    'View your own Classroom submission status.',
  'https://www.googleapis.com/auth/drive.metadata.readonly':
    'View metadata for files in Google Drive.',
  'https://www.googleapis.com/auth/drive.readonly':
    'View and download Google Drive files (restricted scope).',
  'https://www.googleapis.com/auth/tasks.readonly':
    'View your Google Tasks task lists and tasks.',
  'https://www.googleapis.com/auth/gmail.compose':
    'Create and manage Gmail drafts (also permits sending).',
  'https://www.googleapis.com/auth/gmail.send':
    'Send email on your behalf (sensitive scope).',
  'https://www.googleapis.com/auth/calendar.events':
    'Create, edit and delete events on your calendars.',
  'https://www.googleapis.com/auth/drive.file':
    'Create or modify only Drive files this app creates or opens.',
  'https://www.googleapis.com/auth/documents':
    'Create and edit Google Docs documents (restricted scope).',
  'https://www.googleapis.com/auth/tasks':
    'Create, edit and delete Google Tasks.',
};

const MOCK_GOOGLE_LIMITATIONS: Record<string, string> = {
  gmail:
    'Restricted scope; Google may require OAuth verification and a security assessment for external production apps. Gmail.compose also permits sending, so ATHENA enforces draft-only and per-message send gates in code.',
  calendar:
    'Read access is limited to calendars and events. Creating or editing events requires the separate calendar_write feature and exact approval.',
  classroom:
    'Classroom availability depends on account type, role, institution or admin settings, granted scopes and API exposure. ATHENA is read-only: it cannot submit coursework, alter grades or modify Classroom records.',
  drive:
    'Restricted scopes; Google may require verification and a security assessment for external production apps. drive.file only permits files this app creates or opens, so moving or deleting arbitrary files may be denied. Drive indexing is not implemented.',
  tasks:
    'Google Tasks are separate from ATHENA-native tasks. Nothing is synced automatically in either direction; changes require exact approval.',
};

const MOCK_GOOGLE_WRITE_FEATURES: ReadonlyArray<{
  id: GoogleWriteFeatureId;
  service: GoogleServiceId;
  description: string;
  scopes: string[];
}> = [
  {
    id: 'gmail_draft',
    service: 'gmail',
    description: 'Create Gmail drafts (does not send).',
    scopes: ['https://www.googleapis.com/auth/gmail.compose'],
  },
  {
    id: 'gmail_send',
    service: 'gmail',
    description: 'Send email from the connected account after exact approval.',
    scopes: ['https://www.googleapis.com/auth/gmail.send'],
  },
  {
    id: 'calendar_write',
    service: 'calendar',
    description: 'Create, update or delete Calendar events after exact approval.',
    scopes: ['https://www.googleapis.com/auth/calendar.events'],
  },
  {
    id: 'drive_create',
    service: 'drive',
    description: 'Create text files in Google Drive after exact approval.',
    scopes: ['https://www.googleapis.com/auth/drive.file'],
  },
  {
    id: 'drive_organize',
    service: 'drive',
    description:
      'Move Drive files after exact approval; delete only when explicitly allowed.',
    scopes: ['https://www.googleapis.com/auth/drive.file'],
  },
  {
    id: 'docs_write',
    service: 'drive',
    description: 'Create and edit Google Docs after exact approval.',
    scopes: [
      'https://www.googleapis.com/auth/documents',
      'https://www.googleapis.com/auth/drive.file',
    ],
  },
  {
    id: 'tasks_write',
    service: 'tasks',
    description:
      'Create, update, complete or delete Google Tasks after exact approval.',
    scopes: ['https://www.googleapis.com/auth/tasks'],
  },
];

function mockGoogleScopeDescription(scope: string): string {
  if (scope === 'openid') {
    return MOCK_GOOGLE_SCOPE_DESCRIPTIONS['#openid'];
  }
  return MOCK_GOOGLE_SCOPE_DESCRIPTIONS[scope] ?? scope;
}

function unknownHealth(modelKey: string): ModelHealth {
  return {
    model_key: modelKey,
    status: 'unknown',
    quota: 'unknown',
    last_result: null,
    last_latency_ms: null,
    last_success_at: null,
    last_failure_at: null,
    last_error_code: null,
    consecutive_failures: 0,
    cooldown_until: null,
  };
}

export interface MockAthenaApiOptions {
  /** Artificial request delay; tests can set 0. */
  latencyMs?: number;
  /** Delay between synthetic streamed words; tests can set 0. */
  chunkDelayMs?: number;
  now?: () => Date;
  /** Simulate a backend with Web Push VAPID keys configured. */
  pushConfigured?: boolean;
}

const MOCK_PUSH_PUBLIC_KEY =
  'BJJOAJ05jIXWsKiTuSZslcEHzd-ZDUSNHo2MNnfMkLlEcmUMo9HvvDE55wJhfiGPZJbH1Tw8xEYHn5tDjkZy2Ps';
const MOCK_PUSH_MAX_SUBSCRIPTIONS = 5;

function cloneConversation(conversation: Conversation): Conversation {
  return { ...conversation };
}

function cloneMessage(message: Message): Message {
  return { ...message };
}

function cloneMemory(memory: Memory): Memory {
  return { ...memory };
}

function cloneMemoryHistory(entry: MemoryHistoryEntry): MemoryHistoryEntry {
  return { ...entry };
}

function containsSensitiveDemoText(content: string): boolean {
  return (
    /\bgsk_[A-Za-z0-9_-]{8,}/.test(content) ||
    /\bsk-[A-Za-z0-9_-]{12,}/.test(content) ||
    /\bBearer\s+[A-Za-z0-9._-]{12,}/i.test(content) ||
    /\b(?:password|passwd|api[\s_-]?key|secret|access[\s_-]?token|oauth[\s_-]?token)\b\s*(?:is|are|=|:|to)?\s*['"]?[A-Za-z0-9_\-./+=]{4,}/i.test(
      content,
    )
  );
}

function deriveTitle(content: string): string {
  const compact = content.replace(/\s+/g, ' ').trim();
  if (!compact) {
    return 'New conversation';
  }
  if (compact.length <= 60) {
    return compact;
  }
  return `${compact.slice(0, 60).trimEnd()}...`;
}

function abortableDelay(ms: number, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(createAbortError());
  }
  if (ms <= 0) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    const onAbort = () => {
      globalThis.clearTimeout(timer);
      reject(createAbortError());
    };
    const timer = globalThis.setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

function sortConversations(conversations: Conversation[]): Conversation[] {
  return [...conversations].sort(
    (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
  );
}

function syntheticReply(content: string): string {
  const compact = content.replace(/\s+/g, ' ').trim();
  const excerpt = compact.length > 90 ? `${compact.slice(0, 90).trimEnd()}…` : compact;
  return [
    'This is a synthetic demo response. No live model or backend was contacted.',
    `You wrote: “${excerpt}”`,
    'Use this workspace to preview the chat layout, streamed replies, conversation history, timestamps, error states, and the Stop control. Demo data lives only in this browser tab and resets on reload.',
  ].join('\n\n');
}

const MOCK_DEFAULT_TIMEZONE = 'Asia/Kolkata';
const MOCK_TASK_STATUSES: readonly TaskItem['status'][] = [
  'open',
  'in_progress',
  'done',
  'archived',
];
const MOCK_TASK_PRIORITIES: readonly TaskItem['priority'][] = [
  'low',
  'medium',
  'high',
  'urgent',
];
const MOCK_REMINDER_RECURRENCES: readonly Reminder['recurrence'][] = [
  'none',
  'daily',
  'weekly',
  'monthly',
];
const MOCK_REMINDER_STATUSES: readonly Reminder['status'][] = [
  'pending',
  'delivered',
  'cancelled',
];
const MOCK_RESEARCH_STATUSES: readonly ResearchSource['status'][] = [
  'unverified',
  'fetched',
  'failed',
];
const MOCK_AGGREGATE_FUNCTIONS: readonly AggregateFunction[] = [
  'count',
  'sum',
  'avg',
  'min',
  'max',
];
const MOCK_SUPPORTED_FORMATS: readonly SupportedFileFormat[] = [
  { extension: '.txt', media_type: 'text/plain', parser: 'text' },
  { extension: '.text', media_type: 'text/plain', parser: 'text' },
  { extension: '.log', media_type: 'text/plain', parser: 'text' },
  { extension: '.md', media_type: 'text/markdown', parser: 'markdown' },
  { extension: '.markdown', media_type: 'text/markdown', parser: 'markdown' },
  { extension: '.csv', media_type: 'text/csv', parser: 'csv' },
  {
    extension: '.tsv',
    media_type: 'text/tab-separated-values',
    parser: 'tsv',
  },
  { extension: '.pdf', media_type: 'application/pdf', parser: 'pdf' },
  {
    extension: '.docx',
    media_type:
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    parser: 'docx',
  },
  {
    extension: '.xlsx',
    media_type:
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    parser: 'xlsx',
  },
  {
    extension: '.pptx',
    media_type:
      'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    parser: 'pptx',
  },
];
const MOCK_DEFAULT_SYNTHESIS_QUESTION =
  'Summarize the sources, compare their key findings, and note disagreements or uncertainty.';
const MOCK_FILE_MAX_BYTES = 5 * 1024 * 1024;

function mockError(status: number, code: string, message: string): ApiError {
  return new ApiError({ status, code, message });
}

function isAwareIsoTimestamp(value: string): boolean {
  const cleaned = value.trim();
  if (
    !/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})$/i.test(
      cleaned,
    )
  ) {
    return false;
  }
  return Number.isFinite(Date.parse(cleaned));
}

function parseMockAwareTimestamp(value: string, fieldName: string): number {
  if (!isAwareIsoTimestamp(value)) {
    throw mockError(
      422,
      'invalid_productivity_request',
      `${fieldName} must be a valid ISO-8601 timestamp with a timezone offset.`,
    );
  }
  return Date.parse(value);
}

function normalizeMockTimezone(value: string | null | undefined): string {
  const candidate = (value ?? MOCK_DEFAULT_TIMEZONE).trim();
  if (!candidate) {
    throw mockError(
      422,
      'invalid_productivity_request',
      'timezone must not be empty.',
    );
  }
  try {
    new Intl.DateTimeFormat('en-US', { timeZone: candidate });
    return candidate;
  } catch {
    throw mockError(
      422,
      'invalid_productivity_request',
      'timezone must be a valid IANA timezone.',
    );
  }
}

function normalizeMockRelativePath(value: string): string {
  if (typeof value !== 'string') {
    throw mockError(422, 'invalid_file_request', 'relative_path must be text.');
  }
  const raw = value.trim();
  if (!raw) {
    return '';
  }
  if (
    raw.length > 1024 ||
    raw.includes('\0') ||
    raw.includes('\\') ||
    raw.startsWith('/') ||
    raw.startsWith('~') ||
    /^[A-Za-z]:/.test(raw)
  ) {
    throw mockError(
      422,
      'file_path_not_allowed',
      'That file path is not allowed.',
    );
  }
  const cleaned: string[] = [];
  for (const segment of raw.split('/')) {
    if (!segment || segment === '.') {
      continue;
    }
    if (segment === '..') {
      throw mockError(
        422,
        'file_path_not_allowed',
        'Path traversal is not allowed.',
      );
    }
    cleaned.push(segment);
  }
  return cleaned.join('/');
}

function mockExtensionOf(name: string): string {
  const dot = name.lastIndexOf('.');
  if (dot <= 0) {
    return '';
  }
  return name.slice(dot).toLowerCase();
}

function mockFormatFor(extension: string): SupportedFileFormat | undefined {
  return MOCK_SUPPORTED_FORMATS.find((item) => item.extension === extension);
}

function mockNowLocalParts(ms: number, timezone: string) {
  const formatter = new Intl.DateTimeFormat('en-US', {
    timeZone: timezone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
  const values: Record<string, number> = {};
  for (const part of formatter.formatToParts(new Date(ms))) {
    if (part.type !== 'literal') {
      values[part.type] = Number(part.value);
    }
  }
  return {
    year: values.year,
    month: values.month,
    day: values.day,
    hour: values.hour,
    minute: values.minute,
    second: values.second,
  };
}

function mockZonedWallTimeToUtcMs(
  year: number,
  month: number,
  day: number,
  timezone: string,
): number {
  const targetAsUtc = Date.UTC(year, month - 1, day, 0, 0, 0);
  const parts = mockNowLocalParts(targetAsUtc, timezone);
  const localAsUtc = Date.UTC(
    parts.year,
    parts.month - 1,
    parts.day,
    parts.hour,
    parts.minute,
    parts.second,
  );
  return targetAsUtc - (localAsUtc - targetAsUtc);
}

function mockIsoDateLabel(year: number, month: number, day: number): string {
  return `${year.toString().padStart(4, '0')}-${month
    .toString()
    .padStart(2, '0')}-${day.toString().padStart(2, '0')}`;
}

function cloneTask(task: TaskItem): TaskItem {
  return { ...task };
}

function cloneReminder(reminder: Reminder): Reminder {
  return { ...reminder };
}

function publicResearchSource(source: ResearchSource): ResearchSource {
  return {
    id: source.id,
    url: source.url,
    title: source.title,
    domain: source.domain,
    snippet: source.snippet,
    status: source.status,
    readable: source.readable,
    fetched_at: source.fetched_at,
    content_type: source.content_type,
    word_count: source.word_count,
    error_code: source.error_code,
    excerpt: source.excerpt,
    created_at: source.created_at,
    updated_at: source.updated_at,
  };
}

function detailResearchSource(source: ResearchSource): ResearchSource {
  return {
    ...publicResearchSource(source),
    text: source.text ?? '',
  };
}

function cloneProcessedDocument(
  document: ProcessedDocumentDetail,
): ProcessedDocument {
  const cloned: ProcessedDocument = {
    id: document.id,
    root_id: document.root_id,
    root_available: document.root_available,
    relative_path: document.relative_path,
    display_name: document.display_name,
    extension: document.extension,
    media_type: document.media_type,
    size_bytes: document.size_bytes,
    source_modified_at: document.source_modified_at,
    word_count: document.word_count,
    char_count: document.char_count,
    has_text: document.has_text,
    status: document.status,
    metadata: { ...document.metadata },
    warnings: [...document.warnings],
    table_count: document.table_count,
    table_summaries: document.table_summaries.map((item) => ({ ...item })),
    created_at: document.created_at,
  };
  if (document.source !== undefined) cloned.source = document.source;
  if (document.analysis !== undefined) {
    cloned.analysis = document.analysis
      ? JSON.parse(JSON.stringify(document.analysis))
      : null;
  }
  if (document.needs_ocr !== undefined) cloned.needs_ocr = document.needs_ocr;
  if (document.error_code !== undefined) cloned.error_code = document.error_code;
  if (document.error_message !== undefined) {
    cloned.error_message = document.error_message;
  }
  if (document.chunk_count !== undefined) {
    cloned.chunk_count = document.chunk_count;
  }
  if (document.content_hash !== undefined) {
    cloned.content_hash = document.content_hash;
  }
  if (document.updated_at !== undefined) cloned.updated_at = document.updated_at;
  return cloned;
}

function cloneDocumentDetail(
  document: ProcessedDocumentDetail,
): ProcessedDocumentDetail {
  return {
    ...cloneProcessedDocument(document),
    extracted_text: document.extracted_text,
    excerpt: document.excerpt,
    tables: document.tables.map((table) => ({
      ...table,
      columns: [...table.columns],
      rows: table.rows.map((row) => [...row]),
    })),
    ...(document.chunks
      ? { chunks: document.chunks.map((chunk) => ({ ...chunk })) }
      : {}),
  };
}

interface MockFileDefinition {
  relativePath: string;
  sizeBytes: number;
  modifiedOffsetMs: number;
  content: string;
  tables?: ProcessedDocumentDetail['tables'];
  warnings?: string[];
  metadata?: Record<string, unknown>;
}

function mockDemoFileDefinitions(): MockFileDefinition[] {
  const budgetRows = [
    ['Books', '120', 'planned'],
    ['Software', '45', 'planned'],
    ['Books', '30', 'purchased'],
    ['Travel', '80', 'planned'],
  ];
  const budgetColumns = ['category', 'amount', 'status'];
  const budgetTable = {
    name: 'budget.csv',
    columns: budgetColumns,
    rows: budgetRows,
    row_count: budgetRows.length,
    column_count: budgetColumns.length,
    truncated: false,
  };
  const exportRows = [
    ['January', '100'],
    ['February', '140'],
    ['March', '125'],
  ];
  const exportColumns = ['month', 'total'];
  const exportTable = {
    name: 'Sheet1',
    columns: exportColumns,
    rows: exportRows,
    row_count: exportRows.length,
    column_count: exportColumns.length,
    truncated: false,
  };
  const budgetContent = [
    budgetColumns.join(','),
    ...budgetRows.map((row) => row.join(',')),
  ].join('\n');
  const exportContent = [
    exportColumns.join(','),
    ...exportRows.map((row) => row.join(',')),
  ].join('\n');
  return [
    {
      relativePath: 'README.md',
      sizeBytes: 512,
      modifiedOffsetMs: -3 * 60 * 60_000,
      content:
        '# Synthetic demo workspace\n\nThis directory tree is generated locally in demo mode. It contains no real files, personal data, or private documents.',
      metadata: { format: 'markdown', heading_count: 1 },
    },
    {
      relativePath: 'notes/plan.md',
      sizeBytes: 780,
      modifiedOffsetMs: -2 * 60 * 60_000,
      content:
        '# Synthetic weekly plan\n\nReview the demo research notes. Organize a small study routine with two focused sessions and one short review block. This is illustrative demo content, not a real schedule.',
      metadata: { format: 'markdown', heading_count: 1 },
    },
    {
      relativePath: 'notes/ideas.txt',
      sizeBytes: 320,
      modifiedOffsetMs: -90 * 60_000,
      content:
        'Synthetic idea note: keep a short checklist and review progress at the end of each demo session.',
      metadata: { format: 'text', line_count: 1 },
    },
    {
      relativePath: 'notes/draft.docx',
      sizeBytes: 2048,
      modifiedOffsetMs: -45 * 60_000,
      content:
        'Synthetic DOCX draft about time management. It mentions planning a weekly routine, taking short breaks, and reviewing unfinished items. Some formatting in the synthetic draft is intentionally omitted.',
      warnings: ['partial_formatting_ignored'],
      metadata: { format: 'docx', paragraphs: 2 },
    },
    {
      relativePath: 'reports/budget.csv',
      sizeBytes: 160,
      modifiedOffsetMs: -60 * 60_000,
      content: budgetContent,
      tables: [budgetTable],
      metadata: {
        format: 'csv',
        row_count: budgetRows.length,
        column_count: budgetColumns.length,
        truncated: false,
      },
    },
    {
      relativePath: 'reports/export.xlsx',
      sizeBytes: 4096,
      modifiedOffsetMs: -30 * 60_000,
      content: exportContent,
      tables: [exportTable],
      metadata: {
        format: 'xlsx',
        sheet_count: 1,
        row_count: exportRows.length,
        column_count: exportColumns.length,
        truncated: false,
      },
    },
    {
      relativePath: 'reports/slides.pptx',
      sizeBytes: 6144,
      modifiedOffsetMs: -25 * 60_000,
      content:
        'Synthetic slide deck overview.\n\nSlide 1: Demo agenda.\nSlide 2: Synthetic summary points.',
      metadata: { format: 'pptx', slides: 2 },
    },
    {
      relativePath: 'reports/archive.zip',
      sizeBytes: 2048,
      modifiedOffsetMs: -20 * 60_000,
      content: '',
    },
    {
      relativePath: 'reports/huge-notes.txt',
      sizeBytes: MOCK_FILE_MAX_BYTES + 1024,
      modifiedOffsetMs: -15 * 60_000,
      content: 'Synthetic oversized file placeholder.',
    },
  ];
}

const MOCK_DEMO_FILES = mockDemoFileDefinitions();

function mockRelativeParent(relativePath: string): string {
  const index = relativePath.lastIndexOf('/');
  return index < 0 ? '' : relativePath.slice(0, index);
}

function mockDirectoryEntries(directory: string, nowMs: number): FileEntry[] {
  const entries: FileEntry[] = [];
  for (const definition of MOCK_DEMO_FILES) {
    const parent = mockRelativeParent(definition.relativePath);
    if (parent === directory) {
      const name =
        definition.relativePath.split('/').at(-1) ?? definition.relativePath;
      const extension = mockExtensionOf(name);
      const info = mockFormatFor(extension);
      entries.push({
        name,
        relative_path: definition.relativePath,
        kind: 'file',
        extension: extension || null,
        media_type: info?.media_type ?? null,
        supported: Boolean(info),
        size_bytes: definition.sizeBytes,
        modified_at: new Date(
          nowMs + definition.modifiedOffsetMs,
        ).toISOString(),
      });
    }
  }
  return entries;
}

function mockSubdirectories(directory: string): string[] {
  const prefix = directory ? `${directory}/` : '';
  const names = new Set<string>();
  for (const definition of MOCK_DEMO_FILES) {
    if (!definition.relativePath.startsWith(prefix)) {
      continue;
    }
    const rest = definition.relativePath.slice(prefix.length);
    const slash = rest.indexOf('/');
    if (slash > 0) {
      names.add(rest.slice(0, slash));
    }
  }
  return [...names].sort();
}

function mockDirectoryExists(directory: string): boolean {
  if (!directory) {
    return true;
  }
  const prefix = `${directory}/`;
  return MOCK_DEMO_FILES.some((item) => item.relativePath.startsWith(prefix));
}

function mockFileDefinition(relativePath: string): MockFileDefinition | null {
  return (
    MOCK_DEMO_FILES.find((item) => item.relativePath === relativePath) ?? null
  );
}

function mockParseNumber(value: string): number | null {
  const cleaned = value.trim().replace(/,/g, '');
  if (!cleaned) {
    return null;
  }
  const parsed = Number(cleaned);
  return Number.isFinite(parsed) ? parsed : null;
}

function mockResolveColumn(
  columns: string[],
  name: string | null | undefined,
  fieldName: string,
): string {
  if (typeof name !== 'string' || !name.trim()) {
    throw mockError(
      422,
      'invalid_file_request',
      `${fieldName} must be a column name.`,
    );
  }
  const target = name.trim();
  if (columns.includes(target)) {
    return target;
  }
  const match = columns.find(
    (column) => column.toLowerCase() === target.toLowerCase(),
  );
  if (match) {
    return match;
  }
  throw mockError(422, 'invalid_file_request', `Unknown column: ${fieldName}.`);
}

function mockFindResearchSource(
  sources: Map<string, ResearchSource>,
  url: string,
): ResearchSource | null {
  for (const source of sources.values()) {
    if (source.url === url) {
      return source;
    }
  }
  return null;
}

function mockIsPrivateHost(hostname: string): boolean {
  const host = hostname.toLowerCase();
  if (
    host === 'localhost' ||
    host.endsWith('.localhost') ||
    host.endsWith('.local') ||
    host.endsWith('.internal') ||
    host === '::1' ||
    host.startsWith('fc') ||
    host.startsWith('fd') ||
    host.startsWith('fe80:')
  ) {
    return true;
  }
  const match = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!match) {
    return false;
  }
  const parts = match.slice(1).map(Number);
  if (parts.some((part) => part > 255)) {
    return true;
  }
  const [a, b] = parts;
  return (
    a === 0 ||
    a === 10 ||
    a === 127 ||
    (a === 169 && b === 254) ||
    (a === 172 && b >= 16 && b <= 31) ||
    (a === 192 && b === 168) ||
    (a === 100 && b >= 64 && b <= 127)
  );
}

const MOCK_SEARCH_CAPABILITIES: Record<string, SearchProviderCapabilities> = {
  tavily: {
    site: true,
    freshness: true,
    date_range: true,
    topic: true,
    language: false,
    region: false,
  },
  exa: {
    site: true,
    freshness: true,
    date_range: true,
    topic: true,
    language: false,
    region: false,
  },
  brave: {
    site: true,
    freshness: true,
    date_range: false,
    topic: false,
    language: true,
    region: true,
  },
  searxng: {
    site: true,
    freshness: true,
    date_range: false,
    topic: true,
    language: true,
    region: false,
  },
};

function mockNormalizeDomain(value: string): string {
  const cleaned = value.trim().toLowerCase().replace(/\.$/, '');
  if (
    !cleaned ||
    cleaned.length > 253 ||
    /[:/\\@*?#\s]/.test(cleaned) ||
    cleaned.includes('..') ||
    /^\d+(?:\.\d+){3}$/.test(cleaned) ||
    !/^[a-z0-9-]+(?:\.[a-z0-9-]+)+$/.test(cleaned)
  ) {
    throw mockError(
      422,
      'invalid_research_request',
      'Site must be a public domain name such as example.org.',
    );
  }
  return cleaned;
}

function mockResearchFilters(input: ResearchFilterInput): {
  filters: ResearchFilters;
  warnings: string[];
  scopeDomain: string | null;
} {
  const domains: string[] = [];
  const rawDomains = [
    ...(input.site && input.site.trim() ? [input.site] : []),
    ...(input.domains ?? []),
  ];
  for (const raw of rawDomains) {
    const normalized = mockNormalizeDomain(raw);
    if (!domains.includes(normalized)) {
      domains.push(normalized);
    }
  }
  if (domains.length > 5) {
    throw mockError(
      422,
      'invalid_research_request',
      'At most five site or domain filters are allowed.',
    );
  }
  const freshness = input.freshness ?? null;
  if (
    freshness !== null &&
    !['day', 'week', 'month', 'year'].includes(freshness)
  ) {
    throw mockError(
      422,
      'invalid_research_request',
      'Freshness must be day, week, month or year.',
    );
  }
  const normalizeDate = (value: string | undefined, label: string) => {
    const cleaned = value?.trim() ?? '';
    if (!cleaned) {
      return null;
    }
    if (
      !/^\d{4}-\d{2}-\d{2}$/.test(cleaned) ||
      Number.isNaN(Date.parse(`${cleaned}T00:00:00Z`))
    ) {
      throw mockError(
        422,
        'invalid_research_request',
        `${label} must use YYYY-MM-DD format.`,
      );
    }
    return cleaned;
  };
  const startDate = normalizeDate(input.start_date, 'Start date');
  const endDate = normalizeDate(input.end_date, 'End date');
  if (startDate && endDate && startDate > endDate) {
    throw mockError(
      422,
      'invalid_research_request',
      'Start date must not be after end date.',
    );
  }
  const topic = input.topic ?? null;
  if (topic !== null && !['general', 'news'].includes(topic)) {
    throw mockError(
      422,
      'invalid_research_request',
      'Topic must be general or news.',
    );
  }
  const language =
    input.language?.trim().replace(/_/g, '-').toLowerCase() || null;
  if (
    language !== null &&
    !/^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$/.test(language)
  ) {
    throw mockError(
      422,
      'invalid_research_request',
      'Language must be a language code such as en or en-US.',
    );
  }
  const region = input.region?.trim().toUpperCase() || null;
  if (region !== null && !/^[A-Z]{2}$/.test(region)) {
    throw mockError(
      422,
      'invalid_research_request',
      'Region must be a two-letter country code such as US.',
    );
  }
  const warnings: string[] = [];
  if (language) {
    warnings.push(
      'tavily does not support a language filter; it was ignored.',
    );
  }
  if (region) {
    warnings.push('tavily does not support a region filter; it was ignored.');
  }
  return {
    filters: {
      domains,
      freshness,
      start_date: startDate,
      end_date: endDate,
      topic,
      language,
      region,
    },
    warnings,
    scopeDomain: domains[0] ?? null,
  };
}

function mockParseResearchUrl(value: string): URL {
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > 2048) {
    throw mockError(
      422,
      'invalid_research_request',
      'url must be a valid public http(s) URL.',
    );
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw mockError(
      422,
      'invalid_research_request',
      'url must be a valid public http(s) URL.',
    );
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw mockError(
      422,
      'url_not_allowed',
      'Only public http(s) URLs can be read.',
    );
  }
  if (parsed.username || parsed.password) {
    throw mockError(
      422,
      'url_not_allowed',
      'URLs with embedded credentials are not allowed.',
    );
  }
  const host = parsed.hostname.toLowerCase();
  if (!host || mockIsPrivateHost(host)) {
    throw mockError(
      422,
      'url_not_allowed',
      'Local and private network addresses are not allowed.',
    );
  }
  return parsed;
}

/**
 * Isolated, in-memory adapter for UI development and tests.
 * It is only selected when VITE_ATHENA_DEMO_MODE=true and never talks to the
 * backend or an LLM provider. All content is explicitly synthetic.
 */
export class MockAthenaApi implements AthenaApi {
  readonly mode = 'demo' as const;
  private readonly latencyMs: number;
  private readonly chunkDelayMs: number;
  private readonly now: () => Date;
  private readonly conversations = new Map<string, Conversation>();
  private readonly messages = new Map<string, Message[]>();
  private readonly memories = new Map<string, Memory>();
  private readonly memoryHistory = new Map<string, MemoryHistoryEntry[]>();
  private readonly modelHealth = new Map<string, ModelHealth>();
  private readonly customTaskRoutes = new Map<string, string[]>();
  private readonly tasks = new Map<string, TaskItem>();
  private readonly reminders = new Map<string, Reminder>();
  private readonly researchSources = new Map<string, ResearchSource>();
  private readonly researchRuns = new Map<string, ResearchRunDetail>();
  private readonly documents = new Map<string, ProcessedDocumentDetail>();
  private readonly uploads = new Map<string, ProcessedDocumentDetail>();
  private readonly spaces = new Map<string, Space>();
  private readonly inboxItems = new Map<string, InboxItem>();
  private readonly briefingItems = new Map<string, BriefingItem>();
  private readonly notifications = new Map<string, AthenaNotification>();
  private readonly pushConfigured: boolean;
  private readonly pushSubscriptions = new Map<string, PushSubscriptionSummary>();
  private readonly pushEndpoints = new Map<string, string>();
  private pushSequence = 0;
  private activeSpaceId: string | null = null;
  private captureSettings: CaptureSettings = {
    gmail_enabled: false,
    drive_enabled: false,
  };
  private spaceSequence = 0;
  private inboxSequence = 0;
  private uiState: UiState = {
    last_conversation_id: null,
    scroll_offsets: {},
    active_space_id: null,
  };
  private routingMode: RoutingMode = 'auto';
  private manualModelKey: string | null = null;
  private routingUpdatedAt: string | null = null;
  private customConnections: CustomProviderConnectionInfo[] = [];
  private customModels: CustomProviderModelInfo[] = [];
  private customConnectionKeys = new Map<string, string>();
  private customConnectionSequence = 0;
  private customModelSequence = 0;
  private sequence = 0;
  private memorySequence = 0;
  private historySequence = 0;
  private voiceSequence = 0;
  private taskSequence = 0;
  private reminderSequence = 0;
  private researchSequence = 0;
  private researchRunSequence = 0;
  private documentSequence = 0;
  private uploadSequence = 0;
  private uploadUsedBytes = 0;
  private readonly toolApprovals = new Map<string, ToolApproval>();
  private readonly cancelledVoiceSessions = new Set<string>();
  private googleConnected = true;
  private readonly googleConsent = new Map<GoogleServiceId, boolean>([
    ['gmail', false],
    ['calendar', true],
    ['classroom', false],
    ['drive', false],
    ['tasks', false],
  ]);
  private readonly googleAudit: GoogleAuditAction[] = [];
  private googleAuditSequence = 0;
  private readonly activityLog: ActivityEntry[] = [];
  private readonly activityUndoers = new Map<string, () => void>();
  private activitySequence = 0;
  private readonly trustedTools = new Set<string>();
  private preferences: UserPreferences = {
    default_view: 'today',
    compact_mode: false,
  };
  private styleNotes: string[] = [];
  private checklistDismissed = false;
  private providerTested = false;
  private timezoneConfirmed = false;
  private onboardingCompletedAt: string | null = null;
  private onboardingVersion = 0;
  private readonly onboardingCurrentVersion = 1;
  private searchCacheStats: SearchCacheStats = {
    entries: 2,
    size_chars: 420,
    hits: 1,
  };
  private readonly providerTestLast = new Map<string, number>();

  constructor(options: MockAthenaApiOptions = {}) {
    this.latencyMs = options.latencyMs ?? 140;
    this.chunkDelayMs = options.chunkDelayMs ?? 24;
    this.now = options.now ?? (() => new Date());
    this.pushConfigured = options.pushConfigured ?? false;
    for (const key of ['demo-balanced', 'demo-fast', 'demo-optional']) {
      this.modelHealth.set(key, unknownHealth(key));
    }
    this.seedDemoData();
    this.seedPhase6Data();
    this.seedGoogleData();
    this.seedNotifications();
  }

  private recordMockActivity(
    kind: string,
    action: string,
    targetType: string,
    targetId: string | null,
    summary: string,
    undo?: () => void,
    source = 'user',
  ): ActivityEntry {
    this.activitySequence += 1;
    const now = this.now();
    const id = `demo-activity-${this.activitySequence}`;
    const entry: ActivityEntry = {
      id,
      kind,
      action,
      target_type: targetType,
      target_id: targetId,
      summary,
      undoable: typeof undo === 'function',
      undo_state: typeof undo === 'function' ? 'available' : 'none',
      source,
      expires_at:
        typeof undo === 'function'
          ? new Date(now.getTime() + 10_000).toISOString()
          : null,
      created_at: now.toISOString(),
      undone_at: null,
    };
    this.activityLog.push(entry);
    if (undo) {
      this.activityUndoers.set(id, undo);
    }
    return { ...entry };
  }

  private snapshotMaps() {
    const tasks = new Map([...this.tasks].map(([k, v]) => [k, { ...v }]));
    const reminders = new Map([...this.reminders].map(([k, v]) => [k, { ...v }]));
    const memories = new Map([...this.memories].map(([k, v]) => [k, { ...v }]));
    const memoryHistory = new Map(
      [...this.memoryHistory].map(([k, v]) => [k, v.map((item) => ({ ...item }))]),
    );
    return () => {
      this.tasks.clear();
      for (const [k, v] of tasks) this.tasks.set(k, v);
      this.reminders.clear();
      for (const [k, v] of reminders) this.reminders.set(k, v);
      this.memories.clear();
      for (const [k, v] of memories) this.memories.set(k, v);
      this.memoryHistory.clear();
      for (const [k, v] of memoryHistory) this.memoryHistory.set(k, v);
    };
  }

  private demoProviders(): ProviderInfo[] {
    const providers: ProviderInfo[] = [
      {
        id: DEMO_PROVIDER_ID,
        label: 'Demo provider',
        adapter: 'synthetic_demo',
        base_url: 'https://demo.invalid/v1',
        enabled: true,
        configured: true,
        data_policy: 'Synthetic demo provider. No network requests are made and no data leaves this browser tab.',
        warnings: ['Demo mode only — no live provider is contacted.'],
      },
      {
        id: 'demo-optional',
        label: 'Demo optional provider',
        adapter: 'synthetic_demo',
        base_url: 'https://demo.invalid/optional/v1',
        enabled: false,
        configured: false,
        data_policy: 'Synthetic disabled provider used only to preview unavailable-model states.',
        warnings: ['Disabled in demo data to preview unavailable model handling.'],
      },
    ];
    for (const connection of this.customConnections) {
      providers.push({
        id: connection.id,
        label: connection.name,
        adapter: 'openai_compatible',
        base_url: connection.base_url,
        enabled: true,
        configured: true,
        data_policy: 'Custom endpoint configured by the user (demo placeholder).',
        warnings: [
          'Custom provider is opt-in only and is never used for automatic routing until you explicitly select it.',
          'Demo mode only — no network request is sent to this endpoint.',
        ],
      });
    }
    return providers;
  }

  private demoModels(): ModelInfo[] {
    const base = {
      description: 'Synthetic demo route. No live model or backend is contacted.',
      enabled: true,
      billing: 'free',
      timeout_seconds: 30,
      capabilities: ['text', 'streaming', 'tool_calling'],
      tasks: [...DEMO_TASK_CATEGORIES],
      warnings: [],
    };
    const models: ModelInfo[] = [
      {
        ...base,
        key: 'demo-balanced',
        provider: DEMO_PROVIDER_ID,
        model_id: 'synthetic-balanced',
        label: 'Demo Balanced',
        description: 'Highest-priority synthetic demo route for all task categories.',
        priority: 20,
        configured: true,
        available: true,
        availability_reason: null,
        health: this.healthFor('demo-balanced'),
      },
      {
        ...base,
        key: 'demo-fast',
        provider: DEMO_PROVIDER_ID,
        model_id: 'synthetic-fast',
        label: 'Demo Fast',
        description: 'Lower-priority synthetic demo fallback route.',
        priority: 10,
        configured: true,
        available: true,
        availability_reason: null,
        health: this.healthFor('demo-fast'),
      },
      {
        ...base,
        key: 'demo-optional',
        provider: 'demo-optional',
        model_id: 'synthetic-optional',
        label: 'Demo Optional (disabled)',
        description: 'Disabled synthetic route to preview unavailable model handling.',
        enabled: false,
        priority: 5,
        configured: false,
        available: false,
        availability_reason: 'model_disabled',
        warnings: ['Requires the optional demo provider.'],
        health: this.healthFor('demo-optional'),
      },
    ];
    for (const customModel of this.customModels) {
      const capabilities = ['text', 'streaming'];
      if (customModel.supports_tool_calling) {
        capabilities.push('tool_calling');
      }
      models.push({
        ...base,
        key: customModel.key,
        provider: customModel.connection_id,
        model_id: customModel.model_id,
        label: customModel.label,
        description: 'Custom OpenAI-compatible endpoint configured in demo mode.',
        billing: 'custom',
        priority: 0,
        timeout_seconds: customModel.timeout_seconds,
        capabilities,
        warnings: [
          'Custom provider is opt-in only and is never used for automatic routing until you explicitly select it.',
          'Demo mode only — no network request is sent to this endpoint.',
        ],
        configured: true,
        available: true,
        availability_reason: null,
        health: this.healthFor(customModel.key),
      });
    }
    return models;
  }

  private healthFor(modelKey: string): ModelHealth {
    const existing = this.modelHealth.get(modelKey);
    return existing ? { ...existing } : unknownHealth(modelKey);
  }

  private demoTaskRoute(taskCategory: string): TaskRouteInfo {
    const models = this.demoModels();
    const custom = this.customTaskRoutes.get(taskCategory) ?? null;
    const modelKeys =
      custom ??
      models
        .filter(
          (model) =>
            model.tasks.includes(taskCategory) &&
            model.billing !== 'custom',
        )
        .sort((a, b) => b.priority - a.priority || a.key.localeCompare(b.key))
        .map((model) => model.key);
    const byKey = new Map(models.map((model) => [model.key, model]));
    const availableModelKeys = modelKeys.filter((key) => {
      const model = byKey.get(key);
      return model?.available === true && model.health.status === 'healthy';
    });
    return {
      task_category: taskCategory,
      model_keys: [...modelKeys],
      custom_model_keys: custom ? [...custom] : null,
      available_model_keys: availableModelKeys,
    };
  }

  private demoRoutingState(): RoutingModeState {
    return {
      mode: this.routingMode,
      manual_model_key: this.manualModelKey,
      updated_at: this.routingUpdatedAt,
    };
  }

  private validateDemoModel(modelKey: string): ModelInfo {
    const model = this.demoModels().find((item) => item.key === modelKey);
    if (!model) {
      throw new ApiError({
        status: 422,
        code: 'invalid_model_selection',
        message: 'Unknown model selection.',
      });
    }
    if (!model.available) {
      throw new ApiError({
        status: 409,
        code: 'model_unavailable',
        message: model.enabled ? 'Selected model is unavailable.' : 'Selected model is disabled.',
      });
    }
    return model;
  }

  private selectDemoRoute(
    taskCategory: string,
    temporaryModelKey: string | null,
    conversationOverrideKey: string | null,
  ): { model: ModelInfo; routeMode: string } {
    if (temporaryModelKey) {
      return {
        model: this.validateDemoModel(temporaryModelKey),
        routeMode: 'temporary_override',
      };
    }
    if (conversationOverrideKey) {
      return {
        model: this.validateDemoModel(conversationOverrideKey),
        routeMode: 'conversation_override',
      };
    }
    if (this.routingMode === 'manual') {
      if (!this.manualModelKey) {
        throw new ApiError({
          status: 409,
          code: 'model_unavailable',
          message: 'No manual model is configured.',
        });
      }
      return {
        model: this.validateDemoModel(this.manualModelKey),
        routeMode: 'manual',
      };
    }
    const modelsByKey = new Map(this.demoModels().map((model) => [model.key, model]));
    const ordered = this.demoTaskRoute(taskCategory).model_keys
      .map((key) => modelsByKey.get(key))
      .find((model) => model?.available === true);
    if (!ordered) {
      throw new ApiError({
        status: 503,
        code: 'model_unavailable',
        message: 'No eligible model is available for this task.',
      });
    }
    return { model: ordered, routeMode: 'auto' };
  }

  private seedPhase6Data(): void {
    const nowMs = this.now().getTime();
    const iso = (offsetMs: number) => new Date(nowMs + offsetMs).toISOString();

    const seededTasks: TaskItem[] = [
      {
        id: 'task-1',
        title: 'Demo task: outline the week',
        description:
          'Synthetic example task used to preview priorities, due dates and briefings.',
        status: 'open',
        priority: 'high',
        due_at: iso(2 * 60 * 60_000),
        source: 'demo',
        created_at: iso(-24 * 60 * 60_000),
        updated_at: iso(-2 * 60 * 60_000),
        completed_at: null,
        archived_at: null,
      },
      {
        id: 'task-2',
        title: 'Demo task: review synthetic research notes',
        description:
          'Synthetic overdue task used to preview reminder and briefing states.',
        status: 'in_progress',
        priority: 'medium',
        due_at: iso(-3 * 60 * 60_000),
        source: 'demo',
        created_at: iso(-26 * 60 * 60_000),
        updated_at: iso(-3 * 60 * 60_000),
        completed_at: null,
        archived_at: null,
      },
      {
        id: 'task-3',
        title: 'Demo task: tidy demo notes',
        description: 'Synthetic completed task used to preview completion state.',
        status: 'done',
        priority: 'low',
        due_at: iso(-24 * 60 * 60_000),
        source: 'demo',
        created_at: iso(-30 * 60 * 60_000),
        updated_at: iso(-2 * 60 * 60_000),
        completed_at: iso(-2 * 60 * 60_000),
        archived_at: null,
      },
      {
        id: 'task-4',
        title: 'Demo task: archived example',
        description: 'Synthetic archived task. Archived tasks cannot be edited.',
        status: 'archived',
        priority: 'low',
        due_at: null,
        source: 'demo',
        created_at: iso(-48 * 60 * 60_000),
        updated_at: iso(-5 * 60 * 60_000),
        completed_at: null,
        archived_at: iso(-5 * 60 * 60_000),
      },
    ];
    for (const task of seededTasks) {
      this.tasks.set(task.id, task);
    }

    const seededReminders: Reminder[] = [
      {
        id: 'reminder-1',
        title: 'Demo reminder: check the plan',
        note: 'Synthetic reminder note for previewing upcoming reminders.',
        remind_at: iso(60 * 60_000),
        timezone: MOCK_DEFAULT_TIMEZONE,
        recurrence: 'daily',
        status: 'pending',
        task_id: 'task-1',
        source: 'demo',
        created_at: iso(-2 * 60 * 60_000),
        updated_at: iso(-2 * 60 * 60_000),
        last_fired_at: null,
        delivered_at: null,
        fire_count: 0,
      },
      {
        id: 'reminder-2',
        title: 'Demo reminder: overdue follow-up',
        note: 'Synthetic overdue reminder for briefing previews.',
        remind_at: iso(-30 * 60_000),
        timezone: MOCK_DEFAULT_TIMEZONE,
        recurrence: 'none',
        status: 'pending',
        task_id: 'task-2',
        source: 'demo',
        created_at: iso(-6 * 60 * 60_000),
        updated_at: iso(-6 * 60 * 60_000),
        last_fired_at: null,
        delivered_at: null,
        fire_count: 0,
      },
      {
        id: 'reminder-3',
        title: 'Demo reminder: delivered example',
        note: 'Synthetic delivered reminder. Delivered reminders cannot be cancelled.',
        remind_at: iso(-4 * 60 * 60_000),
        timezone: MOCK_DEFAULT_TIMEZONE,
        recurrence: 'none',
        status: 'delivered',
        task_id: null,
        source: 'demo',
        created_at: iso(-10 * 60 * 60_000),
        updated_at: iso(-4 * 60 * 60_000),
        last_fired_at: iso(-4 * 60 * 60_000),
        delivered_at: iso(-4 * 60 * 60_000),
        fire_count: 1,
      },
      {
        id: 'reminder-4',
        title: 'Demo reminder: cancelled example',
        note: 'Synthetic cancelled reminder for previewing reminder states.',
        remind_at: iso(4 * 60 * 60_000),
        timezone: MOCK_DEFAULT_TIMEZONE,
        recurrence: 'weekly',
        status: 'cancelled',
        task_id: null,
        source: 'demo',
        created_at: iso(-12 * 60 * 60_000),
        updated_at: iso(-8 * 60 * 60_000),
        last_fired_at: null,
        delivered_at: null,
        fire_count: 0,
      },
    ];
    for (const reminder of seededReminders) {
      this.reminders.set(reminder.id, reminder);
    }

    const fetchedText =
      'Synthetic demo article about focused study sessions. It suggests splitting work into short blocks, taking regular breaks, and reviewing progress at the end of a session. This text is synthetic and was not fetched from the web.';
    const seededSources: ResearchSource[] = [
      {
        id: 'demo-source-1',
        url: 'https://demo.athena.invalid/articles/focus-guide',
        title: 'Synthetic guide: focused study sessions',
        domain: 'demo.athena.invalid',
        snippet: 'Synthetic snippet about short focus blocks and regular breaks.',
        status: 'fetched',
        readable: true,
        fetched_at: iso(-60 * 60_000),
        content_type: 'text/html',
        word_count: fetchedText.split(/\s+/).length,
        error_code: null,
        excerpt: fetchedText.slice(0, 400),
        created_at: iso(-70 * 60_000),
        updated_at: iso(-60 * 60_000),
        text: fetchedText,
      },
      {
        id: 'demo-source-2',
        url: 'https://offline.athena.invalid/notes/missing-page',
        title: 'Synthetic unavailable page',
        domain: 'offline.athena.invalid',
        snippet: 'Synthetic search snippet for a page that could not be opened.',
        status: 'failed',
        readable: false,
        fetched_at: null,
        content_type: '',
        word_count: 0,
        error_code: 'fetch_failed',
        excerpt: '',
        created_at: iso(-50 * 60_000),
        updated_at: iso(-48 * 60_000),
      },
      {
        id: 'demo-source-3',
        url: 'https://demo.athena.invalid/articles/time-blocking',
        title: 'Synthetic overview: time blocking',
        domain: 'demo.athena.invalid',
        snippet:
          'Synthetic unverified snippet. Open the page before using it as a source.',
        status: 'unverified',
        readable: false,
        fetched_at: null,
        content_type: '',
        word_count: 0,
        error_code: null,
        excerpt: '',
        created_at: iso(-40 * 60_000),
        updated_at: iso(-40 * 60_000),
      },
    ];
    for (const source of seededSources) {
      this.researchSources.set(source.id, source);
    }

    const seededDocuments: Array<[string, number]> = [
      ['notes/plan.md', -2 * 60 * 60_000],
      ['reports/budget.csv', -60 * 60_000],
      ['notes/draft.docx', -30 * 60_000],
    ];
    for (const [relativePath, offsetMs] of seededDocuments) {
      const definition = mockFileDefinition(relativePath);
      if (!definition) {
        continue;
      }
      const document = this.buildMockDocument(
        'root-demo-notes',
        definition,
        iso(offsetMs),
      );
      this.documents.set(document.id, document);
    }
  }

  private recordMockGoogleAudit(
    action: string,
    service: string,
    status: string,
    metadata: Record<string, unknown> = {},
    errorCode: string | null = null,
  ): void {
    this.googleAuditSequence += 1;
    this.googleAudit.unshift({
      id: this.googleAuditSequence,
      action,
      service,
      status,
      error_code: errorCode,
      metadata: { ...metadata },
      created_at: this.now().toISOString(),
    });
  }

  private seedNotifications(): void {
    const nowMs = this.now().getTime();
    const iso = (offsetMs: number) => new Date(nowMs + offsetMs).toISOString();
    const seeded: AthenaNotification[] = [
      {
        id: 'notification-1',
        kind: 'reminder',
        title: 'Demo reminder: check the plan',
        body: 'Synthetic reminder notification for previewing the notification center.',
        priority: 'normal',
        action_label: 'Open tasks',
        action_target: 'tasks',
        status: 'unread',
        channel_state: 'skipped',
        deliver_at: iso(-5 * 60_000),
        created_at: iso(-5 * 60_000),
        updated_at: iso(-5 * 60_000),
        delivered_at: null,
        read_at: null,
      },
      {
        id: 'notification-2',
        kind: 'briefing',
        title: 'Demo briefing: outline the week',
        body: 'Synthetic deadline briefing for previewing the notification center.',
        priority: 'low',
        action_label: 'Open workspace',
        action_target: 'workspace',
        status: 'unread',
        channel_state: 'skipped',
        deliver_at: iso(-2 * 60 * 60_000),
        created_at: iso(-2 * 60 * 60_000),
        updated_at: iso(-2 * 60 * 60_000),
        delivered_at: null,
        read_at: null,
      },
      {
        id: 'notification-3',
        kind: 'system',
        title: 'Demo notification: welcome',
        body: 'Notifications stay in this browser tab in demo mode and are never written to localStorage.',
        priority: 'normal',
        action_label: null,
        action_target: null,
        status: 'read',
        channel_state: 'skipped',
        deliver_at: iso(-24 * 60 * 60_000),
        created_at: iso(-24 * 60 * 60_000),
        updated_at: iso(-1 * 60 * 60_000),
        delivered_at: null,
        read_at: iso(-1 * 60 * 60_000),
      },
    ];
    for (const item of seeded) {
      this.notifications.set(item.id, item);
    }
  }

  private seedGoogleData(): void {
    const nowMs = this.now().getTime();
    this.googleAuditSequence = 2;
    this.googleAudit.push(
      {
        id: 1,
        action: 'oauth_callback',
        service: 'account',
        status: 'success',
        error_code: null,
        metadata: { scope_count: 4 },
        created_at: new Date(nowMs - 35 * 60_000).toISOString(),
      },
      {
        id: 2,
        action: 'calendar_check',
        service: 'calendar',
        status: 'success',
        error_code: null,
        metadata: {},
        created_at: new Date(nowMs - 20 * 60_000).toISOString(),
      },
    );
  }

  private mockGoogleGrantedScopes(): string[] {
    if (!this.googleConnected) {
      return [];
    }
    return [...MOCK_GOOGLE_BASE_SCOPES, ...MOCK_GOOGLE_READ_SCOPES.calendar];
  }

  private buildMockGoogleStatus(): GoogleStatusResponse {
    const connected = this.googleConnected;
    const grantedScopes = this.mockGoogleGrantedScopes();
    const readServices: GoogleServiceId[] = ['calendar'];
    const requiredScopes = [...MOCK_GOOGLE_BASE_SCOPES, ...MOCK_GOOGLE_READ_SCOPES.calendar];
    const missingRequired = connected
      ? requiredScopes.filter((scope) => !grantedScopes.includes(scope))
      : [...requiredScopes];
    const serviceStatuses: GoogleServiceStatus[] = MOCK_GOOGLE_SERVICE_ORDER.map(
      (service) => {
        const readEnabled = readServices.includes(service);
        const readScopes = [...MOCK_GOOGLE_READ_SCOPES[service]];
        const missingRead = readScopes.filter(
          (scope) => !grantedScopes.includes(scope),
        );
        const consentGranted = this.googleConsent.get(service) === true;
        const consentOk = consentGranted || false;
        const readAvailable = Boolean(
          connected && readEnabled && consentOk && missingRead.length === 0,
        );
        const writeFeatures: GoogleServiceWriteFeature[] =
          MOCK_GOOGLE_WRITE_FEATURES.filter(
            (feature) => feature.service === service,
          ).map((feature) => ({
            id: feature.id,
            enabled: false,
            scopes: [...feature.scopes],
            scope_descriptions: feature.scopes.map(mockGoogleScopeDescription),
            missing_scopes: feature.scopes.filter(
              (scope) => !grantedScopes.includes(scope),
            ),
            requires_approval: true,
          }));
        const hasAnyFeature = readEnabled;
        let state: GoogleServiceState;
        if (!connected) {
          state = hasAnyFeature ? 'not_connected' : 'disabled';
        } else if (!hasAnyFeature) {
          state = 'disabled';
        } else if (!consentOk) {
          state = 'needs_consent';
        } else if (readEnabled && missingRead.length > 0) {
          state = 'needs_scope';
        } else {
          state = 'ready';
        }
        return {
          id: service,
          name: service[0].toUpperCase() + service.slice(1),
          read_enabled: readEnabled,
          read_scopes: readScopes,
          read_scope_descriptions: readScopes.map(mockGoogleScopeDescription),
          missing_read_scopes: missingRead,
          scopes_granted: Boolean(readEnabled && missingRead.length === 0),
          write_features: writeFeatures,
          limitation: MOCK_GOOGLE_LIMITATIONS[service],
          consent_granted: consentGranted,
          consent_required: true,
          read_available: readAvailable,
          state,
        };
      },
    );
    const flatWriteFeatures: GoogleWriteFeature[] = MOCK_GOOGLE_WRITE_FEATURES.map(
      (feature) => {
        const scopes = [...feature.scopes];
        const missingScopes = scopes.filter(
          (scope) => !grantedScopes.includes(scope),
        );
        const item: GoogleWriteFeature = {
          id: feature.id,
          service: feature.service,
          enabled: false,
          scopes,
          scope_descriptions: scopes.map(mockGoogleScopeDescription),
          missing_scopes: missingScopes,
          requires_approval: true,
          description: feature.description,
          available: false,
        };
        if (feature.id === 'drive_organize') {
          item.delete_enabled = false;
        }
        return item;
      },
    );
    const calendarConsent = this.googleConsent.get('calendar') === true;
    const notice = !connected
      ? 'No Google account is connected. Review requested scopes, then connect from this page.'
      : !calendarConsent
        ? 'Review and grant data-sharing consent for each enabled Google service before reading data or running tools.'
        : null;
    const nowMs = this.now().getTime();
    return {
      enabled: true,
      configured: true,
      connected,
      account: connected
        ? {
            email: 'demo.student@example.invalid',
            sub: 'synthetic-demo-google-sub',
          }
        : null,
      expires_at: connected
        ? new Date(nowMs + 60 * 60_000).toISOString()
        : null,
      token_expired: false,
      token_store_error: false,
      needs_reauth: false,
      updated_at: connected
        ? new Date(nowMs - 30 * 60_000).toISOString()
        : null,
      can_connect: true,
      can_disconnect: connected,
      redirect_uri: 'https://demo.athena.invalid/google/oauth/callback',
      redirect_path: '/google/oauth/callback',
      read_services: readServices,
      write_features: flatWriteFeatures,
      required_scopes: requiredScopes,
      granted_scopes: grantedScopes,
      missing_scopes: missingRequired,
      scope_descriptions: Object.fromEntries(
        requiredScopes.map((scope) => [scope, mockGoogleScopeDescription(scope)]),
      ),
      consent_required: true,
      services: serviceStatuses,
      limitations: { ...MOCK_GOOGLE_LIMITATIONS },
      drive_delete_enabled: false,
      notice,
    };
  }

  private buildMockDocument(
    rootId: string,
    definition: MockFileDefinition,
    createdAt: string,
  ): ProcessedDocumentDetail {
    this.documentSequence += 1;
    const extension = mockExtensionOf(definition.relativePath);
    const info = mockFormatFor(extension);
    if (!info) {
      throw mockError(
        422,
        'unsupported_file_type',
        'This file type is not supported.',
      );
    }
    const tables = (definition.tables ?? []).map((table) => ({
      ...table,
      columns: [...table.columns],
      rows: table.rows.map((row) => [...row]),
    }));
    const warnings = [...(definition.warnings ?? [])];
    const content = definition.content;
    const words = content.trim() ? content.trim().split(/\s+/).length : 0;
    const name =
      definition.relativePath.split('/').at(-1) ?? definition.relativePath;
    return {
      id: `demo-document-${this.documentSequence}`,
      root_id: rootId,
      root_available: rootId === 'root-demo-notes',
      relative_path: definition.relativePath,
      display_name: name,
      extension,
      media_type: info.media_type,
      size_bytes: definition.sizeBytes,
      source_modified_at: new Date(
        this.now().getTime() + definition.modifiedOffsetMs,
      ).toISOString(),
      word_count: words,
      char_count: content.length,
      has_text: content.trim().length > 0,
      status: warnings.length > 0 ? 'processed_with_warnings' : 'processed',
      metadata: { ...(definition.metadata ?? {}) },
      warnings,
      table_count: tables.length,
      table_summaries: tables.map((table, index) => ({
        index,
        name: table.name,
        row_count: table.row_count,
        column_count: table.column_count,
        truncated: table.truncated,
      })),
      created_at: createdAt,
      extracted_text: content,
      excerpt: content.slice(0, 400).replace(/\s+/g, ' ').trim(),
      tables,
    };
  }

  private mockSyntheticAttribution(taskCategory: string) {
    return {
      model_key: 'demo-balanced',
      provider_id: DEMO_PROVIDER_ID,
      model_id: 'synthetic-balanced',
      route_mode: 'auto',
      task_category: taskCategory,
      fallback_used: false,
    };
  }

  private seedDemoData(): void {
    const nowMs = this.now().getTime();
    const iso = (offsetMs: number) => new Date(nowMs + offsetMs).toISOString();

    const studyId = 'demo-study-week';
    const studyMessages: Message[] = [
      {
        id: 'demo-message-1',
        conversation_id: studyId,
        role: 'user',
        content: 'What can I explore in demo mode?',
        status: 'complete',
        created_at: iso(-42 * 60_000),
        updated_at: iso(-42 * 60_000),
      },
      {
        id: 'demo-message-2',
        conversation_id: studyId,
        role: 'assistant',
        content:
          'This is a synthetic demo conversation. No live model or backend was contacted.\n\nYou can open this thread, start a new conversation, and send a message to preview streaming replies, timestamps, and the Stop control. Everything here is illustrative and resets when you reload the page.',
        status: 'complete',
        model_key: 'demo-balanced',
        provider_id: DEMO_PROVIDER_ID,
        model_id: 'synthetic-balanced',
        route_mode: 'auto',
        task_category: 'everyday_conversation',
        fallback_used: false,
        created_at: iso(-41 * 60_000),
        updated_at: iso(-41 * 60_000),
      },
    ];
    const studyConversation: Conversation = {
      id: studyId,
      title: 'Demo: Exploring the workspace',
      override_model_key: null,
      created_at: iso(-42 * 60_000),
      updated_at: iso(-41 * 60_000),
    };

    const decisionId = 'demo-decision';
    const decisionMessages: Message[] = [
      {
        id: 'demo-message-3',
        conversation_id: decisionId,
        role: 'user',
        content: 'How could I frame a decision clearly?',
        status: 'complete',
        created_at: iso(-26 * 60 * 60_000),
        updated_at: iso(-26 * 60 * 60_000),
      },
      {
        id: 'demo-message-4',
        conversation_id: decisionId,
        role: 'assistant',
        content:
          'A synthetic example: name the choice in one sentence, list what matters most, note which parts are reversible, and identify the next small step that would reduce uncertainty.',
        status: 'complete',
        model_key: 'demo-balanced',
        provider_id: DEMO_PROVIDER_ID,
        model_id: 'synthetic-balanced',
        route_mode: 'auto',
        task_category: 'reasoning',
        fallback_used: false,
        created_at: iso(-26 * 60 * 60_000 + 20_000),
        updated_at: iso(-26 * 60 * 60_000 + 20_000),
      },
    ];
    const decisionConversation: Conversation = {
      id: decisionId,
      title: 'Demo: Framing a decision',
      override_model_key: null,
      created_at: iso(-26 * 60 * 60_000),
      updated_at: iso(-26 * 60 * 60_000 + 20_000),
    };

    this.conversations.set(studyId, studyConversation);
    this.conversations.set(decisionId, decisionConversation);
    this.messages.set(studyId, studyMessages);
    this.messages.set(decisionId, decisionMessages);

    this.seedDemoMemories(iso);
  }

  private seedDemoMemories(iso: (offsetMs: number) => string): void {
    const seeded: Array<{
      id: string;
      category: MemoryCategory;
      content: string;
      subject: string | null;
      source: MemorySource;
      sourceRef: string | null;
      confidence: number;
      conversationId: string | null;
      offsetMs: number;
    }> = [
      {
        id: 'demo-memory-1',
        category: 'user_preference',
        content:
          'Demo preference: keep replies concise and include practical examples.',
        subject: 'demo_response_style',
        source: 'user_explicit',
        sourceRef: null,
        confidence: 0.95,
        conversationId: null,
        offsetMs: -30 * 60_000,
      },
      {
        id: 'demo-memory-2',
        category: 'project_goal',
        content:
          'Demo goal: explore how ATHENA stores, corrects and deletes long-term memories.',
        subject: 'demo_goal',
        source: 'chat_explicit',
        sourceRef: 'demo-message-1',
        confidence: 0.9,
        conversationId: 'demo-study-week',
        offsetMs: -25 * 60_000,
      },
      {
        id: 'demo-memory-3',
        category: 'episodic_summary',
        content:
          'Compact summary of 2 earlier completed message(s): synthetic demo conversation about exploring the workspace.',
        subject: 'conversation_summary:demo-study-week',
        source: 'conversation_summary',
        sourceRef: 'demo-study-week',
        confidence: 0.8,
        conversationId: 'demo-study-week',
        offsetMs: -20 * 60_000,
      },
    ];
    for (const item of seeded) {
      const timestamp = iso(item.offsetMs);
      const memory: Memory = {
        id: item.id,
        category: item.category,
        content: item.content,
        subject: item.subject,
        source: item.source,
        source_ref: item.sourceRef,
        confidence: item.confidence,
        status: 'active',
        supersedes_id: null,
        superseded_by: null,
        conversation_id: item.conversationId,
        created_at: timestamp,
        updated_at: timestamp,
      };
      this.memories.set(memory.id, memory);
      this.recordMemoryHistory(memory.id, {
        action: 'created',
        previousContent: null,
        newContent: memory.content,
        actor: 'user',
        createdAt: timestamp,
      });
    }
  }

  private recordMemoryHistory(
    memoryId: string,
    entry: {
      action: string;
      previousContent: string | null;
      newContent: string;
      actor: string;
      createdAt: string;
    },
  ): void {
    this.historySequence += 1;
    const history = this.memoryHistory.get(memoryId) ?? [];
    history.push({
      id: this.historySequence,
      memory_id: memoryId,
      action: entry.action,
      previous_content: entry.previousContent,
      new_content: entry.newContent,
      actor: entry.actor,
      created_at: entry.createdAt,
    });
    this.memoryHistory.set(memoryId, history);
  }

  private validateDemoMemoryContent(content: string): string {
    const cleaned = content.trim();
    if (!cleaned) {
      throw new ApiError({
        status: 422,
        code: 'invalid_memory',
        message: 'Memory content must not be empty.',
      });
    }
    if (cleaned.length > 4000) {
      throw new ApiError({
        status: 422,
        code: 'invalid_memory',
        message: 'Memory content must be 4000 characters or fewer.',
      });
    }
    if (containsSensitiveDemoText(cleaned)) {
      throw new ApiError({
        status: 422,
        code: 'sensitive_memory_rejected',
        message: 'Memory content appears to contain a secret and was not stored.',
      });
    }
    return cleaned;
  }

  private normalizeDemoSubject(subject: string | null | undefined): string | null {
    if (!subject) {
      return null;
    }
    const cleaned = subject.replace(/\s+/g, ' ').trim().toLowerCase();
    if (!cleaned) {
      return null;
    }
    if (cleaned.length > 120) {
      throw new ApiError({
        status: 422,
        code: 'invalid_memory',
        message: 'Memory subject must be 120 characters or fewer.',
      });
    }
    return cleaned;
  }

  async getHealth(options: RequestOptions = {}): Promise<HealthResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return { status: 'ok', service: 'ATHENA', version: 'demo' };
  }

  async getReadiness(options: RequestOptions = {}): Promise<ReadyResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      status: 'ready',
      checks: {
        database: { ok: true },
        auth: { configured: true, reason: null },
        llm_provider: {
          configured: true,
          provider: 'demo',
          model: 'synthetic-preview',
          reason: null,
        },
        voice: {
          enabled: true,
          ready: true,
          stt: {
            configured: true,
            provider: 'demo',
            model: 'synthetic-transcription',
            reason: null,
          },
          tts: {
            configured: true,
            provider: 'browser',
            mode: 'browser',
            model: 'browser-speech-synthesis',
            voice: 'synthetic',
            reason: null,
          },
        },
      },
    };
  }

  async getSession(options: RequestOptions = {}): Promise<SessionResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      authenticated: true,
      expires_at: new Date(this.now().getTime() + 7 * 24 * 60 * 60_000).toISOString(),
      device_id: 'demo-current-device',
    };
  }

  async listDevices(options: RequestOptions = {}): Promise<DevicesResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const now = this.now().toISOString();
    return {
      devices: [
        {
          id: 'demo-current-device',
          name: 'This browser',
          user_agent_summary: 'Demo browser',
          ip_prefix: '127.0.0.0/24',
          created_at: now,
          last_seen_at: now,
          expires_at: new Date(
            this.now().getTime() + 30 * 24 * 60 * 60_000,
          ).toISOString(),
          current: true,
        },
      ],
      current_device_id: 'demo-current-device',
    };
  }

  async renameDevice(
    deviceId: string,
    deviceName: string,
    options: RequestOptions = {},
  ): Promise<RenameDeviceResponse> {
    const devices = await this.listDevices(options);
    const device = devices.devices.find((item) => item.id === deviceId);
    if (!device) {
      throw new ApiError({
        status: 404,
        code: 'device_not_found',
        message: 'Device not found.',
      });
    }
    return { device: { ...device, name: deviceName.trim() || device.name } };
  }

  async revokeDevice(
    deviceId: string,
    options: RequestOptions = {},
  ): Promise<RevokeDeviceResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      revoked: true,
      current: deviceId === 'demo-current-device',
      device_id: deviceId,
    };
  }

  async revokeOtherDevices(
    options: RequestOptions = {},
  ): Promise<RevokeOtherDevicesResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return { revoked_count: 0, current_device_id: 'demo-current-device' };
  }

  async login(password: string, options: RequestOptions = {}): Promise<SessionResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!password.trim()) {
      throw new ApiError({
        status: 401,
        code: 'invalid_credentials',
        message: 'Invalid credentials.',
      });
    }
    return this.getSession(options);
  }

  async logout(options: RequestOptions = {}): Promise<LogoutResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return { authenticated: false };
  }

  async listSpaces(options: RequestOptions = {}): Promise<Space[]> {
    await abortableDelay(this.latencyMs, options.signal);
    return [...this.spaces.values()]
      .map((space) => ({ ...space }))
      .sort((a, b) => a.name.localeCompare(b.name));
  }

  async createSpace(input: SpaceInput, options: RequestOptions = {}): Promise<Space> {
    await abortableDelay(this.latencyMs, options.signal);
    const name = input.name.trim().slice(0, 80);
    if (!name) {
      throw mockError(422, 'invalid_space', 'Space name must not be empty.');
    }
    this.spaceSequence += 1;
    const timestamp = this.now().toISOString();
    const space: Space = {
      id: `demo-space-${this.spaceSequence}`,
      name,
      instructions: (input.instructions ?? '').trim().slice(0, 2000),
      created_at: timestamp,
      updated_at: timestamp,
    };
    this.spaces.set(space.id, space);
    return { ...space };
  }

  async updateSpace(
    spaceId: string,
    input: Partial<SpaceInput>,
    options: RequestOptions = {},
  ): Promise<Space> {
    await abortableDelay(this.latencyMs, options.signal);
    const existing = this.spaces.get(spaceId);
    if (!existing) {
      throw mockError(404, 'space_not_found', 'Space not found.');
    }
    const updated: Space = {
      ...existing,
      name:
        input.name === undefined
          ? existing.name
          : input.name.trim().slice(0, 80) || existing.name,
      instructions:
        input.instructions === undefined
          ? existing.instructions
          : input.instructions.trim().slice(0, 2000),
      updated_at: this.now().toISOString(),
    };
    this.spaces.set(spaceId, updated);
    return { ...updated };
  }

  async deleteSpace(
    spaceId: string,
    options: RequestOptions = {},
  ): Promise<{ deleted: true; id: string }> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!this.spaces.delete(spaceId)) {
      throw mockError(404, 'space_not_found', 'Space not found.');
    }
    for (const [id, conversation] of this.conversations) {
      if (conversation.space_id === spaceId) {
        this.conversations.set(id, { ...conversation, space_id: null });
      }
    }
    if (this.activeSpaceId === spaceId) {
      this.activeSpaceId = null;
      this.uiState = { ...this.uiState, active_space_id: null };
    }
    return { deleted: true, id: spaceId };
  }

  async setConversationSpace(
    conversationId: string,
    spaceId: string | null,
    options: RequestOptions = {},
  ): Promise<Conversation> {
    await abortableDelay(this.latencyMs, options.signal);
    const conversation = this.conversations.get(conversationId);
    if (!conversation) {
      throw mockError(404, 'conversation_not_found', 'Conversation not found.');
    }
    if (spaceId !== null && !this.spaces.has(spaceId)) {
      throw mockError(404, 'space_not_found', 'Space not found.');
    }
    const updated = { ...conversation, space_id: spaceId };
    this.conversations.set(conversationId, updated);
    return { ...updated };
  }

  async getUiState(options: RequestOptions = {}): Promise<UiState> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      last_conversation_id: this.uiState.last_conversation_id,
      scroll_offsets: { ...this.uiState.scroll_offsets },
      active_space_id: this.activeSpaceId,
    };
  }

  async saveUiState(state: UiState, options: RequestOptions = {}): Promise<UiState> {
    await abortableDelay(this.latencyMs, options.signal);
    if (state.active_space_id !== undefined) {
      if (state.active_space_id !== null && !this.spaces.has(state.active_space_id)) {
        throw mockError(404, 'space_not_found', 'Space not found.');
      }
      this.activeSpaceId = state.active_space_id;
    }
    this.uiState = {
      last_conversation_id: state.last_conversation_id,
      scroll_offsets: { ...state.scroll_offsets },
      active_space_id: this.activeSpaceId,
    };
    return { ...this.uiState };
  }

  async getCaptureStatus(options: RequestOptions = {}): Promise<CaptureStatusResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      enabled: { ...this.captureSettings },
      gmail_available: this.googleConnected,
      drive_available: this.googleConnected,
      gmail_label: 'athena',
      drive_folder: 'Athena Inbox',
      min_poll_interval_seconds: 300,
      auto_accept: false,
    };
  }

  async updateCaptureSettings(
    input: Partial<CaptureSettings>,
    options: RequestOptions = {},
  ): Promise<CaptureStatusResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    this.captureSettings = {
      gmail_enabled:
        input.gmail_enabled === undefined
          ? this.captureSettings.gmail_enabled
          : Boolean(input.gmail_enabled),
      drive_enabled:
        input.drive_enabled === undefined
          ? this.captureSettings.drive_enabled
          : Boolean(input.drive_enabled),
    };
    return this.getCaptureStatus({ signal: options.signal });
  }

  async pollCapture(
    input: CapturePollInput,
    options: RequestOptions = {},
  ): Promise<CapturePollResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const source = input.source;
    if (!source || !this.captureSettings[`${source}_enabled`]) {
      throw mockError(409, 'capture_disabled', 'Capture is disabled. Enable it first.');
    }
    this.inboxSequence += 1;
    const timestamp = this.now().toISOString();
    const item: InboxItem = {
      id: `demo-inbox-${this.inboxSequence}`,
      source,
      space_id: this.activeSpaceId,
      title: source === 'gmail' ? 'Synthetic capture email' : 'Synthetic capture file',
      summary: 'Synthetic demo summary. No live Gmail or Drive data was read.',
      status: 'new',
      created_at: timestamp,
      updated_at: timestamp,
    };
    this.inboxItems.set(item.id, item);
    return {
      captured: 1,
      sources: [{ source, enabled: true, captured: 1, skipped: 0 }],
    };
  }

  async listInbox(options: InboxListOptions = {}): Promise<InboxListResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    let items = [...this.inboxItems.values()];
    if (options.status) {
      items = items.filter((item) => item.status === options.status);
    }
    if (options.source) {
      items = items.filter((item) => item.source === options.source);
    }
    items.sort((a, b) => b.created_at.localeCompare(a.created_at));
    const total = items.length;
    const offset = options.offset ?? 0;
    const limit = options.limit ?? 50;
    return {
      items: items.slice(offset, offset + limit).map((item) => ({ ...item })),
      total,
      limit,
      offset,
    };
  }

  async updateInboxItem(
    itemId: string,
    status: InboxItem['status'],
    options: RequestOptions = {},
  ): Promise<InboxItem> {
    await abortableDelay(this.latencyMs, options.signal);
    const item = this.inboxItems.get(itemId);
    if (!item) {
      throw mockError(404, 'inbox_item_not_found', 'Inbox item not found.');
    }
    const updated = { ...item, status, updated_at: this.now().toISOString() };
    this.inboxItems.set(itemId, updated);
    return { ...updated };
  }

  async listBriefingItems(
    options: RequestOptions & { status?: BriefingItem['status'] } = {},
  ): Promise<BriefingItemsResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    let items = [...this.briefingItems.values()];
    if (options.status) {
      items = items.filter((item) => item.status === options.status);
    }
    items.sort((a, b) => a.deliver_at.localeCompare(b.deliver_at));
    return { briefings: items.map((item) => ({ ...item })), total: items.length, limit: 100, offset: 0 };
  }

  async refreshBriefingItems(options: RequestOptions = {}): Promise<Record<string, unknown>> {
    await abortableDelay(this.latencyMs, options.signal);
    return { enabled: true, generated_tasks: 0, generated_calendar: 0, delivered: 0, errors: [] };
  }

  async dismissBriefingItem(
    briefingId: string,
    options: RequestOptions = {},
  ): Promise<BriefingItem> {
    await abortableDelay(this.latencyMs, options.signal);
    const item = this.briefingItems.get(briefingId);
    if (!item) {
      throw mockError(404, 'briefing_not_found', 'Briefing not found.');
    }
    const updated = { ...item, status: 'dismissed' as const };
    this.briefingItems.set(briefingId, updated);
    return { ...updated };
  }

  async listNotifications(
    options: NotificationListOptions = {},
  ): Promise<NotificationListResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const all = [...this.notifications.values()];
    const unreadCount = all.filter((item) => item.status === 'unread').length;
    let filtered = options.status
      ? all.filter((item) => item.status === options.status)
      : all.filter((item) => item.status !== 'dismissed');
    filtered = filtered.sort(
      (a, b) =>
        b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id),
    );
    const total = filtered.length;
    const offset = options.offset ?? 0;
    const limit = options.limit ?? 50;
    return {
      notifications: filtered
        .slice(offset, offset + limit)
        .map((item) => ({ ...item })),
      total,
      unread_count: unreadCount,
      limit,
      offset,
    };
  }

  async markNotificationRead(
    notificationId: string,
    options: RequestOptions = {},
  ): Promise<AthenaNotification> {
    await abortableDelay(this.latencyMs, options.signal);
    const item = this.notifications.get(notificationId);
    if (!item) {
      throw mockError(404, 'notification_not_found', 'Notification not found.');
    }
    if (item.status !== 'unread') {
      return { ...item };
    }
    const timestamp = this.now().toISOString();
    const updated: AthenaNotification = {
      ...item,
      status: 'read',
      read_at: item.read_at ?? timestamp,
      updated_at: timestamp,
    };
    this.notifications.set(notificationId, updated);
    return { ...updated };
  }

  async dismissNotification(
    notificationId: string,
    options: RequestOptions = {},
  ): Promise<AthenaNotification> {
    await abortableDelay(this.latencyMs, options.signal);
    const item = this.notifications.get(notificationId);
    if (!item) {
      throw mockError(404, 'notification_not_found', 'Notification not found.');
    }
    if (item.status === 'dismissed') {
      return { ...item };
    }
    const updated: AthenaNotification = {
      ...item,
      status: 'dismissed',
      updated_at: this.now().toISOString(),
    };
    this.notifications.set(notificationId, updated);
    return { ...updated };
  }

  async markAllNotificationsRead(
    options: RequestOptions = {},
  ): Promise<NotificationReadAllResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const timestamp = this.now().toISOString();
    let updated = 0;
    for (const [id, item] of this.notifications) {
      if (item.status !== 'unread') {
        continue;
      }
      this.notifications.set(id, {
        ...item,
        status: 'read',
        read_at: item.read_at ?? timestamp,
        updated_at: timestamp,
      });
      updated += 1;
    }
    return { updated };
  }

  async getPushNotificationStatus(
    options: RequestOptions = {},
  ): Promise<PushNotificationStatusResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      configured: this.pushConfigured,
      public_key: this.pushConfigured ? MOCK_PUSH_PUBLIC_KEY : null,
      subscriptions: [...this.pushSubscriptions.values()]
        .sort(
          (a, b) =>
            b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id),
        )
        .map((item) => ({ ...item })),
      max_subscriptions: MOCK_PUSH_MAX_SUBSCRIPTIONS,
    };
  }

  async registerPushSubscription(
    input: PushSubscriptionInput,
    options: RequestOptions = {},
  ): Promise<PushSubscriptionRegisterResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!this.pushConfigured) {
      throw mockError(
        422,
        'invalid_push_subscription',
        'Phone notifications are not configured on the server.',
      );
    }
    const endpoint = input.endpoint.trim();
    if (
      !endpoint.startsWith('https://') ||
      endpoint.length > 2048 ||
      !input.keys.p256dh.trim() ||
      !input.keys.auth.trim()
    ) {
      throw mockError(
        422,
        'invalid_push_subscription',
        'Push subscription is invalid.',
      );
    }
    const existingId = this.pushEndpoints.get(endpoint);
    if (
      !existingId &&
      this.pushSubscriptions.size >= MOCK_PUSH_MAX_SUBSCRIPTIONS
    ) {
      throw mockError(
        409,
        'push_subscription_limit',
        'This device has reached the maximum number of push subscriptions.',
      );
    }
    const timestamp = this.now().toISOString();
    const existing = existingId
      ? this.pushSubscriptions.get(existingId)
      : undefined;
    const label =
      (input.label ?? '').replace(/\s+/g, ' ').trim().slice(0, 80) ||
      'Phone notifications';
    const id = existing?.id ?? `push-demo-${++this.pushSequence}`;
    const subscription: PushSubscriptionSummary = {
      id,
      label,
      created_at: existing?.created_at ?? timestamp,
      updated_at: timestamp,
      last_success_at: existing?.last_success_at ?? null,
      last_failure_at: existing?.last_failure_at ?? null,
      failure_count: existing?.failure_count ?? 0,
    };
    if (!existing) {
      this.pushEndpoints.set(endpoint, id);
    }
    this.pushSubscriptions.set(id, subscription);
    return { subscription: { ...subscription } };
  }

  async removePushSubscription(
    subscriptionId: string,
    options: RequestOptions = {},
  ): Promise<PushSubscriptionRemoveResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!this.pushSubscriptions.has(subscriptionId)) {
      throw mockError(
        404,
        'push_subscription_not_found',
        'Push subscription not found.',
      );
    }
    this.pushSubscriptions.delete(subscriptionId);
    for (const [endpoint, id] of this.pushEndpoints) {
      if (id === subscriptionId) {
        this.pushEndpoints.delete(endpoint);
      }
    }
    return { removed: true, subscription_id: subscriptionId };
  }

  async sendPushTestNotification(
    options: RequestOptions = {},
  ): Promise<PushNotificationTestResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!this.pushConfigured) {
      throw mockError(
        503,
        'web_push_not_configured',
        'Phone notifications are not configured on the server.',
      );
    }
    if (this.pushSubscriptions.size === 0) {
      throw mockError(
        409,
        'push_not_subscribed',
        'Enable phone notifications on this device first.',
      );
    }
    const delivered = this.pushSubscriptions.size;
    const timestamp = this.now().toISOString();
    for (const [id, item] of this.pushSubscriptions) {
      this.pushSubscriptions.set(id, { ...item, last_success_at: timestamp });
    }
    return { delivered, failed: 0, removed: 0 };
  }

  async uploadImage(
    data: Blob | ArrayBuffer | Uint8Array,
    mimeType: string,
    options: RequestOptions = {},
  ): Promise<ImageUploadResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const bytes =
      data instanceof Blob
        ? data.size
        : data instanceof ArrayBuffer
          ? data.byteLength
          : data.byteLength;
    if (mimeType !== 'image/png' && mimeType !== 'image/jpeg') {
      throw mockError(422, 'unsupported_image_type', 'Only JPEG and PNG images are supported.');
    }
    return {
      image: {
        id: `demo-image-${Date.now()}`,
        mime_type: mimeType,
        bytes,
        expires_at: new Date(this.now().getTime() + 10 * 60_000).toISOString(),
      },
      vision_available: false,
      vision_hint:
        "No enabled model declares vision capability. Add 'vision' to an enabled model in config/models.yaml to enable photo input.",
    };
  }

  async listConversations(options: RequestOptions = {}): Promise<Conversation[]> {
    await abortableDelay(this.latencyMs, options.signal);
    return sortConversations([...this.conversations.values()]).map(cloneConversation);
  }

  async searchConversations(
    options: ConversationSearchOptions,
  ): Promise<ConversationSearchResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const query = String(options.query ?? '').trim();
    if (!query) {
      throw new ApiError({
        status: 422,
        code: 'invalid_conversation_search',
        message: 'Conversation search query is required.',
      });
    }
    if (query.length > 200) {
      throw new ApiError({
        status: 422,
        code: 'invalid_conversation_search',
        message: 'Conversation search query must be 200 characters or fewer.',
      });
    }
    const parseBound = (value: string | undefined, end: boolean): number | null => {
      const cleaned = value?.trim();
      if (!cleaned) return null;
      const parsed =
        cleaned.length === 10
          ? new Date(`${cleaned}T${end ? '23:59:59.999' : '00:00:00.000'}Z`)
          : new Date(cleaned);
      if (Number.isNaN(parsed.getTime())) {
        throw new ApiError({
          status: 422,
          code: 'invalid_conversation_search',
          message: 'Invalid date filter.',
        });
      }
      return parsed.getTime();
    };
    const start = parseBound(options.dateFrom, false);
    const end = parseBound(options.dateTo, true);
    if (start !== null && end !== null && start > end) {
      throw new ApiError({
        status: 422,
        code: 'invalid_conversation_search',
        message: 'date_from must not be after date_to.',
      });
    }
    const tokens = query
      .toLowerCase()
      .split(/[^a-z0-9_]+/)
      .filter((token) => token.length > 0);
    const targetSpace = options.spaceId?.trim() || null;
    const matches: Array<{ result: ConversationSearchResult; rank: number }> = [];
    for (const conversation of this.conversations.values()) {
      const spaceId = conversation.space_id ?? null;
      if (targetSpace === null) {
        if (spaceId !== null) continue;
      } else if (spaceId !== null && spaceId !== targetSpace) {
        continue;
      }
      const stamp = new Date(conversation.updated_at).getTime();
      if (start !== null && (Number.isNaN(stamp) || stamp < start)) continue;
      if (end !== null && (Number.isNaN(stamp) || stamp > end)) continue;
      let best: { message: Message; matched: number } | null = null;
      for (const message of this.messages.get(conversation.id) ?? []) {
        if (message.role !== 'user' && message.role !== 'assistant') continue;
        if (message.status !== 'complete') continue;
        const content = message.content?.trim() ?? '';
        if (!content || !/[a-z0-9]/i.test(content)) continue;
        const lowered = content.toLowerCase();
        const matched = tokens.filter((token) => lowered.includes(token)).length;
        if (matched > 0 && (!best || matched > best.matched)) {
          best = { message, matched };
        }
      }
      if (!best) continue;
      const content = best.message.content.replace(/\s+/g, ' ').trim();
      let snippet = content;
      if (content.length > 220) {
        const lowered = content.toLowerCase();
        const firstMatch = tokens.reduce((found, token) => {
          const index = lowered.indexOf(token);
          if (index < 0) return found;
          return found < 0 || index < found ? index : found;
        }, -1);
        const snippetStart = Math.max(0, (firstMatch < 0 ? 0 : firstMatch) - 70);
        snippet =
          `${snippetStart > 0 ? '…' : ''}${content.slice(
            snippetStart,
            snippetStart + 220,
          ).trim()}${snippetStart + 220 < content.length ? '…' : ''}`;
      }
      const rank = best.matched / Math.max(1, tokens.length);
      matches.push({
        rank,
        result: {
          conversation_id: conversation.id,
          conversation_title: conversation.title || 'Conversation',
          snippet,
          anchor_message_id: best.message.id,
          role_label: best.message.role,
          seq: 0,
          score: Math.round((rank * 0.5 + 0.01) * 10000) / 10000,
          created_at: conversation.created_at,
          updated_at: conversation.updated_at,
        },
      });
    }
    matches.sort(
      (a, b) =>
        b.rank - a.rank ||
        new Date(b.result.updated_at).getTime() -
          new Date(a.result.updated_at).getTime(),
    );
    const limit = Math.min(Math.max(options.limit ?? 5, 1), 10);
    const results = matches.slice(0, limit).map((item) => item.result);
    return {
      query,
      results,
      total: matches.length,
      returned: results.length,
      has_more: matches.length > results.length,
      search_mode: 'keyword',
    };
  }

  async createConversation(
    title?: string,
    options: CreateConversationOptions = {},
  ): Promise<Conversation> {
    await abortableDelay(this.latencyMs, options.signal);
    this.sequence += 1;
    const timestamp = this.now().toISOString();
    const conversation: Conversation = {
      id: `demo-conversation-${this.sequence}`,
      title: (title ?? '').trim().slice(0, 200) || 'New conversation',
      override_model_key: null,
      space_id:
        options.spaceId === undefined
          ? this.activeSpaceId
          : options.spaceId && this.spaces.has(options.spaceId)
            ? options.spaceId
            : null,
      created_at: timestamp,
      updated_at: timestamp,
    };
    this.conversations.set(conversation.id, conversation);
    this.messages.set(conversation.id, []);
    return cloneConversation(conversation);
  }

  async getMessages(
    conversationId: string,
    options: RequestOptions = {},
  ): Promise<{ conversation: Conversation; messages: Message[] }> {
    await abortableDelay(this.latencyMs, options.signal);
    const conversation = this.conversations.get(conversationId);
    if (!conversation) {
      throw new ApiError({
        status: 404,
        code: 'conversation_not_found',
        message: 'Conversation not found.',
      });
    }
    const messages = this.messages.get(conversationId) ?? [];
    return {
      conversation: cloneConversation(conversation),
      messages: messages.map(cloneMessage),
    };
  }

  async setConversationOverride(
    conversationId: string,
    modelKey: string | null,
    options: RequestOptions = {},
  ): Promise<Conversation> {
    await abortableDelay(this.latencyMs, options.signal);
    const conversation = this.conversations.get(conversationId);
    if (!conversation) {
      throw new ApiError({
        status: 404,
        code: 'conversation_not_found',
        message: 'Conversation not found.',
      });
    }
    if (modelKey !== null) {
      this.validateDemoModel(modelKey);
    }
    conversation.override_model_key = modelKey;
    conversation.updated_at = this.now().toISOString();
    return cloneConversation(conversation);
  }

  async getIntelligence(options: RequestOptions = {}): Promise<IntelligenceResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const taskRoutes: Record<string, TaskRouteInfo> = {};
    for (const category of DEMO_TASK_CATEGORIES) {
      taskRoutes[category] = this.demoTaskRoute(category);
    }
    return {
      registry: {
        version: 1,
        providers: this.demoProviders(),
        models: this.demoModels(),
      },
      mode: this.demoRoutingState(),
      task_categories: [...DEMO_TASK_CATEGORIES],
      task_routes: taskRoutes,
      routing: {
        max_attempts: 3,
        cooldown_seconds: 60,
        quota: 'unknown',
      },
    };
  }

  async setRoutingMode(
    mode: RoutingMode,
    manualModelKey: string | null,
    options: RequestOptions = {},
  ): Promise<RoutingModeState> {
    await abortableDelay(this.latencyMs, options.signal);
    if (mode === 'manual') {
      if (!manualModelKey) {
        throw new ApiError({
          status: 422,
          code: 'invalid_model_selection',
          message: 'A manual model must be selected.',
        });
      }
      const model = this.validateDemoModel(manualModelKey);
      this.manualModelKey = model.key;
    } else {
      this.manualModelKey = null;
    }
    this.routingMode = mode;
    this.routingUpdatedAt = this.now().toISOString();
    return this.demoRoutingState();
  }

  async setTaskRoute(
    taskCategory: string,
    modelKeys: string[],
    options: RequestOptions = {},
  ): Promise<TaskRouteInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!(DEMO_TASK_CATEGORIES as readonly string[]).includes(taskCategory)) {
      throw new ApiError({
        status: 404,
        code: 'task_category_not_found',
        message: 'Task category not found.',
      });
    }
    const models = new Map(this.demoModels().map((model) => [model.key, model]));
    for (const key of modelKeys) {
      const model = models.get(key);
      if (!model || !model.tasks.includes(taskCategory)) {
        throw new ApiError({
          status: 422,
          code: 'invalid_task_route',
          message: 'Task route contains an unknown or unsupported model.',
        });
      }
    }
    if (modelKeys.length === 0) {
      this.customTaskRoutes.delete(taskCategory);
    } else {
      this.customTaskRoutes.set(taskCategory, [...modelKeys]);
    }
    return this.demoTaskRoute(taskCategory);
  }

  async testModel(
    modelKey: string,
    options: RequestOptions = {},
  ): Promise<ModelTestResult> {
    await abortableDelay(this.latencyMs, options.signal);
    const model = this.demoModels().find((item) => item.key === modelKey);
    if (!model) {
      throw new ApiError({
        status: 404,
        code: 'model_not_found',
        message: 'Model not found.',
      });
    }
    if (!model.available) {
      throw new ApiError({
        status: 409,
        code: 'model_unavailable',
        message: 'Selected model is disabled.',
      });
    }
    const latency = 12;
    const health: ModelHealth = {
      ...this.healthFor(modelKey),
      status: 'healthy',
      quota: 'unknown',
      last_result: 'success',
      last_latency_ms: latency,
      last_success_at: this.now().toISOString(),
      last_error_code: null,
      consecutive_failures: 0,
      cooldown_until: null,
    };
    this.modelHealth.set(modelKey, health);
    return {
      model_key: modelKey,
      ok: true,
      code: null,
      message: 'Model test succeeded (synthetic demo result).',
      latency_ms: latency,
      sample: 'OK',
      quota: 'unknown',
      health: { ...health },
    };
  }

  private emptyCustomProviderInfo(): CustomProviderInfo {
    return {
      configured: false,
      provider_id: 'custom-openai',
      connections: [],
      models: [],
      model_key: 'custom-openai',
      label: null,
      base_url: null,
      model_id: null,
      timeout_seconds: null,
      supports_tool_calling: false,
      api_key_configured: false,
      updated_at: null,
    };
  }

  private customProviderSnapshot(): CustomProviderInfo {
    if (this.customConnections.length === 0 && this.customModels.length === 0) {
      return this.emptyCustomProviderInfo();
    }
    const connections = this.customConnections.map((connection) => ({
      ...connection,
      model_count: this.customModels.filter(
        (model) => model.connection_id === connection.id,
      ).length,
    }));
    const models = this.customModels.map((model) => ({ ...model }));
    const primaryModel = models[0] ?? null;
    const primaryConnection =
      connections.find(
        (connection) => connection.id === primaryModel?.connection_id,
      ) ?? connections[0] ?? null;
    const timestamps = [...connections, ...models].map((item) => item.updated_at);
    return {
      configured: connections.length > 0 || models.length > 0,
      provider_id: 'custom-openai',
      connections,
      models,
      model_key: primaryModel?.key ?? 'custom-openai',
      label: primaryModel?.label ?? null,
      base_url: primaryConnection?.base_url ?? null,
      model_id: primaryModel?.model_id ?? null,
      timeout_seconds: primaryModel?.timeout_seconds ?? null,
      supports_tool_calling: primaryModel?.supports_tool_calling ?? false,
      api_key_configured: connections.length > 0,
      updated_at: timestamps.length > 0 ? timestamps.sort().at(-1) ?? null : null,
    };
  }

  private normalizeMockCustomBaseUrl(value: string): string {
    const trimmed = value.trim().replace(/\/+$/, '');
    let parsed: URL;
    try {
      parsed = new URL(trimmed);
    } catch {
      throw new ApiError({
        status: 422,
        code: 'invalid_custom_provider',
        message: 'Base URL must be a valid http(s) URL.',
      });
    }
    if (
      (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') ||
      parsed.username ||
      parsed.password ||
      parsed.search ||
      parsed.hash
    ) {
      throw new ApiError({
        status: 422,
        code: 'invalid_custom_provider',
        message:
          'Base URL must use http or https and cannot include credentials, a query or a fragment.',
      });
    }
    return trimmed;
  }

  private normalizeMockModelId(value: string): string {
    const modelId = value.trim();
    if (!modelId || /\s/.test(modelId)) {
      throw new ApiError({
        status: 422,
        code: 'invalid_custom_provider',
        message: 'Model ID must be a non-empty value without whitespace.',
      });
    }
    return modelId;
  }

  private normalizeMockTimeout(value: number | undefined): number {
    const timeout = value ?? 30;
    if (!Number.isFinite(timeout) || timeout < 1 || timeout > 600) {
      throw new ApiError({
        status: 422,
        code: 'invalid_custom_provider',
        message: 'Timeout must be between 1 and 600 seconds.',
      });
    }
    return timeout;
  }

  private cleanupCustomRemovedKeys(keys: string[]): void {
    if (keys.length === 0) {
      return;
    }
    const removed = new Set(keys);
    for (const key of keys) {
      this.modelHealth.delete(key);
    }
    for (const [category, routeKeys] of [...this.customTaskRoutes.entries()]) {
      const filtered = routeKeys.filter((key) => !removed.has(key));
      if (filtered.length === 0) {
        this.customTaskRoutes.delete(category);
      } else {
        this.customTaskRoutes.set(category, filtered);
      }
    }
    if (this.manualModelKey && removed.has(this.manualModelKey)) {
      this.manualModelKey = null;
      this.routingMode = 'auto';
      this.routingUpdatedAt = this.now().toISOString();
    }
    for (const conversation of this.conversations.values()) {
      if (
        conversation.override_model_key &&
        removed.has(conversation.override_model_key)
      ) {
        conversation.override_model_key = null;
        conversation.updated_at = this.now().toISOString();
      }
    }
  }

  private requireMockConnection(
    connectionId: string,
  ): CustomProviderConnectionInfo {
    const connection = this.customConnections.find(
      (item) => item.id === connectionId,
    );
    if (!connection) {
      throw new ApiError({
        status: 404,
        code: 'custom_connection_not_found',
        message: 'Custom connection not found.',
      });
    }
    return connection;
  }

  async getCustomProvider(
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    return this.customProviderSnapshot();
  }

  async createCustomProviderConnection(
    input: CustomProviderConnectionCreateInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    const baseUrl = this.normalizeMockCustomBaseUrl(input.base_url);
    const apiKey = input.api_key.trim();
    if (!apiKey) {
      throw new ApiError({
        status: 422,
        code: 'api_key_required',
        message: 'Enter an API key for this connection.',
      });
    }
    const nowIso = this.now().toISOString();
    const id = `custom-openai-mock-${++this.customConnectionSequence}`;
    const name =
      input.name?.trim() || new URL(baseUrl).hostname || 'Custom connection';
    this.customConnections.push({
      id,
      name,
      base_url: baseUrl,
      api_key_configured: true,
      model_count: 0,
      created_at: nowIso,
      updated_at: nowIso,
    });
    this.customConnectionKeys.set(id, apiKey);
    return this.customProviderSnapshot();
  }

  async updateCustomProviderConnection(
    connectionId: string,
    input: CustomProviderConnectionUpdateInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    const connection = this.requireMockConnection(connectionId);
    const baseUrl =
      input.base_url !== undefined
        ? this.normalizeMockCustomBaseUrl(input.base_url)
        : connection.base_url;
    const name =
      input.name !== undefined
        ? input.name.trim() || new URL(baseUrl).hostname || connection.name
        : connection.name;
    connection.base_url = baseUrl;
    connection.name = name;
    connection.updated_at = this.now().toISOString();
    if (input.api_key !== undefined && input.api_key.trim() !== '') {
      this.customConnectionKeys.set(connectionId, input.api_key.trim());
    }
    return this.customProviderSnapshot();
  }

  async removeCustomProviderConnection(
    connectionId: string,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    this.requireMockConnection(connectionId);
    const removedKeys = this.customModels
      .filter((model) => model.connection_id === connectionId)
      .map((model) => model.key);
    this.customConnections = this.customConnections.filter(
      (item) => item.id !== connectionId,
    );
    this.customModels = this.customModels.filter(
      (model) => model.connection_id !== connectionId,
    );
    this.customConnectionKeys.delete(connectionId);
    this.cleanupCustomRemovedKeys(removedKeys);
    return this.customProviderSnapshot();
  }

  async addCustomProviderModels(
    connectionId: string,
    input: CustomProviderModelsAddInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    this.requireMockConnection(connectionId);
    const timeout = this.normalizeMockTimeout(input.timeout_seconds);
    const nowIso = this.now().toISOString();
    const existing = new Set(
      this.customModels
        .filter((model) => model.connection_id === connectionId)
        .map((model) => model.model_id),
    );
    const added: CustomProviderModelInfo[] = [];
    for (const rawModelId of input.model_ids) {
      const modelId = this.normalizeMockModelId(rawModelId);
      if (existing.has(modelId)) {
        throw new ApiError({
          status: 422,
          code: 'model_already_configured',
          message: `Model ${modelId} is already configured on this connection.`,
        });
      }
      existing.add(modelId);
      const key = `custom-mock-${++this.customModelSequence}`;
      const record: CustomProviderModelInfo = {
        key,
        connection_id: connectionId,
        model_id: modelId,
        label: modelId,
        timeout_seconds: timeout,
        supports_tool_calling: input.supports_tool_calling ?? false,
        created_at: nowIso,
        updated_at: nowIso,
      };
      added.push(record);
      this.modelHealth.set(key, unknownHealth(key));
    }
    this.customModels.push(...added);
    return this.customProviderSnapshot();
  }

  async updateCustomProviderModel(
    modelKey: string,
    input: CustomProviderModelUpdateInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    const model = this.customModels.find((item) => item.key === modelKey);
    if (!model) {
      throw new ApiError({
        status: 404,
        code: 'custom_model_not_found',
        message: 'Custom model not found.',
      });
    }
    if (input.label !== undefined) {
      model.label = input.label.trim() || model.model_id;
    }
    if (input.timeout_seconds !== undefined) {
      model.timeout_seconds = this.normalizeMockTimeout(input.timeout_seconds);
    }
    if (input.supports_tool_calling !== undefined) {
      model.supports_tool_calling = input.supports_tool_calling;
    }
    model.updated_at = this.now().toISOString();
    return this.customProviderSnapshot();
  }

  async removeCustomProviderModel(
    modelKey: string,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!this.customModels.some((item) => item.key === modelKey)) {
      throw new ApiError({
        status: 404,
        code: 'custom_model_not_found',
        message: 'Custom model not found.',
      });
    }
    this.customModels = this.customModels.filter(
      (item) => item.key !== modelKey,
    );
    this.cleanupCustomRemovedKeys([modelKey]);
    return this.customProviderSnapshot();
  }

  async saveCustomProvider(
    input: CustomProviderInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    const baseUrl = this.normalizeMockCustomBaseUrl(input.base_url);
    const modelId = this.normalizeMockModelId(input.model_id);
    const timeout = this.normalizeMockTimeout(input.timeout_seconds);
    const explicitKey = input.api_key?.trim() ?? '';
    let connection = this.customConnections.find(
      (item) => item.id === 'custom-openai',
    );
    const reusingSavedKey =
      connection !== undefined &&
      this.customConnectionKeys.get(connection.id) !== undefined &&
      connection.base_url === baseUrl;
    if (!explicitKey && !reusingSavedKey) {
      throw new ApiError({
        status: 422,
        code: 'api_key_required',
        message:
          'Enter an API key. A saved key is reused only when the base URL is unchanged.',
      });
    }
    const nowIso = this.now().toISOString();
    if (!connection) {
      connection = {
        id: 'custom-openai',
        name: new URL(baseUrl).hostname || 'Custom connection',
        base_url: baseUrl,
        api_key_configured: true,
        model_count: 0,
        created_at: nowIso,
        updated_at: nowIso,
      };
      this.customConnections.push(connection);
    } else {
      connection.base_url = baseUrl;
      connection.updated_at = nowIso;
    }
    this.customConnectionKeys.set(
      connection.id,
      explicitKey || this.customConnectionKeys.get(connection.id) || '',
    );
    const label = input.label?.trim() || modelId;
    const existingModel = this.customModels.find(
      (item) => item.key === 'custom-openai',
    );
    if (existingModel) {
      existingModel.connection_id = connection.id;
      existingModel.model_id = modelId;
      existingModel.label = label;
      existingModel.timeout_seconds = timeout;
      existingModel.supports_tool_calling = input.supports_tool_calling ?? false;
      existingModel.updated_at = nowIso;
    } else {
      this.customModels.push({
        key: 'custom-openai',
        connection_id: connection.id,
        model_id: modelId,
        label,
        timeout_seconds: timeout,
        supports_tool_calling: input.supports_tool_calling ?? false,
        created_at: nowIso,
        updated_at: nowIso,
      });
      this.modelHealth.set('custom-openai', unknownHealth('custom-openai'));
    }
    return this.customProviderSnapshot();
  }

  async removeCustomProvider(
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    await abortableDelay(this.latencyMs, options.signal);
    const removedKeys = this.customModels.map((model) => model.key);
    this.customConnections = [];
    this.customModels = [];
    this.customConnectionKeys.clear();
    this.cleanupCustomRemovedKeys(removedKeys);
    return this.emptyCustomProviderInfo();
  }

  async fetchCustomProviderModels(
    input: CustomProviderFetchModelsInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderFetchModelsResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const baseUrl = this.normalizeMockCustomBaseUrl(input.base_url);
    const explicitKey = input.api_key?.trim() ?? '';
    let savedKey: string | undefined;
    if (input.connection_id) {
      const connection = this.customConnections.find(
        (item) =>
          item.id === input.connection_id && item.base_url === baseUrl,
      );
      if (connection) {
        savedKey = this.customConnectionKeys.get(connection.id);
      }
    } else {
      const connection = this.customConnections.find(
        (item) => item.base_url === baseUrl,
      );
      if (connection) {
        savedKey = this.customConnectionKeys.get(connection.id);
      }
    }
    if (!explicitKey && !savedKey) {
      throw new ApiError({
        status: 422,
        code: 'api_key_required',
        message:
          'Enter an API key. A saved key is reused only when the base URL is unchanged.',
      });
    }
    return {
      models: ['synthetic-custom-model', 'synthetic-custom-model-fast'],
    };
  }

  async listMemories(
    options: MemoryListOptions = {},
  ): Promise<MemoryListResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const status = options.status ?? 'active';
    const tokens = (options.query ?? '')
      .toLowerCase()
      .split(/[^a-z0-9_]+/)
      .filter((token) => token.length >= 2);
    const filtered = [...this.memories.values()]
      .filter((memory) => {
        if (memory.status !== status) {
          return false;
        }
        if (options.category && memory.category !== options.category) {
          return false;
        }
        if (options.source && memory.source !== options.source) {
          return false;
        }
        if (tokens.length > 0) {
          const haystack = `${memory.content} ${memory.subject ?? ''}`.toLowerCase();
          if (!tokens.some((token) => haystack.includes(token))) {
            return false;
          }
        }
        return true;
      })
      .sort(
        (a, b) =>
          new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
      );
    const offset = options.offset ?? 0;
    const limit = options.limit ?? 50;
    return {
      memories: filtered.slice(offset, offset + limit).map(cloneMemory),
      total: filtered.length,
      limit,
      offset,
    };
  }

  async getMemory(
    memoryId: string,
    options: RequestOptions = {},
  ): Promise<MemoryDetailResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const memory = this.memories.get(memoryId);
    if (!memory) {
      throw new ApiError({
        status: 404,
        code: 'memory_not_found',
        message: 'Memory not found.',
      });
    }
    return {
      memory: cloneMemory(memory),
      history: (this.memoryHistory.get(memoryId) ?? []).map(cloneMemoryHistory),
    };
  }

  async createMemory(
    input: MemoryCreateInput,
    options: RequestOptions = {},
  ): Promise<Memory> {
    await abortableDelay(this.latencyMs, options.signal);
    const content = this.validateDemoMemoryContent(input.content);
    const subject = this.normalizeDemoSubject(input.subject);
    const confidence = input.confidence ?? 1;
    if (!Number.isFinite(confidence) || confidence < 0 || confidence > 1) {
      throw new ApiError({
        status: 422,
        code: 'invalid_memory',
        message: 'Memory confidence must be between 0 and 1.',
      });
    }
    const existing = [...this.memories.values()].find(
      (memory) =>
        memory.status === 'active' &&
        memory.category === input.category &&
        (memory.content === content ||
          (subject !== null &&
            memory.subject === subject)),
    );
    if (existing && existing.content === content) {
      return cloneMemory(existing);
    }
    const restore = this.snapshotMaps();
    const timestamp = this.now().toISOString();
    this.memorySequence += 1;
    const memory: Memory = {
      id: `demo-memory-new-${this.memorySequence}`,
      category: input.category,
      content,
      subject,
      source: input.source ?? 'user_explicit',
      source_ref: null,
      confidence: Math.round(confidence * 10000) / 10000,
      status: 'active',
      supersedes_id: existing ? existing.id : null,
      superseded_by: null,
      conversation_id: null,
      created_at: timestamp,
      updated_at: timestamp,
    };
    this.memories.set(memory.id, memory);
    this.recordMemoryHistory(memory.id, {
      action: existing ? 'corrected' : 'created',
      previousContent: null,
      newContent: content,
      actor: 'user',
      createdAt: timestamp,
    });
    if (existing) {
      existing.status = 'superseded';
      existing.superseded_by = memory.id;
      existing.updated_at = timestamp;
      this.recordMemoryHistory(existing.id, {
        action: 'superseded',
        previousContent: existing.content,
        newContent: content,
        actor: 'user',
        createdAt: timestamp,
      });
    }
    this.recordMockActivity('memory', 'created', 'memory', memory.id, 'Saved memory.', restore);
    return cloneMemory(memory);
  }

  async updateMemory(
    memoryId: string,
    input: MemoryUpdateInput,
    options: RequestOptions = {},
  ): Promise<Memory> {
    await abortableDelay(this.latencyMs, options.signal);
    const memory = this.memories.get(memoryId);
    if (!memory) {
      throw new ApiError({
        status: 404,
        code: 'memory_not_found',
        message: 'Memory not found.',
      });
    }
    const restore = this.snapshotMaps();
    const previousContent = memory.content;
    const content =
      input.content !== undefined
        ? this.validateDemoMemoryContent(input.content)
        : memory.content;
    const category = input.category ?? memory.category;
    const subject =
      input.subject !== undefined
        ? this.normalizeDemoSubject(input.subject)
        : memory.subject;
    const confidence = input.confidence ?? memory.confidence;
    if (!Number.isFinite(confidence) || confidence < 0 || confidence > 1) {
      throw new ApiError({
        status: 422,
        code: 'invalid_memory',
        message: 'Memory confidence must be between 0 and 1.',
      });
    }
    const timestamp = this.now().toISOString();
    if (subject) {
      const conflicting = [...this.memories.values()].find(
        (item) =>
          item.id !== memoryId &&
          item.status === 'active' &&
          item.category === category &&
          item.subject === subject,
      );
      if (conflicting) {
        conflicting.status = 'superseded';
        conflicting.superseded_by = memoryId;
        conflicting.updated_at = timestamp;
        this.recordMemoryHistory(conflicting.id, {
          action: 'superseded',
          previousContent: conflicting.content,
          newContent: content,
          actor: 'user',
          createdAt: timestamp,
        });
      }
    }
    const contentChanged = content !== previousContent;
    memory.content = content;
    memory.category = category;
    memory.subject = subject;
    memory.confidence = Math.round(confidence * 10000) / 10000;
    memory.source =
      input.source ?? (contentChanged ? 'memory_correction' : memory.source);
    memory.updated_at = timestamp;
    this.recordMemoryHistory(memory.id, {
      action: contentChanged ? 'corrected' : 'updated',
      previousContent,
      newContent: content,
      actor: 'user',
      createdAt: timestamp,
    });
    this.recordMockActivity('memory', 'updated', 'memory', memory.id, 'Updated memory.', restore);
    return cloneMemory(memory);
  }

  async deleteMemory(
    memoryId: string,
    options: RequestOptions = {},
  ): Promise<{ deleted: true; id: string }> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!this.memories.has(memoryId)) {
      throw new ApiError({
        status: 404,
        code: 'memory_not_found',
        message: 'Memory not found.',
      });
    }
    const restore = this.snapshotMaps();
    this.memories.delete(memoryId);
    this.memoryHistory.delete(memoryId);
    this.recordMockActivity('memory', 'deleted', 'memory', memoryId, 'Deleted memory.', restore);
    return { deleted: true, id: memoryId };
  }

  async exportMemories(options: RequestOptions = {}): Promise<MemoryExport> {
    await abortableDelay(this.latencyMs, options.signal);
    const memories = [...this.memories.values()]
      .sort((a, b) => a.created_at.localeCompare(b.created_at))
      .map(cloneMemory);
    const history = [...this.memoryHistory.values()]
      .flat()
      .sort((a, b) => a.created_at.localeCompare(b.created_at))
      .map(cloneMemoryHistory);
    return {
      version: 1,
      exported_at: this.now().toISOString(),
      memories,
      history,
    };
  }

  async streamMessage(
    conversationId: string,
    content: string,
    options: StreamMessageOptions,
  ): Promise<void> {
    const { signal, onEvent } = options;
    await abortableDelay(this.latencyMs, signal);

    const conversation = this.conversations.get(conversationId);
    if (!conversation) {
      throw new ApiError({
        status: 404,
        code: 'conversation_not_found',
        message: 'Conversation not found.',
      });
    }
    if (!content.trim()) {
      throw new ApiError({
        status: 422,
        code: 'invalid_message',
        message: 'Message must not be empty.',
      });
    }
    const taskCategory = options.taskCategory ?? 'everyday_conversation';
    if (!(DEMO_TASK_CATEGORIES as readonly string[]).includes(taskCategory)) {
      throw new ApiError({
        status: 422,
        code: 'invalid_task_category',
        message: 'Unknown task category.',
      });
    }
    const imageIds = options.imageIds ?? [];
    if (imageIds.length > 3) {
      throw new ApiError({
        status: 422,
        code: 'too_many_images',
        message: 'At most 3 images can be attached to a message.',
      });
    }
    if (imageIds.length > 0) {
      throw new ApiError({
        status: 422,
        code: 'vision_not_available',
        message:
          "No enabled model declares vision capability. Add 'vision' to an enabled model in config/models.yaml to enable photo input.",
      });
    }
    const temporaryModelKey = options.temporaryModelKey ?? null;
    const route = this.selectDemoRoute(
      taskCategory,
      temporaryModelKey,
      conversation.override_model_key ?? null,
    );

    const messageList = this.messages.get(conversationId) ?? [];
    this.messages.set(conversationId, messageList);

    this.sequence += 1;
    const timestamp = this.now().toISOString();
    const userMessage: Message = {
      id: `demo-user-${this.sequence}`,
      conversation_id: conversationId,
      role: 'user',
      content,
      status: 'complete',
      created_at: timestamp,
      updated_at: timestamp,
    };
    const assistantMessage: Message = {
      id: `demo-assistant-${this.sequence}`,
      conversation_id: conversationId,
      role: 'assistant',
      content: '',
      status: 'streaming',
      model_key: route.model.key,
      provider_id: route.model.provider,
      model_id: route.model.model_id,
      route_mode: route.routeMode,
      task_category: taskCategory,
      fallback_used: false,
      created_at: timestamp,
      updated_at: timestamp,
    };
    messageList.push(userMessage, assistantMessage);

    if (conversation.title === 'New conversation') {
      conversation.title = deriveTitle(content);
    }
    conversation.updated_at = timestamp;

    onEvent({
      type: 'start',
      conversation_id: conversationId,
      user_message_id: userMessage.id,
      assistant_message_id: assistantMessage.id,
    });

    const reply = syntheticReply(content);
    const chunks = reply.match(/\S+\s*/g) ?? [reply];
    let accumulated = '';

    for (const chunk of chunks) {
      try {
        await abortableDelay(this.chunkDelayMs, signal);
      } catch (error) {
        assistantMessage.content = accumulated;
        assistantMessage.status = 'cancelled';
        assistantMessage.updated_at = this.now().toISOString();
        conversation.updated_at = assistantMessage.updated_at;
        throw error;
      }
      accumulated += chunk;
      onEvent({ type: 'delta', text: chunk });
    }

    const finishedAt = this.now().toISOString();
    assistantMessage.content = accumulated;
    assistantMessage.status = 'complete';
    assistantMessage.updated_at = finishedAt;
    conversation.updated_at = finishedAt;

    onEvent({
      type: 'done',
      conversation_id: conversationId,
      user_message_id: userMessage.id,
      assistant_message: cloneMessage(assistantMessage),
    });
  }
  async streamVoiceTurn(options: StreamVoiceTurnOptions): Promise<void> {
    const { signal, onEvent } = options;
    await abortableDelay(this.latencyMs, signal);

    let conversationId = options.conversationId ?? null;
    let conversation: Conversation | undefined;
    if (conversationId) {
      conversation = this.conversations.get(conversationId);
      if (!conversation) {
        throw new ApiError({
          status: 404,
          code: 'conversation_not_found',
          message: 'Conversation not found.',
        });
      }
    } else {
      this.sequence += 1;
      const timestamp = this.now().toISOString();
      conversation = {
        id: `demo-conversation-${this.sequence}`,
        title: 'New conversation',
        override_model_key: null,
        created_at: timestamp,
        updated_at: timestamp,
      };
      this.conversations.set(conversation.id, conversation);
      this.messages.set(conversation.id, []);
      conversationId = conversation.id;
    }

    const taskCategory = options.taskCategory ?? 'everyday_conversation';
    if (!(DEMO_TASK_CATEGORIES as readonly string[]).includes(taskCategory)) {
      throw new ApiError({
        status: 422,
        code: 'invalid_task_category',
        message: 'Unknown task category.',
      });
    }
    if (!options.audio || options.audio.size === 0) {
      throw new ApiError({
        status: 422,
        code: 'empty_audio',
        message: 'Audio recording is empty.',
      });
    }

    const route = this.selectDemoRoute(
      taskCategory,
      options.temporaryModelKey ?? null,
      conversation.override_model_key ?? null,
    );

    this.voiceSequence += 1;
    const sessionId = `demo-voice-session-${this.voiceSequence}`;
    const emit = (event: VoiceStreamEvent): void => {
      if (!signal?.aborted && !this.cancelledVoiceSessions.has(sessionId)) {
        onEvent(event);
      }
    };

    emit({
      type: 'session',
      session_id: sessionId,
      conversation_id: options.conversationId ?? null,
      tts: {
        provider: 'browser',
        mode: 'browser',
        model: 'browser-speech-synthesis',
        voice: 'synthetic',
      },
      max_session_seconds: 90,
      max_recording_seconds: 60,
    });
    emit({ type: 'state', state: 'transcribing' });
    await abortableDelay(this.chunkDelayMs, signal);

    const transcript =
      'Synthetic voice note asking ATHENA to organize a small demo plan.';
    emit({
      type: 'transcript',
      text: transcript,
      conversation_id: conversationId,
    });
    emit({ type: 'state', state: 'thinking' });

    const messageList = this.messages.get(conversationId) ?? [];
    this.messages.set(conversationId, messageList);
    this.sequence += 1;
    const timestamp = this.now().toISOString();
    const userMessage: Message = {
      id: `demo-user-${this.sequence}`,
      conversation_id: conversationId,
      role: 'user',
      content: transcript,
      status: 'complete',
      created_at: timestamp,
      updated_at: timestamp,
    };
    const assistantMessage: Message = {
      id: `demo-assistant-${this.sequence}`,
      conversation_id: conversationId,
      role: 'assistant',
      content: '',
      status: 'streaming',
      model_key: route.model.key,
      provider_id: route.model.provider,
      model_id: route.model.model_id,
      route_mode: route.routeMode,
      task_category: taskCategory,
      fallback_used: false,
      created_at: timestamp,
      updated_at: timestamp,
    };
    emit({
      type: 'turn',
      conversation_id: conversationId,
      user_message: cloneMessage(userMessage),
      assistant_message: cloneMessage(assistantMessage),
      task_category: taskCategory,
    });

    const reply = syntheticReply(transcript);
    const words = reply.match(/\S+\s*/g) ?? [reply];
    let accumulated = '';
    let accumulatedSentence = '';
    let speechIndex = 0;
    let speakingSent = false;

    try {
      for (const word of words) {
        await abortableDelay(this.chunkDelayMs, signal);
        if (this.cancelledVoiceSessions.has(sessionId)) {
          break;
        }
        accumulated += word;
        accumulatedSentence += word;
        emit({
          type: 'assistant',
          conversation_id: conversationId,
          assistant_message_id: assistantMessage.id,
          delta: word,
        });
        assistantMessage.content = accumulated;
        if (
          accumulatedSentence.trim().length >= 60 ||
          /[.!?]\s*$/.test(accumulatedSentence.trim())
        ) {
          const speechText = accumulatedSentence.trim();
          accumulatedSentence = '';
          if (speechText) {
            if (!speakingSent) {
              speakingSent = true;
              emit({ type: 'state', state: 'speaking' });
            }
            emit({
              type: 'speech',
              kind: 'browser',
              index: speechIndex,
              text: speechText,
              voice: 'synthetic',
            });
            speechIndex += 1;
          }
        }
      }
      const remainingSpeech = accumulatedSentence.trim();
      if (remainingSpeech) {
        if (!speakingSent) {
          speakingSent = true;
          emit({ type: 'state', state: 'speaking' });
        }
        emit({
          type: 'speech',
          kind: 'browser',
          index: speechIndex,
          text: remainingSpeech,
          voice: 'synthetic',
        });
      }
    } catch (error) {
      const cancelled = this.cancelledVoiceSessions.has(sessionId);
      if (cancelled) {
        assistantMessage.status = 'cancelled';
        assistantMessage.updated_at = this.now().toISOString();
        emit({
          type: 'cancelled',
          session_id: sessionId,
          conversation_id: conversationId,
          reason: 'cancelled',
          assistant_message: cloneMessage(assistantMessage),
        });
        this.cancelledVoiceSessions.delete(sessionId);
        return;
      }
      throw error;
    }

    if (this.cancelledVoiceSessions.has(sessionId)) {
      assistantMessage.content = accumulated;
      assistantMessage.status = 'cancelled';
      assistantMessage.updated_at = this.now().toISOString();
      onEvent({
        type: 'cancelled',
        session_id: sessionId,
        conversation_id: conversationId,
        reason: 'cancelled',
        assistant_message: cloneMessage(assistantMessage),
      });
      this.cancelledVoiceSessions.delete(sessionId);
      return;
    }

    const finishedAt = this.now().toISOString();
    assistantMessage.content = accumulated;
    assistantMessage.status = 'complete';
    assistantMessage.updated_at = finishedAt;
    if (conversation.title === 'New conversation') {
      conversation.title = deriveTitle(transcript);
    }
    conversation.updated_at = finishedAt;
    userMessage.updated_at = finishedAt;
    messageList.push(userMessage, assistantMessage);
    this.cancelledVoiceSessions.delete(sessionId);

    emit({
      type: 'done',
      session_id: sessionId,
      conversation_id: conversationId,
      user_message_id: userMessage.id,
      assistant_message: cloneMessage(assistantMessage),
      timings: {
        stt_ms: 120,
        llm_ms: 420,
        tts_first_chunk_ms: 180,
        total_ms: 900,
      },
    });
  }

  async cancelVoiceSession(
    sessionId: string,
    options: RequestOptions = {},
  ): Promise<VoiceCancelResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    this.cancelledVoiceSessions.add(sessionId);
    return { session_id: sessionId, cancelled: true };
  }

  async listTasks(options: TaskListOptions = {}): Promise<TaskListResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const query = options.query?.trim() ?? '';
    if (query.length > 200) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'query must be 200 characters or fewer.',
      );
    }
    if (options.status && !MOCK_TASK_STATUSES.includes(options.status)) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'Unknown task status.',
      );
    }
    if (options.priority && !MOCK_TASK_PRIORITIES.includes(options.priority)) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'Unknown task priority.',
      );
    }
    const limit = options.limit ?? 50;
    const offset = options.offset ?? 0;
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'limit must be between 1 and 100.',
      );
    }
    if (!Number.isInteger(offset) || offset < 0) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'offset must be a non-negative integer.',
      );
    }
    const loweredQuery = query.toLowerCase();
    const statusRank: Record<TaskItem['status'], number> = {
      open: 0,
      in_progress: 1,
      done: 2,
      archived: 3,
    };
    const filtered = [...this.tasks.values()].filter((task) => {
      if (options.status && task.status !== options.status) {
        return false;
      }
      if (options.priority && task.priority !== options.priority) {
        return false;
      }
      if (
        loweredQuery &&
        !`${task.title}\n${task.description}`
          .toLowerCase()
          .includes(loweredQuery)
      ) {
        return false;
      }
      return true;
    });
    filtered.sort((a, b) => {
      const byStatus = statusRank[a.status] - statusRank[b.status];
      if (byStatus !== 0) {
        return byStatus;
      }
      if (!a.due_at && b.due_at) {
        return 1;
      }
      if (a.due_at && !b.due_at) {
        return -1;
      }
      const byDue = (a.due_at ?? '').localeCompare(b.due_at ?? '');
      if (byDue !== 0) {
        return byDue;
      }
      return b.updated_at.localeCompare(a.updated_at);
    });
    return {
      tasks: filtered.slice(offset, offset + limit).map(cloneTask),
      total: filtered.length,
    };
  }

  async createTask(
    input: TaskCreateInput,
    options: RequestOptions = {},
  ): Promise<TaskItem> {
    await abortableDelay(this.latencyMs, options.signal);
    const title = input.title.trim();
    if (!title || title.length > 200) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'title must contain between 1 and 200 characters.',
      );
    }
    const description = (input.description ?? '').trim();
    if (description.length > 4000) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'description must be 4000 characters or fewer.',
      );
    }
    const priority = input.priority ?? 'medium';
    if (!MOCK_TASK_PRIORITIES.includes(priority)) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'Unknown task priority.',
      );
    }
    let dueAt: string | null = null;
    if (input.due_at !== undefined && input.due_at !== null) {
      dueAt = new Date(
        parseMockAwareTimestamp(input.due_at, 'due_at'),
      ).toISOString();
    }
    this.taskSequence += 1;
    const timestamp = this.now().toISOString();
    const task: TaskItem = {
      id: `demo-task-${this.taskSequence}`,
      title,
      description,
      status: 'open',
      priority,
      due_at: dueAt,
      source: 'user',
      created_at: timestamp,
      updated_at: timestamp,
      completed_at: null,
      archived_at: null,
    };
    const restore = this.snapshotMaps();
    this.tasks.set(task.id, task);
    this.recordMockActivity('task', 'created', 'task', task.id, 'Created task.', restore);
    return cloneTask(task);
  }

  async updateTask(
    taskId: string,
    input: TaskUpdateInput,
    options: RequestOptions = {},
  ): Promise<TaskItem> {
    await abortableDelay(this.latencyMs, options.signal);
    const task = this.tasks.get(taskId);
    if (!task) {
      throw mockError(404, 'task_not_found', 'Record not found.');
    }
    const restore = this.snapshotMaps();
    const hasChanges =
      input.title !== undefined ||
      input.description !== undefined ||
      input.priority !== undefined ||
      input.due_at !== undefined ||
      input.status !== undefined;
    if (task.status === 'archived' && hasChanges) {
      throw mockError(
        409,
        'invalid_productivity_state',
        'Archived tasks cannot be updated.',
      );
    }
    if (!hasChanges) {
      return cloneTask(task);
    }
    if (input.status !== undefined) {
      if (!MOCK_TASK_STATUSES.includes(input.status)) {
        throw mockError(
          422,
          'invalid_productivity_request',
          'Unknown task status.',
        );
      }
      if (task.status === 'archived' && input.status !== 'archived') {
        throw mockError(
          409,
          'invalid_productivity_state',
          'Archived tasks cannot be restored.',
        );
      }
    }
    if (input.title !== undefined) {
      const title = input.title.trim();
      if (!title || title.length > 200) {
        throw mockError(
          422,
          'invalid_productivity_request',
          'title must contain between 1 and 200 characters.',
        );
      }
      task.title = title;
    }
    if (input.description !== undefined) {
      const description = input.description.trim();
      if (description.length > 4000) {
        throw mockError(
          422,
          'invalid_productivity_request',
          'description must be 4000 characters or fewer.',
        );
      }
      task.description = description;
    }
    if (input.priority !== undefined) {
      if (!MOCK_TASK_PRIORITIES.includes(input.priority)) {
        throw mockError(
          422,
          'invalid_productivity_request',
          'Unknown task priority.',
        );
      }
      task.priority = input.priority;
    }
    if (input.due_at !== undefined) {
      task.due_at =
        input.due_at === null
          ? null
          : new Date(
              parseMockAwareTimestamp(input.due_at, 'due_at'),
            ).toISOString();
    }
    const timestamp = this.now().toISOString();
    if (input.status !== undefined) {
      const status = input.status;
      if (status === 'archived' && task.status !== 'archived') {
        task.archived_at = timestamp;
      }
      if (status === 'done') {
        task.completed_at =
          task.status === 'done' ? task.completed_at ?? timestamp : timestamp;
      } else {
        task.completed_at = null;
      }
      task.status = status;
    }
    task.updated_at = timestamp;
    this.recordMockActivity('task', 'updated', 'task', task.id, 'Updated task.', restore);
    return cloneTask(task);
  }

  async completeTask(
    taskId: string,
    options: RequestOptions = {},
  ): Promise<TaskItem> {
    await abortableDelay(this.latencyMs, options.signal);
    const task = this.tasks.get(taskId);
    if (!task) {
      throw mockError(404, 'task_not_found', 'Record not found.');
    }
    if (task.status === 'archived') {
      throw mockError(
        409,
        'invalid_productivity_state',
        'Archived tasks cannot be completed.',
      );
    }
    if (task.status === 'done') {
      return cloneTask(task);
    }
    const restore = this.snapshotMaps();
    const timestamp = this.now().toISOString();
    task.status = 'done';
    task.completed_at = timestamp;
    task.updated_at = timestamp;
    this.recordMockActivity('task', 'completed', 'task', task.id, 'Completed task.', restore);
    return cloneTask(task);
  }

  async archiveTask(
    taskId: string,
    options: RequestOptions = {},
  ): Promise<TaskItem> {
    await abortableDelay(this.latencyMs, options.signal);
    const task = this.tasks.get(taskId);
    if (!task) {
      throw mockError(404, 'task_not_found', 'Record not found.');
    }
    if (task.status === 'archived') {
      return cloneTask(task);
    }
    const restore = this.snapshotMaps();
    const timestamp = this.now().toISOString();
    task.status = 'archived';
    task.archived_at = timestamp;
    task.updated_at = timestamp;
    this.recordMockActivity('task', 'archived', 'task', task.id, 'Archived task.', restore);
    return cloneTask(task);
  }

  async listReminders(
    options: ReminderListOptions = {},
  ): Promise<ReminderListResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (options.status && !MOCK_REMINDER_STATUSES.includes(options.status)) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'Unknown reminder status.',
      );
    }
    let beforeMs: number | null = null;
    if (options.upcoming_before?.trim()) {
      beforeMs = parseMockAwareTimestamp(
        options.upcoming_before,
        'upcoming_before',
      );
    }
    const limit = options.limit ?? 100;
    const offset = options.offset ?? 0;
    if (!Number.isInteger(limit) || limit < 1 || limit > 200) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'limit must be between 1 and 200.',
      );
    }
    if (!Number.isInteger(offset) || offset < 0) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'offset must be a non-negative integer.',
      );
    }
    const filtered = [...this.reminders.values()].filter((reminder) => {
      if (options.status && reminder.status !== options.status) {
        return false;
      }
      if (
        beforeMs !== null &&
        Date.parse(reminder.remind_at) > beforeMs
      ) {
        return false;
      }
      return true;
    });
    filtered.sort((a, b) => {
      const byStatus =
        (a.status === 'pending' ? 0 : 1) - (b.status === 'pending' ? 0 : 1);
      if (byStatus !== 0) {
        return byStatus;
      }
      const byTime = a.remind_at.localeCompare(b.remind_at);
      if (byTime !== 0) {
        return byTime;
      }
      return b.updated_at.localeCompare(a.updated_at);
    });
    return {
      reminders: filtered.slice(offset, offset + limit).map(cloneReminder),
      total: filtered.length,
    };
  }

  async createReminder(
    input: ReminderCreateInput,
    options: RequestOptions = {},
  ): Promise<Reminder> {
    await abortableDelay(this.latencyMs, options.signal);
    const title = input.title.trim();
    if (!title || title.length > 200) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'title must contain between 1 and 200 characters.',
      );
    }
    const note = (input.note ?? '').trim();
    if (note.length > 2000) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'note must be 2000 characters or fewer.',
      );
    }
    const remindAt = new Date(
      parseMockAwareTimestamp(input.remind_at, 'remind_at'),
    ).toISOString();
    const timezone = normalizeMockTimezone(input.timezone);
    const recurrence = input.recurrence ?? 'none';
    if (!MOCK_REMINDER_RECURRENCES.includes(recurrence)) {
      throw mockError(
        422,
        'invalid_productivity_request',
        'Unknown reminder recurrence.',
      );
    }
    let taskId: string | null = null;
    if (input.task_id !== undefined && input.task_id !== null) {
      if (typeof input.task_id !== 'string' || !input.task_id.trim()) {
        throw mockError(
          422,
          'invalid_productivity_request',
          'task_id must be a task identifier.',
        );
      }
      taskId = input.task_id.trim();
      if (!this.tasks.has(taskId)) {
        throw mockError(404, 'task_not_found', 'Record not found.');
      }
    }
    this.reminderSequence += 1;
    const timestamp = this.now().toISOString();
    const reminder: Reminder = {
      id: `demo-reminder-${this.reminderSequence}`,
      title,
      note,
      remind_at: remindAt,
      timezone,
      recurrence,
      status: 'pending',
      task_id: taskId,
      source: 'user',
      created_at: timestamp,
      updated_at: timestamp,
      last_fired_at: null,
      delivered_at: null,
      fire_count: 0,
    };
    const restore = this.snapshotMaps();
    this.reminders.set(reminder.id, reminder);
    this.recordMockActivity('reminder', 'created', 'reminder', reminder.id, 'Created reminder.', restore);
    return cloneReminder(reminder);
  }

  async cancelReminder(
    reminderId: string,
    options: RequestOptions = {},
  ): Promise<Reminder> {
    await abortableDelay(this.latencyMs, options.signal);
    const reminder = this.reminders.get(reminderId);
    if (!reminder) {
      throw mockError(404, 'reminder_not_found', 'Record not found.');
    }
    if (reminder.status === 'cancelled') {
      return cloneReminder(reminder);
    }
    if (reminder.status !== 'pending') {
      throw mockError(
        409,
        'invalid_productivity_state',
        'Delivered reminders cannot be cancelled.',
      );
    }
    const restore = this.snapshotMaps();
    reminder.status = 'cancelled';
    reminder.updated_at = this.now().toISOString();
    this.recordMockActivity('reminder', 'cancelled', 'reminder', reminder.id, 'Cancelled reminder.', restore);
    return cloneReminder(reminder);
  }

  private buildMockBriefing(
    briefingType: 'daily' | 'weekly',
    timezoneName: string,
  ): Briefing {
    const nowMs = this.now().getTime();
    const local = mockNowLocalParts(nowMs, timezoneName);
    let startYear = local.year;
    let startMonth = local.month;
    let startDay = local.day;
    if (briefingType === 'weekly') {
      const localDate = new Date(
        Date.UTC(local.year, local.month - 1, local.day),
      );
      const weekday = (localDate.getUTCDay() + 6) % 7;
      const monday = new Date(
        Date.UTC(local.year, local.month - 1, local.day - weekday),
      );
      startYear = monday.getUTCFullYear();
      startMonth = monday.getUTCMonth() + 1;
      startDay = monday.getUTCDate();
    }
    const periodStartMs = mockZonedWallTimeToUtcMs(
      startYear,
      startMonth,
      startDay,
      timezoneName,
    );
    const periodEndMs =
      periodStartMs + (briefingType === 'daily' ? 1 : 7) * 24 * 60 * 60_000;
    const periodStart = new Date(periodStartMs).toISOString();
    const periodEnd = new Date(periodEndMs).toISOString();
    const nowIso = new Date(nowMs).toISOString();

    const tasks = [...this.tasks.values()];
    const reminders = [...this.reminders.values()];
    const activeTasks = tasks.filter(
      (task) => task.status === 'open' || task.status === 'in_progress',
    );
    const dueMs = (value: string | null): number | null => {
      if (!value) {
        return null;
      }
      const parsed = Date.parse(value);
      return Number.isFinite(parsed) ? parsed : null;
    };
    const overdueTasks = activeTasks
      .filter((task) => {
        const due = dueMs(task.due_at);
        return due !== null && due < nowMs;
      })
      .sort((a, b) => (a.due_at ?? '').localeCompare(b.due_at ?? ''));
    const tasksDue = activeTasks
      .filter((task) => {
        const due = dueMs(task.due_at);
        return due !== null && due >= periodStartMs && due < periodEndMs;
      })
      .sort((a, b) => (a.due_at ?? '').localeCompare(b.due_at ?? ''));
    const tasksCompleted = tasks
      .filter((task) => {
        if (task.status !== 'done' || !task.completed_at) {
          return false;
        }
        const completed = dueMs(task.completed_at);
        return (
          completed !== null &&
          completed >= periodStartMs &&
          completed < periodEndMs
        );
      })
      .sort((a, b) =>
        (b.completed_at ?? '').localeCompare(a.completed_at ?? ''),
      );
    const unscheduledTasks = activeTasks.filter(
      (task) => dueMs(task.due_at) === null,
    );
    const pendingReminders = reminders.filter(
      (reminder) => reminder.status === 'pending',
    );
    const overdueReminders = pendingReminders
      .filter((reminder) => Date.parse(reminder.remind_at) < nowMs)
      .sort((a, b) => a.remind_at.localeCompare(b.remind_at));
    const upcomingReminders = pendingReminders
      .filter((reminder) => {
        const remindAt = Date.parse(reminder.remind_at);
        return remindAt >= periodStartMs && remindAt < periodEndMs;
      })
      .sort((a, b) => a.remind_at.localeCompare(b.remind_at));

    const label = briefingType === 'daily' ? 'Daily' : 'Weekly';
    const summary =
      `${label} briefing for ${mockIsoDateLabel(local.year, local.month, local.day)} (${timezoneName}): ` +
      `${overdueTasks.length} overdue task(s), ` +
      `${tasksDue.length} due this ${briefingType === 'daily' ? 'day' : 'week'}, ` +
      `${tasksCompleted.length} completed, ` +
      `${upcomingReminders.length} upcoming reminder(s), ` +
      `${overdueReminders.length} overdue reminder(s).`;
    return {
      briefing_type: briefingType,
      timezone: timezoneName,
      period_start: periodStart,
      period_end: periodEnd,
      generated_at: nowIso,
      summary,
      counts: {
        active_tasks: activeTasks.length,
        due_in_period: tasksDue.length,
        overdue_tasks: overdueTasks.length,
        completed_in_period: tasksCompleted.length,
        unscheduled_tasks: unscheduledTasks.length,
        upcoming_reminders: upcomingReminders.length,
        overdue_reminders: overdueReminders.length,
      },
      overdue_tasks: overdueTasks.map(cloneTask),
      tasks_due: tasksDue.map(cloneTask),
      tasks_completed: tasksCompleted.map(cloneTask),
      upcoming_reminders: upcomingReminders.map(cloneReminder),
      overdue_reminders: overdueReminders.map(cloneReminder),
    };
  }

  async getDailyBriefing(options: BriefingOptions = {}): Promise<Briefing> {
    await abortableDelay(this.latencyMs, options.signal);
    const timezone = normalizeMockTimezone(options.timezone);
    return this.buildMockBriefing('daily', timezone);
  }

  async getWeeklyBriefing(options: BriefingOptions = {}): Promise<Briefing> {
    await abortableDelay(this.latencyMs, options.signal);
    const timezone = normalizeMockTimezone(options.timezone);
    return this.buildMockBriefing('weekly', timezone);
  }

  async getResearchStatus(
    options: RequestOptions = {},
  ): Promise<ResearchStatusResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const counts = { unverified: 0, fetched: 0, failed: 0 };
    for (const source of this.researchSources.values()) {
      counts[source.status] += 1;
    }
    return {
      provider: 'tavily',
      configured: true,
      privacy_note:
        'Demo mode: no search provider is contacted. In live mode, search queries are sent to the configured search provider.',
      search_max_results: 5,
      counts: {
        unverified: counts.unverified,
        fetched: counts.fetched,
        failed: counts.failed,
        total: counts.unverified + counts.fetched + counts.failed,
      },
      notice:
        'Demo mode: synthetic research data only. No external provider or webpage is contacted.',
      search_usage: this.mockSearchUsage(),
    };
  }

  private mockSearchUsage(): SearchUsageResponse {
    const names = ['tavily', 'exa', 'searxng'];
    const providers: SearchProviderUsage[] = names.map((name) => ({
      name,
      configured: name === 'tavily',
      privacy_note:
        'Demo mode: no search provider is contacted. In live mode, search queries are sent to configured providers.',
      budget_monthly: name === 'searxng' ? null : 1000,
      used_day: 0,
      used_month: 0,
      remaining_month: name === 'searxng' ? null : 1000,
      soft_limit_reached: false,
      circuit: {
        provider: name,
        open: false,
        failure_count: 0,
        open_until: null,
        last_error_code: null,
        last_error_at: null,
      },
      capabilities: { ...MOCK_SEARCH_CAPABILITIES[name] },
    }));
    return {
      order: names,
      configured: true,
      providers,
      cache: { entries: 0, size_chars: 0, hits: 0 },
      last_error: null,
      chat_tools_enabled: true,
      chat_tools: {
        enabled: true,
        web_tools_available: true,
        tool_calling_available: true,
        notice: null,
      },
    };
  }

  async getSearchUsage(
    options: RequestOptions = {},
  ): Promise<SearchUsageResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return this.mockSearchUsage();
  }

  async researchAsk(
    input: ResearchAskInput,
    options: ResearchAskOptions,
  ): Promise<void> {
    await abortableDelay(this.latencyMs, options.signal);
    const question = input.question.trim();
    if (!question || question.length > 2000) {
      throw mockError(
        422,
        'invalid_research_request',
        'question must contain between 1 and 2000 characters.',
      );
    }
    const mode = input.mode ?? 'standard';
    if (!['quick', 'standard', 'deep'].includes(mode)) {
      throw mockError(
        422,
        'invalid_research_request',
        'mode must be quick, standard, or deep.',
      );
    }
    const {
      filters,
      warnings: filterWarnings,
      scopeDomain,
    } = mockResearchFilters(input);
    const linksOnly = input.links_only === true;
    const allStages: Array<{
      stage:
        | 'planning'
        | 'searching'
        | 'reading'
        | 'checking_gaps'
        | 'writing';
      message: string;
      provider?: string;
    }> =
      mode === 'quick'
        ? [
            {
              stage: 'searching',
              message: 'Searching with tavily...',
              provider: 'tavily',
            },
            { stage: 'reading', message: 'Reading up to 3 source page(s)...' },
            { stage: 'writing', message: 'Writing a cited answer...' },
          ]
        : [
            { stage: 'planning', message: 'Planning research queries...' },
            {
              stage: 'searching',
              message: 'Searching with tavily...',
              provider: 'tavily',
            },
            { stage: 'reading', message: 'Reading up to 4 source page(s)...' },
            {
              stage: 'checking_gaps',
              message: 'Checking for missing information...',
            },
            { stage: 'writing', message: 'Writing a cited answer...' },
          ];
    const stages = allStages.filter(
      (item) => !linksOnly || item.stage !== 'reading',
    );
    for (const item of stages) {
      await abortableDelay(this.chunkDelayMs, options.signal);
      options.onEvent({ type: 'progress', progress: item });
    }
    const timestamp = this.now().toISOString();
    const domain = scopeDomain ?? 'demo.athena.invalid';
    if (linksOnly) {
      this.researchSequence += 1;
      const linkSource: ResearchSource = {
        id: `demo-research-${this.researchSequence}`,
        url: `https://${domain}/ask/${encodeURIComponent(
          question.slice(0, 40).replace(/[^a-z0-9]+/gi, '-'),
        )}`,
        title: `Synthetic research link for: ${question}`.slice(0, 160),
        domain,
        snippet: `Synthetic snippet for “${question}”.`,
        status: 'unverified',
        readable: false,
        fetched_at: null,
        content_type: '',
        word_count: 0,
        error_code: null,
        excerpt: '',
        provider: 'tavily',
        published_date: null,
        created_at: timestamp,
        updated_at: timestamp,
      };
      this.researchSources.set(linkSource.id, linkSource);
      this.researchRunSequence += 1;
      const runId = `demo-research-run-${this.researchRunSequence}`;
      const publicSource = publicResearchSource(linkSource);
      const citations = [
        {
          marker: '[S1]',
          source_id: linkSource.id,
          url: linkSource.url,
          title: linkSource.title,
          domain: linkSource.domain,
          provider: 'tavily',
        },
      ];
      const warnings = [
        ...filterWarnings,
        'Links-only mode returned search results without opening the pages; these results are unverified snippets.',
        'Demo mode: synthetic research answer only. Source text is placeholder content.',
      ];
      const answer =
        'Search results (links only; pages were not opened):\n\n' +
        `[S1] ${linkSource.title} — ${linkSource.url}`;
      const attribution = {
        model_key: null,
        provider_id: null,
        model_id: null,
        route_mode: 'links_only',
        task_category: 'research_analysis',
        fallback_used: false,
      };
      const usage = this.mockSearchUsage();
      const plan = { queries: [question], recency: false };
      const grounding = {
        only_fetched_sources_used: false,
        untrusted_source_content: true,
        mode,
        searches_used: 1,
        pages_attempted: 0,
        gap_rounds_used: 0,
        elapsed_seconds: 0,
        snippet_only: true,
        links_only: true,
      };
      this.researchRuns.set(runId, {
        id: runId,
        question,
        mode,
        status: 'completed',
        provider: 'tavily',
        source_count: 1,
        citation_count: 1,
        error_code: null,
        error_message: null,
        created_at: timestamp,
        updated_at: timestamp,
        completed_at: timestamp,
        answer,
        plan,
        queries: plan.queries,
        sources: [publicSource],
        citations,
        invalid_citations: [],
        warnings,
        grounding,
        attribution,
        usage,
      });
      options.onEvent({
        type: 'final',
        response: {
          run_id: runId,
          question,
          mode,
          answer,
          sources: [publicSource],
          citations,
          invalid_citations: [],
          warnings,
          attribution,
          usage,
          plan,
          filters,
          links_only: true,
          grounding,
        },
      });
      return;
    }
    this.researchSequence += 1;
    const source: ResearchSource = {
      id: `demo-research-${this.researchSequence}`,
      url: `https://${domain}/ask/${encodeURIComponent(
        question.slice(0, 40).replace(/[^a-z0-9]+/gi, '-'),
      )}`,
      title: `Synthetic research source for: ${question}`.slice(0, 160),
      domain,
      snippet: `Synthetic snippet for “${question}”.`,
      status: 'fetched',
      readable: true,
      fetched_at: timestamp,
      content_type: 'text/html',
      word_count: 24,
      error_code: null,
      excerpt: `Synthetic demo research excerpt answering “${question}”.`,
      text: `Synthetic demo research excerpt answering “${question}”. This placeholder content was generated locally in demo mode.`,
      provider: 'tavily',
      published_date: null,
      created_at: timestamp,
      updated_at: timestamp,
    };
    this.researchSources.set(source.id, source);
    this.researchRunSequence += 1;
    const runId = `demo-research-run-${this.researchRunSequence}`;
    const publicSource = publicResearchSource(source);
    const citations = [
      {
        marker: '[S1]',
        source_id: source.id,
        url: source.url,
        title: source.title,
        domain: source.domain,
        provider: 'tavily',
      },
    ];
    const warnings = [
      ...filterWarnings,
      'Demo mode: synthetic research answer only. Source text is placeholder content.',
    ];
    const attribution = {
      model_key: 'demo-balanced',
      provider_id: DEMO_PROVIDER_ID,
      model_id: 'synthetic/demo',
      route_mode: 'auto',
      task_category: 'research_analysis',
      fallback_used: false,
    };
    const usage = this.mockSearchUsage();
    const plan = { queries: [question], recency: false };
    const grounding = {
      only_fetched_sources_used: true,
      untrusted_source_content: true,
      mode,
      searches_used: 1,
      pages_attempted: 1,
      gap_rounds_used: 0,
      elapsed_seconds: 0,
      snippet_only: false,
      links_only: false,
    };
    const answer = `Synthetic demo research answer for “${question}” [S1]. This answer was generated locally in demo mode; no live search provider or model was contacted.`;
    this.researchRuns.set(runId, {
      id: runId,
      question,
      mode,
      status: 'completed',
      provider: 'tavily',
      source_count: 1,
      citation_count: 1,
      error_code: null,
      error_message: null,
      created_at: timestamp,
      updated_at: timestamp,
      completed_at: timestamp,
      answer,
      plan,
      queries: plan.queries,
      sources: [publicSource],
      citations,
      invalid_citations: [],
      warnings,
      grounding,
      attribution,
      usage,
    });
    options.onEvent({
      type: 'final',
      response: {
        run_id: runId,
        question,
        mode,
        answer,
        sources: [publicSource],
        citations,
        invalid_citations: [],
        warnings,
        attribution,
        usage,
        plan,
        filters,
        links_only: false,
        grounding,
      },
    });
  }

  async listResearchRuns(
    options: ResearchRunsOptions = {},
  ): Promise<ResearchRunsResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const runs = [...this.researchRuns.values()].reverse();
    const limit = Math.min(Math.max(options.limit ?? 20, 1), 100);
    const offset = Math.max(options.offset ?? 0, 0);
    const page: ResearchRunSummary[] = runs
      .slice(offset, offset + limit)
      .map((run) => ({
        id: run.id,
        question: run.question,
        mode: run.mode,
        status: run.status,
        provider: run.provider,
        source_count: run.source_count,
        citation_count: run.citation_count,
        error_code: run.error_code,
        error_message: run.error_message,
        created_at: run.created_at,
        updated_at: run.updated_at,
        completed_at: run.completed_at,
      }));
    return { runs: page, total: runs.length };
  }

  async getResearchRun(
    runId: string,
    options: RequestOptions = {},
  ): Promise<ResearchRunResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const run = this.researchRuns.get(runId.trim());
    if (!run) {
      throw mockError(
        404,
        'research_run_not_found',
        'Research run not found.',
      );
    }
    return {
      run: {
        ...run,
        plan: { ...run.plan },
        queries: [...run.queries],
        sources: run.sources.map((source) => ({ ...source })),
        citations: run.citations.map((citation) => ({ ...citation })),
        invalid_citations: [...run.invalid_citations],
        warnings: [...run.warnings],
        grounding: { ...run.grounding },
        attribution: { ...run.attribution },
      },
    };
  }

  async researchSearch(
    input: ResearchSearchInput,
    options: RequestOptions = {},
  ): Promise<ResearchSearchResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const query = input.query.trim();
    if (!query || query.length > 500) {
      throw mockError(
        422,
        'invalid_research_request',
        'query must contain between 1 and 500 characters.',
      );
    }
    const maxResults = input.max_results ?? 5;
    if (
      !Number.isInteger(maxResults) ||
      maxResults < 1 ||
      maxResults > 10
    ) {
      throw mockError(
        422,
        'invalid_research_request',
        'max_results must be between 1 and 10.',
      );
    }
    const {
      filters,
      warnings,
      scopeDomain,
    } = mockResearchFilters(input);
    const domain = scopeDomain ?? 'demo.athena.invalid';
    const slug =
      query
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '')
        .slice(0, 40) || 'query';
    const timestamp = this.now().toISOString();
    const results: ResearchSource[] = [];
    for (let index = 0; index < maxResults; index += 1) {
      this.researchSequence += 1;
      const source: ResearchSource = {
        id: `demo-research-${this.researchSequence}`,
        url: `https://${domain}/search/${slug}/${index + 1}`,
        title: `Synthetic result ${index + 1} for: ${query}`.slice(0, 160),
        domain,
        snippet: `Synthetic demo snippet for “${query}”. Open this page to mark it fetched; search snippets stay unverified.`,
        status: 'unverified',
        readable: false,
        fetched_at: null,
        content_type: '',
        word_count: 0,
        error_code: null,
        excerpt: '',
        provider: 'tavily',
        published_date: null,
        rank: index + 1,
        created_at: timestamp,
        updated_at: timestamp,
      };
      this.researchSources.set(source.id, source);
      results.push(source);
    }
    return {
      query,
      provider: 'tavily',
      privacy_note:
        'Demo mode: no search provider is contacted. In live mode, search queries are sent to the configured search provider.',
      cache_hit: false,
      result_count: results.length,
      results: results.map(publicResearchSource),
      filters,
      warnings,
      notice:
        'Synthetic demo search results are snippets only and remain unverified until each page is opened.',
    };
  }

  async researchRead(
    url: string,
    options: RequestOptions = {},
  ): Promise<ResearchReadResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const parsed = mockParseResearchUrl(url);
    const normalized = parsed.toString();
    const rawUrl = url.trim();
    const existing =
      mockFindResearchSource(this.researchSources, rawUrl) ??
      mockFindResearchSource(this.researchSources, normalized);
    const sourceUrl = existing?.url ?? normalized;
    const domain = parsed.hostname.toLowerCase();
    const host = domain;
    const path = parsed.pathname.toLowerCase();
    const timestamp = this.now().toISOString();
    if (
      host.startsWith('offline.') ||
      host.includes('fail') ||
      path.includes('/fail')
    ) {
      let source = existing;
      if (!source) {
        this.researchSequence += 1;
        source = {
          id: `demo-research-${this.researchSequence}`,
          url: sourceUrl,
          title: '',
          domain,
          snippet: '',
          status: 'unverified',
          readable: false,
          fetched_at: null,
          content_type: '',
          word_count: 0,
          error_code: null,
          excerpt: '',
          created_at: timestamp,
          updated_at: timestamp,
        };
      }
      source.status = 'failed';
      source.readable = false;
      source.fetched_at = null;
      source.error_code = 'fetch_failed';
      source.updated_at = timestamp;
      delete source.text;
      this.researchSources.set(source.id, source);
      throw mockError(
        502,
        'fetch_failed',
        'The webpage could not be fetched in demo mode.',
      );
    }
    const title =
      existing?.title?.trim() ||
      `Synthetic page: ${decodeURIComponent(
        parsed.pathname.split('/').filter(Boolean).at(-1) ?? domain,
      ).slice(0, 120)}`;
    const excerptText =
      `Synthetic demo page extracted from ${sourceUrl}. ` +
      'This is placeholder untrusted source content created locally in demo mode; ' +
      'it contains no real-world claims. It can be cited in synthetic synthesis ' +
      'after it is marked fetched.';
    let source: ResearchSource;
    if (existing) {
      source = existing;
    } else {
      this.researchSequence += 1;
      source = {
        id: `demo-research-${this.researchSequence}`,
        url: sourceUrl,
        title,
        domain,
        snippet: `Synthetic snippet for ${domain}.`,
        status: 'unverified',
        readable: false,
        fetched_at: null,
        content_type: '',
        word_count: 0,
        error_code: null,
        excerpt: '',
        created_at: timestamp,
        updated_at: timestamp,
      };
    }
    source.title = source.title.trim() || title;
    source.domain = domain;
    source.status = 'fetched';
    source.readable = true;
    source.fetched_at = timestamp;
    source.content_type = 'text/html';
    source.text = excerptText;
    source.word_count = excerptText.split(/\s+/).length;
    source.error_code = null;
    source.excerpt = excerptText.slice(0, 400);
    source.updated_at = timestamp;
    this.researchSources.set(source.id, source);
    const payload: ResearchSource = {
      ...detailResearchSource(source),
      final_url: sourceUrl,
      truncated: false,
    };
    return {
      read: true,
      source: payload,
      final_url: sourceUrl,
      truncated: false,
    };
  }

  async listResearchSources(
    options: ResearchSourcesOptions = {},
  ): Promise<ResearchSourcesResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (
      options.status &&
      !MOCK_RESEARCH_STATUSES.includes(options.status)
    ) {
      throw mockError(
        422,
        'invalid_research_request',
        'Unknown source status.',
      );
    }
    const limit = options.limit ?? 50;
    const offset = options.offset ?? 0;
    if (!Number.isInteger(limit) || limit < 1 || limit > 200) {
      throw mockError(
        422,
        'invalid_research_request',
        'limit must be between 1 and 200.',
      );
    }
    if (!Number.isInteger(offset) || offset < 0) {
      throw mockError(
        422,
        'invalid_research_request',
        'offset must be a non-negative integer.',
      );
    }
    const filtered = [...this.researchSources.values()].filter(
      (source) => !options.status || source.status === options.status,
    );
    filtered.sort((a, b) =>
      (b.updated_at ?? '').localeCompare(a.updated_at ?? ''),
    );
    return {
      sources: filtered
        .slice(offset, offset + limit)
        .map(publicResearchSource),
      total: filtered.length,
    };
  }

  async getResearchSource(
    sourceId: string,
    options: RequestOptions = {},
  ): Promise<ResearchSourceResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const cleaned = sourceId.trim();
    if (!cleaned) {
      throw mockError(
        422,
        'invalid_research_request',
        'source_id must be a non-empty string.',
      );
    }
    const source = this.researchSources.get(cleaned);
    if (!source) {
      throw mockError(
        404,
        'research_source_not_found',
        'Research source not found.',
      );
    }
    return { source: detailResearchSource(source) };
  }

  async synthesizeResearch(
    input: ResearchSynthesizeInput,
    options: RequestOptions = {},
  ): Promise<ResearchSynthesisResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    let question: string;
    if (input.question === undefined || input.question === null) {
      question = MOCK_DEFAULT_SYNTHESIS_QUESTION;
    } else {
      question = input.question.trim() || MOCK_DEFAULT_SYNTHESIS_QUESTION;
    }
    if (question.length > 2000) {
      throw mockError(
        422,
        'invalid_research_request',
        'question must be 2000 characters or fewer.',
      );
    }
    if (!Array.isArray(input.source_ids) || input.source_ids.length === 0) {
      throw mockError(
        422,
        'invalid_research_request',
        'source_ids must contain at least one source identifier.',
      );
    }
    if (input.source_ids.length > 10) {
      throw mockError(
        422,
        'invalid_research_request',
        'At most 10 sources can be synthesized at once.',
      );
    }
    const orderedIds: string[] = [];
    for (const rawId of input.source_ids) {
      if (typeof rawId !== 'string' || !rawId.trim()) {
        throw mockError(
          422,
          'invalid_research_request',
          'source_ids must contain non-empty strings.',
        );
      }
      const cleaned = rawId.trim();
      if (!orderedIds.includes(cleaned)) {
        orderedIds.push(cleaned);
      }
    }
    const sources: ResearchSource[] = [];
    let notRead = false;
    for (const sourceId of orderedIds) {
      const source = this.researchSources.get(sourceId);
      if (!source) {
        throw mockError(
          404,
          'research_source_not_found',
          'Research source not found.',
        );
      }
      if (source.status !== 'fetched' || !source.text?.trim()) {
        notRead = true;
        continue;
      }
      sources.push(source);
    }
    if (notRead || sources.length === 0) {
      throw mockError(
        422,
        'source_not_read',
        'Only sources that were successfully fetched and extracted can be synthesized. Open unverified sources first.',
      );
    }
    const citations = sources.map((source, index) => ({
      marker: `[S${index + 1}]`,
      source_id: source.id,
      url: source.url,
      title: source.title || source.url,
    }));
    const answerParts = sources.map((source, index) => {
      const firstSentence =
        source.text?.split(/(?<=[.!?])\s+|\n+/)[0]?.trim() ||
        source.excerpt ||
        'No excerpt available.';
      return `Synthetic demo finding from ${source.title || source.domain}: ${firstSentence} [S${index + 1}]`;
    });
    const answer = `Synthetic synthesis generated locally in demo mode; no live model was contacted. ${answerParts.join(' ')}`;
    return {
      question,
      answer,
      sources: sources.map(publicResearchSource),
      citations,
      invalid_citations: [],
      warnings: [
        'Demo mode: synthetic synthesis only. Review source pages directly in live mode.',
      ],
      attribution: this.mockSyntheticAttribution('research_analysis'),
      grounding: {
        only_fetched_sources_used: true,
        untrusted_source_content: true,
      },
    };
  }

  private requireMockFileRoot(rootId: string): {
    id: string;
    available: boolean;
  } {
    const id = typeof rootId === 'string' ? rootId.trim() : '';
    if (!id) {
      throw mockError(
        422,
        'invalid_file_request',
        'root_id must be a non-empty string.',
      );
    }
    if (id === 'root-demo-notes') {
      return { id, available: true };
    }
    if (id === 'root-demo-archive') {
      return { id, available: false };
    }
    throw mockError(
      404,
      'file_root_not_found',
      'Approved file root not found.',
    );
  }

  private requireMockDocument(documentId: string): ProcessedDocumentDetail {
    const cleaned = typeof documentId === 'string' ? documentId.trim() : '';
    if (!cleaned) {
      throw mockError(
        422,
        'invalid_file_request',
        'document_id must be a non-empty string.',
      );
    }
    const document = this.documents.get(cleaned) ?? this.uploads.get(cleaned);
    if (!document) {
      throw mockError(
        404,
        'document_not_found',
        'Processed document not found.',
      );
    }
    return document;
  }

  private requireMockUpload(documentId: string): ProcessedDocumentDetail {
    const cleaned = typeof documentId === 'string' ? documentId.trim() : '';
    if (!cleaned) {
      throw mockError(
        422,
        'invalid_file_request',
        'document_id must be a non-empty string.',
      );
    }
    const document = this.uploads.get(cleaned);
    if (!document) {
      throw mockError(404, 'upload_not_found', 'Uploaded document not found.');
    }
    return document;
  }

  async listFileRoots(
    options: RequestOptions = {},
  ): Promise<FileRootsResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const roots: FileRoot[] = [
      {
        id: 'root-demo-notes',
        label: 'Demo notes (synthetic)',
        available: true,
      },
      {
        id: 'root-demo-archive',
        label: 'Demo archive (synthetic, offline)',
        available: false,
      },
    ];
    return {
      enabled: true,
      roots,
      supported_formats: MOCK_SUPPORTED_FORMATS.map((item) => ({ ...item })),
      notice:
        'Demo mode: this is a synthetic file tree. No local filesystem paths or real files are read.',
    };
  }

  async listFiles(options: FileListOptions): Promise<FileListResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const root = this.requireMockFileRoot(options.rootId);
    if (!root.available) {
      throw mockError(
        409,
        'file_root_unavailable',
        'Approved file root is not available.',
      );
    }
    const relativePath = normalizeMockRelativePath(options.relativePath ?? '');
    const limit = options.limit ?? 200;
    if (!Number.isInteger(limit) || limit < 1 || limit > 500) {
      throw mockError(
        422,
        'invalid_file_request',
        'limit must be between 1 and 500.',
      );
    }
    if (mockFileDefinition(relativePath)) {
      throw mockError(
        422,
        'invalid_file_request',
        'The requested path is not a directory.',
      );
    }
    if (!mockDirectoryExists(relativePath)) {
      throw mockError(
        404,
        'file_not_found',
        'File not found inside the approved root.',
      );
    }
    const entries: FileEntry[] = [
      ...mockSubdirectories(relativePath).map((name) => ({
        name,
        relative_path: relativePath ? `${relativePath}/${name}` : name,
        kind: 'directory' as const,
        extension: null,
        media_type: null,
        supported: false,
        size_bytes: null,
        modified_at: null,
      })),
      ...mockDirectoryEntries(relativePath, this.now().getTime()),
    ];
    entries.sort((a, b) => {
      const byKind =
        (a.kind === 'directory' ? 0 : 1) - (b.kind === 'directory' ? 0 : 1);
      if (byKind !== 0) {
        return byKind;
      }
      return a.name.toLowerCase().localeCompare(b.name.toLowerCase());
    });
    return {
      root_id: root.id,
      relative_path: relativePath,
      entries: entries.slice(0, limit),
      truncated: entries.length > limit,
    };
  }

  async processFile(
    input: FileProcessInput,
    options: RequestOptions = {},
  ): Promise<ProcessFileResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const root = this.requireMockFileRoot(input.root_id);
    if (!root.available) {
      throw mockError(
        409,
        'file_root_unavailable',
        'Approved file root is not available.',
      );
    }
    const relativePath = normalizeMockRelativePath(input.relative_path);
    if (!relativePath) {
      throw mockError(
        422,
        'invalid_file_request',
        'relative_path must point to a file.',
      );
    }
    const definition = mockFileDefinition(relativePath);
    if (!definition) {
      throw mockError(
        404,
        'file_not_found',
        'File not found inside the approved root.',
      );
    }
    const name =
      definition.relativePath.split('/').at(-1) ?? definition.relativePath;
    const extension = mockExtensionOf(name);
    if (!mockFormatFor(extension)) {
      throw mockError(
        422,
        'unsupported_file_type',
        'This file type is not supported.',
      );
    }
    if (definition.sizeBytes > MOCK_FILE_MAX_BYTES) {
      throw mockError(
        413,
        'file_too_large',
        'The file exceeds the configured size limit.',
      );
    }
    const document = this.buildMockDocument(
      root.id,
      definition,
      this.now().toISOString(),
    );
    this.documents.set(document.id, document);
    return { document: cloneProcessedDocument(document) };
  }

  async listDocuments(
    options: DocumentsListOptions = {},
  ): Promise<DocumentsResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    let cleanRoot: string | null = null;
    if (options.rootId !== undefined) {
      const candidate =
        typeof options.rootId === 'string' ? options.rootId.trim() : '';
      if (!candidate) {
        throw mockError(
          422,
          'invalid_file_request',
          'root_id must be a non-empty string.',
        );
      }
      this.requireMockFileRoot(candidate);
      cleanRoot = candidate;
    }
    const limit = options.limit ?? 50;
    const offset = options.offset ?? 0;
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
      throw mockError(
        422,
        'invalid_file_request',
        'limit must be between 1 and 100.',
      );
    }
    if (!Number.isInteger(offset) || offset < 0) {
      throw mockError(
        422,
        'invalid_file_request',
        'offset must be a non-negative integer.',
      );
    }
    const filtered = [...this.documents.values()]
      .filter((document) => document.source !== 'upload')
      .filter((document) => !cleanRoot || document.root_id === cleanRoot)
      .sort((a, b) => b.created_at.localeCompare(a.created_at));
    return {
      documents: filtered
        .slice(offset, offset + limit)
        .map(cloneProcessedDocument),
      total: filtered.length,
    };
  }

  async getDocument(
    documentId: string,
    options: RequestOptions = {},
  ): Promise<DocumentDetailResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const document = this.requireMockDocument(documentId);
    return { document: cloneDocumentDetail(document) };
  }

  async searchDocuments(
    input: DocumentSearchInput,
    options: RequestOptions = {},
  ): Promise<DocumentSearchResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const cleanedQuery = input.query.trim().split(/\s+/).join(' ');
    if (!cleanedQuery) {
      throw mockError(
        422,
        'invalid_file_request',
        'query must not be empty.',
      );
    }
    if (cleanedQuery.length > 500) {
      throw mockError(
        422,
        'invalid_file_request',
        'query must be 500 characters or fewer.',
      );
    }
    const limit = input.limit ?? 20;
    if (!Number.isInteger(limit) || limit < 1) {
      throw mockError(
        422,
        'invalid_file_request',
        'limit must be a positive integer.',
      );
    }
    const effectiveLimit = Math.min(limit, 100);
    const tokens = cleanedQuery
      .toLowerCase()
      .split(/\s+/)
      .filter(Boolean);
    let records: ProcessedDocumentDetail[];
    if (input.document_ids !== undefined && input.document_ids !== null) {
      if (
        !Array.isArray(input.document_ids) ||
        input.document_ids.length === 0
      ) {
        throw mockError(
          422,
          'invalid_file_request',
          'document_ids must be a non-empty list of identifiers.',
        );
      }
      if (input.document_ids.length > 50) {
        throw mockError(
          422,
          'invalid_file_request',
          'Too many document_ids.',
        );
      }
      records = [];
      const seen = new Set<string>();
      for (const rawId of input.document_ids) {
        if (typeof rawId !== 'string' || !rawId.trim()) {
          throw mockError(
            422,
            'invalid_file_request',
            'document_ids must contain non-empty strings.',
          );
        }
        const id = rawId.trim();
        if (seen.has(id)) {
          continue;
        }
        seen.add(id);
        records.push(this.requireMockDocument(id));
      }
    } else {
      records = [...this.documents.values()];
    }
    const loweredQuery = cleanedQuery.toLowerCase();
    const results: DocumentSearchResponse['results'] = [];
    for (const document of records) {
      const text = document.extracted_text;
      if (!text) {
        continue;
      }
      const lowered = text.toLowerCase();
      const counts = tokens.map((token) => lowered.split(token).length - 1);
      if (counts.some((count) => count === 0)) {
        continue;
      }
      const score =
        counts.reduce((sum, count) => sum + count, 0) +
        (lowered.split(loweredQuery).length - 1);
      const positions = tokens
        .map((token) => lowered.indexOf(token))
        .filter((position) => position >= 0);
      const firstPos = Math.min(...positions);
      const start = Math.max(0, firstPos - 120);
      const end = Math.min(text.length, firstPos + 280);
      let snippet = text.slice(start, end).split(/\s+/).join(' ').trim();
      if (start > 0) {
        snippet = `... ${snippet}`;
      }
      if (end < text.length) {
        snippet = `${snippet} ...`;
      }
      results.push({
        document_id: document.id,
        display_name: document.display_name,
        relative_path: document.relative_path,
        root_id: document.root_id,
        extension: document.extension,
        snippet,
        offset: start,
        score,
        matched_terms: tokens,
        created_at: document.created_at,
      });
    }
    results.sort(
      (a, b) =>
        b.score - a.score ||
        (b.created_at ?? '').localeCompare(a.created_at ?? ''),
    );
    return {
      query: cleanedQuery,
      count: results.slice(0, effectiveLimit).length,
      total_matches: results.length,
      results: results.slice(0, effectiveLimit),
    };
  }

  async analyzeDocument(
    input: DocumentAnalyzeInput,
    options: RequestOptions = {},
  ): Promise<DocumentAnalysisResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const operation = input.operation ?? 'describe';
    if (
      operation !== 'preview' &&
      operation !== 'describe' &&
      operation !== 'aggregate'
    ) {
      throw mockError(
        422,
        'invalid_file_request',
        'Unknown analysis operation.',
      );
    }
    const tableIndex = input.table_index ?? 0;
    if (!Number.isInteger(tableIndex) || tableIndex < 0) {
      throw mockError(
        422,
        'invalid_file_request',
        'table_index must be a non-negative integer.',
      );
    }
    const document = this.requireMockDocument(input.document_id);
    if (document.tables.length === 0) {
      throw mockError(
        422,
        'invalid_file_request',
        'This processed document has no extracted tables.',
      );
    }
    if (tableIndex >= document.tables.length) {
      throw mockError(
        422,
        'invalid_file_request',
        'table_index is out of range.',
      );
    }
    const table = document.tables[tableIndex];
    const columns = [...table.columns];
    const rows = table.rows.map((row) => [...row]);
    const base = {
      document_id: document.id,
      display_name: document.display_name,
      table_index: tableIndex,
      table_name: table.name || `Table ${tableIndex + 1}`,
      columns,
      row_count: rows.length,
      column_count: columns.length,
      table_truncated: table.truncated,
    };
    if (operation === 'preview') {
      const limit = input.limit ?? 20;
      if (!Number.isInteger(limit) || limit < 1) {
        throw mockError(
          422,
          'invalid_file_request',
          'limit must be a positive integer.',
        );
      }
      const selected = rows.slice(0, Math.min(limit, 100));
      return {
        ...base,
        operation: 'preview',
        rows: selected,
        returned_rows: selected.length,
      };
    }
    if (operation === 'describe') {
      const isoDatePattern = /^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}.*)?$/;
      const descriptions: DocumentColumnDescription[] = columns.map(
        (name, index) => {
          const values = rows
            .filter((row) => index < row.length)
            .map((row) => row[index]);
          const nonEmpty = values.filter((value) => value.trim());
          const numericValues: number[] = [];
          for (const value of nonEmpty) {
            const parsed = mockParseNumber(value);
            if (parsed !== null) {
              numericValues.push(parsed);
            }
          }
          let inferred = 'text';
          if (nonEmpty.length === 0) {
            inferred = 'empty';
          } else if (numericValues.length === nonEmpty.length) {
            inferred = 'number';
          } else if (
            nonEmpty.every((value) => isoDatePattern.test(value.trim()))
          ) {
            inferred = 'date';
          } else if (numericValues.length > 0) {
            inferred = 'mixed';
          }
          const counts = new Map<string, number>();
          for (const value of nonEmpty) {
            counts.set(value, (counts.get(value) ?? 0) + 1);
          }
          const topValues = [...counts.entries()]
            .sort(
              (a, b) =>
                b[1] - a[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0),
            )
            .slice(0, 5)
            .map(([value, count]) => ({ value, count }));
          let min: number | string | null = null;
          let max: number | string | null = null;
          let mean: number | null = null;
          if (inferred === 'number' && numericValues.length > 0) {
            min = Math.min(...numericValues);
            max = Math.max(...numericValues);
            mean =
              numericValues.reduce((sum, value) => sum + value, 0) /
              numericValues.length;
          } else if (inferred === 'date' && nonEmpty.length > 0) {
            const sorted = nonEmpty.map((value) => value.trim()).sort();
            min = sorted[0];
            max = sorted.at(-1) ?? sorted[0];
          }
          return {
            name,
            inferred_type: inferred,
            non_empty: nonEmpty.length,
            empty: values.length - nonEmpty.length,
            unique_count: counts.size,
            top_values: topValues,
            min,
            max,
            mean,
          };
        },
      );
      return { ...base, operation: 'describe', descriptions };
    }
    const aggregateFunction = input.function ?? 'count';
    if (!MOCK_AGGREGATE_FUNCTIONS.includes(aggregateFunction)) {
      throw mockError(
        422,
        'invalid_file_request',
        'Unknown aggregate function.',
      );
    }
    const rawFilterColumn = input.filter_column ?? null;
    const rawFilterValue = input.filter_value ?? null;
    let cleanFilterColumn: string | null = null;
    let cleanFilterValue: string | null = null;
    if (rawFilterColumn !== null || rawFilterValue !== null) {
      if (rawFilterColumn === null || rawFilterValue === null) {
        throw mockError(
          422,
          'invalid_file_request',
          'filter_column and filter_value must be provided together.',
        );
      }
      cleanFilterColumn = mockResolveColumn(
        columns,
        rawFilterColumn,
        'filter_column',
      );
      if (
        (typeof rawFilterValue !== 'string' &&
          typeof rawFilterValue !== 'number') ||
        (typeof rawFilterValue === 'number' &&
          !Number.isFinite(rawFilterValue))
      ) {
        throw mockError(
          422,
          'invalid_file_request',
          'filter_value must be a scalar value.',
        );
      }
      cleanFilterValue = String(rawFilterValue).trim().toLowerCase();
    }
    const cleanGroupBy =
      input.group_by !== undefined && input.group_by !== null
        ? mockResolveColumn(columns, input.group_by, 'group_by')
        : null;
    const cleanColumn =
      input.column !== undefined && input.column !== null
        ? mockResolveColumn(columns, input.column, 'column')
        : null;
    if (aggregateFunction !== 'count' && cleanColumn === null) {
      throw mockError(
        422,
        'invalid_file_request',
        `column is required for the ${aggregateFunction} aggregate function.`,
      );
    }
    let filteredRows = rows;
    if (cleanFilterColumn !== null && cleanFilterValue !== null) {
      const filterIndex = columns.indexOf(cleanFilterColumn);
      filteredRows = rows.filter(
        (row) =>
          filterIndex < row.length &&
          row[filterIndex].trim().toLowerCase() === cleanFilterValue,
      );
    }
    const groups = new Map<string, string[][]>();
    if (cleanGroupBy !== null) {
      const groupIndex = columns.indexOf(cleanGroupBy);
      for (const row of filteredRows) {
        const key = groupIndex < row.length ? row[groupIndex] : '';
        const existing = groups.get(key) ?? [];
        existing.push(row);
        groups.set(key, existing);
      }
    } else {
      groups.set('__all__', filteredRows);
    }
    const aggregateGroups = [...groups.entries()]
      .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
      .map(([key, groupRows]) => {
        let value: number | null = null;
        let skipped = 0;
        if (aggregateFunction === 'count') {
          if (cleanColumn === null) {
            value = groupRows.length;
          } else {
            const index = columns.indexOf(cleanColumn);
            value = groupRows.filter(
              (row) => index < row.length && row[index].trim(),
            ).length;
          }
        } else {
          const index = columns.indexOf(cleanColumn ?? '');
          const numericValues: number[] = [];
          for (const row of groupRows) {
            const cell = index < row.length ? row[index] : '';
            if (!cell.trim()) {
              continue;
            }
            const parsed = mockParseNumber(cell);
            if (parsed === null) {
              skipped += 1;
            } else {
              numericValues.push(parsed);
            }
          }
          if (numericValues.length > 0) {
            if (aggregateFunction === 'sum') {
              value = numericValues.reduce((sum, item) => sum + item, 0);
            } else if (aggregateFunction === 'avg') {
              value =
                numericValues.reduce((sum, item) => sum + item, 0) /
                numericValues.length;
            } else if (aggregateFunction === 'min') {
              value = Math.min(...numericValues);
            } else {
              value = Math.max(...numericValues);
            }
          }
        }
        return {
          group: cleanGroupBy === null ? null : key,
          value,
          row_count: groupRows.length,
          skipped_non_numeric: skipped,
        };
      });
    if (
      cleanColumn !== null &&
      aggregateFunction !== 'count' &&
      aggregateGroups.every((group) => group.value === null)
    ) {
      throw mockError(
        422,
        'invalid_file_request',
        'The selected column has no numeric values for this aggregate function.',
      );
    }
    return {
      ...base,
      operation: 'aggregate',
      function: aggregateFunction,
      column: cleanColumn,
      group_by: cleanGroupBy,
      filter:
        cleanFilterColumn !== null && cleanFilterValue !== null
          ? { column: cleanFilterColumn, value: cleanFilterValue }
          : null,
      rows_considered: filteredRows.length,
      groups: aggregateGroups,
    };
  }

  async summarizeDocument(
    input: DocumentSummarizeInput,
    options: RequestOptions = {},
  ): Promise<DocumentSummaryResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const mode = input.mode ?? 'local';
    if (mode !== 'local' && mode !== 'external') {
      throw mockError(
        422,
        'invalid_file_request',
        'Unknown summary mode.',
      );
    }
    if (typeof input.focus === 'string' && input.focus.length > 500) {
      throw mockError(
        422,
        'invalid_file_request',
        'focus must be 500 characters or fewer.',
      );
    }
    const focus =
      typeof input.focus === 'string' && input.focus.trim()
        ? input.focus.trim()
        : null;
    const maxSentences = input.max_sentences ?? 5;
    if (
      !Number.isInteger(maxSentences) ||
      maxSentences < 1 ||
      maxSentences > 20
    ) {
      throw mockError(
        422,
        'invalid_file_request',
        'max_sentences must be between 1 and 20.',
      );
    }
    const document = this.requireMockDocument(input.document_id);
    const text = document.extracted_text;
    const pieces = text
      .split(/(?<=[.!?])\s+|\n+/)
      .map((piece) => piece.trim())
      .filter(Boolean);
    if (mode === 'local') {
      let candidates = pieces;
      if (focus) {
        const terms = focus
          .toLowerCase()
          .split(/\s+/)
          .filter(Boolean);
        const prioritized = pieces.filter((piece) =>
          terms.some((term) => piece.toLowerCase().includes(term)),
        );
        const rest = pieces.filter((piece) => !prioritized.includes(piece));
        candidates = [...prioritized, ...rest];
      }
      const selected = candidates.slice(0, maxSentences);
      if (selected.length === 0) {
        selected.push(text.slice(0, 800).replace(/\s+/g, ' ').trim());
      }
      const summary = selected.join(' ').slice(0, 2000);
      return {
        document_id: document.id,
        display_name: document.display_name,
        mode: 'local',
        summary,
        key_points: selected,
        focus,
        external_processing: false,
        consent_confirmed: false,
        sent_chars: 0,
        document_chars: text.length,
        truncated: false,
        attribution: null,
      };
    }
    if (input.confirm_external !== true) {
      throw mockError(
        409,
        'external_processing_consent_required',
        'Explicit confirmation is required before sending document content to the configured LLM provider.',
      );
    }
    const limit = 4000;
    const excerpt = text.slice(0, limit);
    const truncated = text.length > excerpt.length;
    const excerptSummary =
      pieces.slice(0, 2).join(' ').slice(0, 400) ||
      excerpt.replace(/\s+/g, ' ').trim().slice(0, 400);
    return {
      document_id: document.id,
      display_name: document.display_name,
      mode: 'external',
      summary:
        'Synthetic external summary (demo mode; no live provider was contacted): ' +
        excerptSummary,
      key_points: [],
      focus,
      external_processing: true,
      consent_confirmed: true,
      sent_chars: excerpt.length,
      document_chars: text.length,
      truncated,
      attribution: this.mockSyntheticAttribution('summarization'),
      warnings: truncated
        ? ['document_truncated_for_external_summary']
        : [],
      notice:
        'Demo mode: no document text was sent to an external provider.',
    };
  }

  async deleteDocument(
    documentId: string,
    confirm: boolean,
    options: RequestOptions = {},
  ): Promise<DocumentDeleteResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (confirm !== true) {
      throw mockError(
        409,
        'confirmation_required',
        'Explicit confirmation is required to delete a processed document record. The original local file is never modified.',
      );
    }
    const cleaned = documentId.trim();
    if (!cleaned) {
      throw mockError(
        422,
        'invalid_file_request',
        'document_id must be a non-empty string.',
      );
    }
    const uploaded = this.uploads.get(cleaned);
    if (uploaded) {
      this.uploads.delete(cleaned);
      this.uploadUsedBytes = Math.max(
        0,
        this.uploadUsedBytes - uploaded.size_bytes,
      );
      return {
        deleted: true,
        document_id: cleaned,
        original_file_modified: false,
        stored_original_removed: true,
        source: 'upload',
      };
    }
    if (!this.documents.has(cleaned)) {
      throw mockError(
        404,
        'document_not_found',
        'Processed document not found.',
      );
    }
    this.documents.delete(cleaned);
    return {
      deleted: true,
      document_id: cleaned,
      original_file_modified: false,
      source: 'root',
    };
  }

  async uploadDocument(
    file: File,
    options: RequestOptions = {},
  ): Promise<UploadDetailResponse & { deduplicated: boolean }> {
    await abortableDelay(this.latencyMs, options.signal);
    const name = (file.name || 'document.txt').trim();
    const extension = mockExtensionOf(name);
    const info = mockFormatFor(extension);
    if (!info) {
      throw mockError(
        422,
        'unsupported_file_type',
        'This file type is not supported for upload.',
      );
    }
    const sizeBytes =
      typeof file.size === 'number' && file.size > 0
        ? file.size
        : 64;
    if (sizeBytes > MOCK_FILE_MAX_BYTES) {
      throw mockError(
        413,
        'file_too_large',
        'The file exceeds the configured size limit.',
      );
    }
    const quotaBytes = 512 * 1024 * 1024;
    let rawText: string;
    try {
      rawText = typeof file.text === 'function' ? await file.text() : '';
    } catch {
      rawText = '';
    }
    const content =
      rawText.trim() || `Synthetic demo upload for ${name}.`;
    const existing = [...this.uploads.values()].find(
      (item) =>
        item.display_name === name &&
        item.size_bytes === sizeBytes &&
        item.extracted_text === content,
    );
    if (existing) {
      return {
        document: cloneDocumentDetail(existing),
        deduplicated: true,
      };
    }
    if (this.uploadUsedBytes + sizeBytes > quotaBytes) {
      throw mockError(
        409,
        'library_quota_exceeded',
        'The document library quota would be exceeded.',
      );
    }
    this.uploadSequence += 1;
    const id = `demo-upload-${this.uploadSequence}`;
    const nowIso = this.now().toISOString();
    const words = content.trim() ? content.trim().split(/\s+/).length : 0;
    const outline = content
      .split(/\r?\n/)
      .map((line) => line.match(/^#{1,6}\s+(.+)$/)?.[1]?.trim() ?? '')
      .filter(Boolean)
      .slice(0, 20);
    const termCounts = new Map<string, number>();
    for (const word of content.toLowerCase().match(/[a-z0-9]{4,}/g) ?? []) {
      termCounts.set(word, (termCounts.get(word) ?? 0) + 1);
    }
    const keyTerms = [...termCounts.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, 6)
      .map(([word]) => word);
    const tables: ProcessedDocumentDetail['tables'] = [];
    if (extension === '.csv') {
      const lines = content
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean);
      if (lines.length >= 2) {
        const columns = lines[0].split(',').map((cell) => cell.trim());
        const rows = lines
          .slice(1)
          .map((line) => line.split(',').map((cell) => cell.trim()));
        tables.push({
          name,
          columns,
          rows,
          row_count: rows.length,
          column_count: columns.length,
          truncated: false,
        });
      }
    }
    const summarySource = content.replace(/\s+/g, ' ').trim();
    const localSummary = summarySource.slice(0, 280);
    const chunks: DocumentChunkSummary[] = [
      {
        id: `${id}-chunk-1`,
        seq: 1,
        locator_type: 'section',
        locator: outline[0] ?? 'Document',
        locator_index: null,
        section: outline[0] ?? 'Document',
        char_start: 0,
        char_end: content.length,
        citation: `[${name}, ${outline[0] ?? 'Document'}]`,
      },
    ];
    const detail: ProcessedDocumentDetail = {
      id,
      source: 'upload',
      root_id: 'upload-library',
      root_available: true,
      relative_path: `uploads/${id}`,
      display_name: name,
      extension,
      media_type: info.media_type,
      size_bytes: sizeBytes,
      source_modified_at: nowIso,
      word_count: words,
      char_count: content.length,
      has_text: content.trim().length > 0,
      status: 'ready',
      metadata: {
        format: info.media_type.split('/').at(-1) ?? 'upload',
        local_only: true,
      },
      warnings: [],
      table_count: tables.length,
      table_summaries: tables.map((table, index) => ({
        index,
        name: table.name,
        row_count: table.row_count,
        column_count: table.column_count,
        truncated: table.truncated,
      })),
      created_at: nowIso,
      updated_at: nowIso,
      analysis: {
        title: name,
        format: 'upload',
        extension,
        size_bytes: sizeBytes,
        word_count: words,
        char_count: content.length,
        language: 'en',
        outline,
        tables: tables.map((table, index) => ({
          index,
          name: table.name,
          row_count: table.row_count,
          column_count: table.column_count,
          columns: [...table.columns],
          truncated: table.truncated,
        })),
        table_columns: Object.fromEntries(
          tables.map((table) => [table.name, [...table.columns]]),
        ),
        warnings: [],
        needs_ocr: false,
        duplicate: false,
        duplicate_of: null,
        local_only: true,
        key_terms: keyTerms,
        local_summary: localSummary,
        chunk_count: chunks.length,
      },
      needs_ocr: false,
      error_code: null,
      error_message: null,
      chunk_count: chunks.length,
      content_hash: `demo-hash-${sizeBytes}-${content.length}`,
      extracted_text: content,
      excerpt: summarySource.slice(0, 400),
      tables,
      chunks,
    };
    this.uploads.set(id, detail);
    this.uploadUsedBytes += sizeBytes;
    return { document: cloneDocumentDetail(detail), deduplicated: false };
  }

  async listUploads(
    options: UploadsListOptions = {},
  ): Promise<UploadsResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const limit = options.limit ?? 50;
    const offset = options.offset ?? 0;
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
      throw mockError(
        422,
        'invalid_file_request',
        'limit must be between 1 and 100.',
      );
    }
    if (!Number.isInteger(offset) || offset < 0) {
      throw mockError(
        422,
        'invalid_file_request',
        'offset must be a non-negative integer.',
      );
    }
    const filtered = [...this.uploads.values()]
      .filter((item) => !options.status || item.status === options.status)
      .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? ''));
    return {
      documents: filtered
        .slice(offset, offset + limit)
        .map(cloneProcessedDocument),
      total: filtered.length,
      library: {
        used_bytes: this.uploadUsedBytes,
        quota_bytes: 512 * 1024 * 1024,
        max_file_bytes: MOCK_FILE_MAX_BYTES,
      },
    };
  }

  async getUpload(
    documentId: string,
    options: RequestOptions = {},
  ): Promise<UploadDetailResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const document = this.requireMockUpload(documentId);
    return { document: cloneDocumentDetail(document) };
  }

  async getUploadOutline(
    documentId: string,
    options: RequestOptions = {},
  ): Promise<UploadOutlineResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const document = this.requireMockUpload(documentId);
    const analysis = document.analysis ?? {};
    const outline = Array.isArray(analysis.outline)
      ? analysis.outline.map(String)
      : [];
    const chunks = document.chunks ?? [];
    return {
      document_id: document.id,
      display_name: document.display_name,
      status: document.status,
      outline,
      locators: chunks.map((chunk) => ({
        locator_type: chunk.locator_type,
        locator: chunk.locator,
        locator_index: chunk.locator_index,
        section: chunk.section,
        citation: chunk.citation,
      })),
      tables: Array.isArray(analysis.tables)
        ? analysis.tables.map((table) => ({
            index: Number(table.index ?? 0),
            name: String(table.name ?? 'Table'),
            row_count: Number(table.row_count ?? 0),
            column_count: Number(table.column_count ?? 0),
            columns: Array.isArray(table.columns)
              ? table.columns.map(String)
              : [],
            truncated: Boolean(table.truncated),
          }))
        : [],
      warnings: [...document.warnings],
      chunk_count: document.chunk_count ?? chunks.length,
      metadata: { ...document.metadata },
    };
  }

  async searchUploads(
    input: UploadChunkSearchInput,
    options: RequestOptions = {},
  ): Promise<UploadChunkSearchResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const query = input.query.trim();
    if (!query) {
      throw mockError(422, 'invalid_file_request', 'query must not be empty.');
    }
    const limit = Math.min(input.limit ?? 20, 100);
    const terms = query
      .toLowerCase()
      .split(/\s+/)
      .filter(Boolean);
    const ids =
      Array.isArray(input.document_ids) && input.document_ids.length > 0
        ? new Set(input.document_ids)
        : null;
    const results: UploadChunkSearchResponse['results'] = [];
    for (const document of this.uploads.values()) {
      if (ids && !ids.has(document.id)) continue;
      const lowered = document.extracted_text.toLowerCase();
      if (terms.some((term) => !lowered.includes(term))) continue;
      const chunks = document.chunks ?? [];
      const chunk = chunks[0] ?? {
        id: `${document.id}-chunk-1`,
        seq: 1,
        locator_type: 'section',
        locator: 'Document',
        locator_index: null,
        section: 'Document',
        char_start: 0,
        char_end: document.extracted_text.length,
        citation: `[${document.display_name}, Document]`,
      };
      const first = Math.min(
        ...terms.map((term) => lowered.indexOf(term)).filter((i) => i >= 0),
      );
      const start = Math.max(0, first - 80);
      const end = Math.min(
        document.extracted_text.length,
        first + 240,
      );
      results.push({
        chunk_id: chunk.id,
        document_id: document.id,
        display_name: document.display_name,
        extension: document.extension,
        chunk_index: chunk.seq,
        locator_type: chunk.locator_type,
        locator: chunk.locator,
        locator_index: chunk.locator_index,
        section: chunk.section,
        citation: chunk.citation,
        snippet: document.extracted_text.slice(start, end).replace(/\s+/g, ' ').trim(),
        score: 1,
        char_start: chunk.char_start,
        char_end: chunk.char_end,
        matched_terms: terms,
      });
    }
    results.sort((a, b) => b.score - a.score);
    return {
      query,
      count: results.slice(0, limit).length,
      total_matches: results.length,
      results: results.slice(0, limit),
      search: 'local_fts5_demo',
    };
  }

  async getGoogleStatus(
    options: RequestOptions = {},
  ): Promise<GoogleStatusResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return this.buildMockGoogleStatus();
  }

  async startGoogleOAuth(
    options: RequestOptions = {},
  ): Promise<GoogleOAuthStartResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const status = this.buildMockGoogleStatus();
    this.googleConnected = true;
    this.recordMockGoogleAudit('oauth_start', 'account', 'success', {
      scope_count: status.required_scopes.length,
    });
    return {
      authorization_url:
        'https://demo.athena.invalid/google/oauth/authorize?state=synthetic-demo-state',
      scopes: [...status.required_scopes],
      expires_in: 600,
    };
  }

  async disconnectGoogle(
    options: RequestOptions = {},
  ): Promise<GoogleDisconnectResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const wasConnected = this.googleConnected;
    this.googleConnected = false;
    this.recordMockGoogleAudit('disconnect', 'account', 'success', {
      revoke_status: wasConnected ? 'revoked' : 'not_connected',
      local_tokens_deleted: wasConnected,
    });
    return {
      connected: false,
      local_tokens_deleted: wasConnected,
      revoked: wasConnected,
      revoke_status: wasConnected ? 'revoked' : 'not_connected',
      message: wasConnected
        ? 'Disconnected. Google confirmed the grant was revoked (synthetic demo).'
        : 'No Google account was connected (synthetic demo).',
    };
  }

  async updateGoogleConsent(
    service: GoogleServiceId,
    granted: boolean,
    options: RequestOptions = {},
  ): Promise<GoogleConsentResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!MOCK_GOOGLE_SERVICE_ORDER.includes(service)) {
      throw mockError(
        422,
        'google_validation_error',
        'Unknown Google service.',
      );
    }
    if (typeof granted !== 'boolean') {
      throw mockError(
        422,
        'google_validation_error',
        'granted must be a boolean.',
      );
    }
    this.googleConsent.set(service, granted);
    this.recordMockGoogleAudit('consent_updated', service, 'success', { granted });
    return {
      service,
      consent_granted: granted,
      consent_required: true,
    };
  }

  async getGoogleAudit(
    options: GoogleAuditOptions = {},
  ): Promise<GoogleAuditResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const limit = options.limit ?? 50;
    const offset = options.offset ?? 0;
    if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
      throw mockError(
        422,
        'google_validation_error',
        'limit must be between 1 and 100.',
      );
    }
    if (!Number.isInteger(offset) || offset < 0) {
      throw mockError(
        422,
        'google_validation_error',
        'offset must be zero or greater.',
      );
    }
    if (
      options.service &&
      !MOCK_GOOGLE_SERVICE_ORDER.includes(options.service as GoogleServiceId)
    ) {
      throw mockError(
        422,
        'google_validation_error',
        'Unknown Google service.',
      );
    }
    const filtered = this.googleAudit
      .filter(
        (action) => !options.service || action.service === options.service,
      )
      .sort((a, b) => b.id - a.id);
    return {
      actions: filtered.slice(offset, offset + limit).map((action) => ({
        ...action,
        metadata: { ...action.metadata },
      })),
      total: filtered.length,
      limit,
      offset,
    };
  }

  async checkGoogleService(
    service: GoogleServiceId,
    options: RequestOptions = {},
  ): Promise<GoogleCheckResult> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!MOCK_GOOGLE_SERVICE_ORDER.includes(service)) {
      throw mockError(
        422,
        'google_validation_error',
        'Unknown Google service.',
      );
    }
    const status = this.buildMockGoogleStatus();
    const serviceStatus = status.services.find((item) => item.id === service);
    const checkedAt = this.now().toISOString();
    if (!serviceStatus?.read_available) {
      this.recordMockGoogleAudit(
        `${service}_check`,
        service,
        'denied',
        {},
        serviceStatus?.read_enabled ? 'google_service_disabled' : 'google_service_disabled',
      );
      return {
        service,
        ok: false,
        status: 'unavailable',
        error_code: 'google_service_disabled',
        message: 'Synthetic demo check: this service is not enabled and available.',
        checked_at: checkedAt,
      };
    }
    this.recordMockGoogleAudit(`${service}_check`, service, 'success');
    return {
      service,
      ok: true,
      status: 'available',
      message: 'Google responded successfully for this service (synthetic demo).',
      checked_at: checkedAt,
    };
  }

  async getSystemStatus(
    options: RequestOptions = {},
  ): Promise<SystemStatusResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const now = this.now();
    const nowIso = now.toISOString();
    const minute = 60 * 1000;
    return {
      generated_at: nowIso,
      stale_after_seconds: 30,
      platform: {
        system: 'demo',
        machine: 'synthetic',
        is_raspberry_pi: false,
        model: null,
      },
      cpu: {
        available: true,
        usage_percent: 21.4,
        cores: 4,
        load_average: [0.42, 0.31, 0.25],
        reason: null,
      },
      memory: {
        available: true,
        total_bytes: 4 * 1024 * 1024 * 1024,
        used_bytes: 1288490188,
        available_bytes: 3006477108,
        usage_percent: 30,
        swap_total_bytes: 512 * 1024 * 1024,
        swap_used_bytes: 0,
        swap_usage_percent: 0,
        reason: null,
      },
      disks: [
        {
          id: 'root',
          label: 'Root filesystem',
          mount_path: '/',
          exists: true,
          mounted: true,
          writable: true,
          available: true,
          status: 'ok',
          total_bytes: 32 * 1024 * 1024 * 1024,
          used_bytes: 12 * 1024 * 1024 * 1024,
          free_bytes: 20 * 1024 * 1024 * 1024,
          usage_percent: 37.5,
          reason: null,
        },
        {
          id: 'data',
          label: 'Data mount',
          mount_path: '/mnt/seafile',
          exists: true,
          mounted: true,
          writable: true,
          available: true,
          status: 'ok',
          total_bytes: 512 * 1024 * 1024 * 1024,
          used_bytes: 128 * 1024 * 1024 * 1024,
          free_bytes: 384 * 1024 * 1024 * 1024,
          usage_percent: 25,
          reason: null,
        },
      ],
      temperature: {
        available: true,
        celsius: 47.8,
        source: 'synthetic-thermal',
        reason: null,
      },
      throttling: {
        available: true,
        raw: '0x0',
        flags: [],
        current: false,
        occurred: false,
        reason: null,
      },
      network: {
        available: true,
        interfaces: [
          { name: 'eth0', state: 'up', up: true },
          { name: 'lo', state: 'unknown', up: false },
        ],
        reason: null,
      },
      backend: {
        status: 'ok',
        version: 'demo',
        started_at: new Date(now.getTime() - 45 * minute).toISOString(),
        uptime_seconds: 45 * 60,
        bind_host: '127.0.0.1',
        bind_port: 8000,
        database_ok: true,
        auth_configured: true,
        provider_configured: true,
        scheduler_enabled: true,
        reasons: [],
      },
      service: {
        name: 'athena.service',
        available: true,
        load_state: 'loaded',
        active_state: 'active',
        sub_state: 'running',
        unit_file_state: 'enabled',
        main_pid: 4242,
        active_enter_timestamp: new Date(now.getTime() - 45 * minute).toISOString(),
        active_exit_timestamp: null,
        restarts: 0,
        reason: null,
      },
      database: {
        available: true,
        schema_version: 5,
        expected_schema_version: 5,
        size_bytes: 2 * 1024 * 1024,
        reason: null,
      },
      backups: {
        available: true,
        status: 'ok',
        count: 3,
        latest: {
          name: 'athena-20261217T033000Z.db',
          created_at: new Date(now.getTime() - 12 * 60 * minute).toISOString(),
          size_bytes: 2 * 1024 * 1024,
          age_seconds: 12 * 60 * 60,
          checksum_present: true,
        },
        stale_after_hours: 48,
        reason: null,
      },
      wake_word: {
        implemented: false,
        enabled: false,
        listening: false,
        status: 'deferred',
        reason: 'wake_word_runtime_deferred',
        candidate: 'openWakeWord',
        extension_point: 'backend.app.wake_word.WakeWordDetector',
        evaluation_document: 'docs/wake-word-evaluation.md',
      },
      restart: {
        allowed: false,
        requires_confirmation: true,
        service: 'athena.service',
        reason: 'restart_disabled',
        manual_command: 'sudo systemctl restart athena.service',
      },
    };
  }


  async listActivity(
    options: ActivityListOptions = {},
  ): Promise<ActivityListResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const now = this.now().toISOString();
    for (const entry of this.activityLog) {
      if (
        entry.undo_state === 'available' &&
        entry.expires_at !== null &&
        entry.expires_at <= now
      ) {
        entry.undo_state = 'expired';
      }
    }
    const sorted = [...this.activityLog].sort(
      (a, b) =>
        b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id),
    );
    const limit = options.limit ?? 20;
    const offset = options.offset ?? 0;
    return {
      activity: sorted.slice(offset, offset + limit).map((item) => ({ ...item })),
      total: sorted.length,
    };
  }

  async undoActivity(
    activityId: string,
    options: RequestOptions = {},
  ): Promise<ActivityUndoResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const entry = this.activityLog.find((item) => item.id === activityId);
    if (!entry) {
      throw mockError(404, 'activity_not_found', 'Activity entry not found.');
    }
    const now = this.now().toISOString();
    if (
      entry.undo_state === 'available' &&
      entry.expires_at !== null &&
      entry.expires_at <= now
    ) {
      entry.undo_state = 'expired';
    }
    if (entry.undo_state === 'expired') {
      throw mockError(409, 'activity_undo_expired', 'This action can no longer be undone.');
    }
    if (entry.undo_state !== 'available' || !entry.undoable) {
      throw mockError(409, 'activity_not_undoable', 'This action cannot be undone.');
    }
    const undo = this.activityUndoers.get(entry.id);
    try {
      undo?.();
    } catch {
      entry.undo_state = 'failed';
      throw mockError(409, 'activity_undo_failed', 'The action could not be undone.');
    }
    entry.undo_state = 'used';
    entry.undone_at = now;
    return { activity: { ...entry } };
  }

  private mockChecklist(): SetupChecklist {
    const items: SetupChecklist['items'] = [
      {
        id: 'auth',
        label: 'Password sign-in',
        description: 'Protect this install with the configured password sign-in.',
        group: 'required',
        complete: true,
        optional: false,
        step: 1,
        action: { kind: 'navigate', target: 'settings' },
        detail: 'Password sign-in is configured.',
      },
      {
        id: 'provider',
        label: 'LLM provider',
        description: 'Connect a model provider so Athena can answer and use tools.',
        group: 'required',
        complete: true,
        optional: false,
        step: 2,
        action: { kind: 'command', target: 'test-provider' },
        detail: this.providerTested
          ? 'Configured and tested successfully.'
          : 'Configured. Run a provider test to confirm the model responds.',
      },
      {
        id: 'timezone',
        label: 'Confirm timezone',
        description: 'Check that reminders and briefings use your local timezone.',
        group: 'recommended',
        complete: this.timezoneConfirmed,
        optional: true,
        step: 3,
        action: { kind: 'command', target: 'confirm-timezone' },
        detail: this.timezoneConfirmed
          ? `Timezone confirmed: ${MOCK_DEFAULT_TIMEZONE}.`
          : `App timezone is ${MOCK_DEFAULT_TIMEZONE}. Confirm it or update TIMEZONE in .env.`,
      },
      {
        id: 'search',
        label: 'Web search',
        description: 'Add a search provider for research and current information.',
        group: 'recommended',
        complete: false,
        optional: true,
        step: 4,
        action: { kind: 'navigate', target: 'research' },
        detail:
          'No web search provider is configured. Add one in the backend environment.',
      },
      {
        id: 'first_action',
        label: 'Create your first item',
        description: 'Add a task, reminder or memory to make Athena useful right away.',
        group: 'recommended',
        complete: true,
        optional: true,
        step: 5,
        action: { kind: 'navigate', target: 'tasks:new' },
        detail: 'You already have a task, reminder or memory saved.',
      },
      {
        id: 'style_notes',
        label: 'Answer style notes',
        description: 'Shape tone, length and formatting for future answers.',
        group: 'optional',
        complete: this.styleNotes.length > 0,
        optional: true,
        step: 6,
        action: { kind: 'focus', target: 'settings:style-notes' },
        detail:
          this.styleNotes.length > 0
            ? `${this.styleNotes.length} saved style ${
                this.styleNotes.length === 1 ? 'note' : 'notes'
              }.`
            : 'No style notes saved yet. Optional.',
      },
      {
        id: 'google',
        label: 'Google account',
        description: 'Connect Google for read-only Gmail, Calendar, Drive and Tasks.',
        group: 'optional',
        complete: this.googleConnected,
        optional: true,
        step: 7,
        action: { kind: 'command', target: 'connect-google' },
        detail: this.googleConnected
          ? 'Google account is connected.'
          : 'Google is not connected. Optional.',
      },
      {
        id: 'telegram',
        label: 'Telegram notifications',
        description: 'Send reminders and briefings through a Telegram bot.',
        group: 'optional',
        complete: false,
        optional: true,
        step: 8,
        action: { kind: 'focus', target: 'settings:notifications' },
        detail: 'Telegram bot token and chat ID are not configured. Optional.',
      },
    ];
    const requiredComplete = items
      .filter((item) => item.group === 'required')
      .every((item) => item.complete);
    const completedCount = items.filter((item) => item.complete).length;
    const requiredRemaining = items.filter(
      (item) => item.group === 'required' && !item.complete,
    ).length;
    return {
      items,
      dismissed: this.checklistDismissed,
      onboarding_completed: Boolean(
        this.onboardingCompletedAt &&
          this.onboardingVersion >= this.onboardingCurrentVersion,
      ),
      onboarding_completed_at: this.onboardingCompletedAt,
      onboarding_version: this.onboardingVersion,
      onboarding_current_version: this.onboardingCurrentVersion,
      required_complete: requiredComplete,
      ready: requiredComplete,
      completed_count: completedCount,
      total_count: items.length,
      required_remaining: requiredRemaining,
    };
  }

  async getSettingsOverview(
    options: RequestOptions = {},
  ): Promise<SettingsOverviewResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      preferences: { ...this.preferences },
      style_notes: [...this.styleNotes],
      checklist: this.mockChecklist(),
      search_cache: { ...this.searchCacheStats },
    };
  }

  async updatePreferences(
    preferences: UserPreferences,
    options: RequestOptions = {},
  ): Promise<PreferencesResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (
      (preferences.default_view !== 'today' &&
        preferences.default_view !== 'chat') ||
      typeof preferences.compact_mode !== 'boolean'
    ) {
      throw mockError(
        422,
        'validation_error',
        'Preferences are invalid.',
      );
    }
    this.preferences = {
      default_view: preferences.default_view,
      compact_mode: preferences.compact_mode,
    };
    return { preferences: { ...this.preferences } };
  }

  private validateMockStyleNotes(notes: string[]): string[] {
    const cleaned: string[] = [];
    for (const item of notes) {
      if (typeof item !== 'string') {
        throw mockError(422, 'invalid_style_note', 'Style notes must be short strings.');
      }
      const text = item.trim().split(/\s+/).join(' ');
      if (!text) {
        continue;
      }
      if (text.length > 200) {
        throw mockError(
          422,
          'invalid_style_note',
          'Style notes must be at most 200 characters.',
        );
      }
      cleaned.push(text);
    }
    if (cleaned.length > 20) {
      throw mockError(422, 'invalid_style_note', 'At most 20 style notes are allowed.');
    }
    if (cleaned.some((note) => /\b(system prompt|jailbreak|developer mode)\b/i.test(note))) {
      throw mockError(
        422,
        'invalid_style_note',
        'Style notes cannot change truthfulness or safety rules.',
      );
    }
    return cleaned;
  }

  async getStyleNotes(
    options: RequestOptions = {},
  ): Promise<StyleNotesResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return { notes: [...this.styleNotes] };
  }

  async saveStyleNotes(
    notes: string[],
    options: RequestOptions = {},
  ): Promise<StyleNotesResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const cleaned = this.validateMockStyleNotes(notes);
    const previous = [...this.styleNotes];
    this.styleNotes = cleaned;
    if (previous.join('\n') !== cleaned.join('\n')) {
      this.recordMockActivity(
        'settings',
        'updated',
        'style_notes',
        null,
        'Updated answer style notes.',
        () => {
          this.styleNotes = previous;
        },
      );
    }
    return { notes: [...this.styleNotes] };
  }

  async dismissChecklist(
    options: RequestOptions = {},
  ): Promise<ChecklistResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    this.checklistDismissed = true;
    return { checklist: this.mockChecklist() };
  }

  async restoreChecklist(
    options: RequestOptions = {},
  ): Promise<ChecklistResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    this.checklistDismissed = false;
    return { checklist: this.mockChecklist() };
  }

  async completeOnboarding(
    options: RequestOptions = {},
  ): Promise<ChecklistResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!this.onboardingCompletedAt) {
      this.onboardingCompletedAt = this.now().toISOString();
    }
    this.onboardingVersion = Math.max(
      this.onboardingVersion,
      this.onboardingCurrentVersion,
    );
    return { checklist: this.mockChecklist() };
  }

  async confirmTimezone(
    options: RequestOptions = {},
  ): Promise<TimezoneConfirmResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    this.timezoneConfirmed = true;
    return {
      timezone_confirmed: true,
      checklist: this.mockChecklist(),
    };
  }

  async clearSearchCache(
    options: RequestOptions = {},
  ): Promise<SearchCacheClearResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const cleared = this.searchCacheStats.entries;
    this.searchCacheStats = { entries: 0, size_chars: 0, hits: 0 };
    return {
      cleared,
      cache: { ...this.searchCacheStats },
    };
  }

  async testProviderFromSettings(
    modelKey: string,
    options: RequestOptions = {},
  ): Promise<ProviderTestResult> {
    const nowMs = this.now().getTime();
    const last = this.providerTestLast.get(modelKey);
    if (last !== undefined && nowMs - last < 60_000) {
      throw mockError(
        429,
        'rate_limited',
        'Provider test is rate limited. Try again shortly.',
      );
    }
    this.providerTestLast.set(modelKey, nowMs);
    const { sample: _sample, ...result } = await this.testModel(modelKey, options);
    if (result.ok) {
      this.providerTested = true;
    }
    return result;
  }

  async getPermissions(options: RequestOptions = {}): Promise<PermissionSummary> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      auth_configured: true,
      provider: { name: 'demo-provider', configured: true },
      search: {
        provider: 'none',
        configured: false,
        order: [],
        providers: { tavily: false, exa: false, searxng: false, brave: false },
      },
      google: {
        enabled: true,
        configured: true,
        connected: this.googleConnected,
        needs_reauth: false,
        read_services: MOCK_GOOGLE_SERVICE_ORDER.map((id) => ({
          id,
          enabled: this.googleConsent.get(id) === true,
          available: this.googleConnected && this.googleConsent.get(id) === true,
        })),
        write_features: [
          {
            id: 'calendar_write',
            service: 'calendar',
            enabled: this.googleConnected && this.googleConsent.get('calendar') === true,
            available: this.googleConnected && this.googleConsent.get('calendar') === true,
          },
          {
            id: 'tasks_write',
            service: 'tasks',
            enabled: this.googleConnected && this.googleConsent.get('tasks') === true,
            available: this.googleConnected && this.googleConsent.get('tasks') === true,
          },
        ],
      },
      telegram: { configured: false },
      voice: { enabled: true, stt_configured: false, tts_configured: false },
      capture: {
        gmail_enabled: this.captureSettings.gmail_enabled,
        drive_enabled: this.captureSettings.drive_enabled,
      },
      drive_delete_enabled: false,
      notifications: { telegram_configured: false },
    };
  }

  async addTrustRule(
    toolName: string,
    options: RequestOptions = {},
  ): Promise<TrustRuleResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (toolName !== 'create_task' && toolName !== 'create_reminder') {
      throw mockError(409, 'trust_not_eligible', 'This tool is not eligible for trust.');
    }
    this.trustedTools.add(toolName);
    return {
      trust_rule: { tool_name: toolName, created_at: this.now().toISOString() },
      trusted_tools: [...this.trustedTools].sort(),
      trust_offers: [],
    };
  }

  async removeTrustRule(
    toolName: string,
    options: RequestOptions = {},
  ): Promise<TrustRevokeResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const removed = this.trustedTools.delete(toolName);
    return {
      removed,
      tool_name: toolName,
      trusted_tools: [...this.trustedTools].sort(),
      trust_offers: [],
    };
  }

  async getMessageContext(
    conversationId: string,
    messageId: string,
    options: RequestOptions = {},
  ): Promise<MessageContext> {
    await abortableDelay(this.latencyMs, options.signal);
    const messages = this.messages.get(conversationId) ?? [];
    const message = messages.find((item) => item.id === messageId);
    if (!message) {
      throw mockError(404, 'message_not_found', 'Message not found.');
    }
    const memories = [...this.memories.values()]
      .filter((memory) => memory.status === 'active')
      .slice(0, 5)
      .map((memory) => ({
        id: memory.id,
        category: memory.category,
        subject: memory.subject ?? '',
      }));
    const tools = (message.tool_calls ?? []).slice(0, 20).map((call) => ({
      tool_name: call.tool_name,
      status: call.status,
      summary: call.summary ?? 'Tool call recorded.',
    }));
    return {
      route: {
        mode: message.route_mode ?? null,
        task_category: message.task_category ?? null,
        route_reason: message.route_reason ?? null,
        fallback_used: message.fallback_used ?? false,
      },
      model: {
        provider_id: message.provider_id ?? null,
        model_id: message.model_id ?? null,
        model_key: message.model_key ?? null,
      },
      space: null,
      memories,
      style_notes: { count: 0, preview: [] },
      sources: (message.sources ?? []).slice(0, 10).map((source) => ({ ...source })),
      tools,
    };
  }

  async getToolPolicy(options: RequestOptions = {}): Promise<ToolPolicy> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      version: 1,
      chat_tools_enabled: true,
      voice_chat_tools_enabled: false,
      auto_approve: ['read_webpage', 'web_research', 'web_search'],
      read_webpage_auto_approve_scope: ['same_turn_web_search', 'user_message'],
      limits: {
        max_tool_calls_per_turn: 6,
        max_model_round_trips_per_turn: 5,
        max_web_searches_per_turn: 3,
        max_web_searches_per_day: 20,
        per_tool_timeout_seconds: 30,
        turn_timeout_seconds: 90,
        max_tool_result_chars: 8000,
      },
      timezone: 'Asia/Kolkata',
      trusted_tools: [...this.trustedTools].sort(),
      trust_offers: [],
      trust_threshold: 10,
    };
  }

  async listToolApprovals(
    options: RequestOptions = {},
  ): Promise<ToolApprovalListResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const approvals = [...this.toolApprovals.values()].sort((a, b) =>
      a.created_at.localeCompare(b.created_at),
    );
    return { approvals, total: approvals.length };
  }

  async getToolApproval(
    approvalId: string,
    options: RequestOptions = {},
  ): Promise<ToolApproval> {
    await abortableDelay(this.latencyMs, options.signal);
    const approval = this.toolApprovals.get(approvalId);
    if (!approval) {
      throw mockError(404, 'tool_approval_not_found', 'Tool approval not found.');
    }
    return approval;
  }

  async approveToolApproval(
    approvalId: string,
    options: RequestOptions = {},
  ): Promise<ToolApprovalActionResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const approval = this.toolApprovals.get(approvalId);
    if (!approval) {
      throw mockError(404, 'tool_approval_not_found', 'Tool approval not found.');
    }
    if (approval.status !== 'pending') {
      throw mockError(409, 'tool_approval_state', 'This approval cannot be decided.');
    }
    const decidedAt = this.now().toISOString();
    const updated: ToolApproval = {
      ...approval,
      status: 'approved',
      decided_at: decidedAt,
    };
    this.toolApprovals.set(approvalId, updated);
    return { approval: updated };
  }

  async rejectToolApproval(
    approvalId: string,
    options: RequestOptions = {},
  ): Promise<ToolApprovalActionResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const approval = this.toolApprovals.get(approvalId);
    if (!approval) {
      throw mockError(404, 'tool_approval_not_found', 'Tool approval not found.');
    }
    if (approval.status !== 'pending') {
      throw mockError(409, 'tool_approval_state', 'This approval cannot be rejected.');
    }
    const decidedAt = this.now().toISOString();
    const updated: ToolApproval = {
      ...approval,
      status: 'rejected',
      decided_at: decidedAt,
    };
    this.toolApprovals.set(approvalId, updated);
    return { approval: updated };
  }

  async executeToolApproval(
    approvalId: string,
    options: RequestOptions = {},
  ): Promise<ToolApprovalActionResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    const approval = this.toolApprovals.get(approvalId);
    if (!approval) {
      throw mockError(404, 'tool_approval_not_found', 'Tool approval not found.');
    }
    if (approval.status !== 'approved') {
      throw mockError(409, 'tool_approval_state', 'This approval is not ready to execute.');
    }
    const executedAt = this.now().toISOString();
    const updated: ToolApproval = {
      ...approval,
      status: 'executed',
      executed_at: executedAt,
    };
    this.toolApprovals.set(approvalId, updated);
    return {
      approval: updated,
      result: { tool: approval.tool_name, status: 'completed', synthetic: true },
    };
  }
}
