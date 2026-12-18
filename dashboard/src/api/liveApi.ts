import type {
  AthenaApi,
  ChatStreamEvent,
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
  MemoryStatus,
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
  VoiceReadinessCheck,
  VoiceStreamEvent,
} from './types';
import { ApiError, createAbortError, isAbortError, toApiError } from './errors';
import {
  isMessage,
  parseChatStreamEvent,
  parseVoiceStreamEvent,
} from './streamEvents';
import { SseParser } from '../lib/sse';

interface FetchOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  rawBody?: BodyInit;
  contentType?: string;
  signal?: AbortSignal;
  accept?: string;
}

const MEMORY_CATEGORIES: readonly MemoryCategory[] = [
  'user_fact',
  'user_preference',
  'project_goal',
  'episodic_summary',
  'active_context',
  'procedural_preference',
];
const MEMORY_SOURCES: readonly MemorySource[] = [
  'user_explicit',
  'chat_explicit',
  'conversation_summary',
  'memory_correction',
];
const MEMORY_STATUSES: readonly MemoryStatus[] = ['active', 'superseded'];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isString(value: unknown): value is string {
  return typeof value === 'string';
}

function isNullableString(value: unknown): value is string | null {
  return value === null || isString(value);
}

function isConversation(value: unknown): value is Conversation {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.title) &&
    isString(value.created_at) &&
    isString(value.updated_at) &&
    (value.override_model_key === undefined ||
      isNullableString(value.override_model_key))
  );
}

function isModelHealth(value: unknown): value is ModelHealth {
  return (
    isRecord(value) &&
    isString(value.model_key) &&
    isString(value.status) &&
    isString(value.quota) &&
    (value.last_result === null ||
      value.last_result === 'success' ||
      value.last_result === 'error') &&
    (value.last_latency_ms === null ||
      (typeof value.last_latency_ms === 'number' &&
        Number.isFinite(value.last_latency_ms))) &&
    isNullableString(value.last_success_at) &&
    isNullableString(value.last_failure_at) &&
    isNullableString(value.last_error_code) &&
    typeof value.consecutive_failures === 'number' &&
    isNullableString(value.cooldown_until)
  );
}

function isProviderInfo(value: unknown): value is ProviderInfo {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.label) &&
    isString(value.adapter) &&
    isString(value.base_url) &&
    typeof value.enabled === 'boolean' &&
    typeof value.configured === 'boolean' &&
    isString(value.data_policy) &&
    Array.isArray(value.warnings) &&
    value.warnings.every(isString)
  );
}

function isModelInfo(value: unknown): value is ModelInfo {
  return (
    isRecord(value) &&
    isString(value.key) &&
    isString(value.provider) &&
    isString(value.model_id) &&
    isString(value.label) &&
    isString(value.description) &&
    typeof value.enabled === 'boolean' &&
    isString(value.billing) &&
    typeof value.priority === 'number' &&
    typeof value.timeout_seconds === 'number' &&
    Array.isArray(value.capabilities) &&
    value.capabilities.every(isString) &&
    Array.isArray(value.tasks) &&
    value.tasks.every(isString) &&
    Array.isArray(value.warnings) &&
    value.warnings.every(isString) &&
    typeof value.configured === 'boolean' &&
    typeof value.available === 'boolean' &&
    isNullableString(value.availability_reason) &&
    isModelHealth(value.health)
  );
}

function isRoutingModeState(value: unknown): value is RoutingModeState {
  return (
    isRecord(value) &&
    (value.mode === 'auto' || value.mode === 'manual') &&
    isNullableString(value.manual_model_key) &&
    isNullableString(value.updated_at)
  );
}

function isTaskRouteInfo(value: unknown): value is TaskRouteInfo {
  return (
    isRecord(value) &&
    isString(value.task_category) &&
    Array.isArray(value.model_keys) &&
    value.model_keys.every(isString) &&
    (value.custom_model_keys === null ||
      (Array.isArray(value.custom_model_keys) &&
        value.custom_model_keys.every(isString))) &&
    Array.isArray(value.available_model_keys) &&
    value.available_model_keys.every(isString)
  );
}

function isTaskRouteMap(value: unknown): value is Record<string, TaskRouteInfo> {
  return isRecord(value) && Object.values(value).every(isTaskRouteInfo);
}

