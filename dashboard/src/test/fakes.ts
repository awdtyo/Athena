import { vi } from 'vitest';
import type {
  AggregateFunction,
  AthenaApi,
  Briefing,
  BriefingOptions,
  ChatToolSource,
  Conversation,
  CustomProviderConnectionCreateInput,
  CustomProviderConnectionUpdateInput,
  CustomProviderFetchModelsResponse,
  CustomProviderInfo,
  CustomProviderInput,
  CustomProviderModelUpdateInput,
  CustomProviderModelsAddInput,
  DashboardMode,
  DocumentAnalysisResponse,
  DocumentAnalyzeInput,
  DocumentDeleteResponse,
  DocumentDetailResponse,
  DocumentSearchInput,
  DocumentSearchResponse,
  DocumentsListOptions,
  DocumentsResponse,
  DocumentSummarizeInput,
  DocumentSummaryResponse,
  FileEntry,
  FileListOptions,
  FileListResponse,
  FileProcessInput,
  FileRootsResponse,
  GoogleAuditAction,
  GoogleAuditOptions,
  GoogleAuditResponse,
  GoogleCheckResult,
  GoogleConsentResponse,
  GoogleDisconnectResponse,
  GoogleOAuthStartResponse,
  GoogleServiceId,
  GoogleServiceStatus,
  GoogleStatusResponse,
  GoogleWriteFeature,
  ProcessedDocument,
  ProcessedDocumentDetail,
  ProcessFileResponse,
  Reminder,
  ReminderCreateInput,
  ReminderListOptions,
  ReminderListResponse,
  ResearchAskInput,
  ResearchAskOptions,
  ResearchReadResponse,
  ResearchRunDetail,
  ResearchRunResponse,
  ResearchRunsOptions,
  ResearchRunsResponse,
  ResearchRunSummary,
  ResearchSearchInput,
  ResearchSearchResponse,
  ResearchSource,
  ResearchSourcesOptions,
  ResearchSourcesResponse,
  ResearchSourceResponse,
  ResearchStatusResponse,
  ResearchSynthesizeInput,
  ResearchSynthesisResponse,
  SupportedFileFormat,
  SystemStatusResponse,
  UploadChunkSearchInput,
  UploadChunkSearchResponse,
  UploadDetailResponse,
  UploadOutlineResponse,
  UploadsListOptions,
  UploadsResponse,
  TaskCreateInput,
  TaskItem,
  TaskListOptions,
  TaskListResponse,
  TaskUpdateInput,
  HealthResponse,
  IntelligenceResponse,
  LogoutResponse,
  Memory,
  MemoryCreateInput,
  MemoryDetailResponse,
  MemoryExport,
  MemoryHistoryEntry,
  MemoryListOptions,
  MemoryListResponse,
  MemoryUpdateInput,
  Message,
  ModelHealth,
  ModelInfo,
  ModelTestResult,
  ReadyResponse,
  RequestOptions,
  RoutingMode,
  RoutingModeState,
  SearchUsageResponse,
  SessionResponse,
  StreamMessageOptions,
  StreamVoiceTurnOptions,
  TaskRouteInfo,
  ToolApproval,
  ToolApprovalActionResponse,
  ToolApprovalListResponse,
  ToolPolicy,
  VoiceCancelResponse,
} from '../api/types';

export const NOW_ISO = '2026-12-17T10:00:00.000Z';
export const EXPIRES_ISO = '2026-12-24T10:00:00.000Z';

export const TEST_TASK_CATEGORIES = [
  'everyday_conversation',
  'reasoning',
  'coding',
  'research_analysis',
  'summarization',
  'tool_action_planning',
];

export const fakeConversation: Conversation = {
  id: 'conv-1',
  title: 'Synthetic test conversation',
  override_model_key: null,
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
};

export const fakeToolSource: ChatToolSource = {
  id: 'source-1',
  title: 'Synthetic source page',
  url: 'https://example.test/source-1',
};

export const fakeToolApproval: ToolApproval = {
  id: 'approval-1',
  tool_name: 'create_task',
  tier: 'approval',
  arguments: { title: 'Synthetic approval task' },
  summary: 'Create task: Synthetic approval task',
  status: 'pending',
  created_at: NOW_ISO,
  expires_at: EXPIRES_ISO,
  decided_at: null,
  executed_at: null,
  error_code: null,
};

export const fakeToolPolicy: ToolPolicy = {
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
  trusted_tools: [],
  trust_offers: [],
  trust_threshold: 10,
};

export const fakeAssistantMessage: Message = {
  id: 'assistant-1',
  conversation_id: 'conv-1',
  role: 'assistant',
  content: 'Recovered reply',
  status: 'complete',
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
};

export const fakeMemory: Memory = {
  id: 'memory-1',
  category: 'user_preference',
  content: 'Synthetic preference: concise answers.',
  subject: 'response_style',
  source: 'user_explicit',
  source_ref: null,
  confidence: 0.9,
  status: 'active',
  supersedes_id: null,
  superseded_by: null,
  conversation_id: null,
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
};

export const fakeMemoryHistory: MemoryHistoryEntry = {
  id: 1,
  memory_id: 'memory-1',
  action: 'created',
  previous_content: null,
  new_content: fakeMemory.content,
  actor: 'user',
  created_at: NOW_ISO,
};

export const EMPTY_CUSTOM_PROVIDER_INFO: CustomProviderInfo = {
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

export const CONFIGURED_CUSTOM_PROVIDER_INFO: CustomProviderInfo = {
  configured: true,
  provider_id: 'custom-openai',
  connections: [
    {
      id: 'custom-openai',
      name: 'Synthetic custom connection',
      base_url: 'https://provider.invalid/v1',
      api_key_configured: true,
      model_count: 1,
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    },
  ],
  models: [
    {
      key: 'custom-openai',
      connection_id: 'custom-openai',
      model_id: 'synthetic-custom-model',
      label: 'Synthetic custom model',
      timeout_seconds: 30,
      supports_tool_calling: false,
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    },
  ],
  model_key: 'custom-openai',
  label: 'Synthetic custom model',
  base_url: 'https://provider.invalid/v1',
  model_id: 'synthetic-custom-model',
  timeout_seconds: 30,
  supports_tool_calling: false,
  api_key_configured: true,
  updated_at: NOW_ISO,
};

export function makeModelHealth(
  modelKey: string,
  overrides: Partial<ModelHealth> = {},
): ModelHealth {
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
    ...overrides,
  };
}

export function makeModelInfo(
  key: string,
  overrides: Partial<ModelInfo> = {},
): ModelInfo {
  return {
    key,
    provider: 'test-provider',
    model_id: `synthetic/${key}`,
    label: `Test ${key}`,
    description: 'Synthetic test model.',
    enabled: true,
    billing: 'free',
    priority: 10,
    timeout_seconds: 30,
    capabilities: ['text', 'streaming', 'tool_calling'],
    tasks: [...TEST_TASK_CATEGORIES],
    warnings: [],
    configured: true,
    available: true,
    availability_reason: null,
    health: makeModelHealth(key),
    ...overrides,
  };
}

function makeTaskRoutes(modelKeys: string[]): Record<string, TaskRouteInfo> {
  const routes: Record<string, TaskRouteInfo> = {};
  for (const category of TEST_TASK_CATEGORIES) {
    routes[category] = {
      task_category: category,
      model_keys: [...modelKeys],
      custom_model_keys: null,
      available_model_keys: [...modelKeys],
    };
  }
  return routes;
}

