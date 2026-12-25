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
  /** Optional workspace space binding (Phase 4). */
  space_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationSearchResult {
  conversation_id: string;
  conversation_title: string;
  snippet: string;
  anchor_message_id: string | null;
  role_label: string;
  seq: number;
  score: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationSearchResponse {
  query: string;
  results: ConversationSearchResult[];
  total: number;
  returned: number;
  has_more: boolean;
  search_mode: 'keyword' | 'hybrid';
}

export interface ConversationSearchOptions extends RequestOptions {
  query: string;
  limit?: number;
  spaceId?: string | null;
  dateFrom?: string;
  dateTo?: string;
}

export interface ChatToolSource {
  id: string;
  title: string;
  url: string;
}

export interface ToolApproval {
  id: string;
  tool_name: string;
  tier: string;
  arguments: Record<string, unknown>;
  summary: string;
  status: string;
  created_at: string;
  expires_at?: string | null;
  decided_at?: string | null;
  executed_at?: string | null;
  error_code?: string | null;
  tainted?: boolean;
  timezone?: string | null;
  details_redacted?: boolean;
}

export interface ChatToolCall {
  id: string;
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
  tool_call_id: string;
  round_index: number;
  tool_name: string;
  tier: string;
  label?: string | null;
  arguments: Record<string, unknown>;
  status: string;
  result?: unknown;
  summary?: string | null;
  error_code?: string | null;
  approval_id?: string | null;
  approval?: ToolApproval | null;
  sources?: ChatToolSource[];
  created_at: string;
  updated_at: string;
}

export interface ToolPolicyLimits {
  max_tool_calls_per_turn: number;
  max_model_round_trips_per_turn: number;
  max_web_searches_per_turn: number;
  max_web_searches_per_day: number;
  per_tool_timeout_seconds: number;
  turn_timeout_seconds: number;
  max_tool_result_chars: number;
}

export interface TrustOffer {
  tool_name: string;
  approvals_count: number;
  threshold: number;
}

export interface ToolPolicy {
  version: number;
  chat_tools_enabled: boolean;
  voice_chat_tools_enabled: boolean;
  auto_approve: string[];
  read_webpage_auto_approve_scope: string[];
  limits: ToolPolicyLimits;
  timezone: string;
  trusted_tools?: string[];
  trust_offers?: TrustOffer[];
  trust_threshold?: number;
}

export interface ToolApprovalListResponse {
  approvals: ToolApproval[];
  total: number;
}

export interface ToolApprovalActionResponse {
  approval: ToolApproval;
  result?: unknown;
  activity?: ActivityEntry;
}

export interface MessageContextRoute {
  mode: string | null;
  task_category: string | null;
  route_reason: string | null;
  fallback_used?: boolean;
}

export interface MessageContextModel {
  provider_id: string | null;
  model_id: string | null;
  model_key: string | null;
}

export interface MessageContextMemory {
  id: string;
  category: string;
  subject: string;
}

export interface MessageContextStyleNotes {
  count: number;
  preview: string[];
}

export interface MessageContextTool {
  tool_name: string;
  status: string;
  summary: string;
}

export interface MessageContext {
  route: MessageContextRoute;
  model: MessageContextModel;
  space: { id: string; name: string } | null;
  memories: MessageContextMemory[];
  style_notes: MessageContextStyleNotes;
  sources: ChatToolSource[];
  tools: MessageContextTool[];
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
  route_reason?: string | null;
  fallback_used?: boolean;
  /** Persisted tool calls and safe source metadata enriched by the backend. */
  tool_calls?: ChatToolCall[];
  sources?: ChatToolSource[];
  /** Safe, bounded why-this-answer context returned by the backend. */
  context?: MessageContext | null;
  /** Client-only safe error/status detail shown alongside an error message. */
  notice?: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface VoiceReadinessCheck {
  enabled: boolean;
  ready: boolean;
  stt: {
    configured: boolean;
    provider: string;
    model: string;
    reason: string | null;
  };
  tts: {
    configured: boolean;
    provider: string;
    mode: string;
    model: string;
    voice: string;
    reason: string | null;
  };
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
    /** Optional so older backend readiness responses remain readable. */
    voice?: VoiceReadinessCheck;
  };
}

export interface SessionResponse {
  authenticated: true;
  expires_at: string;
  device_id?: string | null;
}

export interface AuthDevice {
  id: string;
  name: string;
  user_agent_summary: string;
  ip_prefix: string | null;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  current: boolean;
}

export interface DevicesResponse {
  devices: AuthDevice[];
  current_device_id: string;
}

export interface RenameDeviceResponse {
  device: AuthDevice;
}

export interface RevokeDeviceResponse {
  revoked: boolean;
  current: boolean;
  device_id: string;
}

export interface RevokeOtherDevicesResponse {
  revoked_count: number;
  current_device_id: string;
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

export interface ProviderTestResult {
  model_key: string;
  ok: boolean;
  code: string | null;
  message: string;
  latency_ms: number;
  quota: string;
  health: ModelHealth;
}

export type DefaultView = 'today' | 'chat';

export interface UserPreferences {
  default_view: DefaultView;
  compact_mode: boolean;
}

export type SetupChecklistGroup = 'required' | 'recommended' | 'optional';

export interface SetupChecklistAction {
  kind: 'navigate' | 'focus' | 'command';
  target: string;
}

export interface SetupChecklistItem {
  id: string;
  label: string;
  description: string;
  group: SetupChecklistGroup;
  complete: boolean;
  optional: boolean;
  step: number;
  action: SetupChecklistAction;
  detail: string;
}

export interface SetupChecklist {
  items: SetupChecklistItem[];
  dismissed: boolean;
  onboarding_completed: boolean;
  onboarding_completed_at: string | null;
  onboarding_version: number;
  onboarding_current_version: number;
  required_complete: boolean;
  ready: boolean;
  completed_count: number;
  total_count: number;
  required_remaining: number;
}

export interface SearchCacheStats {
  entries: number;
  size_chars: number;
  hits: number;
}

export interface SettingsOverviewResponse {
  preferences: UserPreferences;
  style_notes: string[];
  checklist: SetupChecklist;
  search_cache: SearchCacheStats;
}

export interface PreferencesResponse {
  preferences: UserPreferences;
}

export interface ChecklistResponse {
  checklist: SetupChecklist;
}

export interface TimezoneConfirmResponse {
  timezone_confirmed: boolean;
  checklist: SetupChecklist;
}

export interface StyleNotesResponse {
  notes: string[];
}

export interface SearchCacheClearResponse {
  cleared: number;
  cache: SearchCacheStats;
}

export interface CustomProviderConnectionInfo {
  id: string;
  name: string;
  base_url: string;
  api_key_configured: boolean;
  model_count: number;
  created_at: string;
  updated_at: string;
}

export interface CustomProviderModelInfo {
  key: string;
  connection_id: string;
  model_id: string;
  label: string;
  timeout_seconds: number;
  supports_tool_calling: boolean;
  created_at: string;
  updated_at: string;
}

export interface CustomProviderInfo {
  configured: boolean;
  provider_id: string;
  connections?: CustomProviderConnectionInfo[];
  models?: CustomProviderModelInfo[];
  model_key: string;
  label: string | null;
  base_url: string | null;
  model_id: string | null;
  timeout_seconds: number | null;
  supports_tool_calling: boolean;
  api_key_configured: boolean;
  updated_at: string | null;
}

export interface CustomProviderInput {
  base_url: string;
  model_id: string;
  api_key?: string;
  label?: string;
  timeout_seconds?: number;
  supports_tool_calling?: boolean;
}

export interface CustomProviderConnectionCreateInput {
  name?: string;
  base_url: string;
  api_key: string;
}

export interface CustomProviderConnectionUpdateInput {
  name?: string;
  base_url?: string;
  api_key?: string;
}

export interface CustomProviderModelsAddInput {
  model_ids: string[];
  timeout_seconds?: number;
  supports_tool_calling?: boolean;
}

export interface CustomProviderModelUpdateInput {
  label?: string;
  timeout_seconds?: number;
  supports_tool_calling?: boolean;
}

export interface CustomProviderFetchModelsInput {
  base_url: string;
  api_key?: string;
  connection_id?: string;
}

export interface CustomProviderFetchModelsResponse {
  models: string[];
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

export interface MessageStreamCancelledEvent {
  type: 'cancelled';
  conversation_id: string;
  assistant_message_id: string;
  assistant_message: Message;
}

export interface MessageStreamToolStartedEvent {
  type: 'tool_started';
  conversation_id: string;
  assistant_message_id: string;
  tool_call_id: string;
  tool_name: string;
  label?: string;
  status?: string;
  summary?: string;
  error_code?: string;
}

export interface MessageStreamToolFinishedEvent {
  type: 'tool_finished';
  conversation_id: string;
  assistant_message_id: string;
  tool_call_id: string;
  tool_name: string;
  label?: string;
  status?: string;
  summary?: string;
  error_code?: string;
}

export interface MessageStreamApprovalRequiredEvent {
  type: 'approval_required';
  conversation_id: string;
  assistant_message_id: string;
  tool_call_id: string;
  tool_name: string;
  label?: string;
  status?: string;
  summary?: string;
  error_code?: string;
  approval: ToolApproval;
}

export interface MessageStreamSourcesEvent {
  type: 'sources';
  conversation_id: string;
  assistant_message_id: string;
  sources: ChatToolSource[];
}

export interface MessageStreamNoticeEvent {
  type: 'notice';
  conversation_id: string;
  assistant_message_id: string;
  code: string;
  message: string;
  reconnect_google?: boolean;
}

export type ChatStreamEvent =
  | MessageStreamStartEvent
  | MessageStreamDeltaEvent
  | MessageStreamDoneEvent
  | MessageStreamErrorEvent
  | MessageStreamCancelledEvent
  | MessageStreamToolStartedEvent
  | MessageStreamToolFinishedEvent
  | MessageStreamApprovalRequiredEvent
  | MessageStreamSourcesEvent
  | MessageStreamNoticeEvent;

export interface RequestOptions {
  signal?: AbortSignal;
}

export interface StreamMessageOptions extends RequestOptions {
  taskCategory?: TaskCategory;
  temporaryModelKey?: string | null;
  toolsEnabled?: boolean;
  idempotencyKey?: string;
  imageIds?: string[];
  onEvent: (event: ChatStreamEvent) => void;
}

export interface CreateConversationOptions extends RequestOptions {
  /** Explicit space binding; null clears the default active space. */
  spaceId?: string | null;
}

export interface ConversationDraft {
  conversation_id: string;
  content: string;
  updated_at: string;
}

export interface UiState {
  last_conversation_id: string | null;
  scroll_offsets: Record<string, number>;
  active_space_id?: string | null;
}

export interface MessageEventsOptions extends RequestOptions {
  afterSeq?: number;
  onEvent: (event: ChatStreamEvent) => void;
}

export type VoiceState =
  | 'idle'
  | 'permission_request'
  | 'listening'
  | 'transcribing'
  | 'thinking'
  | 'speaking'
  | 'interrupted'
  | 'error';

export type VoicePipelineState = 'transcribing' | 'thinking' | 'speaking';

export interface VoiceTtsInfo {
  provider: string;
  mode: 'browser' | 'server';
  model: string;
  voice: string;
}

export interface VoiceTimings {
  stt_ms: number | null;
  llm_ms: number | null;
  tts_first_chunk_ms: number | null;
  total_ms: number | null;
}

export interface VoiceSessionEvent {
  type: 'session';
  session_id: string;
  conversation_id: string | null;
  tts: VoiceTtsInfo;
  max_session_seconds: number;
  max_recording_seconds: number;
}

export interface VoiceStateEvent {
  type: 'state';
  state: VoicePipelineState;
}

export interface VoiceTranscriptEvent {
  type: 'transcript';
  text: string;
  conversation_id: string;
}

export interface VoiceTurnEvent {
  type: 'turn';
  conversation_id: string;
  user_message: Message;
  assistant_message: Message;
  task_category?: string | null;
}

export interface VoiceAssistantEvent {
  type: 'assistant';
  conversation_id: string;
  assistant_message_id: string;
  delta: string;
}

export interface VoiceSpeechBrowserEvent {
  type: 'speech';
  kind: 'browser';
  index: number;
  text: string;
  voice?: string;
}

export interface VoiceSpeechServerEvent {
  type: 'speech';
  kind: 'server';
  index: number;
  media_type: string;
  audio_base64: string;
}

export type VoiceSpeechEvent = VoiceSpeechBrowserEvent | VoiceSpeechServerEvent;

export interface VoiceSpeechError {
  code: string;
  message: string;
}

export interface VoiceDoneEvent {
  type: 'done';
  session_id?: string;
  conversation_id: string;
  user_message_id?: string;
  assistant_message: Message;
  timings?: VoiceTimings;
  speech_error?: VoiceSpeechError;
}

export interface VoiceErrorEvent {
  type: 'error';
  code: string;
  message: string;
  conversation_id: string | null;
  session_id?: string;
  assistant_message_id?: string;
  assistant_message?: Message;
  timings?: VoiceTimings;
}

export interface VoiceCancelledEvent {
  type: 'cancelled';
  session_id?: string;
  conversation_id?: string | null;
  reason?: string;
  assistant_message_id?: string;
  assistant_message?: Message | null;
  timings?: VoiceTimings;
}

export type VoiceStreamEvent =
  | VoiceSessionEvent
  | VoiceStateEvent
  | VoiceTranscriptEvent
  | VoiceTurnEvent
  | VoiceAssistantEvent
  | VoiceSpeechEvent
  | VoiceDoneEvent
  | VoiceErrorEvent
  | VoiceCancelledEvent;

export interface StreamVoiceTurnOptions extends RequestOptions {
  audio: Blob;
  conversationId?: string | null;
  taskCategory?: TaskCategory;
  temporaryModelKey?: string | null;
  onEvent: (event: VoiceStreamEvent) => void;
}

export interface VoiceCancelResponse {
  session_id: string;
  cancelled: true;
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
  | 'memory_correction'
  | 'assistant_inferred';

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

/* ---------- Phase 6: personal productivity, research and files ---------- */

export type TaskStatus = 'open' | 'in_progress' | 'done' | 'archived';
export type TaskPriority = 'low' | 'medium' | 'high' | 'urgent';
export type ReminderRecurrence = 'none' | 'daily' | 'weekly' | 'monthly';
export type ReminderStatus = 'pending' | 'delivered' | 'cancelled';

export interface TaskItem {
  id: string;
  title: string;
  description: string;
  status: TaskStatus;
  priority: TaskPriority;
  due_at: string | null;
  source: string;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  archived_at: string | null;
}

export interface TaskListResponse {
  tasks: TaskItem[];
  total: number;
}

export interface TaskCreateInput {
  title: string;
  description?: string;
  priority?: TaskPriority;
  due_at?: string | null;
}

export interface TaskUpdateInput {
  title?: string;
  description?: string;
  priority?: TaskPriority;
  due_at?: string | null;
  status?: TaskStatus;
}

export interface TaskListOptions extends RequestOptions {
  query?: string;
  status?: TaskStatus | '';
  priority?: TaskPriority | '';
  limit?: number;
  offset?: number;
}

export interface Reminder {
  id: string;
  title: string;
  note: string;
  remind_at: string;
  timezone: string;
  recurrence: ReminderRecurrence;
  status: ReminderStatus;
  task_id: string | null;
  source: string;
  created_at: string;
  updated_at: string;
  last_fired_at: string | null;
  delivered_at: string | null;
  fire_count: number;
}

export interface ReminderListResponse {
  reminders: Reminder[];
  total: number;
}

export interface ReminderCreateInput {
  title: string;
  note?: string;
  remind_at: string;
  timezone?: string | null;
  recurrence?: ReminderRecurrence;
  task_id?: string | null;
}

export interface ReminderListOptions extends RequestOptions {
  status?: ReminderStatus | '';
  upcoming_before?: string;
  limit?: number;
  offset?: number;
}

export interface ReminderDelivery {
  id: number;
  reminder_id: string;
  scheduled_for: string;
  delivered_at: string;
}

export interface BriefingCounts {
  active_tasks: number;
  due_in_period: number;
  overdue_tasks: number;
  completed_in_period: number;
  unscheduled_tasks: number;
  upcoming_reminders: number;
  overdue_reminders: number;
}

export interface Briefing {
  briefing_type: 'daily' | 'weekly';
  timezone: string;
  period_start: string;
  period_end: string;
  generated_at: string;
  summary: string;
  counts: BriefingCounts;
  overdue_tasks: TaskItem[];
  tasks_due: TaskItem[];
  tasks_completed: TaskItem[];
  upcoming_reminders: Reminder[];
  overdue_reminders: Reminder[];
}

export interface BriefingOptions extends RequestOptions {
  timezone?: string;
}

export type ResearchSourceStatus = 'unverified' | 'fetched' | 'failed';

export type ResearchMode = 'quick' | 'standard' | 'deep';

export interface ResearchSource {
  id: string;
  url: string;
  title: string;
  domain: string;
  snippet: string;
  status: ResearchSourceStatus;
  readable: boolean;
  fetched_at: string | null;
  content_type: string;
  word_count: number;
  error_code: string | null;
  excerpt: string;
  created_at: string | null;
  updated_at: string | null;
  provider?: string;
  published_date?: string | null;
  rank?: number;
  /** Only present on source detail and read responses. */
  text?: string;
  /** Only present on read responses. */
  final_url?: string | null;
  /** Only present on read responses. */
  truncated?: boolean;
}

export interface SearchCircuitState {
  provider: string;
  open: boolean;
  failure_count: number;
  open_until: string | null;
  last_error_code: string | null;
  last_error_at: string | null;
}

export interface SearchProviderCapabilities {
  site: boolean;
  freshness: boolean;
  date_range: boolean;
  topic: boolean;
  language: boolean;
  region: boolean;
}

export interface SearchProviderUsage {
  name: string;
  configured: boolean;
  privacy_note: string;
  budget_monthly: number | null;
  used_day: number;
  used_month: number;
  remaining_month: number | null;
  soft_limit_reached: boolean;
  circuit: SearchCircuitState;
  capabilities?: SearchProviderCapabilities;
}

export interface SearchUsageLastError {
  provider: string;
  code: string;
  at: string;
}

export interface SearchChatToolsDiagnostics {
  enabled: boolean;
  web_tools_available: boolean;
  tool_calling_available: boolean;
  notice: string | null;
}

export interface SearchUsageResponse {
  order: string[];
  configured: boolean;
  providers: SearchProviderUsage[];
  cache: {
    entries: number;
    size_chars: number;
    hits: number;
  };
  last_error: SearchUsageLastError | null;
  chat_tools_enabled?: boolean;
  chat_tools?: SearchChatToolsDiagnostics;
}

export interface ResearchStatusResponse {
  provider: string;
  configured: boolean;
  privacy_note: string;
  search_max_results: number;
  counts: {
    unverified: number;
    fetched: number;
    failed: number;
    total: number;
  };
  notice: string | null;
  search_usage?: SearchUsageResponse;
}

export type ResearchFreshness = 'day' | 'week' | 'month' | 'year';
export type ResearchTopic = 'general' | 'news';

export interface ResearchFilterInput {
  site?: string;
  domains?: string[];
  freshness?: ResearchFreshness;
  start_date?: string;
  end_date?: string;
  topic?: ResearchTopic;
  language?: string;
  region?: string;
}

export interface ResearchFilters {
  domains: string[];
  freshness: ResearchFreshness | null;
  start_date: string | null;
  end_date: string | null;
  topic: ResearchTopic | null;
  language: string | null;
  region: string | null;
}

export interface ResearchSearchInput extends ResearchFilterInput {
  query: string;
  max_results?: number;
}

export interface ResearchSearchResponse {
  query: string;
  provider: string;
  privacy_note: string;
  cache_hit?: boolean;
  result_count: number;
  results: ResearchSource[];
  filters?: ResearchFilters;
  warnings?: string[];
  notice: string;
}

export interface ResearchReadResponse {
  read: true;
  source: ResearchSource;
  final_url?: string | null;
  truncated?: boolean;
}

export interface ResearchSourcesOptions extends RequestOptions {
  status?: ResearchSourceStatus | '';
  limit?: number;
  offset?: number;
}

export interface ResearchSourcesResponse {
  sources: ResearchSource[];
  total: number;
}

export interface ResearchSourceResponse {
  source: ResearchSource;
}

export interface ResearchCitation {
  marker: string;
  source_id: string;
  url: string;
  title: string;
  domain?: string;
  provider?: string;
}

export interface ModelAttribution {
  model_key: string | null;
  provider_id: string | null;
  model_id: string | null;
  route_mode: string;
  task_category: string;
  fallback_used: boolean;
}

export interface ResearchGrounding {
  only_fetched_sources_used: boolean;
  untrusted_source_content: boolean;
  snippet_only?: boolean;
  links_only?: boolean;
}

export interface ResearchSynthesizeInput {
  question?: string | null;
  source_ids: string[];
}

export interface ResearchSynthesisResponse {
  question: string;
  answer: string;
  sources: ResearchSource[];
  citations: ResearchCitation[];
  invalid_citations: string[];
  warnings: string[];
  attribution: ModelAttribution;
  grounding: ResearchGrounding;
}

export interface ResearchAskInput extends ResearchFilterInput {
  question: string;
  mode?: ResearchMode;
  links_only?: boolean;
}

export interface ResearchAskProgressEvent {
  stage: 'planning' | 'searching' | 'reading' | 'checking_gaps' | 'writing';
  message: string;
  provider?: string;
  query_count?: number;
  candidate_count?: number;
  round?: number;
  source_count?: number;
}

export interface ResearchAskGrounding extends ResearchGrounding {
  mode?: ResearchMode;
  searches_used?: number;
  pages_attempted?: number;
  gap_rounds_used?: number;
  elapsed_seconds?: number;
}

export interface ResearchAskResponse {
  run_id?: string;
  question: string;
  mode: ResearchMode;
  answer: string;
  sources: ResearchSource[];
  citations: ResearchCitation[];
  invalid_citations: string[];
  warnings: string[];
  attribution: ModelAttribution;
  usage: SearchUsageResponse | { configured: boolean };
  plan: {
    queries: string[];
    recency: boolean;
  };
  filters?: ResearchFilters;
  links_only?: boolean;
  grounding: ResearchAskGrounding;
}

export type ResearchRunStatus = 'running' | 'completed' | 'failed' | 'cancelled';

export interface ResearchRunSummary {
  id: string;
  question: string;
  mode: ResearchMode;
  status: ResearchRunStatus;
  provider: string;
  source_count: number;
  citation_count: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string | null;
  updated_at: string | null;
  completed_at: string | null;
}

export interface ResearchRunDetail extends ResearchRunSummary {
  answer: string;
  plan: { queries?: string[]; recency?: boolean };
  queries: string[];
  sources: ResearchSource[];
  citations: ResearchCitation[];
  invalid_citations: string[];
  warnings: string[];
  grounding: Partial<ResearchAskGrounding>;
  attribution: Partial<ModelAttribution>;
  usage: SearchUsageResponse | { configured?: boolean };
}

export interface ResearchRunsOptions extends RequestOptions {
  limit?: number;
  offset?: number;
}

export interface ResearchRunsResponse {
  runs: ResearchRunSummary[];
  total: number;
}

export interface ResearchRunResponse {
  run: ResearchRunDetail;
}

export interface ResearchAskErrorEvent {
  code: string;
  message: string;
}

export type ResearchAskStreamEvent =
  | { type: 'progress'; progress: ResearchAskProgressEvent }
  | { type: 'final'; response: ResearchAskResponse }
  | { type: 'error'; error: ResearchAskErrorEvent };

export interface ResearchAskOptions extends RequestOptions {
  onEvent: (event: ResearchAskStreamEvent) => void;
}

export interface FileRoot {
  id: string;
  label: string;
  available: boolean;
}

export interface SupportedFileFormat {
  extension: string;
  media_type: string;
  parser: string;
}

export interface FileRootsResponse {
  enabled: boolean;
  roots: FileRoot[];
  supported_formats: SupportedFileFormat[];
  notice: string | null;
}

export interface FileEntry {
  name: string;
  relative_path: string;
  kind: 'directory' | 'file';
  extension?: string | null;
  media_type?: string | null;
  supported?: boolean;
  size_bytes?: number | null;
  modified_at?: string | null;
}

export interface FileListResponse {
  root_id: string;
  relative_path: string;
  entries: FileEntry[];
  truncated: boolean;
}

export interface FileListOptions extends RequestOptions {
  rootId: string;
  relativePath?: string;
  limit?: number;
}

export interface FileProcessInput {
  root_id: string;
  relative_path: string;
}

export interface DocumentTableSummary {
  index: number;
  name: string;
  row_count: number;
  column_count: number;
  truncated: boolean;
}

export type UploadDocumentStatus =
  | 'uploading'
  | 'processing'
  | 'ready'
  | 'failed'
  | 'needs_ocr';

export interface UploadTableAnalysis {
  index: number;
  name: string;
  row_count: number;
  column_count: number;
  columns: string[];
  truncated: boolean;
}

export interface UploadDocumentAnalysis {
  title?: string;
  format?: string;
  extension?: string;
  size_bytes?: number;
  word_count?: number;
  char_count?: number;
  page_count?: number;
  language?: string | null;
  outline?: string[];
  tables?: UploadTableAnalysis[];
  table_columns?: Record<string, string[]>;
  warnings?: string[];
  needs_ocr?: boolean;
  duplicate?: boolean;
  duplicate_of?: string | null;
  local_only?: boolean;
  key_terms?: string[];
  local_summary?: string;
  chunk_count?: number;
  failures?: string[];
  [key: string]: unknown;
}

export interface DocumentChunkSummary {
  id: string;
  seq: number;
  locator_type: string;
  locator: string;
  locator_index: number | null;
  section: string | null;
  char_start: number;
  char_end: number;
  citation: string;
}

export interface ProcessedDocument {
  id: string;
  source?: 'root' | 'upload';
  root_id: string;
  root_available: boolean;
  relative_path: string;
  display_name: string;
  extension: string;
  media_type: string;
  size_bytes: number;
  source_modified_at: string | null;
  word_count: number;
  char_count: number;
  has_text: boolean;
  status:
    | 'processed'
    | 'processed_with_warnings'
    | UploadDocumentStatus;
  metadata: Record<string, unknown>;
  warnings: string[];
  table_count: number;
  table_summaries: DocumentTableSummary[];
  created_at: string;
  analysis?: UploadDocumentAnalysis | null;
  needs_ocr?: boolean;
  error_code?: string | null;
  error_message?: string | null;
  chunk_count?: number;
  content_hash?: string | null;
  updated_at?: string | null;
}

export interface DocumentTable {
  name: string;
  columns: string[];
  rows: string[][];
  row_count: number;
  column_count: number;
  truncated: boolean;
}

export interface ProcessedDocumentDetail extends ProcessedDocument {
  extracted_text: string;
  excerpt: string;
  tables: DocumentTable[];
  chunks?: DocumentChunkSummary[];
}

export interface ProcessFileResponse {
  document: ProcessedDocument;
}

export interface DocumentsResponse {
  documents: ProcessedDocument[];
  total: number;
}

export interface DocumentDetailResponse {
  document: ProcessedDocumentDetail;
}

export interface DocumentsListOptions extends RequestOptions {
  rootId?: string;
  limit?: number;
  offset?: number;
}

export interface DocumentSearchInput {
  query: string;
  document_ids?: string[] | null;
  limit?: number;
}

export interface DocumentSearchResult {
  document_id: string;
  display_name: string;
  relative_path: string;
  root_id: string;
  extension: string;
  snippet: string;
  offset: number;
  score: number;
  matched_terms: string[];
  created_at: string | null;
}

export interface DocumentSearchResponse {
  query: string;
  count: number;
  total_matches: number;
  results: DocumentSearchResult[];
}

export interface DocumentAnalysisBase {
  document_id: string;
  display_name: string;
  table_index: number;
  table_name: string;
  columns: string[];
  row_count: number;
  column_count: number;
  table_truncated: boolean;
}

export interface DocumentAnalysisPreview extends DocumentAnalysisBase {
  operation: 'preview';
  rows: string[][];
  returned_rows: number;
}

export interface DocumentColumnDescription {
  name: string;
  inferred_type: string;
  non_empty: number;
  empty: number;
  unique_count: number;
  top_values: Array<{ value: string; count: number }>;
  min: number | string | null;
  max: number | string | null;
  mean: number | null;
}

export interface DocumentAnalysisDescribe extends DocumentAnalysisBase {
  operation: 'describe';
  descriptions: DocumentColumnDescription[];
}

export interface DocumentAggregateGroup {
  group: string | null;
  value: number | null;
  row_count: number;
  skipped_non_numeric: number;
}

export interface DocumentAggregateFilter {
  column: string;
  value: string;
}

export type AggregateFunction = 'count' | 'sum' | 'avg' | 'min' | 'max';

export interface DocumentAnalysisAggregate extends DocumentAnalysisBase {
  operation: 'aggregate';
  function: AggregateFunction;
  column: string | null;
  group_by: string | null;
  filter: DocumentAggregateFilter | null;
  rows_considered: number;
  groups: DocumentAggregateGroup[];
}

export type DocumentAnalysisResponse =
  | DocumentAnalysisPreview
  | DocumentAnalysisDescribe
  | DocumentAnalysisAggregate;

export interface DocumentAnalyzeInput {
  document_id: string;
  operation?: 'preview' | 'describe' | 'aggregate';
  table_index?: number;
  column?: string | null;
  group_by?: string | null;
  function?: AggregateFunction;
  filter_column?: string | null;
  filter_value?: string | number | null;
  limit?: number;
}

export interface DocumentSummarizeInput {
  document_id: string;
  mode?: 'local' | 'external';
  focus?: string | null;
  confirm_external?: boolean;
  max_sentences?: number;
}

export interface DocumentSummaryResponse {
  document_id: string;
  display_name: string;
  mode: 'local' | 'external';
  summary: string;
  key_points: string[];
  focus: string | null;
  external_processing: boolean;
  consent_confirmed: boolean;
  sent_chars: number;
  document_chars: number;
  truncated: boolean;
  attribution: ModelAttribution | null;
  warnings?: string[];
  notice?: string;
}

export interface DocumentDeleteResponse {
  deleted: true;
  document_id: string;
  original_file_modified: false;
  stored_original_removed?: boolean;
  source?: 'root' | 'upload';
}

export interface UploadLibraryUsage {
  used_bytes: number;
  quota_bytes: number;
  max_file_bytes: number;
}

export interface UploadsListOptions extends RequestOptions {
  status?: UploadDocumentStatus;
  limit?: number;
  offset?: number;
}

export interface UploadsResponse {
  documents: ProcessedDocument[];
  total: number;
  library: UploadLibraryUsage;
}

export interface UploadDetailResponse {
  document: ProcessedDocumentDetail;
}

export interface UploadOutlineLocator {
  locator_type: string;
  locator: string;
  locator_index: number | null;
  section: string | null;
  citation: string;
}

export interface UploadOutlineResponse {
  document_id: string;
  display_name: string;
  status: string;
  outline: string[];
  locators: UploadOutlineLocator[];
  tables: UploadTableAnalysis[];
  warnings: string[];
  chunk_count: number;
  metadata: Record<string, unknown>;
}

export interface UploadChunkSearchInput {
  query: string;
  document_ids?: string[] | null;
  limit?: number;
}

export interface UploadChunkSearchResult {
  chunk_id: string;
  document_id: string;
  display_name: string;
  extension: string;
  chunk_index: number;
  locator_type: string;
  locator: string;
  locator_index: number | null;
  section: string | null;
  citation: string;
  snippet: string;
  score: number;
  char_start: number;
  char_end: number;
  matched_terms: string[];
}

export interface UploadChunkSearchResponse {
  query: string;
  count: number;
  total_matches: number;
  results: UploadChunkSearchResult[];
  search: string;
}

/* ---------- Phase 7: Google account integration ---------- */

export type GoogleServiceId =
  | 'gmail'
  | 'calendar'
  | 'classroom'
  | 'drive'
  | 'tasks';

export type GoogleWriteFeatureId =
  | 'gmail_draft'
  | 'gmail_send'
  | 'calendar_write'
  | 'drive_create'
  | 'drive_organize'
  | 'docs_write'
  | 'tasks_write';

export type GoogleServiceState =
  | 'not_configured'
  | 'disabled'
  | 'not_connected'
  | 'needs_consent'
  | 'needs_scope'
  | 'ready';

export interface GoogleAccount {
  email: string | null;
  sub: string | null;
}

export interface GoogleServiceWriteFeature {
  id: GoogleWriteFeatureId;
  enabled: boolean;
  scopes: string[];
  scope_descriptions: string[];
  missing_scopes: string[];
  requires_approval: boolean;
}

export interface GoogleWriteFeature extends GoogleServiceWriteFeature {
  service: GoogleServiceId;
  description: string;
  available: boolean;
  delete_enabled?: boolean;
}

export interface GoogleServiceStatus {
  id: GoogleServiceId;
  name: string;
  read_enabled: boolean;
  read_scopes: string[];
  read_scope_descriptions: string[];
  missing_read_scopes: string[];
  scopes_granted: boolean;
  write_features: GoogleServiceWriteFeature[];
  limitation: string;
  consent_granted: boolean;
  consent_required: boolean;
  read_available: boolean;
  state: GoogleServiceState;
}

export interface GoogleStatusResponse {
  enabled: boolean;
  configured: boolean;
  connected: boolean;
  account: GoogleAccount | null;
  expires_at: string | null;
  token_expired: boolean;
  token_store_error: boolean;
  needs_reauth: boolean;
  updated_at: string | null;
  can_connect: boolean;
  can_disconnect: boolean;
  redirect_uri: string;
  redirect_path: string;
  read_services: GoogleServiceId[];
  write_features: GoogleWriteFeature[];
  required_scopes: string[];
  granted_scopes: string[];
  missing_scopes: string[];
  scope_descriptions: Record<string, string>;
  consent_required: boolean;
  services: GoogleServiceStatus[];
  limitations: Record<string, string>;
  drive_delete_enabled: boolean;
  notice: string | null;
}

export interface GoogleOAuthStartResponse {
  authorization_url: string;
  scopes: string[];
  expires_in: number;
}

export interface GoogleDisconnectResponse {
  connected: boolean;
  local_tokens_deleted: boolean;
  revoked: boolean;
  revoke_status: string;
  message: string;
}

export interface GoogleConsentResponse {
  service: GoogleServiceId;
  consent_granted: boolean;
  consent_required: boolean;
}

export interface GoogleAuditAction {
  id: number;
  action: string;
  service: string;
  status: string;
  error_code: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface GoogleAuditResponse {
  actions: GoogleAuditAction[];
  total: number;
  limit: number;
  offset: number;
}

export interface GoogleAuditOptions extends RequestOptions {
  limit?: number;
  offset?: number;
  service?: GoogleServiceId | '';
}

export interface GoogleCheckResult {
  service: GoogleServiceId;
  ok: boolean;
  status: string;
  message: string;
  checked_at: string;
  error_code?: string | null;
}

/* ---------- Phase 8: system monitoring ---------- */

export type SystemMetricStatus = 'ok' | 'warning' | 'critical' | 'unavailable';

export interface SystemPlatformInfo {
  system: string;
  machine: string;
  is_raspberry_pi: boolean;
  model: string | null;
}

export interface SystemCpuInfo {
  available: boolean;
  usage_percent: number | null;
  cores: number | null;
  load_average: number[] | null;
  reason: string | null;
}

export interface SystemMemoryInfo {
  available: boolean;
  total_bytes: number | null;
  used_bytes: number | null;
  available_bytes: number | null;
  usage_percent: number | null;
  swap_total_bytes: number | null;
  swap_used_bytes: number | null;
  swap_usage_percent: number | null;
  reason: string | null;
}

export interface SystemDiskInfo {
  id: string;
  label: string;
  mount_path: string;
  exists: boolean;
  mounted: boolean;
  writable: boolean;
  available: boolean;
  status: SystemMetricStatus | string;
  total_bytes: number | null;
  used_bytes: number | null;
  free_bytes: number | null;
  usage_percent: number | null;
  reason: string | null;
}

export interface SystemTemperatureInfo {
  available: boolean;
  celsius: number | null;
  source: string | null;
  reason: string | null;
}

export interface SystemThrottlingInfo {
  available: boolean;
  raw: string | null;
  flags: string[];
  current: boolean | null;
  occurred: boolean | null;
  reason: string | null;
}

export interface SystemNetworkInterface {
  name: string;
  state: string;
  up: boolean;
}

export interface SystemNetworkInfo {
  available: boolean;
  interfaces: SystemNetworkInterface[];
  reason: string | null;
}

export interface SystemBackendInfo {
  status: string;
  version: string;
  started_at: string;
  uptime_seconds: number;
  bind_host: string;
  bind_port: number;
  database_ok: boolean;
  auth_configured: boolean;
  provider_configured: boolean;
  scheduler_enabled: boolean;
  reasons: string[];
}

export interface SystemServiceInfo {
  name: string;
  available: boolean;
  load_state: string | null;
  active_state: string | null;
  sub_state: string | null;
  unit_file_state: string | null;
  main_pid: number | null;
  active_enter_timestamp: string | null;
  active_exit_timestamp: string | null;
  restarts: number | null;
  reason: string | null;
}

export interface SystemDatabaseInfo {
  available: boolean;
  schema_version: number | null;
  expected_schema_version: number;
  size_bytes: number | null;
  reason: string | null;
}

export interface SystemBackupLatest {
  name: string;
  created_at: string;
  size_bytes: number;
  age_seconds: number;
  checksum_present: boolean;
}

export interface SystemBackupsInfo {
  available: boolean;
  status: string;
  count: number;
  latest: SystemBackupLatest | null;
  stale_after_hours: number;
  reason: string | null;
}

export interface SystemWakeWordInfo {
  implemented: boolean;
  enabled: boolean;
  listening: boolean;
  status: string;
  reason: string;
  candidate: string;
  extension_point: string;
  evaluation_document: string;
}

export interface SystemRestartInfo {
  allowed: boolean;
  requires_confirmation: boolean;
  service: string;
  reason: string;
  manual_command: string;
}

export interface SystemStatusResponse {
  generated_at: string;
  stale_after_seconds: number;
  platform: SystemPlatformInfo;
  cpu: SystemCpuInfo;
  memory: SystemMemoryInfo;
  disks: SystemDiskInfo[];
  temperature: SystemTemperatureInfo;
  throttling: SystemThrottlingInfo;
  network: SystemNetworkInfo;
  backend: SystemBackendInfo;
  service: SystemServiceInfo;
  database: SystemDatabaseInfo;
  backups: SystemBackupsInfo;
  wake_word: SystemWakeWordInfo;
  restart: SystemRestartInfo;
}

export interface Space {
  id: string;
  name: string;
  instructions: string;
  created_at: string;
  updated_at: string;
}

export interface SpaceInput {
  name: string;
  instructions?: string;
}

export interface SpaceListResponse {
  spaces: Space[];
}

export interface SpaceResponse {
  space: Space;
}

export interface CaptureSettings {
  gmail_enabled: boolean;
  drive_enabled: boolean;
}

export interface CaptureStatusResponse {
  enabled: CaptureSettings;
  gmail_available: boolean;
  drive_available: boolean;
  gmail_label: string;
  drive_folder: string;
  min_poll_interval_seconds: number;
  auto_accept: false;
}

export interface CapturePollInput {
  source?: 'gmail' | 'drive';
}

export interface CaptureSourceResult {
  source: string;
  enabled?: boolean;
  captured: number;
  skipped?: number;
  folder_found?: boolean;
  error?: string;
}

export interface CapturePollResponse {
  captured: number;
  sources: CaptureSourceResult[];
}

export interface InboxItem {
  id: string;
  source: 'gmail' | 'drive';
  space_id: string | null;
  title: string;
  summary: string;
  status: 'new' | 'accepted' | 'dismissed';
  created_at: string;
  updated_at: string;
}

export interface InboxListOptions extends RequestOptions {
  status?: InboxItem['status'];
  source?: InboxItem['source'];
  limit?: number;
  offset?: number;
}

export interface InboxListResponse {
  items: InboxItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface BriefingItem {
  id: string;
  kind: 'task_deadline' | 'calendar_event';
  ref_id: string;
  title: string;
  body: string;
  due_at: string;
  deliver_at: string;
  status: 'pending' | 'delivered' | 'dismissed';
  created_at: string;
  delivered_at: string | null;
}

export interface BriefingItemsResponse {
  briefings: BriefingItem[];
  total: number;
  limit: number;
  offset: number;
}

export type NotificationPriority = 'low' | 'normal' | 'urgent';

export type NotificationStatus = 'unread' | 'read' | 'dismissed';

export type NotificationChannelState =
  | 'pending'
  | 'held'
  | 'delivered'
  | 'skipped'
  | 'failed';

export interface AthenaNotification {
  id: string;
  kind: string;
  title: string;
  body: string;
  priority: NotificationPriority;
  action_label: string | null;
  action_target: string | null;
  status: NotificationStatus;
  channel_state: NotificationChannelState;
  deliver_at: string;
  created_at: string;
  updated_at: string;
  delivered_at: string | null;
  read_at: string | null;
}

export interface NotificationListOptions extends RequestOptions {
  status?: NotificationStatus;
  limit?: number;
  offset?: number;
}

export interface NotificationListResponse {
  notifications: AthenaNotification[];
  total: number;
  unread_count: number;
  limit: number;
  offset: number;
}

export interface NotificationReadAllResponse {
  updated: number;
}

export interface PushSubscriptionSummary {
  id: string;
  label: string;
  created_at: string;
  updated_at: string;
  last_success_at: string | null;
  last_failure_at: string | null;
  failure_count: number;
}

export interface PushNotificationStatusResponse {
  configured: boolean;
  public_key: string | null;
  subscriptions: PushSubscriptionSummary[];
  max_subscriptions: number;
}

export interface PushSubscriptionKeys {
  p256dh: string;
  auth: string;
}

export interface PushSubscriptionInput {
  endpoint: string;
  expiration_time: number | null;
  keys: PushSubscriptionKeys;
  label?: string | null;
}

export interface PushSubscriptionRegisterResponse {
  subscription: PushSubscriptionSummary;
}

export interface PushSubscriptionRemoveResponse {
  removed: boolean;
  subscription_id: string;
}

export interface PushNotificationTestResponse {
  delivered: number;
  failed: number;
  removed: number;
}

export interface UploadedImage {
  id: string;
  mime_type: 'image/png' | 'image/jpeg';
  bytes: number;
  expires_at: string;
}

export interface ImageUploadResponse {
  image: UploadedImage;
  vision_available: boolean;
  vision_hint?: string;
}

export type ActivityUndoState = 'none' | 'available' | 'used' | 'expired' | 'failed';

export interface ActivityEntry {
  id: string;
  kind: string;
  action: string;
  target_type: string;
  target_id: string | null;
  summary: string;
  undoable: boolean;
  undo_state: ActivityUndoState | string;
  source: string;
  expires_at: string | null;
  created_at: string;
  undone_at: string | null;
}

export interface ActivityListOptions extends RequestOptions {
  limit?: number;
  offset?: number;
}

export interface ActivityListResponse {
  activity: ActivityEntry[];
  total: number;
}

export interface ActivityUndoResponse {
  activity: ActivityEntry;
}

export interface TrustRuleResponse {
  trust_rule: {
    tool_name: string;
    created_at?: string;
  };
  trusted_tools: string[];
  trust_offers: TrustOffer[];
}

export interface TrustRevokeResponse {
  removed: boolean;
  tool_name: string;
  trusted_tools: string[];
  trust_offers: TrustOffer[];
}

export interface PermissionProviderSummary {
  name: string;
  configured: boolean;
}

export interface PermissionSearchSummary {
  provider: string;
  configured: boolean;
  order: string[];
  providers: {
    tavily: boolean;
    exa: boolean;
    searxng: boolean;
    brave: boolean;
  };
}

export interface PermissionGoogleReadService {
  id: string;
  enabled: boolean;
  available: boolean;
}

export interface PermissionGoogleWriteFeature {
  id: string;
  service: string;
  enabled: boolean;
  available: boolean;
}

export interface PermissionGoogleSummary {
  enabled: boolean;
  configured: boolean;
  connected: boolean;
  needs_reauth: boolean;
  read_services: PermissionGoogleReadService[];
  write_features: PermissionGoogleWriteFeature[];
}

export interface PermissionSummary {
  auth_configured: boolean;
  provider: PermissionProviderSummary;
  search: PermissionSearchSummary;
  google: PermissionGoogleSummary;
  telegram: { configured: boolean };
  voice: {
    enabled: boolean;
    stt_configured: boolean;
    tts_configured: boolean;
  };
  capture: {
    gmail_enabled: boolean;
    drive_enabled: boolean;
  };
  drive_delete_enabled: boolean;
  notifications: {
    telegram_configured: boolean;
  };
}

export interface MessageContextResponse {
  context: MessageContext;
}

export interface AthenaApi {
  readonly mode: DashboardMode;
  getHealth(options?: RequestOptions): Promise<HealthResponse>;
  getReadiness(options?: RequestOptions): Promise<ReadyResponse>;
  getSession(options?: RequestOptions): Promise<SessionResponse>;
  login(
    password: string,
    options?: RequestOptions,
    deviceName?: string,
  ): Promise<SessionResponse>;
  logout(options?: RequestOptions): Promise<LogoutResponse>;
  listDevices?(options?: RequestOptions): Promise<DevicesResponse>;
  renameDevice?(
    deviceId: string,
    deviceName: string,
    options?: RequestOptions,
  ): Promise<RenameDeviceResponse>;
  revokeDevice?(
    deviceId: string,
    options?: RequestOptions,
  ): Promise<RevokeDeviceResponse>;
  revokeOtherDevices?(
    options?: RequestOptions,
  ): Promise<RevokeOtherDevicesResponse>;
  listConversations(options?: RequestOptions): Promise<Conversation[]>;
  searchConversations?(
    options: ConversationSearchOptions,
  ): Promise<ConversationSearchResponse>;
  createConversation(
    title?: string,
    options?: CreateConversationOptions,
  ): Promise<Conversation>;
  listSpaces?(options?: RequestOptions): Promise<Space[]>;
  createSpace?(input: SpaceInput, options?: RequestOptions): Promise<Space>;
  updateSpace?(
    spaceId: string,
    input: Partial<SpaceInput>,
    options?: RequestOptions,
  ): Promise<Space>;
  deleteSpace?(
    spaceId: string,
    options?: RequestOptions,
  ): Promise<{ deleted: true; id: string }>;
  setConversationSpace?(
    conversationId: string,
    spaceId: string | null,
    options?: RequestOptions,
  ): Promise<Conversation>;
  getCaptureStatus?(options?: RequestOptions): Promise<CaptureStatusResponse>;
  updateCaptureSettings?(
    input: Partial<CaptureSettings>,
    options?: RequestOptions,
  ): Promise<CaptureStatusResponse>;
  pollCapture?(
    input: CapturePollInput,
    options?: RequestOptions,
  ): Promise<CapturePollResponse>;
  listInbox?(
    options?: InboxListOptions,
  ): Promise<InboxListResponse>;
  updateInboxItem?(
    itemId: string,
    status: InboxItem['status'],
    options?: RequestOptions,
  ): Promise<InboxItem>;
  listBriefingItems?(
    options?: RequestOptions & { status?: BriefingItem['status'] },
  ): Promise<BriefingItemsResponse>;
  refreshBriefingItems?(options?: RequestOptions): Promise<Record<string, unknown>>;
  dismissBriefingItem?(
    briefingId: string,
    options?: RequestOptions,
  ): Promise<BriefingItem>;
  listNotifications?(
    options?: NotificationListOptions,
  ): Promise<NotificationListResponse>;
  markNotificationRead?(
    notificationId: string,
    options?: RequestOptions,
  ): Promise<AthenaNotification>;
  dismissNotification?(
    notificationId: string,
    options?: RequestOptions,
  ): Promise<AthenaNotification>;
  markAllNotificationsRead?(
    options?: RequestOptions,
  ): Promise<NotificationReadAllResponse>;
  getPushNotificationStatus?(
    options?: RequestOptions,
  ): Promise<PushNotificationStatusResponse>;
  registerPushSubscription?(
    input: PushSubscriptionInput,
    options?: RequestOptions,
  ): Promise<PushSubscriptionRegisterResponse>;
  removePushSubscription?(
    subscriptionId: string,
    options?: RequestOptions,
  ): Promise<PushSubscriptionRemoveResponse>;
  sendPushTestNotification?(
    options?: RequestOptions,
  ): Promise<PushNotificationTestResponse>;
  listActivity?(
    options?: ActivityListOptions,
  ): Promise<ActivityListResponse>;
  undoActivity?(
    activityId: string,
    options?: RequestOptions,
  ): Promise<ActivityUndoResponse>;
  getPermissions?(options?: RequestOptions): Promise<PermissionSummary>;
  getSettingsOverview?(
    options?: RequestOptions,
  ): Promise<SettingsOverviewResponse>;
  updatePreferences?(
    preferences: UserPreferences,
    options?: RequestOptions,
  ): Promise<PreferencesResponse>;
  getStyleNotes?(options?: RequestOptions): Promise<StyleNotesResponse>;
  saveStyleNotes?(
    notes: string[],
    options?: RequestOptions,
  ): Promise<StyleNotesResponse>;
  dismissChecklist?(options?: RequestOptions): Promise<ChecklistResponse>;
  restoreChecklist?(options?: RequestOptions): Promise<ChecklistResponse>;
  completeOnboarding?(options?: RequestOptions): Promise<ChecklistResponse>;
  confirmTimezone?(options?: RequestOptions): Promise<TimezoneConfirmResponse>;
  clearSearchCache?(
    options?: RequestOptions,
  ): Promise<SearchCacheClearResponse>;
  testProviderFromSettings?(
    modelKey: string,
    options?: RequestOptions,
  ): Promise<ProviderTestResult>;
  addTrustRule?(
    toolName: string,
    options?: RequestOptions,
  ): Promise<TrustRuleResponse>;
  removeTrustRule?(
    toolName: string,
    options?: RequestOptions,
  ): Promise<TrustRevokeResponse>;
  getMessageContext?(
    conversationId: string,
    messageId: string,
    options?: RequestOptions,
  ): Promise<MessageContext>;
  uploadImage?(
    data: Blob | ArrayBuffer | Uint8Array,
    mimeType: string,
    options?: RequestOptions,
  ): Promise<ImageUploadResponse>;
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
  getDraft?(
    conversationId: string,
    options?: RequestOptions,
  ): Promise<ConversationDraft | null>;
  saveDraft?(
    conversationId: string,
    content: string,
    options?: RequestOptions,
  ): Promise<ConversationDraft | null>;
  getUiState?(options?: RequestOptions): Promise<UiState>;
  saveUiState?(state: UiState, options?: RequestOptions): Promise<UiState>;
  cancelMessageGeneration?(
    conversationId: string,
    messageId: string,
    options?: RequestOptions,
  ): Promise<{ cancelled: boolean }>;
  reattachMessageEvents?(
    conversationId: string,
    messageId: string,
    options: MessageEventsOptions,
  ): Promise<void>;
  streamVoiceTurn(options: StreamVoiceTurnOptions): Promise<void>;
  cancelVoiceSession(
    sessionId: string,
    options?: RequestOptions,
  ): Promise<VoiceCancelResponse>;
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
  getCustomProvider(options?: RequestOptions): Promise<CustomProviderInfo>;
  saveCustomProvider(
    input: CustomProviderInput,
    options?: RequestOptions,
  ): Promise<CustomProviderInfo>;
  removeCustomProvider(options?: RequestOptions): Promise<CustomProviderInfo>;
  fetchCustomProviderModels(
    input: CustomProviderFetchModelsInput,
    options?: RequestOptions,
  ): Promise<CustomProviderFetchModelsResponse>;
  createCustomProviderConnection(
    input: CustomProviderConnectionCreateInput,
    options?: RequestOptions,
  ): Promise<CustomProviderInfo>;
  updateCustomProviderConnection(
    connectionId: string,
    input: CustomProviderConnectionUpdateInput,
    options?: RequestOptions,
  ): Promise<CustomProviderInfo>;
  removeCustomProviderConnection(
    connectionId: string,
    options?: RequestOptions,
  ): Promise<CustomProviderInfo>;
  addCustomProviderModels(
    connectionId: string,
    input: CustomProviderModelsAddInput,
    options?: RequestOptions,
  ): Promise<CustomProviderInfo>;
  updateCustomProviderModel(
    modelKey: string,
    input: CustomProviderModelUpdateInput,
    options?: RequestOptions,
  ): Promise<CustomProviderInfo>;
  removeCustomProviderModel(
    modelKey: string,
    options?: RequestOptions,
  ): Promise<CustomProviderInfo>;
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
  listTasks(options?: TaskListOptions): Promise<TaskListResponse>;
  createTask(input: TaskCreateInput, options?: RequestOptions): Promise<TaskItem>;
  updateTask(
    taskId: string,
    input: TaskUpdateInput,
    options?: RequestOptions,
  ): Promise<TaskItem>;
  completeTask(taskId: string, options?: RequestOptions): Promise<TaskItem>;
  archiveTask(taskId: string, options?: RequestOptions): Promise<TaskItem>;
  listReminders(options?: ReminderListOptions): Promise<ReminderListResponse>;
  createReminder(
    input: ReminderCreateInput,
    options?: RequestOptions,
  ): Promise<Reminder>;
  cancelReminder(
    reminderId: string,
    options?: RequestOptions,
  ): Promise<Reminder>;
  getDailyBriefing(options?: BriefingOptions): Promise<Briefing>;
  getWeeklyBriefing(options?: BriefingOptions): Promise<Briefing>;
  getResearchStatus(options?: RequestOptions): Promise<ResearchStatusResponse>;
  getSearchUsage(options?: RequestOptions): Promise<SearchUsageResponse>;
  researchAsk(
    input: ResearchAskInput,
    options: ResearchAskOptions,
  ): Promise<void>;
  researchSearch(
    input: ResearchSearchInput,
    options?: RequestOptions,
  ): Promise<ResearchSearchResponse>;
  researchRead(url: string, options?: RequestOptions): Promise<ResearchReadResponse>;
  listResearchSources(
    options?: ResearchSourcesOptions,
  ): Promise<ResearchSourcesResponse>;
  getResearchSource(
    sourceId: string,
    options?: RequestOptions,
  ): Promise<ResearchSourceResponse>;
  synthesizeResearch(
    input: ResearchSynthesizeInput,
    options?: RequestOptions,
  ): Promise<ResearchSynthesisResponse>;
  listResearchRuns(
    options?: ResearchRunsOptions,
  ): Promise<ResearchRunsResponse>;
  getResearchRun(
    runId: string,
    options?: RequestOptions,
  ): Promise<ResearchRunResponse>;
  listFileRoots(options?: RequestOptions): Promise<FileRootsResponse>;
  listFiles(options: FileListOptions): Promise<FileListResponse>;
  processFile(
    input: FileProcessInput,
    options?: RequestOptions,
  ): Promise<ProcessFileResponse>;
  listDocuments(options?: DocumentsListOptions): Promise<DocumentsResponse>;
  getDocument(
    documentId: string,
    options?: RequestOptions,
  ): Promise<DocumentDetailResponse>;
  searchDocuments(
    input: DocumentSearchInput,
    options?: RequestOptions,
  ): Promise<DocumentSearchResponse>;
  analyzeDocument(
    input: DocumentAnalyzeInput,
    options?: RequestOptions,
  ): Promise<DocumentAnalysisResponse>;
  summarizeDocument(
    input: DocumentSummarizeInput,
    options?: RequestOptions,
  ): Promise<DocumentSummaryResponse>;
  deleteDocument(
    documentId: string,
    confirm: boolean,
    options?: RequestOptions,
  ): Promise<DocumentDeleteResponse>;
  uploadDocument(
    file: File,
    options?: RequestOptions,
  ): Promise<UploadDetailResponse & { deduplicated: boolean }>;
  listUploads(options?: UploadsListOptions): Promise<UploadsResponse>;
  getUpload(
    documentId: string,
    options?: RequestOptions,
  ): Promise<UploadDetailResponse>;
  getUploadOutline(
    documentId: string,
    options?: RequestOptions,
  ): Promise<UploadOutlineResponse>;
  searchUploads?(
    input: UploadChunkSearchInput,
    options?: RequestOptions,
  ): Promise<UploadChunkSearchResponse>;
  getGoogleStatus(options?: RequestOptions): Promise<GoogleStatusResponse>;
  startGoogleOAuth(options?: RequestOptions): Promise<GoogleOAuthStartResponse>;
  disconnectGoogle(options?: RequestOptions): Promise<GoogleDisconnectResponse>;
  updateGoogleConsent(
    service: GoogleServiceId,
    granted: boolean,
    options?: RequestOptions,
  ): Promise<GoogleConsentResponse>;
  getGoogleAudit(options?: GoogleAuditOptions): Promise<GoogleAuditResponse>;
  checkGoogleService(
    service: GoogleServiceId,
    options?: RequestOptions,
  ): Promise<GoogleCheckResult>;
  getSystemStatus(options?: RequestOptions): Promise<SystemStatusResponse>;
  getToolPolicy(options?: RequestOptions): Promise<ToolPolicy>;
  listToolApprovals(options?: RequestOptions): Promise<ToolApprovalListResponse>;
  getToolApproval(
    approvalId: string,
    options?: RequestOptions,
  ): Promise<ToolApproval>;
  approveToolApproval(
    approvalId: string,
    options?: RequestOptions,
  ): Promise<ToolApprovalActionResponse>;
  rejectToolApproval(
    approvalId: string,
    options?: RequestOptions,
  ): Promise<ToolApprovalActionResponse>;
  executeToolApproval(
    approvalId: string,
    options?: RequestOptions,
  ): Promise<ToolApprovalActionResponse>;
}