function isIntelligenceResponse(value: unknown): value is IntelligenceResponse {
  if (!isRecord(value) || !isRecord(value.registry) || !isRecord(value.routing)) {
    return false;
  }
  const { registry, mode, task_categories: categories, task_routes: routes, routing } = value;
  return (
    typeof registry.version === 'number' &&
    Array.isArray(registry.providers) &&
    registry.providers.every(isProviderInfo) &&
    Array.isArray(registry.models) &&
    registry.models.every(isModelInfo) &&
    isRoutingModeState(mode) &&
    Array.isArray(categories) &&
    categories.every(isString) &&
    isTaskRouteMap(routes) &&
    typeof routing.max_attempts === 'number' &&
    typeof routing.cooldown_seconds === 'number' &&
    isString(routing.quota)
  );
}

function isModelTestResult(value: unknown): value is ModelTestResult {
  return (
    isRecord(value) &&
    isString(value.model_key) &&
    typeof value.ok === 'boolean' &&
    isNullableString(value.code) &&
    isString(value.message) &&
    typeof value.latency_ms === 'number' &&
    isString(value.sample) &&
    isString(value.quota) &&
    isModelHealth(value.health)
  );
}

function isMemoryCategory(value: unknown): value is MemoryCategory {
  return isString(value) && (MEMORY_CATEGORIES as readonly string[]).includes(value);
}

function isMemorySource(value: unknown): value is MemorySource {
  return isString(value) && (MEMORY_SOURCES as readonly string[]).includes(value);
}

function isMemoryStatus(value: unknown): value is MemoryStatus {
  return isString(value) && (MEMORY_STATUSES as readonly string[]).includes(value);
}

function isMemory(value: unknown): value is Memory {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isMemoryCategory(value.category) &&
    isString(value.content) &&
    isNullableString(value.subject) &&
    isMemorySource(value.source) &&
    isNullableString(value.source_ref) &&
    typeof value.confidence === 'number' &&
    Number.isFinite(value.confidence) &&
    isMemoryStatus(value.status) &&
    isNullableString(value.supersedes_id) &&
    isNullableString(value.superseded_by) &&
    isNullableString(value.conversation_id) &&
    isString(value.created_at) &&
    isString(value.updated_at)
  );
}

function isMemoryHistoryEntry(value: unknown): value is MemoryHistoryEntry {
  return (
    isRecord(value) &&
    typeof value.id === 'number' &&
    isString(value.memory_id) &&
    isString(value.action) &&
    isNullableString(value.previous_content) &&
    isString(value.new_content) &&
    isString(value.actor) &&
    isString(value.created_at)
  );
}

function isMemoryListResponse(value: unknown): value is MemoryListResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.memories) &&
    value.memories.every(isMemory) &&
    typeof value.total === 'number' &&
    typeof value.limit === 'number' &&
    typeof value.offset === 'number'
  );
}

function isMemoryDetailResponse(value: unknown): value is MemoryDetailResponse {
  return (
    isRecord(value) &&
    isMemory(value.memory) &&
    Array.isArray(value.history) &&
    value.history.every(isMemoryHistoryEntry)
  );
}

function isMemoryExport(value: unknown): value is MemoryExport {
  return (
    isRecord(value) &&
    typeof value.version === 'number' &&
    isString(value.exported_at) &&
    Array.isArray(value.memories) &&
    value.memories.every(isMemory) &&
    Array.isArray(value.history) &&
    value.history.every(isMemoryHistoryEntry)
  );
}

function isHealthResponse(value: unknown): value is HealthResponse {
  return (
    isRecord(value) &&
    isString(value.status) &&
    isString(value.service) &&
    isString(value.version)
  );
}

function isVoiceReadinessCheck(value: unknown): value is VoiceReadinessCheck {
  if (!isRecord(value)) {
    return false;
  }
  const { stt, tts } = value;
  return (
    typeof value.enabled === 'boolean' &&
    typeof value.ready === 'boolean' &&
    isRecord(stt) &&
    typeof stt.configured === 'boolean' &&
    isString(stt.provider) &&
    isString(stt.model) &&
    (stt.reason === null || isString(stt.reason)) &&
    isRecord(tts) &&
    typeof tts.configured === 'boolean' &&
    isString(tts.provider) &&
    isString(tts.mode) &&
    isString(tts.model) &&
    isString(tts.voice) &&
    (tts.reason === null || isString(tts.reason))
  );
}

