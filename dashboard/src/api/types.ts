export type DashboardMode = 'live' | 'demo';

export type MessageRole = 'system' | 'user' | 'assistant';

export type MessageStatus = 'streaming' | 'complete' | 'cancelled' | 'error';

export type TaskCategory =
  | 'everyday_conversation'
  | 'reasoning'
  | 'coding'
  | 'research_analysis'
  | 'summarization'
  | 'tool_action_planning';

export type RoutingMode = 'auto' | 'manual';

export interface Conversation {
  id: string;
  title: string;
  /** Conversation-scoped model override; null means use the global routing mode. */
  override_model_key?: string | null;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: MessageRole;
  content: string;
  status: MessageStatus;
  created_at: string;
  updated_at: string;
  /** Actual model attribution returned by the backend for assistant messages. */
  model_key?: string | null;
  provider_id?: string | null;
  model_id?: string | null;
  route_mode?: string | null;
  task_category?: string | null;
  fallback_used?: boolean;
  /** Client-only safe error/status detail shown alongside an error message. */
  notice?: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface ReadyResponse {
  status: 'ready' | 'not_ready' | string;
  checks: {
    database: { ok: boolean };
    auth: { configured: boolean; reason: string | null };
    llm_provider: {
      configured: boolean;
      provider: string;
      model: string;
      reason: string | null;
    };
  };
}

export interface SessionResponse {
  authenticated: true;
  expires_at: string;
}

export interface LogoutResponse {
  authenticated: false;
}

export type HealthStatus = 'healthy' | 'degraded' | 'cooldown' | 'unknown';

export interface ModelHealth {
  model_key: string;
  status: HealthStatus | string;
  quota: string;
  last_result: 'success' | 'error' | null;
  last_latency_ms: number | null;
  last_success_at: string | null;
  last_failure_at: string | null;
  last_error_code: string | null;
  consecutive_failures: number;
  cooldown_until: string | null;
}

export interface ProviderInfo {
  id: string;
  label: string;
  adapter: string;
  base_url: string;
  enabled: boolean;
  configured: boolean;
  data_policy: string;
  warnings: string[];
}

export interface ModelInfo {
  key: string;
  provider: string;
  model_id: string;
  label: string;
  description: string;
  enabled: boolean;
  billing: string;
  priority: number;
  timeout_seconds: number;
  capabilities: string[];
  tasks: string[];
  warnings: string[];
  configured: boolean;
  available: boolean;
  availability_reason: string | null;
  health: ModelHealth;
}

export interface RoutingModeState {
  mode: RoutingMode;
  manual_model_key: string | null;
  updated_at: string | null;
}

export interface TaskRouteInfo {
  task_category: string;
  model_keys: string[];
  custom_model_keys: string[] | null;
  available_model_keys: string[];
}

export interface RoutingSettings {
  max_attempts: number;
  cooldown_seconds: number;
  quota: string;
}

export interface IntelligenceResponse {
  registry: {
    version: number;
    providers: ProviderInfo[];
    models: ModelInfo[];
  };
  mode: RoutingModeState;
  task_categories: string[];
  task_routes: Record<string, TaskRouteInfo>;
  routing: RoutingSettings;
}

export interface ModelTestResult {
  model_key: string;
  ok: boolean;
  code: string | null;
  message: string;
  latency_ms: number;
  sample: string;
  quota: string;
  health: ModelHealth;
}

export interface MessageStreamStartEvent {
  type: 'start';
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
}

export interface MessageStreamDeltaEvent {
  type: 'delta';
  text: string;
}

export interface MessageStreamDoneEvent {
  type: 'done';
  conversation_id: string;
  user_message_id: string;
  assistant_message: Message;
}

export interface MessageStreamErrorEvent {
  type: 'error';
  code: string;
  message: string;
  conversation_id: string;
  assistant_message_id: string;
  assistant_message: Message;
}

export type ChatStreamEvent =
  | MessageStreamStartEvent
  | MessageStreamDeltaEvent
  | MessageStreamDoneEvent
  | MessageStreamErrorEvent;

export interface RequestOptions {
  signal?: AbortSignal;
}

export interface StreamMessageOptions extends RequestOptions {
  taskCategory?: TaskCategory;
  temporaryModelKey?: string | null;
  onEvent: (event: ChatStreamEvent) => void;
}

export type MemoryCategory =
  | 'user_fact'
  | 'user_preference'
  | 'project_goal'
  | 'episodic_summary'
  | 'active_context'
  | 'procedural_preference';

export type MemorySource =
  | 'user_explicit'
  | 'chat_explicit'
  | 'conversation_summary'
  | 'memory_correction';

export type MemoryStatus = 'active' | 'superseded';

export interface Memory {
  id: string;
  category: MemoryCategory;
  content: string;
  subject: string | null;
  source: MemorySource;
  source_ref: string | null;
  confidence: number;
  status: MemoryStatus;
  supersedes_id: string | null;
  superseded_by: string | null;
  conversation_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface MemoryHistoryEntry {
  id: number;
  memory_id: string;
  action: string;
  previous_content: string | null;
  new_content: string;
  actor: string;
  created_at: string;
}

export interface MemoryListResponse {
  memories: Memory[];
  total: number;
  limit: number;
  offset: number;
}

export interface MemoryDetailResponse {
  memory: Memory;
  history: MemoryHistoryEntry[];
}

export interface MemoryExport {
  version: number;
  exported_at: string;
  memories: Memory[];
  history: MemoryHistoryEntry[];
}

export interface MemoryListOptions extends RequestOptions {
  query?: string;
  category?: MemoryCategory | '';
  source?: MemorySource | '';
  status?: MemoryStatus;
  limit?: number;
  offset?: number;
}

export interface MemoryCreateInput {
  category: MemoryCategory;
  content: string;
  subject?: string | null;
  confidence?: number;
  source?: MemorySource;
}

export interface MemoryUpdateInput {
  category?: MemoryCategory;
  content?: string;
  subject?: string | null;
  confidence?: number;
  source?: MemorySource;
}

export interface AthenaApi {
  readonly mode: DashboardMode;
  getHealth(options?: RequestOptions): Promise<HealthResponse>;
  getReadiness(options?: RequestOptions): Promise<ReadyResponse>;
  getSession(options?: RequestOptions): Promise<SessionResponse>;
  login(password: string, options?: RequestOptions): Promise<SessionResponse>;
  logout(options?: RequestOptions): Promise<LogoutResponse>;
  listConversations(options?: RequestOptions): Promise<Conversation[]>;
  createConversation(title?: string, options?: RequestOptions): Promise<Conversation>;
  getMessages(
    conversationId: string,
    options?: RequestOptions,
  ): Promise<{ conversation: Conversation; messages: Message[] }>;
  setConversationOverride(
    conversationId: string,
    modelKey: string | null,
    options?: RequestOptions,
  ): Promise<Conversation>;
  streamMessage(
    conversationId: string,
    content: string,
    options: StreamMessageOptions,
  ): Promise<void>;
  getIntelligence(options?: RequestOptions): Promise<IntelligenceResponse>;
  setRoutingMode(
    mode: RoutingMode,
    manualModelKey: string | null,
    options?: RequestOptions,
  ): Promise<RoutingModeState>;
  setTaskRoute(
    taskCategory: string,
    modelKeys: string[],
    options?: RequestOptions,
  ): Promise<TaskRouteInfo>;
  testModel(modelKey: string, options?: RequestOptions): Promise<ModelTestResult>;
  listMemories(options?: MemoryListOptions): Promise<MemoryListResponse>;
  getMemory(memoryId: string, options?: RequestOptions): Promise<MemoryDetailResponse>;
  createMemory(input: MemoryCreateInput, options?: RequestOptions): Promise<Memory>;
  updateMemory(
    memoryId: string,
    input: MemoryUpdateInput,
    options?: RequestOptions,
  ): Promise<Memory>;
  deleteMemory(
    memoryId: string,
    options?: RequestOptions,
  ): Promise<{ deleted: true; id: string }>;
  exportMemories(options?: RequestOptions): Promise<MemoryExport>;
}
