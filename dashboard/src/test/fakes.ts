import { vi } from 'vitest';
import type {
  AthenaApi,
  Conversation,
  DashboardMode,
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
  SessionResponse,
  StreamMessageOptions,
  StreamVoiceTurnOptions,
  TaskRouteInfo,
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

  constructor(mode: DashboardMode = 'live') {
    this.mode = mode;
  }
}