function isReadyResponse(value: unknown): value is ReadyResponse {
  if (!isRecord(value) || !isString(value.status) || !isRecord(value.checks)) {
    return false;
  }
  const { database, auth, llm_provider: provider, voice } = value.checks;
  return (
    isRecord(database) &&
    typeof database.ok === 'boolean' &&
    isRecord(auth) &&
    typeof auth.configured === 'boolean' &&
    (auth.reason === null || isString(auth.reason)) &&
    isRecord(provider) &&
    typeof provider.configured === 'boolean' &&
    isString(provider.provider) &&
    isString(provider.model) &&
    (provider.reason === null || isString(provider.reason)) &&
    (voice === undefined || isVoiceReadinessCheck(voice))
  );
}

function isSessionResponse(value: unknown): value is SessionResponse {
  return (
    isRecord(value) && value.authenticated === true && isString(value.expires_at)
  );
}

function defaultMessageForStatus(status: number): string {
  switch (status) {
    case 401:
      return 'Authentication required.';
    case 403:
      return 'This request was blocked by the backend security policy.';
    case 404:
      return 'The requested item was not found.';
    case 422:
      return 'The request was not valid.';
    case 429:
      return 'Too many requests. Please wait a moment and try again.';
    case 500:
      return 'The backend encountered an error.';
    case 502:
      return 'The provider request failed.';
    case 503:
      return 'The service is not available right now.';
    case 504:
      return 'The provider timed out.';
    default:
      return 'Request failed.';
  }
}

function invalidResponse(status = 502): ApiError {
  return new ApiError({
    status,
    code: 'invalid_response',
    message: 'The backend returned an unreadable response.',
  });
}

export interface LiveAthenaApiOptions {
  baseUrl: string;
  fetchImpl?: typeof fetch;
}