export function makeIntelligence(): IntelligenceResponse {
  const models = [
    makeModelInfo('test-smart', {
      priority: 20,
      label: 'Test Smart',
      model_id: 'synthetic/smart',
    }),
    makeModelInfo('test-lite', {
      priority: 10,
      label: 'Test Lite',
      model_id: 'synthetic/lite',
    }),
    makeModelInfo('test-disabled', {
      priority: 5,
      label: 'Test Disabled',
      model_id: 'synthetic/disabled',
      enabled: false,
      configured: false,
      available: false,
      availability_reason: 'model_disabled',
      warnings: ['Synthetic warning for disabled model.'],
    }),
  ];
  return {
    registry: {
      version: 1,
      providers: [
        {
          id: 'test-provider',
          label: 'Test Provider',
          adapter: 'openai_compatible',
          base_url: 'https://provider.example.invalid/v1',
          enabled: true,
          configured: true,
          data_policy: 'Synthetic test provider policy.',
          warnings: [],
        },
        {
          id: 'test-optional',
          label: 'Test Optional Provider',
          adapter: 'openai_compatible',
          base_url: 'https://optional.example.invalid/v1',
          enabled: false,
          configured: false,
          data_policy: 'Synthetic disabled provider policy.',
          warnings: ['Synthetic provider warning.'],
        },
      ],
      models,
    },
    mode: {
      mode: 'auto',
      manual_model_key: null,
      updated_at: NOW_ISO,
    },
    task_categories: [...TEST_TASK_CATEGORIES],
    task_routes: makeTaskRoutes(['test-smart', 'test-lite']),
    routing: {
      max_attempts: 3,
      cooldown_seconds: 60,
      quota: 'unknown',
    },
  };
}

export function makeReadiness(
  overrides: {
    configured?: boolean;
    provider?: string;
    model?: string;
    reason?: string | null;
    voiceReady?: boolean;
    voiceEnabled?: boolean;
    voiceSttConfigured?: boolean;
    voiceTtsConfigured?: boolean;
    voiceSttReason?: string | null;
    voiceTtsReason?: string | null;
  } = {},
): ReadyResponse {
  const configured = overrides.configured ?? true;
  const voiceEnabled = overrides.voiceEnabled ?? true;
  const voiceSttConfigured = overrides.voiceSttConfigured ?? true;
  const voiceTtsConfigured = overrides.voiceTtsConfigured ?? true;
  const voiceReady =
    overrides.voiceReady ??
    (voiceEnabled && voiceSttConfigured && voiceTtsConfigured);
  return {
    status: configured ? 'ready' : 'not_ready',
    checks: {
      database: { ok: true },
      auth: { configured: true, reason: null },
      llm_provider: {
        configured,
        provider: overrides.provider ?? 'groq',
        model: overrides.model ?? 'test-model',
        reason:
          overrides.reason === undefined
            ? configured
              ? null
              : 'provider_not_configured'
            : overrides.reason,
      },
      voice: {
        enabled: voiceEnabled,
        ready: voiceReady,
        stt: {
          configured: voiceSttConfigured,
          provider: 'groq',
          model: 'whisper-large-v3-turbo',
          reason:
            overrides.voiceSttReason === undefined
              ? voiceSttConfigured
                ? null
                : 'missing_provider_credentials'
              : overrides.voiceSttReason,
        },
        tts: {
          configured: voiceTtsConfigured,
          provider: 'browser',
          mode: 'browser',
          model: 'browser-speech-synthesis',
          voice: 'autumn',
          reason:
            overrides.voiceTtsReason === undefined
              ? voiceTtsConfigured
                ? null
                : 'missing_provider_credentials'
              : overrides.voiceTtsReason,
        },
      },
    },
  };
}


export const fakeTask: TaskItem = {
  id: 'task-1',
  title: 'Synthetic test task',
  description: 'Synthetic task for dashboard component tests.',
  status: 'open',
  priority: 'medium',
  due_at: '2026-12-18T09:00:00.000Z',
  source: 'user',
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
  completed_at: null,
  archived_at: null,
};

export const fakeReminder: Reminder = {
  id: 'reminder-1',
  title: 'Synthetic test reminder',
  note: 'Synthetic reminder for dashboard tests.',
  remind_at: '2026-12-18T09:00:00.000Z',
  timezone: 'Asia/Kolkata',
  recurrence: 'none',
  status: 'pending',
  task_id: 'task-1',
  source: 'user',
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
  last_fired_at: null,
  delivered_at: null,
  fire_count: 0,
};

export const fakeBriefing: Briefing = {
  briefing_type: 'daily',
  timezone: 'Asia/Kolkata',
  period_start: '2026-12-17T18:30:00.000Z',
  period_end: '2026-12-18T18:30:00.000Z',
  generated_at: NOW_ISO,
  summary: 'Synthetic daily briefing summary.',
  counts: {
    active_tasks: 1,
    due_in_period: 1,
    overdue_tasks: 0,
    completed_in_period: 1,
    unscheduled_tasks: 0,
    upcoming_reminders: 1,
    overdue_reminders: 0,
  },
  overdue_tasks: [],
  tasks_due: [{ ...fakeTask }],
  tasks_completed: [],
  upcoming_reminders: [{ ...fakeReminder }],
  overdue_reminders: [],
};

export const fakeResearchSource: ResearchSource = {
  id: 'source-1',
  url: 'https://example.invalid/synthetic-article',
  title: 'Synthetic unverified result',
  domain: 'example.invalid',
  snippet: 'Synthetic unverified snippet for dashboard tests.',
  status: 'unverified',
  readable: false,
  fetched_at: null,
  content_type: '',
  word_count: 0,
  error_code: null,
  excerpt: '',
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
};

export const fakeFetchedResearchSource: ResearchSource = {
  ...fakeResearchSource,
  id: 'source-fetched-1',
  title: 'Synthetic fetched result',
  status: 'fetched',
  readable: true,
  fetched_at: NOW_ISO,
  content_type: 'text/html',
  word_count: 12,
  excerpt: 'Synthetic extracted page content for tests.',
  text: 'Synthetic extracted page content for tests.',
};

