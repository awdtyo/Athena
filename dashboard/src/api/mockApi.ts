import type {
  AthenaApi,
  Conversation,
  HealthResponse,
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
  ModelHealth,
  ModelInfo,
  ModelTestResult,
  ProviderInfo,
  ReadyResponse,
  RequestOptions,
  RoutingMode,
  RoutingModeState,
  SessionResponse,
  StreamMessageOptions,
  StreamVoiceTurnOptions,
  TaskRouteInfo,
  VoiceCancelResponse,
  VoiceStreamEvent,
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
}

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
  private routingMode: RoutingMode = 'auto';
  private manualModelKey: string | null = null;
  private routingUpdatedAt: string | null = null;
  private sequence = 0;
  private memorySequence = 0;
  private historySequence = 0;
  private voiceSequence = 0;
  private readonly cancelledVoiceSessions = new Set<string>();

  constructor(options: MockAthenaApiOptions = {}) {
    this.latencyMs = options.latencyMs ?? 140;
    this.chunkDelayMs = options.chunkDelayMs ?? 24;
    this.now = options.now ?? (() => new Date());
    for (const key of ['demo-balanced', 'demo-fast', 'demo-optional']) {
      this.modelHealth.set(key, unknownHealth(key));
    }
    this.seedDemoData();
  }

  private demoProviders(): ProviderInfo[] {
    return [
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
    return [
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
        .filter((model) => model.tasks.includes(taskCategory))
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
    };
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

  async listConversations(options: RequestOptions = {}): Promise<Conversation[]> {
    await abortableDelay(this.latencyMs, options.signal);
    return sortConversations([...this.conversations.values()]).map(cloneConversation);
  }

  async createConversation(
    title?: string,
    options: RequestOptions = {},
  ): Promise<Conversation> {
    await abortableDelay(this.latencyMs, options.signal);
    this.sequence += 1;
    const timestamp = this.now().toISOString();
    const conversation: Conversation = {
      id: `demo-conversation-${this.sequence}`,
      title: (title ?? '').trim().slice(0, 200) || 'New conversation',
      override_model_key: null,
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
    this.memories.delete(memoryId);
    this.memoryHistory.delete(memoryId);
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

}