/** Typed browser client for the documented Phase 1 ATHENA HTTP API. */
export class LiveAthenaApi implements AthenaApi {
  readonly mode = 'live' as const;
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(options: LiveAthenaApiOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, '');
    this.fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis);
  }

  private async fetchRaw(path: string, options: FetchOptions = {}): Promise<Response> {
    const headers: Record<string, string> = {
      Accept: options.accept ?? 'application/json',
    };
    let body: string | undefined;
    let rawBody: BodyInit | undefined;
    if (options.rawBody !== undefined) {
      rawBody = options.rawBody;
      if (options.contentType) {
        headers['Content-Type'] = options.contentType;
      }
    } else if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(options.body);
    }

    try {
      return await this.fetchImpl(`${this.baseUrl}${path}`, {
        method: options.method ?? 'GET',
        headers,
        credentials: 'include',
        signal: options.signal,
        body: rawBody ?? body,
      });
    } catch (error) {
      if (isAbortError(error)) {
        throw error;
      }
      throw toApiError(error);
    }
  }

  private async readJson(response: Response): Promise<unknown> {
    try {
      return await response.json();
    } catch {
      throw invalidResponse(response.ok ? 502 : response.status);
    }
  }

  private async errorFromResponse(response: Response): Promise<ApiError> {
    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }

    if (isRecord(payload) && isRecord(payload.error)) {
      const rawError = payload.error;
      const code = isString(rawError.code) ? rawError.code : `http_${response.status}`;
      const message = isString(rawError.message)
        ? rawError.message
        : defaultMessageForStatus(response.status);
      const requestId = isString(rawError.request_id) ? rawError.request_id : undefined;
      const fields = Array.isArray(rawError.fields)
        ? rawError.fields
            .filter(
              (field): field is { loc: string[]; type: string } =>
                isRecord(field) &&
                Array.isArray(field.loc) &&
                field.loc.every(isString) &&
                isString(field.type),
            )
            .map((field) => ({ loc: field.loc, type: field.type }))
        : undefined;
      return new ApiError({
        status: response.status,
        code,
        message,
        requestId,
        fields,
      });
    }

    return new ApiError({
      status: response.status,
      code: `http_${response.status}`,
      message: defaultMessageForStatus(response.status),
    });
  }

  async getHealth(options: RequestOptions = {}): Promise<HealthResponse> {
    const response = await this.fetchRaw('/health', { signal: options.signal });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isHealthResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getReadiness(options: RequestOptions = {}): Promise<ReadyResponse> {
    const response = await this.fetchRaw('/ready', { signal: options.signal });
    // 503 is the documented "not ready, but here is why" response.
    if (response.status === 200 || response.status === 503) {
      const payload = await this.readJson(response);
      if (!isReadyResponse(payload)) {
        throw invalidResponse();
      }
      return payload;
    }
    throw await this.errorFromResponse(response);
  }

  async getSession(options: RequestOptions = {}): Promise<SessionResponse> {
    const response = await this.fetchRaw('/auth/session', { signal: options.signal });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isSessionResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async login(password: string, options: RequestOptions = {}): Promise<SessionResponse> {
    const response = await this.fetchRaw('/auth/login', {
      method: 'POST',
      body: { password },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isSessionResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async logout(options: RequestOptions = {}): Promise<LogoutResponse> {
    const response = await this.fetchRaw('/auth/logout', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || payload.authenticated !== false) {
      throw invalidResponse();
    }
    return { authenticated: false };
  }

  async listConversations(options: RequestOptions = {}): Promise<Conversation[]> {
    const response = await this.fetchRaw('/conversations?limit=50', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !Array.isArray(payload.conversations)) {
      throw invalidResponse();
    }
    if (!payload.conversations.every(isConversation)) {
      throw invalidResponse();
    }
    return payload.conversations;
  }

  async createConversation(title?: string, options: RequestOptions = {}): Promise<Conversation> {
    const body: Record<string, string> = {};
    if (title !== undefined) {
      body.title = title;
    }
    const response = await this.fetchRaw('/conversations', {
      method: 'POST',
      body,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isConversation(payload.conversation)) {
      throw invalidResponse();
    }
    return payload.conversation;
  }

  async getMessages(
    conversationId: string,
    options: RequestOptions = {},
  ): Promise<{ conversation: Conversation; messages: Message[] }> {
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/messages`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !isConversation(payload.conversation) ||
      !Array.isArray(payload.messages) ||
      !payload.messages.every(isMessage)
    ) {
      throw invalidResponse();
    }
    return { conversation: payload.conversation, messages: payload.messages };
  }

  async setConversationOverride(
    conversationId: string,
    modelKey: string | null,
    options: RequestOptions = {},
  ): Promise<Conversation> {
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/override`,
      {
        method: 'PUT',
        body: { model_key: modelKey },
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isConversation(payload.conversation)) {
      throw invalidResponse();
    }
    return payload.conversation;
  }

  async getIntelligence(options: RequestOptions = {}): Promise<IntelligenceResponse> {
    const response = await this.fetchRaw('/intelligence', { signal: options.signal });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isIntelligenceResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async setRoutingMode(
    mode: RoutingMode,
    manualModelKey: string | null,
    options: RequestOptions = {},
  ): Promise<RoutingModeState> {
    const response = await this.fetchRaw('/intelligence/mode', {
      method: 'PUT',
      body: {
        mode,
        manual_model_key: mode === 'manual' ? manualModelKey : null,
      },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isRoutingModeState(payload.mode)) {
      throw invalidResponse();
    }
    return payload.mode;
  }

  async setTaskRoute(
    taskCategory: string,
    modelKeys: string[],
    options: RequestOptions = {},
  ): Promise<TaskRouteInfo> {
    const response = await this.fetchRaw(
      `/intelligence/tasks/${encodeURIComponent(taskCategory)}`,
      {
        method: 'PUT',
        body: { model_keys: modelKeys },
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isTaskRouteInfo(payload.task_route)) {
      throw invalidResponse();
    }
    return payload.task_route;
  }

  async testModel(
    modelKey: string,
    options: RequestOptions = {},
  ): Promise<ModelTestResult> {
    const response = await this.fetchRaw(
      `/intelligence/models/${encodeURIComponent(modelKey)}/test`,
      {
        method: 'POST',
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isModelTestResult(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async listMemories(
    options: MemoryListOptions = {},
  ): Promise<MemoryListResponse> {
    const params = new URLSearchParams();
    if (options.query?.trim()) {
      params.set('query', options.query.trim());
    }
    if (options.category) {
      params.set('category', options.category);
    }
    if (options.source) {
      params.set('source', options.source);
    }
    if (options.status) {
      params.set('status', options.status);
    }
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const queryString = params.toString();
    const response = await this.fetchRaw(
      `/memories${queryString ? `?${queryString}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isMemoryListResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getMemory(
    memoryId: string,
    options: RequestOptions = {},
  ): Promise<MemoryDetailResponse> {
    const response = await this.fetchRaw(
      `/memories/${encodeURIComponent(memoryId)}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isMemoryDetailResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async createMemory(
    input: MemoryCreateInput,
    options: RequestOptions = {},
  ): Promise<Memory> {
    const response = await this.fetchRaw('/memories', {
      method: 'POST',
      body: input,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isMemory(payload.memory)) {
      throw invalidResponse();
    }
    return payload.memory;
  }

  async updateMemory(
    memoryId: string,
    input: MemoryUpdateInput,
    options: RequestOptions = {},
  ): Promise<Memory> {
    const response = await this.fetchRaw(
      `/memories/${encodeURIComponent(memoryId)}`,
      {
        method: 'PUT',
        body: input,
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isMemory(payload.memory)) {
      throw invalidResponse();
    }
    return payload.memory;
  }

  async deleteMemory(
    memoryId: string,
    options: RequestOptions = {},
  ): Promise<{ deleted: true; id: string }> {
    const response = await this.fetchRaw(
      `/memories/${encodeURIComponent(memoryId)}`,
      {
        method: 'DELETE',
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || payload.deleted !== true || !isString(payload.id)) {
      throw invalidResponse();
    }
    return { deleted: true, id: payload.id };
  }

  async exportMemories(options: RequestOptions = {}): Promise<MemoryExport> {
    const response = await this.fetchRaw('/memories/export', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isMemoryExport(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async streamMessage(
    conversationId: string,
    content: string,
    options: StreamMessageOptions,
  ): Promise<void> {
    const body: Record<string, unknown> = { content, stream: true };
    if (options.taskCategory) {
      body.task_category = options.taskCategory;
    }
    if (options.temporaryModelKey) {
      body.temporary_model_key = options.temporaryModelKey;
    }
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/messages`,
      {
        method: 'POST',
        body,
        signal: options.signal,
        accept: 'text/event-stream',
      },
    );

    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }

    const contentType = response.headers.get('content-type') ?? '';
    if (!contentType.includes('text/event-stream') || !response.body) {
      throw invalidResponse();
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    const parser = new SseParser();
    let terminal = false;
    let streamClosed = false;
    let aborted = false;

    const handleAbort = () => {
      aborted = true;
      // Cancel the reader so a pending read resolves even if the fetch
      // implementation does not reject body reads on abort by itself.
      void reader.cancel().catch(() => {
        // The stream may already be closed.
      });
    };
    if (options.signal?.aborted) {
      handleAbort();
    } else {
      options.signal?.addEventListener('abort', handleAbort, { once: true });
    }

    const handleFrame = (frame: { event: string; data: string; id?: string }): void => {
      if (terminal || aborted) {
        return;
      }
      const event: ChatStreamEvent | null = parseChatStreamEvent(frame);
      if (!event) {
        return;
      }
      if (event.type === 'done' || event.type === 'error') {
        terminal = true;
      }
      options.onEvent(event);
    };

    try {
      while (!terminal && !aborted) {
        const { done, value } = await reader.read();
        if (aborted || options.signal?.aborted) {
          throw createAbortError();
        }
        if (done) {
          streamClosed = true;
          break;
        }
        const chunk = decoder.decode(value, { stream: true });
        for (const frame of parser.push(chunk)) {
          handleFrame(frame);
          if (terminal || aborted) {
            break;
          }
        }
      }

      if (aborted || options.signal?.aborted) {
        throw createAbortError();
      }

      if (!terminal) {
        for (const frame of parser.push(decoder.decode())) {
          handleFrame(frame);
          if (terminal) {
            break;
          }
        }
      }

      if (!terminal) {
        for (const frame of parser.finish()) {
          handleFrame(frame);
          if (terminal) {
            break;
          }
        }
      }

      if (!terminal) {
        throw new ApiError({
          status: 502,
          code: 'incomplete_stream',
          message: 'The response stream ended before the reply was complete.',
        });
      }
    } catch (error) {
      if (isAbortError(error)) {
        try {
          await reader.cancel();
        } catch {
          // The stream may already be closed after an abort.
        }
        throw error;
      }
      throw error;
    } finally {
      options.signal?.removeEventListener('abort', handleAbort);
      if (!streamClosed) {
        try {
          await reader.cancel();
        } catch {
          // Cancellation is best-effort cleanup for an already-finished stream.
        }
      }
      try {
        reader.releaseLock();
      } catch {
        // Ignore lock-release errors after a cancelled stream.
      }
    }
  }
  async streamVoiceTurn(options: StreamVoiceTurnOptions): Promise<void> {
    const params = new URLSearchParams();
    if (options.conversationId) {
      params.set('conversation_id', options.conversationId);
    }
    if (options.taskCategory) {
      params.set('task_category', options.taskCategory);
    }
    if (options.temporaryModelKey) {
      params.set('temporary_model_key', options.temporaryModelKey);
    }
    const query = params.toString();
    const path = `/voice/turns${query ? `?${query}` : ''}`;
    const response = await this.fetchRaw(path, {
      method: 'POST',
      rawBody: options.audio,
      contentType: options.audio.type || 'audio/webm',
      signal: options.signal,
      accept: 'text/event-stream',
    });

    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }

    const contentType = response.headers.get('content-type') ?? '';
    if (!contentType.includes('text/event-stream') || !response.body) {
      throw invalidResponse();
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    const parser = new SseParser();
    let terminal = false;
    let streamClosed = false;
    let aborted = false;

    const handleAbort = () => {
      aborted = true;
      void reader.cancel().catch(() => {
        // The stream may already be closed.
      });
    };
    if (options.signal?.aborted) {
      handleAbort();
    } else {
      options.signal?.addEventListener('abort', handleAbort, { once: true });
    }

    const handleFrame = (frame: { event: string; data: string; id?: string }): void => {
      if (terminal || aborted) {
        return;
      }
      const event: VoiceStreamEvent | null = parseVoiceStreamEvent(frame);
      if (!event) {
        return;
      }
      if (
        event.type === 'done' ||
        event.type === 'error' ||
        event.type === 'cancelled'
      ) {
        terminal = true;
      }
      options.onEvent(event);
    };

    try {
      while (!terminal && !aborted) {
        const { done, value } = await reader.read();
        if (aborted || options.signal?.aborted) {
          throw createAbortError();
        }
        if (done) {
          streamClosed = true;
          break;
        }
        const chunk = decoder.decode(value, { stream: true });
        for (const frame of parser.push(chunk)) {
          handleFrame(frame);
          if (terminal || aborted) {
            break;
          }
        }
      }

      if (aborted || options.signal?.aborted) {
        throw createAbortError();
      }

      if (!terminal) {
        for (const frame of parser.push(decoder.decode())) {
          handleFrame(frame);
          if (terminal) {
            break;
          }
        }
      }
      if (!terminal) {
        for (const frame of parser.finish()) {
          handleFrame(frame);
          if (terminal) {
            break;
          }
        }
      }
      if (!terminal) {
        throw new ApiError({
          status: 502,
          code: 'incomplete_stream',
          message: 'The voice response stream ended before the reply was complete.',
        });
      }
    } catch (error) {
      if (isAbortError(error)) {
        try {
          await reader.cancel();
        } catch {
          // The stream may already be closed after an abort.
        }
        throw error;
      }
      throw error;
    } finally {
      options.signal?.removeEventListener('abort', handleAbort);
      if (!streamClosed) {
        try {
          await reader.cancel();
        } catch {
          // Cancellation is best-effort cleanup for an already-finished stream.
        }
      }
      try {
        reader.releaseLock();
      } catch {
        // Ignore lock-release errors after a cancelled stream.
      }
    }
  }

  async cancelVoiceSession(
    sessionId: string,
    options: RequestOptions = {},
  ): Promise<VoiceCancelResponse> {
    const response = await this.fetchRaw(
      `/voice/sessions/${encodeURIComponent(sessionId)}`,
      { method: 'DELETE', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !isString(payload.session_id) ||
      payload.cancelled !== true
    ) {
      throw invalidResponse();
    }
    return { session_id: payload.session_id, cancelled: true };
  }

}