export const fakeSearchUsage: SearchUsageResponse = {
  order: ['tavily', 'exa', 'searxng'],
  configured: true,
  providers: [
    {
      name: 'tavily',
      configured: true,
      privacy_note: 'Synthetic provider privacy note.',
      budget_monthly: 1000,
      used_day: 1,
      used_month: 4,
      remaining_month: 996,
      soft_limit_reached: false,
      circuit: {
        provider: 'tavily',
        open: false,
        failure_count: 0,
        open_until: null,
        last_error_code: null,
        last_error_at: null,
      },
      capabilities: {
        site: true,
        freshness: true,
        date_range: true,
        topic: true,
        language: false,
        region: false,
      },
    },
    {
      name: 'exa',
      configured: false,
      privacy_note: 'Synthetic secondary provider privacy note.',
      budget_monthly: 1000,
      used_day: 0,
      used_month: 0,
      remaining_month: 1000,
      soft_limit_reached: false,
      circuit: {
        provider: 'exa',
        open: false,
        failure_count: 0,
        open_until: null,
        last_error_code: null,
        last_error_at: null,
      },
      capabilities: {
        site: true,
        freshness: true,
        date_range: true,
        topic: true,
        language: false,
        region: false,
      },
    },
  ],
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

export const fakeResearchStatus: ResearchStatusResponse = {
  provider: 'tavily',
  configured: true,
  privacy_note: 'Synthetic provider privacy note.',
  search_max_results: 5,
  counts: { unverified: 1, fetched: 1, failed: 0, total: 2 },
  notice: 'Synthetic research status notice.',
  search_usage: fakeSearchUsage,
};

export const fakeResearchRunSummary: ResearchRunSummary = {
  id: 'run-1',
  question: 'Synthetic saved research question?',
  mode: 'standard',
  status: 'completed',
  provider: 'tavily',
  source_count: 1,
  citation_count: 1,
  error_code: null,
  error_message: null,
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
  completed_at: NOW_ISO,
};

export const fakeResearchRunDetail: ResearchRunDetail = {
  ...fakeResearchRunSummary,
  answer: 'Synthetic saved research answer [S1].',
  plan: { queries: ['synthetic saved query'], recency: false },
  queries: ['synthetic saved query'],
  sources: [{ ...fakeFetchedResearchSource }],
  citations: [
    {
      marker: '[S1]',
      source_id: fakeFetchedResearchSource.id,
      url: fakeFetchedResearchSource.url,
      title: fakeFetchedResearchSource.title,
      domain: fakeFetchedResearchSource.domain,
      provider: 'tavily',
    },
  ],
  invalid_citations: [],
  warnings: [],
  grounding: {
    only_fetched_sources_used: true,
    untrusted_source_content: true,
    mode: 'standard',
    searches_used: 1,
    pages_attempted: 1,
    gap_rounds_used: 0,
    elapsed_seconds: 0.5,
  },
  attribution: {
    model_key: 'test-lite',
    provider_id: 'test-provider',
    model_id: 'synthetic/lite',
    route_mode: 'auto',
    task_category: 'research_analysis',
    fallback_used: false,
  },
  usage: fakeSearchUsage,
};

export const fakeSupportedFormats: SupportedFileFormat[] = [
  { extension: '.txt', media_type: 'text/plain', parser: 'text' },
  { extension: '.md', media_type: 'text/markdown', parser: 'markdown' },
];

export const fakeFileRoots: FileRootsResponse = {
  enabled: true,
  roots: [
    { id: 'root-demo-notes', label: 'Synthetic notes root', available: true },
  ],
  supported_formats: fakeSupportedFormats,
  notice: 'Synthetic file root notice.',
};

export const fakeFileDirectory: FileListResponse = {
  root_id: 'root-demo-notes',
  relative_path: '',
  entries: [
    {
      name: 'notes',
      relative_path: 'notes',
      kind: 'directory',
      extension: null,
      media_type: null,
      supported: false,
      size_bytes: null,
      modified_at: null,
    } as FileEntry,
    {
      name: 'plan.md',
      relative_path: 'plan.md',
      kind: 'file',
      extension: '.md',
      media_type: 'text/markdown',
      supported: true,
      size_bytes: 128,
      modified_at: NOW_ISO,
    },
    {
      name: 'archive.zip',
      relative_path: 'archive.zip',
      kind: 'file',
      extension: '.zip',
      media_type: null,
      supported: false,
      size_bytes: 256,
      modified_at: NOW_ISO,
    },
  ],
  truncated: false,
};

export const fakeProcessedDocument: ProcessedDocument = {
  id: 'document-1',
  root_id: 'root-demo-notes',
  root_available: true,
  relative_path: 'plan.md',
  display_name: 'plan.md',
  extension: '.md',
  media_type: 'text/markdown',
  size_bytes: 128,
  source_modified_at: NOW_ISO,
  word_count: 8,
  char_count: 48,
  has_text: true,
  status: 'processed',
  metadata: { format: 'markdown' },
  warnings: [],
  table_count: 1,
  table_summaries: [
    { index: 0, name: 'Budget', row_count: 2, column_count: 2, truncated: false },
  ],
  created_at: NOW_ISO,
};

export const fakeProcessedDocumentDetail: ProcessedDocumentDetail = {
  ...fakeProcessedDocument,
  extracted_text: 'Synthetic extracted text for the processed document.',
  excerpt: 'Synthetic extracted text.',
  tables: [
    {
      name: 'Budget',
      columns: ['category', 'amount'],
      rows: [
        ['Books', '20'],
        ['Travel', '80'],
      ],
      row_count: 2,
      column_count: 2,
      truncated: false,
    },
  ],
};

export const fakeDocumentSearchResponse: DocumentSearchResponse = {
  query: 'synthetic',
  count: 1,
  total_matches: 1,
  results: [
    {
      document_id: 'document-1',
      display_name: 'plan.md',
      relative_path: 'plan.md',
      root_id: 'root-demo-notes',
      extension: '.md',
      snippet: 'Synthetic extracted text for the processed document.',
      offset: 0,
      score: 1,
      matched_terms: ['synthetic'],
      created_at: NOW_ISO,
    },
  ],
};

export const fakeUploadDocument: ProcessedDocument = {
  id: 'upload-1',
  source: 'upload',
  root_id: 'upload-library',
  root_available: true,
  relative_path: 'uploads/upload-1',
  display_name: 'report.md',
  extension: '.md',
  media_type: 'text/markdown',
  size_bytes: 256,
  source_modified_at: NOW_ISO,
  word_count: 12,
  char_count: 120,
  has_text: true,
  status: 'ready',
  metadata: { format: 'markdown', local_only: true },
  warnings: [],
  table_count: 1,
  table_summaries: [
    { index: 0, name: 'Summary', row_count: 2, column_count: 2, truncated: false },
  ],
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
  analysis: {
    title: 'report.md',
    format: 'markdown',
    extension: '.md',
    size_bytes: 256,
    word_count: 12,
    char_count: 120,
    language: 'en',
    outline: ['Summary'],
    tables: [
      {
        index: 0,
        name: 'Summary',
        row_count: 2,
        column_count: 2,
        columns: ['item', 'amount'],
        truncated: false,
      },
    ],
    table_columns: { Summary: ['item', 'amount'] },
    warnings: [],
    needs_ocr: false,
    duplicate: false,
    duplicate_of: null,
    local_only: true,
    key_terms: ['synthetic', 'report'],
    local_summary: 'Synthetic local summary of the uploaded report.',
    chunk_count: 2,
  },
  needs_ocr: false,
  error_code: null,
  error_message: null,
  chunk_count: 2,
  content_hash: 'hash-upload-1',
};

export const fakeUploadDocumentDetail: ProcessedDocumentDetail = {
  ...fakeUploadDocument,
  extracted_text:
    'Synthetic uploaded report text about budget planning and quarterly totals.',
  excerpt: 'Synthetic uploaded report text.',
  tables: [
    {
      name: 'Summary',
      columns: ['item', 'amount'],
      rows: [
        ['Books', '20'],
        ['Travel', '80'],
      ],
      row_count: 2,
      column_count: 2,
      truncated: false,
    },
  ],
  chunks: [
    {
      id: 'upload-1-chunk-1',
      seq: 1,
      locator_type: 'section',
      locator: 'Summary',
      locator_index: null,
      section: 'Summary',
      char_start: 0,
      char_end: 60,
      citation: '[report.md, Summary]',
    },
    {
      id: 'upload-1-chunk-2',
      seq: 2,
      locator_type: 'section',
      locator: 'Totals',
      locator_index: null,
      section: 'Totals',
      char_start: 61,
      char_end: 120,
      citation: '[report.md, Totals]',
    },
  ],
};

export const fakeUploadsResponse: UploadsResponse = {
  documents: [{ ...fakeUploadDocument }],
  total: 1,
  library: {
    used_bytes: 256,
    quota_bytes: 512 * 1024 * 1024,
    max_file_bytes: 25 * 1024 * 1024,
  },
};

export const fakeUploadOutlineResponse: UploadOutlineResponse = {
  document_id: 'upload-1',
  display_name: 'report.md',
  status: 'ready',
  outline: ['Summary'],
  locators: [
    {
      locator_type: 'section',
      locator: 'Summary',
      locator_index: null,
      section: 'Summary',
      citation: '[report.md, Summary]',
    },
  ],
  tables: [
    {
      index: 0,
      name: 'Summary',
      row_count: 2,
      column_count: 2,
      columns: ['item', 'amount'],
      truncated: false,
    },
  ],
  warnings: [],
  chunk_count: 2,
  metadata: { format: 'markdown', local_only: true },
};

export const fakeUploadChunkSearchResponse: UploadChunkSearchResponse = {
  query: 'budget',
  count: 1,
  total_matches: 1,
  results: [
    {
      chunk_id: 'upload-1-chunk-1',
      document_id: 'upload-1',
      display_name: 'report.md',
      extension: '.md',
      chunk_index: 1,
      locator_type: 'section',
      locator: 'Summary',
      locator_index: null,
      section: 'Summary',
      citation: '[report.md, Summary]',
      snippet: 'Synthetic uploaded report text about budget planning.',
      score: 1.2,
      char_start: 0,
      char_end: 60,
      matched_terms: ['budget'],
    },
  ],
  search: 'local_fts5',
};

export const fakeDocumentAnalysis: DocumentAnalysisResponse = {
  document_id: 'document-1',
  display_name: 'plan.md',
  table_index: 0,
  table_name: 'Budget',
  columns: ['category', 'amount'],
  row_count: 2,
  column_count: 2,
  table_truncated: false,
  operation: 'aggregate',
  function: 'sum',
  column: 'amount',
  group_by: null,
  filter: null,
  rows_considered: 2,
  groups: [
    { group: null, value: 100, row_count: 2, skipped_non_numeric: 0 },
  ],
};

export const fakeDocumentSummary: DocumentSummaryResponse = {
  document_id: 'document-1',
  display_name: 'plan.md',
  mode: 'local',
  summary: 'Synthetic local summary.',
  key_points: ['Synthetic key point.'],
  focus: null,
  external_processing: false,
  consent_confirmed: false,
  sent_chars: 0,
  document_chars: 48,
  truncated: false,
  attribution: null,
};

const fakeGoogleCalendarScopes = [
  'https://www.googleapis.com/auth/calendar.calendarlist.readonly',
  'https://www.googleapis.com/auth/calendar.events.readonly',
];
const fakeGoogleBaseScopes = [
  'openid',
  'https://www.googleapis.com/auth/userinfo.email',
];
const fakeGoogleRequiredScopes = [
  ...fakeGoogleBaseScopes,
  ...fakeGoogleCalendarScopes,
];

function makeFakeGoogleWriteFeatures(): GoogleWriteFeature[] {
  const definitions: Array<{
    id: GoogleWriteFeature['id'];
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
  return definitions.map((definition) => ({
    ...definition,
    scopes: [...definition.scopes],
    enabled: false,
    scope_descriptions: definition.scopes.map(
      (scope) => `Synthetic scope description for ${scope}`,
    ),
    missing_scopes: [...definition.scopes],
    requires_approval: true,
    available: false,
    ...(definition.id === 'drive_organize' ? { delete_enabled: false } : {}),
  }));
}

const fakeGoogleCalendarScopesDescriptions: Record<string, string> = {
  openid: 'Confirm your Google account identity.',
  'https://www.googleapis.com/auth/userinfo.email':
    'View your primary Google Account email address.',
  'https://www.googleapis.com/auth/calendar.calendarlist.readonly':
    'View your list of Google calendars.',
  'https://www.googleapis.com/auth/calendar.events.readonly':
    'View events on your Google calendars.',
};

function makeFakeGoogleServices(): GoogleServiceStatus[] {
  const ids: GoogleServiceId[] = [
    'gmail',
    'calendar',
    'classroom',
    'drive',
    'tasks',
  ];
  const limitations: Record<GoogleServiceId, string> = {
    gmail:
      'Restricted scope; Google may require OAuth verification and a security assessment for external production apps.',
    calendar:
      'Read access is limited to calendars and events. Creating or editing events requires the separate calendar_write feature and exact approval.',
    classroom:
      'Classroom availability depends on account type, role, institution or admin settings, granted scopes and API exposure. ATHENA is read-only.',
    drive:
      'Restricted scopes; Google may require verification and a security assessment for external production apps. Drive indexing is not implemented.',
    tasks:
      'Google Tasks are separate from ATHENA-native tasks. Nothing is synced automatically in either direction.',
  };
  const readScopes: Record<GoogleServiceId, string[]> = {
    gmail: ['https://www.googleapis.com/auth/gmail.readonly'],
    calendar: [...fakeGoogleCalendarScopes],
    classroom: [
      'https://www.googleapis.com/auth/classroom.courses.readonly',
    ],
    drive: ['https://www.googleapis.com/auth/drive.metadata.readonly'],
    tasks: ['https://www.googleapis.com/auth/tasks.readonly'],
  };
  const writeFeatures = makeFakeGoogleWriteFeatures();
  return ids.map((id) => {
    const readEnabled = id === 'calendar';
    const scopes = readScopes[id];
    return {
      id,
      name: id[0].toUpperCase() + id.slice(1),
      read_enabled: readEnabled,
      read_scopes: [...scopes],
      read_scope_descriptions: scopes.map(
        (scope) => fakeGoogleCalendarScopesDescriptions[scope] ?? `Synthetic scope description for ${scope}`,
      ),
      missing_read_scopes: readEnabled
        ? []
        : scopes.filter((scope) => !fakeGoogleRequiredScopes.includes(scope)),
      scopes_granted: readEnabled,
      write_features: writeFeatures
        .filter((feature) => feature.service === id)
        .map((feature) => ({
          id: feature.id,
          enabled: feature.enabled,
          scopes: [...feature.scopes],
          scope_descriptions: [...feature.scope_descriptions],
          missing_scopes: [...feature.missing_scopes],
          requires_approval: feature.requires_approval,
        })),
      limitation: limitations[id],
      consent_granted: readEnabled,
      consent_required: true,
      read_available: readEnabled,
      state: readEnabled ? 'ready' : 'disabled',
    };
  });
}

export const fakeGoogleStatus: GoogleStatusResponse = {
  enabled: true,
  configured: true,
  connected: true,
  account: {
    email: 'synthetic.student@example.test',
    sub: 'synthetic-google-sub-123',
  },
  expires_at: '2026-12-17T11:00:00.000Z',
  token_expired: false,
  token_store_error: false,
  needs_reauth: false,
  updated_at: NOW_ISO,
  can_connect: true,
  can_disconnect: true,
  redirect_uri: 'https://athena.example.test/google/oauth/callback',
  redirect_path: '/google/oauth/callback',
  read_services: ['calendar'],
  write_features: makeFakeGoogleWriteFeatures(),
  required_scopes: [...fakeGoogleRequiredScopes],
  granted_scopes: [...fakeGoogleRequiredScopes],
  missing_scopes: [],
  scope_descriptions: { ...fakeGoogleCalendarScopesDescriptions },
  consent_required: true,
  services: makeFakeGoogleServices(),
  limitations: {
    gmail:
      'Restricted scope; Google may require OAuth verification and a security assessment for external production apps.',
    calendar:
      'Read access is limited to calendars and events. Creating or editing events requires the separate calendar_write feature and exact approval.',
    classroom:
      'Classroom availability depends on account type, role, institution or admin settings, granted scopes and API exposure. ATHENA is read-only.',
    drive:
      'Restricted scopes; Google may require verification and a security assessment for external production apps. Drive indexing is not implemented.',
    tasks:
      'Google Tasks are separate from ATHENA-native tasks. Nothing is synced automatically in either direction.',
  },
  drive_delete_enabled: false,
  notice: null,
};

export function cloneGoogleStatus(
  status: GoogleStatusResponse = fakeGoogleStatus,
): GoogleStatusResponse {
  return {
    ...status,
    account: status.account ? { ...status.account } : null,
    read_services: [...status.read_services],
    write_features: status.write_features.map((feature) => ({
      ...feature,
      scopes: [...feature.scopes],
      scope_descriptions: [...feature.scope_descriptions],
      missing_scopes: [...feature.missing_scopes],
    })),
    required_scopes: [...status.required_scopes],
    granted_scopes: [...status.granted_scopes],
    missing_scopes: [...status.missing_scopes],
    scope_descriptions: { ...status.scope_descriptions },
    services: status.services.map((service) => ({
      ...service,
      read_scopes: [...service.read_scopes],
      read_scope_descriptions: [...service.read_scope_descriptions],
      missing_read_scopes: [...service.missing_read_scopes],
      write_features: service.write_features.map((feature) => ({
        ...feature,
        scopes: [...feature.scopes],
        scope_descriptions: [...feature.scope_descriptions],
        missing_scopes: [...feature.missing_scopes],
      })),
    })),
    limitations: { ...status.limitations },
  };
}

export const fakeGoogleAuditAction: GoogleAuditAction = {
  id: 2,
  action: 'calendar_check',
  service: 'calendar',
  status: 'success',
  error_code: null,
  metadata: { synthetic: true },
  created_at: NOW_ISO,
};

export const fakeSystemStatus: SystemStatusResponse = {
  generated_at: NOW_ISO,
  stale_after_seconds: 30,
  platform: {
    system: 'linux',
    machine: 'x86_64',
    is_raspberry_pi: false,
    model: null,
  },
  cpu: {
    available: true,
    usage_percent: 18.5,
    cores: 4,
    load_average: [0.4, 0.3, 0.2],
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
    source: 'thermal_zone0',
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
    version: '0.1.0',
    started_at: NOW_ISO,
    uptime_seconds: 3600,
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
    active_enter_timestamp: NOW_ISO,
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
      created_at: '2026-12-17T03:30:00.000Z',
      size_bytes: 2 * 1024 * 1024,
      age_seconds: 23400,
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

export function cloneSystemStatus(
  status: SystemStatusResponse = fakeSystemStatus,
): SystemStatusResponse {
  return {
    ...status,
    platform: { ...status.platform },
    cpu: {
      ...status.cpu,
      load_average: status.cpu.load_average ? [...status.cpu.load_average] : null,
    },
    memory: { ...status.memory },
    disks: status.disks.map((disk) => ({ ...disk })),
    temperature: { ...status.temperature },
    throttling: {
      ...status.throttling,
      flags: [...status.throttling.flags],
    },
    network: {
      ...status.network,
      interfaces: status.network.interfaces.map((item) => ({ ...item })),
    },
    backend: { ...status.backend, reasons: [...status.backend.reasons] },
    service: { ...status.service },
    database: { ...status.database },
    backups: {
      ...status.backups,
      latest: status.backups.latest ? { ...status.backups.latest } : null,
    },
    wake_word: { ...status.wake_word },
    restart: { ...status.restart },
  };
}

export class FakeAthenaApi implements AthenaApi {
  readonly mode: DashboardMode;

  getHealth = vi.fn(
    async (_options?: RequestOptions): Promise<HealthResponse> => ({
      status: 'ok',
      service: 'ATHENA',
      version: '0.1.0',
    }),
  );

  getReadiness = vi.fn(
    async (_options?: RequestOptions): Promise<ReadyResponse> => makeReadiness(),
  );

  getSession = vi.fn(
    async (_options?: RequestOptions): Promise<SessionResponse> => ({
      authenticated: true,
      expires_at: EXPIRES_ISO,
    }),
  );

  login = vi.fn(
    async (_password: string, _options?: RequestOptions): Promise<SessionResponse> => ({
      authenticated: true,
      expires_at: EXPIRES_ISO,
    }),
  );

  logout = vi.fn(
    async (_options?: RequestOptions): Promise<LogoutResponse> => ({
      authenticated: false,
    }),
  );

  listConversations = vi.fn(
    async (_options?: RequestOptions): Promise<Conversation[]> => [],
  );

  createConversation = vi.fn(
    async (_title?: string, _options?: RequestOptions): Promise<Conversation> => ({
      ...fakeConversation,
    }),
  );

  getMessages = vi.fn(
    async (
      _conversationId: string,
      _options?: RequestOptions,
    ): Promise<{ conversation: Conversation; messages: Message[] }> => ({
      conversation: { ...fakeConversation },
      messages: [],
    }),
  );

  setConversationOverride = vi.fn(
    async (
      conversationId: string,
      modelKey: string | null,
      _options?: RequestOptions,
    ): Promise<Conversation> => ({
      ...fakeConversation,
      id: conversationId,
      override_model_key: modelKey,
    }),
  );

  streamMessage = vi.fn(
    async (
      _conversationId: string,
      _content: string,
      _options: StreamMessageOptions,
    ): Promise<void> => undefined,
  );

  streamVoiceTurn = vi.fn(
    async (_options: StreamVoiceTurnOptions): Promise<void> => undefined,
  );

  cancelVoiceSession = vi.fn(
    async (
      sessionId: string,
      _options?: RequestOptions,
    ): Promise<VoiceCancelResponse> => ({
      session_id: sessionId,
      cancelled: true,
    }),
  );

  getIntelligence = vi.fn(
    async (_options?: RequestOptions): Promise<IntelligenceResponse> =>
      makeIntelligence(),
  );

  setRoutingMode = vi.fn(
    async (
      mode: RoutingMode,
      manualModelKey: string | null,
      _options?: RequestOptions,
    ): Promise<RoutingModeState> => ({
      mode,
      manual_model_key: mode === 'manual' ? manualModelKey : null,
      updated_at: NOW_ISO,
    }),
  );

  setTaskRoute = vi.fn(
    async (
      taskCategory: string,
      modelKeys: string[],
      _options?: RequestOptions,
    ): Promise<TaskRouteInfo> => {
      const fallback = makeTaskRoutes(['test-smart', 'test-lite'])[taskCategory];
      return {
        task_category: taskCategory,
        model_keys: modelKeys.length > 0 ? [...modelKeys] : fallback.model_keys,
        custom_model_keys: modelKeys.length > 0 ? [...modelKeys] : null,
        available_model_keys:
          modelKeys.length > 0 ? [...modelKeys] : fallback.available_model_keys,
      };
    },
  );

  testModel = vi.fn(
    async (modelKey: string, _options?: RequestOptions): Promise<ModelTestResult> => ({
      model_key: modelKey,
      ok: true,
      code: null,
      message: 'Model test succeeded.',
      latency_ms: 25,
      sample: 'OK',
      quota: 'unknown',
      health: makeModelHealth(modelKey, {
        status: 'healthy',
        last_result: 'success',
        last_latency_ms: 25,
        last_success_at: NOW_ISO,
      }),
    }),
  );

  getCustomProvider = vi.fn(
    async (_options?: RequestOptions): Promise<CustomProviderInfo> => ({
      ...EMPTY_CUSTOM_PROVIDER_INFO,
    }),
  );

  saveCustomProvider = vi.fn(
    async (
      _input: CustomProviderInput,
      _options?: RequestOptions,
    ): Promise<CustomProviderInfo> => ({
      ...CONFIGURED_CUSTOM_PROVIDER_INFO,
    }),
  );

  removeCustomProvider = vi.fn(
    async (_options?: RequestOptions): Promise<CustomProviderInfo> => ({
      ...EMPTY_CUSTOM_PROVIDER_INFO,
    }),
  );

  fetchCustomProviderModels = vi.fn(
    async (
      _input: { base_url: string; api_key?: string; connection_id?: string },
      _options?: RequestOptions,
    ): Promise<CustomProviderFetchModelsResponse> => ({
      models: ['synthetic-custom-model', 'synthetic-custom-model-fast'],
    }),
  );

  createCustomProviderConnection = vi.fn(
    async (
      _input: CustomProviderConnectionCreateInput,
      _options?: RequestOptions,
    ): Promise<CustomProviderInfo> => ({
      ...CONFIGURED_CUSTOM_PROVIDER_INFO,
    }),
  );

  updateCustomProviderConnection = vi.fn(
    async (
      _connectionId: string,
      _input: CustomProviderConnectionUpdateInput,
      _options?: RequestOptions,
    ): Promise<CustomProviderInfo> => ({
      ...CONFIGURED_CUSTOM_PROVIDER_INFO,
    }),
  );

  removeCustomProviderConnection = vi.fn(
    async (
      _connectionId: string,
      _options?: RequestOptions,
    ): Promise<CustomProviderInfo> => ({
      ...EMPTY_CUSTOM_PROVIDER_INFO,
    }),
  );

  addCustomProviderModels = vi.fn(
    async (
      _connectionId: string,
      _input: CustomProviderModelsAddInput,
      _options?: RequestOptions,
    ): Promise<CustomProviderInfo> => ({
      ...CONFIGURED_CUSTOM_PROVIDER_INFO,
    }),
  );

  updateCustomProviderModel = vi.fn(
    async (
      _modelKey: string,
      _input: CustomProviderModelUpdateInput,
      _options?: RequestOptions,
    ): Promise<CustomProviderInfo> => ({
      ...CONFIGURED_CUSTOM_PROVIDER_INFO,
    }),
  );

  removeCustomProviderModel = vi.fn(
    async (
      _modelKey: string,
      _options?: RequestOptions,
    ): Promise<CustomProviderInfo> => ({
      ...EMPTY_CUSTOM_PROVIDER_INFO,
    }),
  );

  listMemories = vi.fn(
    async (_options?: MemoryListOptions): Promise<MemoryListResponse> => ({
      memories: [{ ...fakeMemory }],
      total: 1,
      limit: 50,
      offset: 0,
    }),
  );

  getMemory = vi.fn(
    async (
      memoryId: string,
      _options?: RequestOptions,
    ): Promise<MemoryDetailResponse> => ({
      memory: { ...fakeMemory, id: memoryId },
      history: [{ ...fakeMemoryHistory, memory_id: memoryId }],
    }),
  );

  createMemory = vi.fn(
    async (
      input: MemoryCreateInput,
      _options?: RequestOptions,
    ): Promise<Memory> => ({
      ...fakeMemory,
      id: 'memory-created',
      category: input.category,
      content: input.content,
      subject: input.subject ?? null,
      confidence: input.confidence ?? 1,
      source: input.source ?? 'user_explicit',
    }),
  );

  updateMemory = vi.fn(
    async (
      memoryId: string,
      input: MemoryUpdateInput,
      _options?: RequestOptions,
    ): Promise<Memory> => ({
      ...fakeMemory,
      id: memoryId,
      category: input.category ?? fakeMemory.category,
      content: input.content ?? fakeMemory.content,
      subject:
        input.subject === undefined ? fakeMemory.subject : input.subject,
      confidence: input.confidence ?? fakeMemory.confidence,
    }),
  );

  deleteMemory = vi.fn(
    async (
      memoryId: string,
      _options?: RequestOptions,
    ): Promise<{ deleted: true; id: string }> => ({
      deleted: true,
      id: memoryId,
    }),
  );

  exportMemories = vi.fn(
    async (_options?: RequestOptions): Promise<MemoryExport> => ({
      version: 1,
      exported_at: NOW_ISO,
      memories: [{ ...fakeMemory }],
      history: [{ ...fakeMemoryHistory }],
    }),
  );


  listTasks = vi.fn(
    async (_options?: TaskListOptions): Promise<TaskListResponse> => ({
      tasks: [{ ...fakeTask }],
      total: 1,
    }),
  );

  createTask = vi.fn(
    async (input: TaskCreateInput, _options?: RequestOptions): Promise<TaskItem> => ({
      ...fakeTask,
      id: 'task-created',
      title: input.title,
      description: input.description ?? '',
      priority: input.priority ?? 'medium',
      due_at: input.due_at ?? null,
    }),
  );

  updateTask = vi.fn(
    async (
      taskId: string,
      input: TaskUpdateInput,
      _options?: RequestOptions,
    ): Promise<TaskItem> => ({
      ...fakeTask,
      id: taskId,
      ...(input.title !== undefined ? { title: input.title } : {}),
      ...(input.description !== undefined
        ? { description: input.description }
        : {}),
      ...(input.priority !== undefined ? { priority: input.priority } : {}),
      ...(input.due_at !== undefined ? { due_at: input.due_at } : {}),
      ...(input.status !== undefined ? { status: input.status } : {}),
    }),
  );

  completeTask = vi.fn(
    async (taskId: string, _options?: RequestOptions): Promise<TaskItem> => ({
      ...fakeTask,
      id: taskId,
      status: 'done',
      completed_at: NOW_ISO,
    }),
  );

  archiveTask = vi.fn(
    async (taskId: string, _options?: RequestOptions): Promise<TaskItem> => ({
      ...fakeTask,
      id: taskId,
      status: 'archived',
      archived_at: NOW_ISO,
    }),
  );

  listReminders = vi.fn(
    async (_options?: ReminderListOptions): Promise<ReminderListResponse> => ({
      reminders: [{ ...fakeReminder }],
      total: 1,
    }),
  );

  createReminder = vi.fn(
    async (
      input: ReminderCreateInput,
      _options?: RequestOptions,
    ): Promise<Reminder> => ({
      ...fakeReminder,
      id: 'reminder-created',
      title: input.title,
      note: input.note ?? '',
      remind_at: input.remind_at,
      timezone: input.timezone ?? fakeReminder.timezone,
      recurrence: input.recurrence ?? 'none',
      task_id: input.task_id ?? null,
    }),
  );

  cancelReminder = vi.fn(
    async (reminderId: string, _options?: RequestOptions): Promise<Reminder> => ({
      ...fakeReminder,
      id: reminderId,
      status: 'cancelled',
    }),
  );

  getDailyBriefing = vi.fn(
    async (_options?: BriefingOptions): Promise<Briefing> => ({
      ...fakeBriefing,
    }),
  );

  getWeeklyBriefing = vi.fn(
    async (_options?: BriefingOptions): Promise<Briefing> => ({
      ...fakeBriefing,
      briefing_type: 'weekly',
      summary: 'Synthetic weekly briefing summary.',
    }),
  );

  getResearchStatus = vi.fn(
    async (_options?: RequestOptions): Promise<ResearchStatusResponse> => ({
      ...fakeResearchStatus,
      counts: { ...fakeResearchStatus.counts },
      search_usage: fakeSearchUsage,
    }),
  );

  getSearchUsage = vi.fn(
    async (_options?: RequestOptions): Promise<SearchUsageResponse> => ({
      ...fakeSearchUsage,
      order: [...fakeSearchUsage.order],
      providers: fakeSearchUsage.providers.map((provider) => ({
        ...provider,
        circuit: { ...provider.circuit },
        capabilities: provider.capabilities
          ? { ...provider.capabilities }
          : undefined,
      })),
      cache: { ...fakeSearchUsage.cache },
      last_error: fakeSearchUsage.last_error
        ? { ...fakeSearchUsage.last_error }
        : null,
      chat_tools: fakeSearchUsage.chat_tools
        ? { ...fakeSearchUsage.chat_tools }
        : undefined,
    }),
  );

  researchAsk = vi.fn(
    async (
      input: ResearchAskInput,
      options: ResearchAskOptions,
    ): Promise<void> => {
      const mode = input.mode ?? 'standard';
      options.onEvent({
        type: 'progress',
        progress:
          mode === 'quick'
            ? {
                stage: 'searching',
                message: 'Searching with tavily...',
                provider: 'tavily',
              }
            : { stage: 'planning', message: 'Planning research queries...' },
      });
      options.onEvent({
        type: 'progress',
        progress: {
          stage: 'writing',
          message: 'Writing a cited answer...',
          source_count: 1,
        },
      });
      options.onEvent({
        type: 'final',
        response: {
          run_id: 'run-1',
          question: input.question,
          mode,
          answer: 'Synthetic research answer [S1].',
          sources: [{ ...fakeFetchedResearchSource }],
          citations: [
            {
              marker: '[S1]',
              source_id: fakeFetchedResearchSource.id,
              url: fakeFetchedResearchSource.url,
              title: fakeFetchedResearchSource.title,
              domain: fakeFetchedResearchSource.domain,
              provider: 'tavily',
            },
          ],
          invalid_citations: [],
          warnings: [],
          attribution: {
            model_key: 'test-lite',
            provider_id: 'test-provider',
            model_id: 'synthetic/lite',
            route_mode: 'auto',
            task_category: 'research_analysis',
            fallback_used: false,
          },
          usage: fakeSearchUsage,
          plan: { queries: [input.question], recency: false },
          grounding: {
            only_fetched_sources_used: true,
            untrusted_source_content: true,
            mode,
            searches_used: 1,
            pages_attempted: 1,
            gap_rounds_used: 0,
            elapsed_seconds: 0,
          },
        },
      });
    },
  );

  researchSearch = vi.fn(
    async (
      input: ResearchSearchInput,
      _options?: RequestOptions,
    ): Promise<ResearchSearchResponse> => ({
      query: input.query,
      provider: 'tavily',
      privacy_note: 'Synthetic provider privacy note.',
      result_count: 1,
      results: [{ ...fakeResearchSource }],
      notice: 'Synthetic search notice.',
    }),
  );

  researchRead = vi.fn(
    async (url: string, _options?: RequestOptions): Promise<ResearchReadResponse> => ({
      read: true,
      source: { ...fakeFetchedResearchSource, url },
      final_url: url,
      truncated: false,
    }),
  );

  listResearchSources = vi.fn(
    async (
      _options?: ResearchSourcesOptions,
    ): Promise<ResearchSourcesResponse> => ({
      sources: [{ ...fakeResearchSource }, { ...fakeFetchedResearchSource }],
      total: 2,
    }),
  );

  getResearchSource = vi.fn(
    async (
      sourceId: string,
      _options?: RequestOptions,
    ): Promise<ResearchSourceResponse> => ({
      source: {
        ...fakeFetchedResearchSource,
        id: sourceId,
      },
    }),
  );

  synthesizeResearch = vi.fn(
    async (
      input: ResearchSynthesizeInput,
      _options?: RequestOptions,
    ): Promise<ResearchSynthesisResponse> => ({
      question: input.question ?? 'Synthetic synthesis question.',
      answer: 'Synthetic synthesis answer [S1].',
      sources: [{ ...fakeFetchedResearchSource }],
      citations: [
        {
          marker: '[S1]',
          source_id: fakeFetchedResearchSource.id,
          url: fakeFetchedResearchSource.url,
          title: fakeFetchedResearchSource.title,
        },
      ],
      invalid_citations: [],
      warnings: ['Synthetic synthesis warning.'],
      attribution: {
        model_key: 'test-lite',
        provider_id: 'test-provider',
        model_id: 'synthetic/lite',
        route_mode: 'auto',
        task_category: 'research_analysis',
        fallback_used: false,
      },
      grounding: {
        only_fetched_sources_used: true,
        untrusted_source_content: true,
      },
    }),
  );

  listResearchRuns = vi.fn(
    async (
      _options?: ResearchRunsOptions,
    ): Promise<ResearchRunsResponse> => ({
      runs: [{ ...fakeResearchRunSummary }],
      total: 1,
    }),
  );

  getResearchRun = vi.fn(
    async (
      runId: string,
      _options?: RequestOptions,
    ): Promise<ResearchRunResponse> => ({
      run: {
        ...fakeResearchRunDetail,
        id: runId,
        sources: fakeResearchRunDetail.sources.map((source) => ({ ...source })),
        citations: fakeResearchRunDetail.citations.map((citation) => ({
          ...citation,
        })),
      },
    }),
  );

  listFileRoots = vi.fn(
    async (_options?: RequestOptions): Promise<FileRootsResponse> => ({
      ...fakeFileRoots,
      roots: fakeFileRoots.roots.map((root) => ({ ...root })),
      supported_formats: fakeFileRoots.supported_formats.map((item) => ({
        ...item,
      })),
    }),
  );

  listFiles = vi.fn(
    async (_options: FileListOptions): Promise<FileListResponse> => ({
      ...fakeFileDirectory,
      entries: fakeFileDirectory.entries.map((entry) => ({ ...entry })),
    }),
  );

  processFile = vi.fn(
    async (
      input: FileProcessInput,
      _options?: RequestOptions,
    ): Promise<ProcessFileResponse> => ({
      document: {
        ...fakeProcessedDocument,
        id: 'document-processed',
        relative_path: input.relative_path,
        display_name:
          input.relative_path.split('/').at(-1) ?? input.relative_path,
      },
    }),
  );

  listDocuments = vi.fn(
    async (_options?: DocumentsListOptions): Promise<DocumentsResponse> => ({
      documents: [{ ...fakeProcessedDocument }],
      total: 1,
    }),
  );

  getDocument = vi.fn(
    async (
      documentId: string,
      _options?: RequestOptions,
    ): Promise<DocumentDetailResponse> => ({
      document: { ...fakeProcessedDocumentDetail, id: documentId },
    }),
  );

  searchDocuments = vi.fn(
    async (
      input: DocumentSearchInput,
      _options?: RequestOptions,
    ): Promise<DocumentSearchResponse> => ({
      ...fakeDocumentSearchResponse,
      query: input.query,
      results: fakeDocumentSearchResponse.results.map((result) => ({
        ...result,
      })),
    }),
  );

  analyzeDocument = vi.fn(
    async (
      input: DocumentAnalyzeInput,
      _options?: RequestOptions,
    ): Promise<DocumentAnalysisResponse> => {
      const operation = input.operation ?? 'describe';
      const base = {
        document_id: input.document_id,
        display_name: fakeProcessedDocument.display_name,
        table_index: input.table_index ?? 0,
        table_name: 'Budget',
        columns: ['category', 'amount'],
        row_count: 2,
        column_count: 2,
        table_truncated: false,
      };
      if (operation === 'preview') {
        return {
          ...base,
          operation: 'preview',
          rows: [
            ['Books', '20'],
            ['Travel', '80'],
          ],
          returned_rows: 2,
        };
      }
      if (operation === 'describe') {
        return {
          ...base,
          operation: 'describe',
          descriptions: [
            {
              name: 'category',
              inferred_type: 'text',
              non_empty: 2,
              empty: 0,
              unique_count: 2,
              top_values: [
                { value: 'Books', count: 1 },
                { value: 'Travel', count: 1 },
              ],
              min: null,
              max: null,
              mean: null,
            },
          ],
        };
      }
      const fn: AggregateFunction = input.function ?? 'count';
      return {
        ...base,
        operation: 'aggregate',
        function: fn,
        column: input.column ?? null,
        group_by: input.group_by ?? null,
        filter: null,
        rows_considered: 2,
        groups: [
          { group: null, value: 100, row_count: 2, skipped_non_numeric: 0 },
        ],
      };
    },
  );

  summarizeDocument = vi.fn(
    async (
      input: DocumentSummarizeInput,
      _options?: RequestOptions,
    ): Promise<DocumentSummaryResponse> => {
      if (input.mode === 'external' && input.confirm_external !== true) {
        throw new Error('consent required');
      }
      if (input.mode === 'external') {
        return {
          ...fakeDocumentSummary,
          mode: 'external',
          summary: 'Synthetic external summary.',
          external_processing: true,
          consent_confirmed: true,
          sent_chars: 40,
          attribution: {
            model_key: 'test-lite',
            provider_id: 'test-provider',
            model_id: 'synthetic/lite',
            route_mode: 'auto',
            task_category: 'summarization',
            fallback_used: false,
          },
        };
      }
      return {
        ...fakeDocumentSummary,
        focus: input.focus ?? null,
      };
    },
  );

  deleteDocument = vi.fn(
    async (
      documentId: string,
      confirm: boolean,
      _options?: RequestOptions,
    ): Promise<DocumentDeleteResponse> => {
      if (confirm !== true) {
        throw new Error('confirmation required');
      }
      return {
        deleted: true,
        document_id: documentId,
        original_file_modified: false,
      };
    },
  );

  uploadDocument = vi.fn(
    async (
      file: File,
      _options?: RequestOptions,
    ): Promise<UploadDetailResponse & { deduplicated: boolean }> => ({
      document: {
        ...fakeUploadDocumentDetail,
        display_name: file.name || fakeUploadDocumentDetail.display_name,
      },
      deduplicated: false,
    }),
  );

  listUploads = vi.fn(
    async (_options?: UploadsListOptions): Promise<UploadsResponse> => ({
      ...fakeUploadsResponse,
      documents: fakeUploadsResponse.documents.map((document) => ({
        ...document,
      })),
      library: { ...fakeUploadsResponse.library },
    }),
  );

  getUpload = vi.fn(
    async (
      documentId: string,
      _options?: RequestOptions,
    ): Promise<UploadDetailResponse> => ({
      document: { ...fakeUploadDocumentDetail, id: documentId },
    }),
  );

  getUploadOutline = vi.fn(
    async (
      documentId: string,
      _options?: RequestOptions,
    ): Promise<UploadOutlineResponse> => ({
      ...fakeUploadOutlineResponse,
      document_id: documentId,
    }),
  );

  searchUploads = vi.fn(
    async (
      input: UploadChunkSearchInput,
      _options?: RequestOptions,
    ): Promise<UploadChunkSearchResponse> => ({
      ...fakeUploadChunkSearchResponse,
      query: input.query,
      results: fakeUploadChunkSearchResponse.results.map((result) => ({
        ...result,
      })),
    }),
  );

  getGoogleStatus = vi.fn(
    async (_options?: RequestOptions): Promise<GoogleStatusResponse> =>
      cloneGoogleStatus(),
  );

  startGoogleOAuth = vi.fn(
    async (_options?: RequestOptions): Promise<GoogleOAuthStartResponse> => ({
      authorization_url:
        'https://google.example.invalid/o/oauth2/v2/auth?state=synthetic-state',
      scopes: [...fakeGoogleRequiredScopes],
      expires_in: 600,
    }),
  );

  disconnectGoogle = vi.fn(
    async (_options?: RequestOptions): Promise<GoogleDisconnectResponse> => ({
      connected: false,
      local_tokens_deleted: true,
      revoked: true,
      revoke_status: 'revoked',
      message: 'Disconnected. Google confirmed the grant was revoked.',
    }),
  );

  updateGoogleConsent = vi.fn(
    async (
      service: GoogleServiceId,
      granted: boolean,
      _options?: RequestOptions,
    ): Promise<GoogleConsentResponse> => ({
      service,
      consent_granted: granted,
      consent_required: true,
    }),
  );

  getGoogleAudit = vi.fn(
    async (options: GoogleAuditOptions = {}): Promise<GoogleAuditResponse> => {
      const actions = [{ ...fakeGoogleAuditAction, metadata: { synthetic: true } }].filter(
        (action) => !options.service || action.service === options.service,
      );
      const offset = options.offset ?? 0;
      const limit = options.limit ?? 50;
      return {
        actions: actions.slice(offset, offset + limit),
        total: actions.length,
        limit,
        offset,
      };
    },
  );

  checkGoogleService = vi.fn(
    async (
      service: GoogleServiceId,
      _options?: RequestOptions,
    ): Promise<GoogleCheckResult> => ({
      service,
      ok: service === 'calendar',
      status: service === 'calendar' ? 'available' : 'unavailable',
      message:
        service === 'calendar'
          ? 'Google responded successfully for this service.'
          : 'Synthetic demo check: this service is not enabled and available.',
      checked_at: NOW_ISO,
      ...(service === 'calendar'
        ? {}
        : { error_code: 'google_service_disabled' }),
    }),
  );

  getSystemStatus = vi.fn(
    async (_options?: RequestOptions): Promise<SystemStatusResponse> =>
      cloneSystemStatus(),
  );

  getToolPolicy = vi.fn(
    async (_options?: RequestOptions): Promise<ToolPolicy> => ({
      ...fakeToolPolicy,
      auto_approve: [...fakeToolPolicy.auto_approve],
      read_webpage_auto_approve_scope: [
        ...fakeToolPolicy.read_webpage_auto_approve_scope,
      ],
      limits: { ...fakeToolPolicy.limits },
      trusted_tools: [...(fakeToolPolicy.trusted_tools ?? [])],
      trust_offers: (fakeToolPolicy.trust_offers ?? []).map((offer) => ({
        ...offer,
      })),
      trust_threshold: fakeToolPolicy.trust_threshold,
    }),
  );

  listToolApprovals = vi.fn(
    async (_options?: RequestOptions): Promise<ToolApprovalListResponse> => ({
      approvals: [],
      total: 0,
    }),
  );

  getToolApproval = vi.fn(
    async (
      approvalId: string,
      _options?: RequestOptions,
    ): Promise<ToolApproval> => ({
      ...fakeToolApproval,
      id: approvalId,
    }),
  );

  approveToolApproval = vi.fn(
    async (
      approvalId: string,
      _options?: RequestOptions,
    ): Promise<ToolApprovalActionResponse> => ({
      approval: {
        ...fakeToolApproval,
        id: approvalId,
        status: 'approved',
        decided_at: NOW_ISO,
      },
    }),
  );

  rejectToolApproval = vi.fn(
    async (
      approvalId: string,
      _options?: RequestOptions,
    ): Promise<ToolApprovalActionResponse> => ({
      approval: {
        ...fakeToolApproval,
        id: approvalId,
        status: 'rejected',
        decided_at: NOW_ISO,
      },
    }),
  );

  executeToolApproval = vi.fn(
    async (
      approvalId: string,
      _options?: RequestOptions,
    ): Promise<ToolApprovalActionResponse> => ({
      approval: {
        ...fakeToolApproval,
        id: approvalId,
        status: 'executed',
        decided_at: NOW_ISO,
        executed_at: NOW_ISO,
      },
      result: { synthetic: true },
    }),
  );

  constructor(mode: DashboardMode = 'live') {
    this.mode = mode;
  }
}
