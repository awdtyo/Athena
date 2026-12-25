import type {
  ActivityListOptions,
  ActivityListResponse,
  ActivityUndoResponse,
  AggregateFunction,
  AthenaApi,
  AthenaNotification,
  Briefing,
  AuthDevice,
  BriefingOptions,
  BriefingItem,
  BriefingItemsResponse,
  CapturePollInput,
  CapturePollResponse,
  CaptureSettings,
  CaptureStatusResponse,
  ChatStreamEvent,
  Conversation,
  ConversationDraft,
  ConversationSearchOptions,
  ConversationSearchResponse,
  ConversationSearchResult,
  CreateConversationOptions,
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
  DocumentColumnDescription,
  DocumentDeleteResponse,
  DocumentDetailResponse,
  DocumentSearchInput,
  DocumentSearchResponse,
  DocumentsListOptions,
  DocumentsResponse,
  DocumentSummarizeInput,
  DocumentSummaryResponse,
  DevicesResponse,
  RenameDeviceResponse,
  RevokeDeviceResponse,
  RevokeOtherDevicesResponse,
  FileListOptions,
  FileListResponse,
  FileProcessInput,
  FileRootsResponse,
  FileEntry,
  FileRoot,
  GoogleAccount,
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
  MemoryStatus,
  MemoryUpdateInput,
  Message,
  MessageContext,
  MessageEventsOptions,
  ModelAttribution,
  ModelHealth,
  ModelInfo,
  ModelTestResult,
  ProviderTestResult,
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
  PreferencesResponse,
  ProcessedDocument,
  ProcessedDocumentDetail,
  ProcessFileResponse,
  UploadChunkSearchInput,
  UploadChunkSearchResponse,
  UploadDetailResponse,
  UploadOutlineResponse,
  UploadsListOptions,
  UploadsResponse,
  ProviderInfo,
  ReadyResponse,
  Reminder,
  ReminderCreateInput,
  ReminderListOptions,
  ReminderListResponse,
  RequestOptions,
  ResearchAskInput,
  ResearchAskOptions,
  ResearchAskProgressEvent,
  ResearchAskResponse,
  ResearchAskStreamEvent,
  ResearchFilterInput,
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
  ResearchSynthesisResponse,
  RoutingMode,
  RoutingModeState,
  SearchCacheClearResponse,
  SearchCacheStats,
  SearchCircuitState,
  SearchProviderUsage,
  SearchUsageResponse,
  SessionResponse,
  SettingsOverviewResponse,
  SetupChecklist,
  StyleNotesResponse,
  UserPreferences,
  ChecklistResponse,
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
  TimezoneConfirmResponse,
  ToolApproval,
  ToolApprovalActionResponse,
  ToolApprovalListResponse,
  ToolPolicy,
  TrustRevokeResponse,
  TrustRuleResponse,
  UiState,
  UploadedImage,
  VoiceCancelResponse,
  VoiceReadinessCheck,
  VoiceStreamEvent,
} from './types';
import { ApiError, createAbortError, isAbortError, toApiError } from './errors';
import {
  isActivityListResponse,
  isActivityUndoResponse,
  isMessage,
  isMessageContext,
  isPermissionSummary,
  isToolApprovalActionResponse,
  isToolApprovalListResponse,
  isToolPolicy,
  isTrustRevokeResponse,
  isTrustRuleResponse,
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
  'assistant_inferred',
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

function isSpace(value: unknown): value is Space {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.name) &&
    isString(value.instructions) &&
    isString(value.created_at) &&
    isString(value.updated_at)
  );
}

function isCaptureStatus(value: unknown): value is CaptureStatusResponse {
  return (
    isRecord(value) &&
    isRecord(value.enabled) &&
    typeof value.enabled.gmail_enabled === 'boolean' &&
    typeof value.enabled.drive_enabled === 'boolean' &&
    typeof value.gmail_available === 'boolean' &&
    typeof value.drive_available === 'boolean' &&
    isString(value.gmail_label) &&
    isString(value.drive_folder) &&
    typeof value.min_poll_interval_seconds === 'number' &&
    value.auto_accept === false
  );
}

function isInboxItem(value: unknown): value is InboxItem {
  return (
    isRecord(value) &&
    isString(value.id) &&
    (value.source === 'gmail' || value.source === 'drive') &&
    isNullableString(value.space_id) &&
    isString(value.title) &&
    isString(value.summary) &&
    (value.status === 'new' ||
      value.status === 'accepted' ||
      value.status === 'dismissed') &&
    isString(value.created_at) &&
    isString(value.updated_at)
  );
}

function isBriefingItem(value: unknown): value is BriefingItem {
  return (
    isRecord(value) &&
    isString(value.id) &&
    (value.kind === 'task_deadline' || value.kind === 'calendar_event') &&
    isString(value.ref_id) &&
    isString(value.title) &&
    isString(value.body) &&
    isString(value.due_at) &&
    isString(value.deliver_at) &&
    (value.status === 'pending' ||
      value.status === 'delivered' ||
      value.status === 'dismissed') &&
    isString(value.created_at) &&
    isNullableString(value.delivered_at)
  );
}

function isAthenaNotification(value: unknown): value is AthenaNotification {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.kind) &&
    isString(value.title) &&
    isString(value.body) &&
    (value.priority === 'low' ||
      value.priority === 'normal' ||
      value.priority === 'urgent') &&
    isNullableString(value.action_label) &&
    isNullableString(value.action_target) &&
    (value.status === 'unread' ||
      value.status === 'read' ||
      value.status === 'dismissed') &&
    (value.channel_state === 'pending' ||
      value.channel_state === 'held' ||
      value.channel_state === 'delivered' ||
      value.channel_state === 'skipped' ||
      value.channel_state === 'failed') &&
    isString(value.deliver_at) &&
    isString(value.created_at) &&
    isString(value.updated_at) &&
    isNullableString(value.delivered_at) &&
    isNullableString(value.read_at)
  );
}

function isPushSubscriptionSummary(
  value: unknown,
): value is PushSubscriptionSummary {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.label) &&
    isString(value.created_at) &&
    isString(value.updated_at) &&
    isNullableString(value.last_success_at) &&
    isNullableString(value.last_failure_at) &&
    typeof value.failure_count === 'number' &&
    Number.isFinite(value.failure_count)
  );
}

function isPushNotificationStatusResponse(
  value: unknown,
): value is PushNotificationStatusResponse {
  return (
    isRecord(value) &&
    typeof value.configured === 'boolean' &&
    isNullableString(value.public_key) &&
    Array.isArray(value.subscriptions) &&
    value.subscriptions.every(isPushSubscriptionSummary) &&
    typeof value.max_subscriptions === 'number' &&
    Number.isFinite(value.max_subscriptions)
  );
}

function isUploadedImage(value: unknown): value is UploadedImage {
  return (
    isRecord(value) &&
    isString(value.id) &&
    (value.mime_type === 'image/png' || value.mime_type === 'image/jpeg') &&
    typeof value.bytes === 'number' &&
    isString(value.expires_at)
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

function isProviderTestResult(value: unknown): value is ProviderTestResult {
  return (
    isRecord(value) &&
    !('sample' in value) &&
    isString(value.model_key) &&
    typeof value.ok === 'boolean' &&
    isNullableString(value.code) &&
    isString(value.message) &&
    typeof value.latency_ms === 'number' &&
    isFiniteNumber(value.latency_ms) &&
    isString(value.quota) &&
    isModelHealth(value.health)
  );
}

function isNonNegativeFiniteNumber(value: unknown): value is number {
  return (
    typeof value === 'number' && Number.isFinite(value) && value >= 0
  );
}

function isUserPreferences(value: unknown): value is UserPreferences {
  return (
    isRecord(value) &&
    (value.default_view === 'today' || value.default_view === 'chat') &&
    typeof value.compact_mode === 'boolean'
  );
}

function isSearchCacheStats(value: unknown): value is SearchCacheStats {
  return (
    isRecord(value) &&
    isNonNegativeFiniteNumber(value.entries) &&
    isNonNegativeFiniteNumber(value.size_chars) &&
    isNonNegativeFiniteNumber(value.hits)
  );
}

function isSetupChecklistGroup(value: unknown): boolean {
  return value === 'required' || value === 'recommended' || value === 'optional';
}

function isSetupChecklistAction(value: unknown): boolean {
  return (
    isRecord(value) &&
    (value.kind === 'navigate' ||
      value.kind === 'focus' ||
      value.kind === 'command') &&
    isString(value.target)
  );
}

function isNonNegativeInteger(value: unknown): value is number {
  return (
    typeof value === 'number' &&
    Number.isInteger(value) &&
    value >= 0
  );
}

function isSetupChecklist(value: unknown): value is SetupChecklist {
  return (
    isRecord(value) &&
    Array.isArray(value.items) &&
    value.items.every(
      (item) =>
        isRecord(item) &&
        isString(item.id) &&
        isString(item.label) &&
        isString(item.description) &&
        isSetupChecklistGroup(item.group) &&
        typeof item.complete === 'boolean' &&
        typeof item.optional === 'boolean' &&
        typeof item.step === 'number' &&
        Number.isFinite(item.step) &&
        isSetupChecklistAction(item.action) &&
        isString(item.detail),
    ) &&
    typeof value.dismissed === 'boolean' &&
    typeof value.onboarding_completed === 'boolean' &&
    (value.onboarding_completed_at === null ||
      isString(value.onboarding_completed_at)) &&
    isNonNegativeInteger(value.onboarding_version) &&
    isNonNegativeInteger(value.onboarding_current_version) &&
    typeof value.required_complete === 'boolean' &&
    typeof value.ready === 'boolean' &&
    isNonNegativeInteger(value.completed_count) &&
    isNonNegativeInteger(value.total_count) &&
    isNonNegativeInteger(value.required_remaining)
  );
}

function isSettingsOverviewResponse(
  value: unknown,
): value is SettingsOverviewResponse {
  return (
    isRecord(value) &&
    isUserPreferences(value.preferences) &&
    isStringArray(value.style_notes) &&
    isSetupChecklist(value.checklist) &&
    isSearchCacheStats(value.search_cache)
  );
}

function isCustomProviderConnectionInfo(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.name) &&
    isString(value.base_url) &&
    typeof value.api_key_configured === 'boolean' &&
    typeof value.model_count === 'number' &&
    isString(value.created_at) &&
    isString(value.updated_at)
  );
}

function isCustomProviderModelInfo(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.key) &&
    isString(value.connection_id) &&
    isString(value.model_id) &&
    isString(value.label) &&
    typeof value.timeout_seconds === 'number' &&
    Number.isFinite(value.timeout_seconds) &&
    typeof value.supports_tool_calling === 'boolean' &&
    isString(value.created_at) &&
    isString(value.updated_at)
  );
}

function isCustomProviderInfo(value: unknown): value is CustomProviderInfo {
  return (
    isRecord(value) &&
    typeof value.configured === 'boolean' &&
    isString(value.provider_id) &&
    isString(value.model_key) &&
    Array.isArray(value.connections) &&
    value.connections.every(isCustomProviderConnectionInfo) &&
    Array.isArray(value.models) &&
    value.models.every(isCustomProviderModelInfo) &&
    isNullableString(value.label) &&
    isNullableString(value.base_url) &&
    isNullableString(value.model_id) &&
    (value.timeout_seconds === null ||
      (typeof value.timeout_seconds === 'number' &&
        Number.isFinite(value.timeout_seconds))) &&
    typeof value.supports_tool_calling === 'boolean' &&
    typeof value.api_key_configured === 'boolean' &&
    isNullableString(value.updated_at)
  );
}

function isCustomProviderFetchModelsResponse(
  value: unknown,
): value is CustomProviderFetchModelsResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.models) &&
    value.models.every(isString)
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

function isConversationSearchResult(
  value: unknown,
): value is ConversationSearchResult {
  return (
    isRecord(value) &&
    isString(value.conversation_id) &&
    isString(value.conversation_title) &&
    isString(value.snippet) &&
    isNullableString(value.anchor_message_id) &&
    isString(value.role_label) &&
    typeof value.seq === 'number' &&
    Number.isFinite(value.seq) &&
    typeof value.score === 'number' &&
    Number.isFinite(value.score) &&
    isString(value.created_at) &&
    isString(value.updated_at)
  );
}

function isConversationSearchResponse(
  value: unknown,
): value is ConversationSearchResponse {
  return (
    isRecord(value) &&
    isString(value.query) &&
    Array.isArray(value.results) &&
    value.results.every(isConversationSearchResult) &&
    typeof value.total === 'number' &&
    typeof value.returned === 'number' &&
    typeof value.has_more === 'boolean' &&
    (value.search_mode === 'keyword' || value.search_mode === 'hybrid')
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
    isRecord(value) &&
    value.authenticated === true &&
    isString(value.expires_at) &&
    (value.device_id === undefined ||
      value.device_id === null ||
      isString(value.device_id))
  );
}

function isAuthDevice(value: unknown): value is AuthDevice {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.name) &&
    isString(value.user_agent_summary) &&
    (value.ip_prefix === null || isString(value.ip_prefix)) &&
    isString(value.created_at) &&
    isString(value.last_seen_at) &&
    isString(value.expires_at) &&
    typeof value.current === 'boolean'
  );
}

const TASK_STATUSES: readonly TaskItem['status'][] = [
  'open',
  'in_progress',
  'done',
  'archived',
];
const TASK_PRIORITIES: readonly TaskItem['priority'][] = [
  'low',
  'medium',
  'high',
  'urgent',
];
const REMINDER_RECURRENCES: readonly Reminder['recurrence'][] = [
  'none',
  'daily',
  'weekly',
  'monthly',
];
const REMINDER_STATUSES: readonly Reminder['status'][] = [
  'pending',
  'delivered',
  'cancelled',
];
const RESEARCH_SOURCE_STATUSES: readonly ResearchSource['status'][] = [
  'unverified',
  'fetched',
  'failed',
];
const RESEARCH_MODES: readonly ResearchAskResponse['mode'][] = [
  'quick',
  'standard',
  'deep',
];
const RESEARCH_PROGRESS_STAGES: readonly ResearchAskProgressEvent['stage'][] = [
  'planning',
  'searching',
  'reading',
  'checking_gaps',
  'writing',
];
const RESEARCH_RUN_STATUSES: readonly ResearchRunSummary['status'][] = [
  'running',
  'completed',
  'failed',
  'cancelled',
];
const AGGREGATE_FUNCTIONS: readonly AggregateFunction[] = [
  'count',
  'sum',
  'avg',
  'min',
  'max',
];

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function isNullableNumber(value: unknown): value is number | null {
  return value === null || isFiniteNumber(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(isString);
}

function isTaskItem(value: unknown): value is TaskItem {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.title) &&
    isString(value.description) &&
    isString(value.status) &&
    (TASK_STATUSES as readonly string[]).includes(value.status) &&
    isString(value.priority) &&
    (TASK_PRIORITIES as readonly string[]).includes(value.priority) &&
    isNullableString(value.due_at) &&
    isString(value.source) &&
    isString(value.created_at) &&
    isString(value.updated_at) &&
    isNullableString(value.completed_at) &&
    isNullableString(value.archived_at)
  );
}

function isTaskListResponse(value: unknown): value is TaskListResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.tasks) &&
    value.tasks.every(isTaskItem) &&
    isFiniteNumber(value.total)
  );
}

function isReminder(value: unknown): value is Reminder {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.title) &&
    isString(value.note) &&
    isString(value.remind_at) &&
    isString(value.timezone) &&
    isString(value.recurrence) &&
    (REMINDER_RECURRENCES as readonly string[]).includes(value.recurrence) &&
    isString(value.status) &&
    (REMINDER_STATUSES as readonly string[]).includes(value.status) &&
    isNullableString(value.task_id) &&
    isString(value.source) &&
    isString(value.created_at) &&
    isString(value.updated_at) &&
    isNullableString(value.last_fired_at) &&
    isNullableString(value.delivered_at) &&
    isFiniteNumber(value.fire_count)
  );
}

function isReminderListResponse(value: unknown): value is ReminderListResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.reminders) &&
    value.reminders.every(isReminder) &&
    isFiniteNumber(value.total)
  );
}

function isBriefing(value: unknown): value is Briefing {
  if (!isRecord(value) || !isRecord(value.counts)) {
    return false;
  }
  const counts = value.counts;
  return (
    (value.briefing_type === 'daily' || value.briefing_type === 'weekly') &&
    isString(value.timezone) &&
    isString(value.period_start) &&
    isString(value.period_end) &&
    isString(value.generated_at) &&
    isString(value.summary) &&
    isFiniteNumber(counts.active_tasks) &&
    isFiniteNumber(counts.due_in_period) &&
    isFiniteNumber(counts.overdue_tasks) &&
    isFiniteNumber(counts.completed_in_period) &&
    isFiniteNumber(counts.unscheduled_tasks) &&
    isFiniteNumber(counts.upcoming_reminders) &&
    isFiniteNumber(counts.overdue_reminders) &&
    Array.isArray(value.overdue_tasks) &&
    value.overdue_tasks.every(isTaskItem) &&
    Array.isArray(value.tasks_due) &&
    value.tasks_due.every(isTaskItem) &&
    Array.isArray(value.tasks_completed) &&
    value.tasks_completed.every(isTaskItem) &&
    Array.isArray(value.upcoming_reminders) &&
    value.upcoming_reminders.every(isReminder) &&
    Array.isArray(value.overdue_reminders) &&
    value.overdue_reminders.every(isReminder)
  );
}

function isResearchSource(value: unknown): value is ResearchSource {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.url) &&
    isString(value.title) &&
    isString(value.domain) &&
    isString(value.snippet) &&
    isString(value.status) &&
    (RESEARCH_SOURCE_STATUSES as readonly string[]).includes(value.status) &&
    typeof value.readable === 'boolean' &&
    isNullableString(value.fetched_at) &&
    isString(value.content_type) &&
    isFiniteNumber(value.word_count) &&
    isNullableString(value.error_code) &&
    isString(value.excerpt) &&
    isNullableString(value.created_at) &&
    isNullableString(value.updated_at) &&
    (value.provider === undefined || isString(value.provider)) &&
    (value.published_date === undefined ||
      isNullableString(value.published_date)) &&
    (value.rank === undefined || isFiniteNumber(value.rank)) &&
    (value.text === undefined || isString(value.text)) &&
    (value.final_url === undefined || isNullableString(value.final_url)) &&
    (value.truncated === undefined || typeof value.truncated === 'boolean')
  );
}

function isSearchCircuitState(value: unknown): value is SearchCircuitState {
  return (
    isRecord(value) &&
    isString(value.provider) &&
    typeof value.open === 'boolean' &&
    isFiniteNumber(value.failure_count) &&
    isNullableString(value.open_until) &&
    isNullableString(value.last_error_code) &&
    isNullableString(value.last_error_at)
  );
}

const SEARCH_CAPABILITY_KEYS = [
  'site',
  'freshness',
  'date_range',
  'topic',
  'language',
  'region',
] as const;

function isSearchProviderCapabilities(value: unknown): boolean {
  if (!isRecord(value)) {
    return false;
  }
  return SEARCH_CAPABILITY_KEYS.every(
    (key) => value[key] === undefined || typeof value[key] === 'boolean',
  );
}

function isSearchChatToolsDiagnostics(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.enabled === 'boolean' &&
    typeof value.web_tools_available === 'boolean' &&
    typeof value.tool_calling_available === 'boolean' &&
    isNullableString(value.notice)
  );
}

function isSearchProviderUsage(value: unknown): value is SearchProviderUsage {
  return (
    isRecord(value) &&
    isString(value.name) &&
    typeof value.configured === 'boolean' &&
    isString(value.privacy_note) &&
    (value.budget_monthly === null || isFiniteNumber(value.budget_monthly)) &&
    isFiniteNumber(value.used_day) &&
    isFiniteNumber(value.used_month) &&
    (value.remaining_month === null ||
      isFiniteNumber(value.remaining_month)) &&
    typeof value.soft_limit_reached === 'boolean' &&
    isSearchCircuitState(value.circuit) &&
    (value.capabilities === undefined ||
      isSearchProviderCapabilities(value.capabilities))
  );
}

function isSearchUsageResponse(value: unknown): value is SearchUsageResponse {
  return (
    isRecord(value) &&
    isStringArray(value.order) &&
    typeof value.configured === 'boolean' &&
    Array.isArray(value.providers) &&
    value.providers.every(isSearchProviderUsage) &&
    isRecord(value.cache) &&
    isFiniteNumber(value.cache.entries) &&
    isFiniteNumber(value.cache.size_chars) &&
    isFiniteNumber(value.cache.hits) &&
    (value.last_error === null ||
      (isRecord(value.last_error) &&
        isString(value.last_error.provider) &&
        isString(value.last_error.code) &&
        isString(value.last_error.at))) &&
    (value.chat_tools_enabled === undefined ||
      typeof value.chat_tools_enabled === 'boolean') &&
    (value.chat_tools === undefined ||
      isSearchChatToolsDiagnostics(value.chat_tools))
  );
}

function isResearchFilters(value: unknown): boolean {
  return (
    isRecord(value) &&
    isStringArray(value.domains) &&
    (value.freshness === null ||
      value.freshness === 'day' ||
      value.freshness === 'week' ||
      value.freshness === 'month' ||
      value.freshness === 'year') &&
    isNullableString(value.start_date) &&
    isNullableString(value.end_date) &&
    (value.topic === null ||
      value.topic === 'general' ||
      value.topic === 'news') &&
    isNullableString(value.language) &&
    isNullableString(value.region)
  );
}

function appendResearchFilters(
  body: Record<string, unknown>,
  input: ResearchFilterInput,
): void {
  const optionalKeys = [
    'site',
    'freshness',
    'start_date',
    'end_date',
    'topic',
    'language',
    'region',
  ] as const;
  for (const key of optionalKeys) {
    const value = input[key];
    if (value !== undefined && value !== '') {
      body[key] = value;
    }
  }
  if (input.domains !== undefined && input.domains.length > 0) {
    body.domains = input.domains;
  }
}

function isResearchStatusResponse(value: unknown): value is ResearchStatusResponse {
  if (!isRecord(value) || !isRecord(value.counts)) {
    return false;
  }
  return (
    isString(value.provider) &&
    typeof value.configured === 'boolean' &&
    isString(value.privacy_note) &&
    isFiniteNumber(value.search_max_results) &&
    isFiniteNumber(value.counts.unverified) &&
    isFiniteNumber(value.counts.fetched) &&
    isFiniteNumber(value.counts.failed) &&
    isFiniteNumber(value.counts.total) &&
    isNullableString(value.notice) &&
    (value.search_usage === undefined ||
      isSearchUsageResponse(value.search_usage))
  );
}

function isResearchSearchResponse(value: unknown): value is ResearchSearchResponse {
  return (
    isRecord(value) &&
    isString(value.query) &&
    isString(value.provider) &&
    isString(value.privacy_note) &&
    (value.cache_hit === undefined || typeof value.cache_hit === 'boolean') &&
    isFiniteNumber(value.result_count) &&
    Array.isArray(value.results) &&
    value.results.every(isResearchSource) &&
    (value.filters === undefined || isResearchFilters(value.filters)) &&
    (value.warnings === undefined || isStringArray(value.warnings)) &&
    isString(value.notice)
  );
}

function isResearchReadResponse(value: unknown): value is ResearchReadResponse {
  return (
    isRecord(value) &&
    value.read === true &&
    isResearchSource(value.source) &&
    (value.final_url === undefined || isNullableString(value.final_url)) &&
    (value.truncated === undefined || typeof value.truncated === 'boolean')
  );
}

function isResearchSourcesResponse(value: unknown): value is ResearchSourcesResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.sources) &&
    value.sources.every(isResearchSource) &&
    isFiniteNumber(value.total)
  );
}

function isModelAttribution(value: unknown): value is ModelAttribution {
  return (
    isRecord(value) &&
    isNullableString(value.model_key) &&
    isNullableString(value.provider_id) &&
    isNullableString(value.model_id) &&
    isString(value.route_mode) &&
    isString(value.task_category) &&
    typeof value.fallback_used === 'boolean'
  );
}

function isResearchCitation(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.marker) &&
    isString(value.source_id) &&
    isString(value.url) &&
    isString(value.title) &&
    (value.domain === undefined || isString(value.domain)) &&
    (value.provider === undefined || isString(value.provider))
  );
}

function isResearchSynthesisResponse(
  value: unknown,
): value is ResearchSynthesisResponse {
  return (
    isRecord(value) &&
    isString(value.question) &&
    isString(value.answer) &&
    Array.isArray(value.sources) &&
    value.sources.every(isResearchSource) &&
    Array.isArray(value.citations) &&
    value.citations.every(isResearchCitation) &&
    isStringArray(value.invalid_citations) &&
    isStringArray(value.warnings) &&
    isModelAttribution(value.attribution) &&
    isRecord(value.grounding) &&
    value.grounding.only_fetched_sources_used === true &&
    value.grounding.untrusted_source_content === true
  );
}

function isResearchRunSummary(value: unknown): value is ResearchRunSummary {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.question) &&
    isString(value.mode) &&
    (RESEARCH_MODES as readonly string[]).includes(value.mode) &&
    isString(value.status) &&
    (RESEARCH_RUN_STATUSES as readonly string[]).includes(value.status) &&
    isString(value.provider) &&
    isFiniteNumber(value.source_count) &&
    isFiniteNumber(value.citation_count) &&
    isNullableString(value.error_code) &&
    isNullableString(value.error_message) &&
    isNullableString(value.created_at) &&
    isNullableString(value.updated_at) &&
    isNullableString(value.completed_at)
  );
}

function isPartialResearchAttribution(value: unknown): boolean {
  if (!isRecord(value)) {
    return false;
  }
  return (
    (value.model_key === undefined || isNullableString(value.model_key)) &&
    (value.provider_id === undefined || isNullableString(value.provider_id)) &&
    (value.model_id === undefined || isNullableString(value.model_id)) &&
    (value.route_mode === undefined || isString(value.route_mode)) &&
    (value.task_category === undefined || isString(value.task_category)) &&
    (value.fallback_used === undefined ||
      typeof value.fallback_used === 'boolean')
  );
}

function isPartialResearchGrounding(value: unknown): boolean {
  if (!isRecord(value)) {
    return false;
  }
  const optionalFlags = [
    'only_fetched_sources_used',
    'untrusted_source_content',
    'snippet_only',
    'links_only',
  ];
  for (const key of optionalFlags) {
    if (value[key] !== undefined && typeof value[key] !== 'boolean') {
      return false;
    }
  }
  const optionalNumbers = [
    'searches_used',
    'pages_attempted',
    'gap_rounds_used',
    'elapsed_seconds',
  ];
  for (const key of optionalNumbers) {
    if (value[key] !== undefined && !isFiniteNumber(value[key])) {
      return false;
    }
  }
  return (
    value.mode === undefined ||
    (RESEARCH_MODES as readonly string[]).includes(String(value.mode))
  );
}

function isResearchRunDetail(value: unknown): value is ResearchRunDetail {
  if (!isResearchRunSummary(value)) {
    return false;
  }
  const run = value as unknown as Record<string, unknown>;
  return (
    isString(run.answer) &&
    isRecord(run.plan) &&
    (run.plan.queries === undefined || isStringArray(run.plan.queries)) &&
    (run.plan.recency === undefined ||
      typeof run.plan.recency === 'boolean') &&
    isStringArray(run.queries) &&
    Array.isArray(run.sources) &&
    run.sources.every(isResearchSource) &&
    Array.isArray(run.citations) &&
    run.citations.every(isResearchCitation) &&
    isStringArray(run.invalid_citations) &&
    isStringArray(run.warnings) &&
    isPartialResearchGrounding(run.grounding) &&
    isPartialResearchAttribution(run.attribution) &&
    isRecord(run.usage)
  );
}

function isResearchRunsResponse(
  value: unknown,
): value is ResearchRunsResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.runs) &&
    value.runs.every(isResearchRunSummary) &&
    isFiniteNumber(value.total)
  );
}

function isResearchAskResponse(value: unknown): value is ResearchAskResponse {
  return (
    isRecord(value) &&
    (value.run_id === undefined || isString(value.run_id)) &&
    isString(value.question) &&
    isString(value.mode) &&
    (RESEARCH_MODES as readonly string[]).includes(value.mode) &&
    isString(value.answer) &&
    Array.isArray(value.sources) &&
    value.sources.every(isResearchSource) &&
    Array.isArray(value.citations) &&
    value.citations.every(isResearchCitation) &&
    isStringArray(value.invalid_citations) &&
    isStringArray(value.warnings) &&
    isModelAttribution(value.attribution) &&
    isRecord(value.usage) &&
    (isSearchUsageResponse(value.usage) ||
      typeof value.usage.configured === 'boolean') &&
    isRecord(value.plan) &&
    isStringArray(value.plan.queries) &&
    typeof value.plan.recency === 'boolean' &&
    (value.filters === undefined || isResearchFilters(value.filters)) &&
    (value.links_only === undefined ||
      typeof value.links_only === 'boolean') &&
    isRecord(value.grounding) &&
    typeof value.grounding.only_fetched_sources_used === 'boolean' &&
    typeof value.grounding.untrusted_source_content === 'boolean' &&
    (value.grounding.snippet_only === undefined ||
      typeof value.grounding.snippet_only === 'boolean') &&
    (value.grounding.links_only === undefined ||
      typeof value.grounding.links_only === 'boolean')
  );
}

function parseResearchAskEvent(
  frame: { event: string; data: string; id?: string },
): ResearchAskStreamEvent | null {
  if (frame.data === '[DONE]') {
    return null;
  }
  let payload: unknown;
  try {
    payload = JSON.parse(frame.data);
  } catch {
    throw new ApiError({
      status: 502,
      code: 'invalid_stream',
      message: 'The backend sent an unreadable stream event.',
    });
  }
  if (!isRecord(payload)) {
    throw new ApiError({
      status: 502,
      code: 'invalid_stream',
      message: 'The backend sent an unreadable stream event.',
    });
  }
  if (frame.event === 'progress') {
    if (
      !isString(payload.stage) ||
      !(RESEARCH_PROGRESS_STAGES as readonly string[]).includes(payload.stage) ||
      !isString(payload.message) ||
      (payload.provider !== undefined && !isString(payload.provider)) ||
      (payload.query_count !== undefined &&
        !isFiniteNumber(payload.query_count)) ||
      (payload.candidate_count !== undefined &&
        !isFiniteNumber(payload.candidate_count)) ||
      (payload.round !== undefined && !isFiniteNumber(payload.round)) ||
      (payload.source_count !== undefined &&
        !isFiniteNumber(payload.source_count))
    ) {
      throw new ApiError({
        status: 502,
        code: 'invalid_stream',
        message: 'The backend sent an unreadable stream event.',
      });
    }
    return {
      type: 'progress',
      progress: payload as unknown as ResearchAskProgressEvent,
    };
  }
  if (frame.event === 'final') {
    if (!isResearchAskResponse(payload)) {
      throw new ApiError({
        status: 502,
        code: 'invalid_stream',
        message: 'The backend sent an unreadable stream event.',
      });
    }
    return { type: 'final', response: payload };
  }
  if (frame.event === 'error') {
    if (!isString(payload.code) || !isString(payload.message)) {
      throw new ApiError({
        status: 502,
        code: 'invalid_stream',
        message: 'The backend sent an unreadable stream event.',
      });
    }
    return {
      type: 'error',
      error: { code: payload.code, message: payload.message },
    };
  }
  return null;
}

function isFileRoot(value: unknown): value is FileRoot {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.label) &&
    typeof value.available === 'boolean'
  );
}

function isSupportedFileFormat(value: unknown): value is SupportedFileFormat {
  return (
    isRecord(value) &&
    isString(value.extension) &&
    isString(value.media_type) &&
    isString(value.parser)
  );
}

function isFileRootsResponse(value: unknown): value is FileRootsResponse {
  return (
    isRecord(value) &&
    typeof value.enabled === 'boolean' &&
    Array.isArray(value.roots) &&
    value.roots.every(isFileRoot) &&
    Array.isArray(value.supported_formats) &&
    value.supported_formats.every(isSupportedFileFormat) &&
    isNullableString(value.notice)
  );
}

function isFileEntry(value: unknown): value is FileEntry {
  return (
    isRecord(value) &&
    isString(value.name) &&
    isString(value.relative_path) &&
    (value.kind === 'directory' || value.kind === 'file') &&
    isNullableString(value.extension) &&
    isNullableString(value.media_type) &&
    typeof value.supported === 'boolean' &&
    isNullableNumber(value.size_bytes) &&
    isNullableString(value.modified_at)
  );
}

function isFileListResponse(value: unknown): value is FileListResponse {
  return (
    isRecord(value) &&
    isString(value.root_id) &&
    isString(value.relative_path) &&
    Array.isArray(value.entries) &&
    value.entries.every(isFileEntry) &&
    typeof value.truncated === 'boolean'
  );
}

function isProcessedDocument(value: unknown): value is ProcessedDocument {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.root_id) &&
    typeof value.root_available === 'boolean' &&
    isString(value.relative_path) &&
    isString(value.display_name) &&
    isString(value.extension) &&
    isString(value.media_type) &&
    isFiniteNumber(value.size_bytes) &&
    isNullableString(value.source_modified_at) &&
    isFiniteNumber(value.word_count) &&
    isFiniteNumber(value.char_count) &&
    typeof value.has_text === 'boolean' &&
    (value.status === 'processed' ||
      value.status === 'processed_with_warnings' ||
      value.status === 'uploading' ||
      value.status === 'processing' ||
      value.status === 'ready' ||
      value.status === 'failed' ||
      value.status === 'needs_ocr') &&
    isRecord(value.metadata) &&
    isStringArray(value.warnings) &&
    isFiniteNumber(value.table_count) &&
    Array.isArray(value.table_summaries) &&
    value.table_summaries.every(
      (summary) =>
        isRecord(summary) &&
        isFiniteNumber(summary.index) &&
        isString(summary.name) &&
        isFiniteNumber(summary.row_count) &&
        isFiniteNumber(summary.column_count) &&
        typeof summary.truncated === 'boolean',
    ) &&
    isString(value.created_at) &&
    (value.source === undefined ||
      value.source === 'root' ||
      value.source === 'upload') &&
    (value.analysis === undefined ||
      value.analysis === null ||
      isRecord(value.analysis)) &&
    (value.needs_ocr === undefined || typeof value.needs_ocr === 'boolean') &&
    (value.error_code === undefined || isNullableString(value.error_code)) &&
    (value.error_message === undefined ||
      isNullableString(value.error_message)) &&
    (value.chunk_count === undefined ||
      isFiniteNumber(value.chunk_count)) &&
    (value.updated_at === undefined || isNullableString(value.updated_at))
  );
}

function isDocumentTable(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.name) &&
    isStringArray(value.columns) &&
    Array.isArray(value.rows) &&
    value.rows.every(isStringArray) &&
    isFiniteNumber(value.row_count) &&
    isFiniteNumber(value.column_count) &&
    typeof value.truncated === 'boolean'
  );
}

function isProcessedDocumentDetail(
  value: unknown,
): value is ProcessedDocumentDetail {
  if (!isProcessedDocument(value)) {
    return false;
  }
  const record = value as unknown as Record<string, unknown>;
  return (
    isString(record.extracted_text) &&
    isString(record.excerpt) &&
    Array.isArray(record.tables) &&
    record.tables.every(isDocumentTable) &&
    (record.chunks === undefined ||
      (Array.isArray(record.chunks) &&
        record.chunks.every(
          (chunk) =>
            isRecord(chunk) &&
            isString(chunk.id) &&
            isFiniteNumber(chunk.seq) &&
            isString(chunk.locator_type) &&
            isString(chunk.locator) &&
            (chunk.locator_index === null ||
              isFiniteNumber(chunk.locator_index)) &&
            isNullableString(chunk.section) &&
            isFiniteNumber(chunk.char_start) &&
            isFiniteNumber(chunk.char_end) &&
            isString(chunk.citation),
        )))
  );
}

function isUploadLibraryUsage(value: unknown): boolean {
  return (
    isRecord(value) &&
    isFiniteNumber(value.used_bytes) &&
    isFiniteNumber(value.quota_bytes) &&
    isFiniteNumber(value.max_file_bytes)
  );
}

function isUploadsResponse(value: unknown): value is UploadsResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.documents) &&
    value.documents.every(isProcessedDocument) &&
    isFiniteNumber(value.total) &&
    isUploadLibraryUsage(value.library)
  );
}

function isUploadOutlineResponse(value: unknown): value is UploadOutlineResponse {
  return (
    isRecord(value) &&
    isString(value.document_id) &&
    isString(value.display_name) &&
    isString(value.status) &&
    isStringArray(value.outline) &&
    isStringArray(value.warnings) &&
    isFiniteNumber(value.chunk_count) &&
    isRecord(value.metadata) &&
    Array.isArray(value.locators) &&
    value.locators.every(
      (item) =>
        isRecord(item) &&
        isString(item.locator_type) &&
        isString(item.locator) &&
        (item.locator_index === null || isFiniteNumber(item.locator_index)) &&
        isNullableString(item.section) &&
        isString(item.citation),
    ) &&
    Array.isArray(value.tables)
  );
}

function isUploadChunkSearchResponse(
  value: unknown,
): value is UploadChunkSearchResponse {
  return (
    isRecord(value) &&
    isString(value.query) &&
    isFiniteNumber(value.count) &&
    isFiniteNumber(value.total_matches) &&
    isString(value.search) &&
    Array.isArray(value.results) &&
    value.results.every(
      (item) =>
        isRecord(item) &&
        isString(item.chunk_id) &&
        isString(item.document_id) &&
        isString(item.display_name) &&
        isString(item.extension) &&
        isFiniteNumber(item.chunk_index) &&
        isString(item.locator_type) &&
        isString(item.locator) &&
        (item.locator_index === null || isFiniteNumber(item.locator_index)) &&
        isNullableString(item.section) &&
        isString(item.citation) &&
        isString(item.snippet) &&
        isFiniteNumber(item.score) &&
        isFiniteNumber(item.char_start) &&
        isFiniteNumber(item.char_end) &&
        isStringArray(item.matched_terms),
    )
  );
}

function isDocumentsResponse(value: unknown): value is DocumentsResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.documents) &&
    value.documents.every(isProcessedDocument) &&
    isFiniteNumber(value.total)
  );
}

function isDocumentDetailResponse(
  value: unknown,
): value is DocumentDetailResponse {
  return isRecord(value) && isProcessedDocumentDetail(value.document);
}

function isDocumentSearchResponse(
  value: unknown,
): value is DocumentSearchResponse {
  return (
    isRecord(value) &&
    isString(value.query) &&
    isFiniteNumber(value.count) &&
    isFiniteNumber(value.total_matches) &&
    Array.isArray(value.results) &&
    value.results.every(
      (result) =>
        isRecord(result) &&
        isString(result.document_id) &&
        isString(result.display_name) &&
        isString(result.relative_path) &&
        isString(result.root_id) &&
        isString(result.extension) &&
        isString(result.snippet) &&
        isFiniteNumber(result.offset) &&
        isFiniteNumber(result.score) &&
        isStringArray(result.matched_terms) &&
        isNullableString(result.created_at),
    )
  );
}

function isDocumentAnalysisBase(value: Record<string, unknown>): boolean {
  return (
    isString(value.document_id) &&
    isString(value.display_name) &&
    isFiniteNumber(value.table_index) &&
    isString(value.table_name) &&
    isStringArray(value.columns) &&
    isFiniteNumber(value.row_count) &&
    isFiniteNumber(value.column_count) &&
    typeof value.table_truncated === 'boolean'
  );
}

function isColumnDescription(value: unknown): value is DocumentColumnDescription {
  return (
    isRecord(value) &&
    isString(value.name) &&
    isString(value.inferred_type) &&
    isFiniteNumber(value.non_empty) &&
    isFiniteNumber(value.empty) &&
    isFiniteNumber(value.unique_count) &&
    Array.isArray(value.top_values) &&
    value.top_values.every(
      (item) =>
        isRecord(item) && isString(item.value) && isFiniteNumber(item.count),
    ) &&
    (value.min === null || isString(value.min) || isFiniteNumber(value.min)) &&
    (value.max === null || isString(value.max) || isFiniteNumber(value.max)) &&
    isNullableNumber(value.mean)
  );
}

function isDocumentAnalysisResponse(
  value: unknown,
): value is DocumentAnalysisResponse {
  if (!isRecord(value) || !isDocumentAnalysisBase(value)) {
    return false;
  }
  if (value.operation === 'preview') {
    return (
      Array.isArray(value.rows) &&
      value.rows.every(isStringArray) &&
      isFiniteNumber(value.returned_rows)
    );
  }
  if (value.operation === 'describe') {
    return (
      Array.isArray(value.descriptions) &&
      value.descriptions.every(isColumnDescription)
    );
  }
  if (value.operation === 'aggregate') {
    return (
      isString(value.function) &&
      (AGGREGATE_FUNCTIONS as readonly string[]).includes(value.function) &&
      isNullableString(value.column) &&
      isNullableString(value.group_by) &&
      (value.filter === null ||
        (isRecord(value.filter) &&
          isString(value.filter.column) &&
          isString(value.filter.value))) &&
      isFiniteNumber(value.rows_considered) &&
      Array.isArray(value.groups) &&
      value.groups.every(
        (group) =>
          isRecord(group) &&
          isNullableString(group.group) &&
          isNullableNumber(group.value) &&
          isFiniteNumber(group.row_count) &&
          isFiniteNumber(group.skipped_non_numeric),
      )
    );
  }
  return false;
}

function isDocumentSummaryResponse(
  value: unknown,
): value is DocumentSummaryResponse {
  return (
    isRecord(value) &&
    isString(value.document_id) &&
    isString(value.display_name) &&
    (value.mode === 'local' || value.mode === 'external') &&
    isString(value.summary) &&
    isStringArray(value.key_points) &&
    isNullableString(value.focus) &&
    typeof value.external_processing === 'boolean' &&
    typeof value.consent_confirmed === 'boolean' &&
    isFiniteNumber(value.sent_chars) &&
    isFiniteNumber(value.document_chars) &&
    typeof value.truncated === 'boolean' &&
    (value.attribution === null || isModelAttribution(value.attribution)) &&
    (value.warnings === undefined || isStringArray(value.warnings)) &&
    (value.notice === undefined || isString(value.notice))
  );
}

function isDocumentDeleteResponse(
  value: unknown,
): value is DocumentDeleteResponse {
  return (
    isRecord(value) &&
    value.deleted === true &&
    isString(value.document_id) &&
    value.original_file_modified === false
  );
}

const GOOGLE_SERVICE_IDS: readonly GoogleServiceId[] = [
  'gmail',
  'calendar',
  'classroom',
  'drive',
  'tasks',
];
const GOOGLE_WRITE_FEATURE_IDS: readonly GoogleWriteFeatureId[] = [
  'gmail_draft',
  'gmail_send',
  'calendar_write',
  'drive_create',
  'drive_organize',
  'docs_write',
  'tasks_write',
];
const GOOGLE_SERVICE_STATES: readonly GoogleServiceState[] = [
  'not_configured',
  'disabled',
  'not_connected',
  'needs_consent',
  'needs_scope',
  'ready',
];

function isStringRecord(value: unknown): value is Record<string, string> {
  return isRecord(value) && Object.values(value).every(isString);
}

function isGoogleServiceId(value: unknown): value is GoogleServiceId {
  return isString(value) && (GOOGLE_SERVICE_IDS as readonly string[]).includes(value);
}

function isGoogleWriteFeatureId(value: unknown): value is GoogleWriteFeatureId {
  return (
    isString(value) && (GOOGLE_WRITE_FEATURE_IDS as readonly string[]).includes(value)
  );
}

function isGoogleAccount(value: unknown): value is GoogleAccount {
  return isRecord(value) && isNullableString(value.email) && isNullableString(value.sub);
}

function isGoogleServiceWriteFeature(
  value: unknown,
): value is GoogleServiceWriteFeature {
  return (
    isRecord(value) &&
    isGoogleWriteFeatureId(value.id) &&
    typeof value.enabled === 'boolean' &&
    isStringArray(value.scopes) &&
    isStringArray(value.scope_descriptions) &&
    isStringArray(value.missing_scopes) &&
    typeof value.requires_approval === 'boolean'
  );
}

function isGoogleWriteFeature(value: unknown): value is GoogleWriteFeature {
  if (!isRecord(value)) {
    return false;
  }
  return (
    isGoogleWriteFeatureId(value.id) &&
    typeof value.enabled === 'boolean' &&
    isStringArray(value.scopes) &&
    isStringArray(value.scope_descriptions) &&
    isStringArray(value.missing_scopes) &&
    typeof value.requires_approval === 'boolean' &&
    isGoogleServiceId(value.service) &&
    isString(value.description) &&
    typeof value.available === 'boolean' &&
    (value.delete_enabled === undefined ||
      typeof value.delete_enabled === 'boolean')
  );
}

function isGoogleServiceStatus(value: unknown): value is GoogleServiceStatus {
  return (
    isRecord(value) &&
    isGoogleServiceId(value.id) &&
    isString(value.name) &&
    typeof value.read_enabled === 'boolean' &&
    isStringArray(value.read_scopes) &&
    isStringArray(value.read_scope_descriptions) &&
    isStringArray(value.missing_read_scopes) &&
    typeof value.scopes_granted === 'boolean' &&
    Array.isArray(value.write_features) &&
    value.write_features.every(isGoogleServiceWriteFeature) &&
    isString(value.limitation) &&
    typeof value.consent_granted === 'boolean' &&
    typeof value.consent_required === 'boolean' &&
    typeof value.read_available === 'boolean' &&
    isString(value.state) &&
    (GOOGLE_SERVICE_STATES as readonly string[]).includes(value.state)
  );
}

function isGoogleStatusResponse(value: unknown): value is GoogleStatusResponse {
  return (
    isRecord(value) &&
    typeof value.enabled === 'boolean' &&
    typeof value.configured === 'boolean' &&
    typeof value.connected === 'boolean' &&
    (value.account === null || isGoogleAccount(value.account)) &&
    isNullableString(value.expires_at) &&
    typeof value.token_expired === 'boolean' &&
    typeof value.token_store_error === 'boolean' &&
    typeof value.needs_reauth === 'boolean' &&
    isNullableString(value.updated_at) &&
    typeof value.can_connect === 'boolean' &&
    typeof value.can_disconnect === 'boolean' &&
    isString(value.redirect_uri) &&
    isString(value.redirect_path) &&
    Array.isArray(value.read_services) &&
    value.read_services.every(isGoogleServiceId) &&
    Array.isArray(value.write_features) &&
    value.write_features.every(isGoogleWriteFeature) &&
    isStringArray(value.required_scopes) &&
    isStringArray(value.granted_scopes) &&
    isStringArray(value.missing_scopes) &&
    isStringRecord(value.scope_descriptions) &&
    typeof value.consent_required === 'boolean' &&
    Array.isArray(value.services) &&
    value.services.every(isGoogleServiceStatus) &&
    isStringRecord(value.limitations) &&
    typeof value.drive_delete_enabled === 'boolean' &&
    isNullableString(value.notice)
  );
}

function isGoogleOAuthStartResponse(
  value: unknown,
): value is GoogleOAuthStartResponse {
  return (
    isRecord(value) &&
    isString(value.authorization_url) &&
    isStringArray(value.scopes) &&
    typeof value.expires_in === 'number' &&
    Number.isFinite(value.expires_in)
  );
}

function isGoogleDisconnectResponse(
  value: unknown,
): value is GoogleDisconnectResponse {
  return (
    isRecord(value) &&
    typeof value.connected === 'boolean' &&
    typeof value.local_tokens_deleted === 'boolean' &&
    typeof value.revoked === 'boolean' &&
    isString(value.revoke_status) &&
    isString(value.message)
  );
}

function isGoogleConsentResponse(value: unknown): value is GoogleConsentResponse {
  return (
    isRecord(value) &&
    isGoogleServiceId(value.service) &&
    typeof value.consent_granted === 'boolean' &&
    typeof value.consent_required === 'boolean'
  );
}

function isGoogleAuditAction(value: unknown): value is GoogleAuditAction {
  return (
    isRecord(value) &&
    typeof value.id === 'number' &&
    isString(value.action) &&
    isString(value.service) &&
    isString(value.status) &&
    isNullableString(value.error_code) &&
    isRecord(value.metadata) &&
    isString(value.created_at)
  );
}

function isGoogleAuditResponse(value: unknown): value is GoogleAuditResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.actions) &&
    value.actions.every(isGoogleAuditAction) &&
    typeof value.total === 'number' &&
    typeof value.limit === 'number' &&
    typeof value.offset === 'number'
  );
}

function isGoogleCheckResult(value: unknown): value is GoogleCheckResult {
  return (
    isRecord(value) &&
    isGoogleServiceId(value.service) &&
    typeof value.ok === 'boolean' &&
    isString(value.status) &&
    isString(value.message) &&
    isString(value.checked_at) &&
    (value.error_code === undefined || isNullableString(value.error_code))
  );
}

function isGoogleServiceInput(value: unknown): value is GoogleServiceId {
  return isGoogleServiceId(value);
}

function isSystemCpuInfo(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.available === 'boolean' &&
    isNullableNumber(value.usage_percent) &&
    isNullableNumber(value.cores) &&
    (value.load_average === null ||
      (Array.isArray(value.load_average) &&
        value.load_average.every(isFiniteNumber))) &&
    isNullableString(value.reason)
  );
}

function isSystemMemoryInfo(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.available === 'boolean' &&
    isNullableNumber(value.total_bytes) &&
    isNullableNumber(value.used_bytes) &&
    isNullableNumber(value.available_bytes) &&
    isNullableNumber(value.usage_percent) &&
    isNullableNumber(value.swap_total_bytes) &&
    isNullableNumber(value.swap_used_bytes) &&
    isNullableNumber(value.swap_usage_percent) &&
    isNullableString(value.reason)
  );
}

function isSystemDiskInfo(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.label) &&
    isString(value.mount_path) &&
    typeof value.exists === 'boolean' &&
    typeof value.mounted === 'boolean' &&
    typeof value.writable === 'boolean' &&
    typeof value.available === 'boolean' &&
    isString(value.status) &&
    isNullableNumber(value.total_bytes) &&
    isNullableNumber(value.used_bytes) &&
    isNullableNumber(value.free_bytes) &&
    isNullableNumber(value.usage_percent) &&
    isNullableString(value.reason)
  );
}

function isSystemStatusResponse(value: unknown): value is SystemStatusResponse {
  if (!isRecord(value)) {
    return false;
  }
  const platform = value.platform;
  const temperature = value.temperature;
  const throttling = value.throttling;
  const network = value.network;
  const backend = value.backend;
  const service = value.service;
  const database = value.database;
  const backups = value.backups;
  const wakeWord = value.wake_word;
  const restart = value.restart;
  return (
    isString(value.generated_at) &&
    isFiniteNumber(value.stale_after_seconds) &&
    isRecord(platform) &&
    isString(platform.system) &&
    isString(platform.machine) &&
    typeof platform.is_raspberry_pi === 'boolean' &&
    isNullableString(platform.model) &&
    isSystemCpuInfo(value.cpu) &&
    isSystemMemoryInfo(value.memory) &&
    Array.isArray(value.disks) &&
    value.disks.every(isSystemDiskInfo) &&
    isRecord(temperature) &&
    typeof temperature.available === 'boolean' &&
    isNullableNumber(temperature.celsius) &&
    isNullableString(temperature.source) &&
    isNullableString(temperature.reason) &&
    isRecord(throttling) &&
    typeof throttling.available === 'boolean' &&
    isNullableString(throttling.raw) &&
    isStringArray(throttling.flags) &&
    (throttling.current === null || typeof throttling.current === 'boolean') &&
    (throttling.occurred === null || typeof throttling.occurred === 'boolean') &&
    isNullableString(throttling.reason) &&
    isRecord(network) &&
    typeof network.available === 'boolean' &&
    Array.isArray(network.interfaces) &&
    network.interfaces.every(
      (item) =>
        isRecord(item) &&
        isString(item.name) &&
        isString(item.state) &&
        typeof item.up === 'boolean',
    ) &&
    isNullableString(network.reason) &&
    isRecord(backend) &&
    isString(backend.status) &&
    isString(backend.version) &&
    isString(backend.started_at) &&
    isFiniteNumber(backend.uptime_seconds) &&
    isString(backend.bind_host) &&
    isFiniteNumber(backend.bind_port) &&
    typeof backend.database_ok === 'boolean' &&
    typeof backend.auth_configured === 'boolean' &&
    typeof backend.provider_configured === 'boolean' &&
    typeof backend.scheduler_enabled === 'boolean' &&
    isStringArray(backend.reasons) &&
    isRecord(service) &&
    isString(service.name) &&
    typeof service.available === 'boolean' &&
    isNullableString(service.load_state) &&
    isNullableString(service.active_state) &&
    isNullableString(service.sub_state) &&
    isNullableString(service.unit_file_state) &&
    isNullableNumber(service.main_pid) &&
    isNullableString(service.active_enter_timestamp) &&
    isNullableString(service.active_exit_timestamp) &&
    isNullableNumber(service.restarts) &&
    isNullableString(service.reason) &&
    isRecord(database) &&
    typeof database.available === 'boolean' &&
    isNullableNumber(database.schema_version) &&
    isFiniteNumber(database.expected_schema_version) &&
    isNullableNumber(database.size_bytes) &&
    isNullableString(database.reason) &&
    isRecord(backups) &&
    typeof backups.available === 'boolean' &&
    isString(backups.status) &&
    isFiniteNumber(backups.count) &&
    (backups.latest === null ||
      (isRecord(backups.latest) &&
        isString(backups.latest.name) &&
        isString(backups.latest.created_at) &&
        isFiniteNumber(backups.latest.size_bytes) &&
        isFiniteNumber(backups.latest.age_seconds) &&
        typeof backups.latest.checksum_present === 'boolean')) &&
    isFiniteNumber(backups.stale_after_hours) &&
    isNullableString(backups.reason) &&
    isRecord(wakeWord) &&
    typeof wakeWord.implemented === 'boolean' &&
    typeof wakeWord.enabled === 'boolean' &&
    typeof wakeWord.listening === 'boolean' &&
    isString(wakeWord.status) &&
    isString(wakeWord.reason) &&
    isString(wakeWord.candidate) &&
    isString(wakeWord.extension_point) &&
    isString(wakeWord.evaluation_document) &&
    isRecord(restart) &&
    typeof restart.allowed === 'boolean' &&
    typeof restart.requires_confirmation === 'boolean' &&
    isString(restart.service) &&
    isString(restart.reason) &&
    isString(restart.manual_command)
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
    const retryAfterRaw = response.headers.get('retry-after');
    let retryAfter: number | undefined;
    if (retryAfterRaw) {
      const seconds = Number(retryAfterRaw);
      if (Number.isFinite(seconds) && seconds >= 0) {
        retryAfter = seconds;
      } else {
        const when = Date.parse(retryAfterRaw);
        if (Number.isFinite(when)) {
          retryAfter = Math.max(0, Math.ceil((when - Date.now()) / 1000));
        }
      }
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
        retryAfter,
      });
    }

    return new ApiError({
      status: response.status,
      code: `http_${response.status}`,
      message: defaultMessageForStatus(response.status),
      retryAfter,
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

  async login(
    password: string,
    options: RequestOptions = {},
    deviceName?: string,
  ): Promise<SessionResponse> {
    const trimmedName = deviceName?.trim();
    const response = await this.fetchRaw('/auth/login', {
      method: 'POST',
      body: trimmedName ? { password, device_name: trimmedName } : { password },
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

  async listDevices(options: RequestOptions = {}): Promise<DevicesResponse> {
    const response = await this.fetchRaw('/auth/devices', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !Array.isArray(payload.devices) ||
      !payload.devices.every(isAuthDevice) ||
      !isString(payload.current_device_id)
    ) {
      throw invalidResponse();
    }
    return payload as unknown as DevicesResponse;
  }

  async renameDevice(
    deviceId: string,
    deviceName: string,
    options: RequestOptions = {},
  ): Promise<RenameDeviceResponse> {
    const response = await this.fetchRaw(
      `/auth/devices/${encodeURIComponent(deviceId)}`,
      {
        method: 'PATCH',
        body: { device_name: deviceName },
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isAuthDevice(payload.device)) {
      throw invalidResponse();
    }
    return { device: payload.device };
  }

  async revokeDevice(
    deviceId: string,
    options: RequestOptions = {},
  ): Promise<RevokeDeviceResponse> {
    const response = await this.fetchRaw(
      `/auth/devices/${encodeURIComponent(deviceId)}`,
      { method: 'DELETE', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      typeof payload.revoked !== 'boolean' ||
      typeof payload.current !== 'boolean' ||
      !isString(payload.device_id)
    ) {
      throw invalidResponse();
    }
    return {
      revoked: payload.revoked,
      current: payload.current,
      device_id: payload.device_id,
    };
  }

  async revokeOtherDevices(
    options: RequestOptions = {},
  ): Promise<RevokeOtherDevicesResponse> {
    const response = await this.fetchRaw('/auth/devices/revoke-others', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      typeof payload.revoked_count !== 'number' ||
      !isString(payload.current_device_id)
    ) {
      throw invalidResponse();
    }
    return {
      revoked_count: payload.revoked_count,
      current_device_id: payload.current_device_id,
    };
  }

  async listSpaces(options: RequestOptions = {}): Promise<Space[]> {
    const response = await this.fetchRaw('/spaces', { signal: options.signal });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !Array.isArray(payload.spaces) || !payload.spaces.every(isSpace)) {
      throw invalidResponse();
    }
    return payload.spaces;
  }

  async createSpace(input: SpaceInput, options: RequestOptions = {}): Promise<Space> {
    const response = await this.fetchRaw('/spaces', {
      method: 'POST',
      body: input,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isSpace(payload.space)) {
      throw invalidResponse();
    }
    return payload.space;
  }

  async updateSpace(
    spaceId: string,
    input: Partial<SpaceInput>,
    options: RequestOptions = {},
  ): Promise<Space> {
    const response = await this.fetchRaw(`/spaces/${encodeURIComponent(spaceId)}`, {
      method: 'PATCH',
      body: input,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isSpace(payload.space)) {
      throw invalidResponse();
    }
    return payload.space;
  }

  async deleteSpace(
    spaceId: string,
    options: RequestOptions = {},
  ): Promise<{ deleted: true; id: string }> {
    const response = await this.fetchRaw(`/spaces/${encodeURIComponent(spaceId)}`, {
      method: 'DELETE',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || payload.deleted !== true || !isString(payload.id)) {
      throw invalidResponse();
    }
    return { deleted: true, id: payload.id };
  }

  async setConversationSpace(
    conversationId: string,
    spaceId: string | null,
    options: RequestOptions = {},
  ): Promise<Conversation> {
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/space`,
      {
        method: 'PUT',
        body: { space_id: spaceId },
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

  async getCaptureStatus(options: RequestOptions = {}): Promise<CaptureStatusResponse> {
    const response = await this.fetchRaw('/capture/status', { signal: options.signal });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isCaptureStatus(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async updateCaptureSettings(
    input: Partial<CaptureSettings>,
    options: RequestOptions = {},
  ): Promise<CaptureStatusResponse> {
    const response = await this.fetchRaw('/capture/settings', {
      method: 'PUT',
      body: input,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isCaptureStatus(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async pollCapture(
    input: CapturePollInput,
    options: RequestOptions = {},
  ): Promise<CapturePollResponse> {
    const response = await this.fetchRaw('/capture/poll', {
      method: 'POST',
      body: input,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      typeof payload.captured !== 'number' ||
      !Array.isArray(payload.sources)
    ) {
      throw invalidResponse();
    }
    return payload as unknown as CapturePollResponse;
  }

  async listInbox(options: InboxListOptions = {}): Promise<InboxListResponse> {
    const params = new URLSearchParams();
    if (options.status) {
      params.set('status', options.status);
    }
    if (options.source) {
      params.set('source', options.source);
    }
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const query = params.toString();
    const response = await this.fetchRaw(`/capture/inbox${query ? `?${query}` : ''}`, {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !Array.isArray(payload.items) ||
      !payload.items.every(isInboxItem) ||
      typeof payload.total !== 'number'
    ) {
      throw invalidResponse();
    }
    return payload as unknown as InboxListResponse;
  }

  async updateInboxItem(
    itemId: string,
    status: InboxItem['status'],
    options: RequestOptions = {},
  ): Promise<InboxItem> {
    const response = await this.fetchRaw(`/capture/inbox/${encodeURIComponent(itemId)}`, {
      method: 'PATCH',
      body: { status },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isInboxItem(payload.item)) {
      throw invalidResponse();
    }
    return payload.item;
  }

  async listBriefingItems(
    options: RequestOptions & { status?: BriefingItem['status'] } = {},
  ): Promise<BriefingItemsResponse> {
    const query = options.status ? `?status=${encodeURIComponent(options.status)}` : '';
    const response = await this.fetchRaw(`/briefings${query}`, { signal: options.signal });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !Array.isArray(payload.briefings) ||
      !payload.briefings.every(isBriefingItem) ||
      typeof payload.total !== 'number'
    ) {
      throw invalidResponse();
    }
    return payload as unknown as BriefingItemsResponse;
  }

  async refreshBriefingItems(options: RequestOptions = {}): Promise<Record<string, unknown>> {
    const response = await this.fetchRaw('/briefings/refresh', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async dismissBriefingItem(
    briefingId: string,
    options: RequestOptions = {},
  ): Promise<BriefingItem> {
    const response = await this.fetchRaw(
      `/briefings/${encodeURIComponent(briefingId)}/dismiss`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isBriefingItem(payload.briefing)) {
      throw invalidResponse();
    }
    return payload.briefing;
  }

  async listNotifications(
    options: NotificationListOptions = {},
  ): Promise<NotificationListResponse> {
    const params = new URLSearchParams();
    if (options.status) {
      params.set('status', options.status);
    }
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const query = params.toString();
    const response = await this.fetchRaw(
      `/notifications${query ? `?${query}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !Array.isArray(payload.notifications) ||
      !payload.notifications.every(isAthenaNotification) ||
      typeof payload.total !== 'number' ||
      typeof payload.unread_count !== 'number' ||
      typeof payload.limit !== 'number' ||
      typeof payload.offset !== 'number'
    ) {
      throw invalidResponse();
    }
    return payload as unknown as NotificationListResponse;
  }

  async markNotificationRead(
    notificationId: string,
    options: RequestOptions = {},
  ): Promise<AthenaNotification> {
    const response = await this.fetchRaw(
      `/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isAthenaNotification(payload.notification)) {
      throw invalidResponse();
    }
    return payload.notification;
  }

  async dismissNotification(
    notificationId: string,
    options: RequestOptions = {},
  ): Promise<AthenaNotification> {
    const response = await this.fetchRaw(
      `/notifications/${encodeURIComponent(notificationId)}/dismiss`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isAthenaNotification(payload.notification)) {
      throw invalidResponse();
    }
    return payload.notification;
  }

  async markAllNotificationsRead(
    options: RequestOptions = {},
  ): Promise<NotificationReadAllResponse> {
    const response = await this.fetchRaw('/notifications/read-all', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || typeof payload.updated !== 'number') {
      throw invalidResponse();
    }
    return { updated: payload.updated };
  }

  async getPushNotificationStatus(
    options: RequestOptions = {},
  ): Promise<PushNotificationStatusResponse> {
    const response = await this.fetchRaw('/notifications/push', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isPushNotificationStatusResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async registerPushSubscription(
    input: PushSubscriptionInput,
    options: RequestOptions = {},
  ): Promise<PushSubscriptionRegisterResponse> {
    const response = await this.fetchRaw('/notifications/push/subscriptions', {
      method: 'POST',
      body: {
        endpoint: input.endpoint,
        expiration_time: input.expiration_time,
        keys: {
          p256dh: input.keys.p256dh,
          auth: input.keys.auth,
        },
        label: input.label ?? null,
      },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !isPushSubscriptionSummary(payload.subscription)
    ) {
      throw invalidResponse();
    }
    return { subscription: payload.subscription };
  }

  async removePushSubscription(
    subscriptionId: string,
    options: RequestOptions = {},
  ): Promise<PushSubscriptionRemoveResponse> {
    const response = await this.fetchRaw(
      `/notifications/push/subscriptions/${encodeURIComponent(subscriptionId)}`,
      { method: 'DELETE', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      payload.removed !== true ||
      !isString(payload.subscription_id)
    ) {
      throw invalidResponse();
    }
    return { removed: true, subscription_id: payload.subscription_id };
  }

  async sendPushTestNotification(
    options: RequestOptions = {},
  ): Promise<PushNotificationTestResponse> {
    const response = await this.fetchRaw('/notifications/push/test', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      typeof payload.delivered !== 'number' ||
      typeof payload.failed !== 'number' ||
      typeof payload.removed !== 'number'
    ) {
      throw invalidResponse();
    }
    return {
      delivered: payload.delivered,
      failed: payload.failed,
      removed: payload.removed,
    };
  }

  async uploadImage(
    data: Blob | ArrayBuffer | Uint8Array,
    mimeType: string,
    options: RequestOptions = {},
  ): Promise<ImageUploadResponse> {
    const response = await this.fetchRaw('/images', {
      method: 'POST',
      rawBody: data as BodyInit,
      contentType: mimeType,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !isUploadedImage(payload.image) ||
      typeof payload.vision_available !== 'boolean' ||
      (payload.vision_hint !== undefined && !isString(payload.vision_hint))
    ) {
      throw invalidResponse();
    }
    return payload as unknown as ImageUploadResponse;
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

  async searchConversations(
    options: ConversationSearchOptions,
  ): Promise<ConversationSearchResponse> {
    const params = new URLSearchParams();
    params.set('query', options.query.trim());
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.spaceId) {
      params.set('space_id', options.spaceId);
    }
    if (options.dateFrom?.trim()) {
      params.set('date_from', options.dateFrom.trim());
    }
    if (options.dateTo?.trim()) {
      params.set('date_to', options.dateTo.trim());
    }
    const response = await this.fetchRaw(
      `/conversations/search?${params.toString()}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isConversationSearchResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async createConversation(
    title?: string,
    options: CreateConversationOptions = {},
  ): Promise<Conversation> {
    const body: Record<string, unknown> = {};
    if (title !== undefined) {
      body.title = title;
    }
    if (options.spaceId !== undefined) {
      body.space_id = options.spaceId;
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

  async getCustomProvider(
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    const response = await this.fetchRaw('/intelligence/custom-provider', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isCustomProviderInfo(payload.custom_provider)) {
      throw invalidResponse();
    }
    return payload.custom_provider;
  }

  async saveCustomProvider(
    input: CustomProviderInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    const body: Record<string, unknown> = {
      base_url: input.base_url,
      model_id: input.model_id,
      timeout_seconds: input.timeout_seconds,
      supports_tool_calling: input.supports_tool_calling,
    };
    if (input.label !== undefined) {
      body.label = input.label;
    }
    if (input.api_key !== undefined && input.api_key.trim() !== '') {
      body.api_key = input.api_key;
    }
    const response = await this.fetchRaw('/intelligence/custom-provider', {
      method: 'PUT',
      body,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isCustomProviderInfo(payload.custom_provider)) {
      throw invalidResponse();
    }
    return payload.custom_provider;
  }

  async removeCustomProvider(
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    const response = await this.fetchRaw('/intelligence/custom-provider', {
      method: 'DELETE',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isCustomProviderInfo(payload.custom_provider)) {
      throw invalidResponse();
    }
    return payload.custom_provider;
  }

  async fetchCustomProviderModels(
    input: CustomProviderFetchModelsInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderFetchModelsResponse> {
    const body: Record<string, unknown> = { base_url: input.base_url };
    if (input.api_key !== undefined && input.api_key.trim() !== '') {
      body.api_key = input.api_key;
    }
    if (input.connection_id !== undefined) {
      body.connection_id = input.connection_id;
    }
    const response = await this.fetchRaw(
      '/intelligence/custom-provider/fetch-models',
      {
        method: 'POST',
        body,
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isCustomProviderFetchModelsResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  private async customProviderMutation(
    path: string,
    method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
    body: Record<string, unknown> | undefined,
    options: RequestOptions,
  ): Promise<CustomProviderInfo> {
    const response = await this.fetchRaw(path, {
      method,
      ...(body !== undefined ? { body } : {}),
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isCustomProviderInfo(payload.custom_provider)) {
      throw invalidResponse();
    }
    return payload.custom_provider;
  }

  async createCustomProviderConnection(
    input: CustomProviderConnectionCreateInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    const body: Record<string, unknown> = {
      base_url: input.base_url,
      api_key: input.api_key,
    };
    if (input.name !== undefined) {
      body.name = input.name;
    }
    return this.customProviderMutation(
      '/intelligence/custom-provider/connections',
      'POST',
      body,
      options,
    );
  }

  async updateCustomProviderConnection(
    connectionId: string,
    input: CustomProviderConnectionUpdateInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    const body: Record<string, unknown> = {};
    if (input.name !== undefined) {
      body.name = input.name;
    }
    if (input.base_url !== undefined) {
      body.base_url = input.base_url;
    }
    if (input.api_key !== undefined && input.api_key.trim() !== '') {
      body.api_key = input.api_key;
    }
    return this.customProviderMutation(
      `/intelligence/custom-provider/connections/${encodeURIComponent(connectionId)}`,
      'PUT',
      body,
      options,
    );
  }

  async removeCustomProviderConnection(
    connectionId: string,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    return this.customProviderMutation(
      `/intelligence/custom-provider/connections/${encodeURIComponent(connectionId)}`,
      'DELETE',
      undefined,
      options,
    );
  }

  async addCustomProviderModels(
    connectionId: string,
    input: CustomProviderModelsAddInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    const body: Record<string, unknown> = {
      model_ids: input.model_ids,
    };
    if (input.timeout_seconds !== undefined) {
      body.timeout_seconds = input.timeout_seconds;
    }
    if (input.supports_tool_calling !== undefined) {
      body.supports_tool_calling = input.supports_tool_calling;
    }
    return this.customProviderMutation(
      `/intelligence/custom-provider/connections/${encodeURIComponent(connectionId)}/models`,
      'POST',
      body,
      options,
    );
  }

  async updateCustomProviderModel(
    modelKey: string,
    input: CustomProviderModelUpdateInput,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    const body: Record<string, unknown> = {};
    if (input.label !== undefined) {
      body.label = input.label;
    }
    if (input.timeout_seconds !== undefined) {
      body.timeout_seconds = input.timeout_seconds;
    }
    if (input.supports_tool_calling !== undefined) {
      body.supports_tool_calling = input.supports_tool_calling;
    }
    return this.customProviderMutation(
      `/intelligence/custom-provider/models/${encodeURIComponent(modelKey)}`,
      'PUT',
      body,
      options,
    );
  }

  async removeCustomProviderModel(
    modelKey: string,
    options: RequestOptions = {},
  ): Promise<CustomProviderInfo> {
    return this.customProviderMutation(
      `/intelligence/custom-provider/models/${encodeURIComponent(modelKey)}`,
      'DELETE',
      undefined,
      options,
    );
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
    if (options.toolsEnabled !== undefined) {
      body.tools_enabled = options.toolsEnabled;
    }
    if (options.idempotencyKey) {
      body.idempotency_key = options.idempotencyKey;
    }
    if (options.imageIds && options.imageIds.length > 0) {
      body.image_ids = options.imageIds;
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
  async getDraft(
    conversationId: string,
    options: RequestOptions = {},
  ): Promise<ConversationDraft | null> {
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/draft`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !('draft' in payload)) {
      throw invalidResponse();
    }
    if (payload.draft === null) {
      return null;
    }
    const draft = payload.draft;
    if (
      !isRecord(draft) ||
      !isString(draft.conversation_id) ||
      !isString(draft.content) ||
      !isString(draft.updated_at)
    ) {
      throw invalidResponse();
    }
    return {
      conversation_id: draft.conversation_id,
      content: draft.content,
      updated_at: draft.updated_at,
    };
  }

  async saveDraft(
    conversationId: string,
    content: string,
    options: RequestOptions = {},
  ): Promise<ConversationDraft | null> {
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/draft`,
      {
        method: 'PUT',
        body: { content },
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    return this.getDraft(conversationId, options);
  }

  async getUiState(options: RequestOptions = {}): Promise<UiState> {
    const response = await this.fetchRaw('/ui/state', { signal: options.signal });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload)) {
      throw invalidResponse();
    }
    const last = payload.last_conversation_id;
    if (last !== null && !isString(last)) {
      throw invalidResponse();
    }
    const offsets: Record<string, number> = {};
    if (isRecord(payload.scroll_offsets)) {
      for (const [key, value] of Object.entries(payload.scroll_offsets)) {
        if (typeof value === 'number' && Number.isFinite(value)) {
          offsets[key] = value;
        }
      }
    }
    const activeSpace = payload.active_space_id;
    if (activeSpace !== undefined && !isNullableString(activeSpace)) {
      throw invalidResponse();
    }
    return {
      last_conversation_id: last as string | null,
      scroll_offsets: offsets,
      active_space_id: (activeSpace as string | null | undefined) ?? null,
    };
  }

  async saveUiState(
    state: UiState,
    options: RequestOptions = {},
  ): Promise<UiState> {
    const response = await this.fetchRaw('/ui/state', {
      method: 'PUT',
      body: state,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    return this.getUiState(options);
  }

  async cancelMessageGeneration(
    conversationId: string,
    messageId: string,
    options: RequestOptions = {},
  ): Promise<{ cancelled: boolean }> {
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/cancel`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || typeof payload.cancelled !== 'boolean') {
      throw invalidResponse();
    }
    return { cancelled: payload.cancelled };
  }

  async reattachMessageEvents(
    conversationId: string,
    messageId: string,
    options: MessageEventsOptions,
  ): Promise<void> {
    const query = options.afterSeq ? `?after_seq=${options.afterSeq}` : '';
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/events${query}`,
      {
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
    let aborted = false;
    const handleAbort = () => {
      aborted = true;
      void reader.cancel().catch(() => undefined);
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
      const event = parseChatStreamEvent(frame);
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
          break;
        }
        for (const frame of parser.push(decoder.decode(value, { stream: true }))) {
          handleFrame(frame);
          if (terminal || aborted) {
            break;
          }
        }
      }
      if (!terminal && !aborted) {
        for (const frame of parser.finish()) {
          handleFrame(frame);
          if (terminal) {
            break;
          }
        }
      }
    } finally {
      options.signal?.removeEventListener('abort', handleAbort);
      try {
        await reader.cancel();
      } catch {
        // Cleanup is best-effort.
      }
      try {
        reader.releaseLock();
      } catch {
        // Ignore lock-release errors.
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

  async listTasks(options: TaskListOptions = {}): Promise<TaskListResponse> {
    const params = new URLSearchParams();
    if (options.query?.trim()) {
      params.set('query', options.query.trim());
    }
    if (options.status) {
      params.set('status', options.status);
    }
    if (options.priority) {
      params.set('priority', options.priority);
    }
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const queryString = params.toString();
    const response = await this.fetchRaw(
      `/tasks${queryString ? `?${queryString}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isTaskListResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async createTask(
    input: TaskCreateInput,
    options: RequestOptions = {},
  ): Promise<TaskItem> {
    const response = await this.fetchRaw('/tasks', {
      method: 'POST',
      body: input,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isTaskItem(payload.task)) {
      throw invalidResponse();
    }
    return payload.task;
  }

  async updateTask(
    taskId: string,
    input: TaskUpdateInput,
    options: RequestOptions = {},
  ): Promise<TaskItem> {
    const response = await this.fetchRaw(
      `/tasks/${encodeURIComponent(taskId)}`,
      {
        method: 'PATCH',
        body: input,
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isTaskItem(payload.task)) {
      throw invalidResponse();
    }
    return payload.task;
  }

  async completeTask(
    taskId: string,
    options: RequestOptions = {},
  ): Promise<TaskItem> {
    const response = await this.fetchRaw(
      `/tasks/${encodeURIComponent(taskId)}/complete`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isTaskItem(payload.task)) {
      throw invalidResponse();
    }
    return payload.task;
  }

  async archiveTask(
    taskId: string,
    options: RequestOptions = {},
  ): Promise<TaskItem> {
    const response = await this.fetchRaw(
      `/tasks/${encodeURIComponent(taskId)}/archive`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isTaskItem(payload.task)) {
      throw invalidResponse();
    }
    return payload.task;
  }

  async listReminders(
    options: ReminderListOptions = {},
  ): Promise<ReminderListResponse> {
    const params = new URLSearchParams();
    if (options.status) {
      params.set('status', options.status);
    }
    if (options.upcoming_before?.trim()) {
      params.set('upcoming_before', options.upcoming_before.trim());
    }
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const queryString = params.toString();
    const response = await this.fetchRaw(
      `/reminders${queryString ? `?${queryString}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isReminderListResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async createReminder(
    input: ReminderCreateInput,
    options: RequestOptions = {},
  ): Promise<Reminder> {
    const response = await this.fetchRaw('/reminders', {
      method: 'POST',
      body: input,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isReminder(payload.reminder)) {
      throw invalidResponse();
    }
    return payload.reminder;
  }

  async cancelReminder(
    reminderId: string,
    options: RequestOptions = {},
  ): Promise<Reminder> {
    const response = await this.fetchRaw(
      `/reminders/${encodeURIComponent(reminderId)}/cancel`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isReminder(payload.reminder)) {
      throw invalidResponse();
    }
    return payload.reminder;
  }

  private async getBriefing(
    path: '/briefings/daily' | '/briefings/weekly',
    options: BriefingOptions = {},
  ): Promise<Briefing> {
    const timezone = options.timezone?.trim();
    const query = timezone ? `?timezone=${encodeURIComponent(timezone)}` : '';
    const response = await this.fetchRaw(`${path}${query}`, {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isBriefing(payload.briefing)) {
      throw invalidResponse();
    }
    return payload.briefing;
  }

  async getDailyBriefing(options: BriefingOptions = {}): Promise<Briefing> {
    return this.getBriefing('/briefings/daily', options);
  }

  async getWeeklyBriefing(options: BriefingOptions = {}): Promise<Briefing> {
    return this.getBriefing('/briefings/weekly', options);
  }

  async getResearchStatus(
    options: RequestOptions = {},
  ): Promise<ResearchStatusResponse> {
    const response = await this.fetchRaw('/research/status', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isResearchStatusResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getSearchUsage(
    options: RequestOptions = {},
  ): Promise<SearchUsageResponse> {
    const response = await this.fetchRaw('/search/usage', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isSearchUsageResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async researchAsk(
    input: ResearchAskInput,
    options: ResearchAskOptions,
  ): Promise<void> {
    const body: Record<string, unknown> = { question: input.question };
    if (input.mode !== undefined) {
      body.mode = input.mode;
    }
    appendResearchFilters(body, input);
    if (input.links_only === true) {
      body.links_only = true;
    }
    const response = await this.fetchRaw('/research/ask', {
      method: 'POST',
      body,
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

    const handleFrame = (frame: {
      event: string;
      data: string;
      id?: string;
    }): void => {
      if (terminal || aborted) {
        return;
      }
      const event = parseResearchAskEvent(frame);
      if (!event) {
        return;
      }
      if (event.type === 'final' || event.type === 'error') {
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
          message: 'The research stream ended before the answer was complete.',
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

  async researchSearch(
    input: ResearchSearchInput,
    options: RequestOptions = {},
  ): Promise<ResearchSearchResponse> {
    const body: Record<string, unknown> = { query: input.query };
    if (input.max_results !== undefined) {
      body.max_results = input.max_results;
    }
    appendResearchFilters(body, input);
    const response = await this.fetchRaw('/research/search', {
      method: 'POST',
      body,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isResearchSearchResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async researchRead(
    url: string,
    options: RequestOptions = {},
  ): Promise<ResearchReadResponse> {
    const response = await this.fetchRaw('/research/read', {
      method: 'POST',
      body: { url },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isResearchReadResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async listResearchSources(
    options: ResearchSourcesOptions = {},
  ): Promise<ResearchSourcesResponse> {
    const params = new URLSearchParams();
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
      `/research/sources${queryString ? `?${queryString}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isResearchSourcesResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getResearchSource(
    sourceId: string,
    options: RequestOptions = {},
  ): Promise<ResearchSourceResponse> {
    const response = await this.fetchRaw(
      `/research/sources/${encodeURIComponent(sourceId)}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isResearchSource(payload.source)) {
      throw invalidResponse();
    }
    return { source: payload.source };
  }

  async synthesizeResearch(
    input: ResearchSynthesizeInput,
    options: RequestOptions = {},
  ): Promise<ResearchSynthesisResponse> {
    const body: Record<string, unknown> = { source_ids: input.source_ids };
    if (input.question !== undefined) {
      body.question = input.question;
    }
    const response = await this.fetchRaw('/research/synthesize', {
      method: 'POST',
      body,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isResearchSynthesisResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async listResearchRuns(
    options: ResearchRunsOptions = {},
  ): Promise<ResearchRunsResponse> {
    const params = new URLSearchParams();
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const queryString = params.toString();
    const response = await this.fetchRaw(
      `/research/runs${queryString ? `?${queryString}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isResearchRunsResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getResearchRun(
    runId: string,
    options: RequestOptions = {},
  ): Promise<ResearchRunResponse> {
    const response = await this.fetchRaw(
      `/research/runs/${encodeURIComponent(runId)}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isResearchRunDetail(payload.run)) {
      throw invalidResponse();
    }
    return { run: payload.run };
  }

  async listFileRoots(options: RequestOptions = {}): Promise<FileRootsResponse> {
    const response = await this.fetchRaw('/files/roots', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isFileRootsResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async listFiles(options: FileListOptions): Promise<FileListResponse> {
    const params = new URLSearchParams();
    params.set('root_id', options.rootId);
    if (options.relativePath !== undefined) {
      params.set('relative_path', options.relativePath);
    }
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    const response = await this.fetchRaw(
      `/files/list?${params.toString()}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isFileListResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async processFile(
    input: FileProcessInput,
    options: RequestOptions = {},
  ): Promise<ProcessFileResponse> {
    const response = await this.fetchRaw('/files/process', {
      method: 'POST',
      body: input,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isProcessedDocument(payload.document)) {
      throw invalidResponse();
    }
    return { document: payload.document };
  }

  async listDocuments(
    options: DocumentsListOptions = {},
  ): Promise<DocumentsResponse> {
    const params = new URLSearchParams();
    if (options.rootId?.trim()) {
      params.set('root_id', options.rootId.trim());
    }
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const queryString = params.toString();
    const response = await this.fetchRaw(
      `/files/documents${queryString ? `?${queryString}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isDocumentsResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getDocument(
    documentId: string,
    options: RequestOptions = {},
  ): Promise<DocumentDetailResponse> {
    const response = await this.fetchRaw(
      `/files/documents/${encodeURIComponent(documentId)}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isDocumentDetailResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async searchDocuments(
    input: DocumentSearchInput,
    options: RequestOptions = {},
  ): Promise<DocumentSearchResponse> {
    const body: Record<string, unknown> = { query: input.query };
    if (input.document_ids !== undefined) {
      body.document_ids = input.document_ids;
    }
    if (input.limit !== undefined) {
      body.limit = input.limit;
    }
    const response = await this.fetchRaw('/files/search', {
      method: 'POST',
      body,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isDocumentSearchResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async analyzeDocument(
    input: DocumentAnalyzeInput,
    options: RequestOptions = {},
  ): Promise<DocumentAnalysisResponse> {
    const body: Record<string, unknown> = { document_id: input.document_id };
    if (input.operation !== undefined) {
      body.operation = input.operation;
    }
    if (input.table_index !== undefined) {
      body.table_index = input.table_index;
    }
    if (input.column !== undefined) {
      body.column = input.column;
    }
    if (input.group_by !== undefined) {
      body.group_by = input.group_by;
    }
    if (input.function !== undefined) {
      body.function = input.function;
    }
    if (input.filter_column !== undefined) {
      body.filter_column = input.filter_column;
    }
    if (input.filter_value !== undefined) {
      body.filter_value = input.filter_value;
    }
    if (input.limit !== undefined) {
      body.limit = input.limit;
    }
    const response = await this.fetchRaw('/files/analyze', {
      method: 'POST',
      body,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isDocumentAnalysisResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async summarizeDocument(
    input: DocumentSummarizeInput,
    options: RequestOptions = {},
  ): Promise<DocumentSummaryResponse> {
    const body: Record<string, unknown> = { document_id: input.document_id };
    if (input.mode !== undefined) {
      body.mode = input.mode;
    }
    if (input.focus !== undefined) {
      body.focus = input.focus;
    }
    if (input.confirm_external !== undefined) {
      body.confirm_external = input.confirm_external;
    }
    if (input.max_sentences !== undefined) {
      body.max_sentences = input.max_sentences;
    }
    const response = await this.fetchRaw('/files/summarize', {
      method: 'POST',
      body,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isDocumentSummaryResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async deleteDocument(
    documentId: string,
    confirm: boolean,
    options: RequestOptions = {},
  ): Promise<DocumentDeleteResponse> {
    const response = await this.fetchRaw('/files/delete', {
      method: 'POST',
      body: { document_id: documentId, confirm },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isDocumentDeleteResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async uploadDocument(
    file: File,
    options: RequestOptions = {},
  ): Promise<UploadDetailResponse & { deduplicated: boolean }> {
    const filename = file.name || 'document';
    const response = await this.fetchRaw(
      `/files/uploads?filename=${encodeURIComponent(filename)}`,
      {
        method: 'POST',
        rawBody: file,
        contentType: file.type || 'application/octet-stream',
        signal: options.signal,
      },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !isProcessedDocument(payload.document) ||
      typeof payload.deduplicated !== 'boolean'
    ) {
      throw invalidResponse();
    }
    return payload as unknown as UploadDetailResponse & {
      deduplicated: boolean;
    };
  }

  async listUploads(
    options: UploadsListOptions = {},
  ): Promise<UploadsResponse> {
    const params = new URLSearchParams();
    if (options.status) {
      params.set('status', options.status);
    }
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const query = params.toString();
    const response = await this.fetchRaw(
      `/files/uploads${query ? `?${query}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isUploadsResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getUpload(
    documentId: string,
    options: RequestOptions = {},
  ): Promise<UploadDetailResponse> {
    const response = await this.fetchRaw(
      `/files/uploads/${encodeURIComponent(documentId)}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isProcessedDocumentDetail(payload.document)) {
      throw invalidResponse();
    }
    return payload as unknown as UploadDetailResponse;
  }

  async getUploadOutline(
    documentId: string,
    options: RequestOptions = {},
  ): Promise<UploadOutlineResponse> {
    const response = await this.fetchRaw(
      `/files/uploads/${encodeURIComponent(documentId)}/outline`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isUploadOutlineResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async searchUploads(
    input: UploadChunkSearchInput,
    options: RequestOptions = {},
  ): Promise<UploadChunkSearchResponse> {
    const body: Record<string, unknown> = { query: input.query };
    if (input.document_ids !== undefined) {
      body.document_ids = input.document_ids;
    }
    if (input.limit !== undefined) {
      body.limit = input.limit;
    }
    const response = await this.fetchRaw('/files/uploads/search', {
      method: 'POST',
      body,
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isUploadChunkSearchResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getGoogleStatus(
    options: RequestOptions = {},
  ): Promise<GoogleStatusResponse> {
    const response = await this.fetchRaw('/google/status', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isGoogleStatusResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async startGoogleOAuth(
    options: RequestOptions = {},
  ): Promise<GoogleOAuthStartResponse> {
    const response = await this.fetchRaw('/google/oauth/start', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isGoogleOAuthStartResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async disconnectGoogle(
    options: RequestOptions = {},
  ): Promise<GoogleDisconnectResponse> {
    const response = await this.fetchRaw('/google/disconnect', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isGoogleDisconnectResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async updateGoogleConsent(
    service: GoogleServiceId,
    granted: boolean,
    options: RequestOptions = {},
  ): Promise<GoogleConsentResponse> {
    const response = await this.fetchRaw('/google/consent', {
      method: 'PUT',
      body: { service, granted },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isGoogleConsentResponse(payload) || !isGoogleServiceInput(payload.service)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getGoogleAudit(
    options: GoogleAuditOptions = {},
  ): Promise<GoogleAuditResponse> {
    const params = new URLSearchParams();
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    if (options.service) {
      params.set('service', options.service);
    }
    const queryString = params.toString();
    const response = await this.fetchRaw(
      `/google/audit${queryString ? `?${queryString}` : ''}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isGoogleAuditResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async checkGoogleService(
    service: GoogleServiceId,
    options: RequestOptions = {},
  ): Promise<GoogleCheckResult> {
    const response = await this.fetchRaw('/google/check', {
      method: 'POST',
      body: { service },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isGoogleCheckResult(payload) || !isGoogleServiceInput(payload.service)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getSystemStatus(
    options: RequestOptions = {},
  ): Promise<SystemStatusResponse> {
    const response = await this.fetchRaw('/system/status', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isSystemStatusResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }


  async listActivity(
    options: ActivityListOptions = {},
  ): Promise<ActivityListResponse> {
    const params = new URLSearchParams();
    if (options.limit !== undefined) {
      params.set('limit', String(options.limit));
    }
    if (options.offset !== undefined) {
      params.set('offset', String(options.offset));
    }
    const query = params.toString();
    const response = await this.fetchRaw(`/activity${query ? `?${query}` : ''}`, {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isActivityListResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async undoActivity(
    activityId: string,
    options: RequestOptions = {},
  ): Promise<ActivityUndoResponse> {
    const response = await this.fetchRaw(
      `/activity/${encodeURIComponent(activityId)}/undo`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isActivityUndoResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getSettingsOverview(
    options: RequestOptions = {},
  ): Promise<SettingsOverviewResponse> {
    const response = await this.fetchRaw('/settings/overview', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isSettingsOverviewResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async updatePreferences(
    preferences: UserPreferences,
    options: RequestOptions = {},
  ): Promise<PreferencesResponse> {
    const response = await this.fetchRaw('/settings/preferences', {
      method: 'PUT',
      body: {
        default_view: preferences.default_view,
        compact_mode: preferences.compact_mode,
      },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isUserPreferences(payload.preferences)) {
      throw invalidResponse();
    }
    return payload as unknown as PreferencesResponse;
  }

  async getStyleNotes(
    options: RequestOptions = {},
  ): Promise<StyleNotesResponse> {
    const response = await this.fetchRaw('/style-notes', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isStringArray(payload.notes)) {
      throw invalidResponse();
    }
    return { notes: payload.notes };
  }

  async saveStyleNotes(
    notes: string[],
    options: RequestOptions = {},
  ): Promise<StyleNotesResponse> {
    const response = await this.fetchRaw('/style-notes', {
      method: 'PUT',
      body: { notes },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isStringArray(payload.notes)) {
      throw invalidResponse();
    }
    return { notes: payload.notes };
  }

  async dismissChecklist(
    options: RequestOptions = {},
  ): Promise<ChecklistResponse> {
    const response = await this.fetchRaw('/settings/checklist/dismiss', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isSetupChecklist(payload.checklist)) {
      throw invalidResponse();
    }
    return payload as unknown as ChecklistResponse;
  }

  async restoreChecklist(
    options: RequestOptions = {},
  ): Promise<ChecklistResponse> {
    const response = await this.fetchRaw('/settings/checklist/restore', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isSetupChecklist(payload.checklist)) {
      throw invalidResponse();
    }
    return payload as unknown as ChecklistResponse;
  }

  async completeOnboarding(
    options: RequestOptions = {},
  ): Promise<ChecklistResponse> {
    const response = await this.fetchRaw('/settings/checklist/complete', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isSetupChecklist(payload.checklist)) {
      throw invalidResponse();
    }
    return payload as unknown as ChecklistResponse;
  }

  async confirmTimezone(
    options: RequestOptions = {},
  ): Promise<TimezoneConfirmResponse> {
    const response = await this.fetchRaw('/settings/timezone/confirm', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      typeof payload.timezone_confirmed !== 'boolean' ||
      !isSetupChecklist(payload.checklist)
    ) {
      throw invalidResponse();
    }
    return payload as unknown as TimezoneConfirmResponse;
  }

  async clearSearchCache(
    options: RequestOptions = {},
  ): Promise<SearchCacheClearResponse> {
    const response = await this.fetchRaw('/settings/search-cache/clear', {
      method: 'POST',
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (
      !isRecord(payload) ||
      !isNonNegativeFiniteNumber(payload.cleared) ||
      !isSearchCacheStats(payload.cache)
    ) {
      throw invalidResponse();
    }
    return {
      cleared: payload.cleared,
      cache: payload.cache,
    };
  }

  async testProviderFromSettings(
    modelKey: string,
    options: RequestOptions = {},
  ): Promise<ProviderTestResult> {
    const response = await this.fetchRaw('/settings/provider-test', {
      method: 'POST',
      body: { model_key: modelKey },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isProviderTestResult(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getPermissions(options: RequestOptions = {}): Promise<PermissionSummary> {
    const response = await this.fetchRaw('/permissions', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isPermissionSummary(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async addTrustRule(
    toolName: string,
    options: RequestOptions = {},
  ): Promise<TrustRuleResponse> {
    const response = await this.fetchRaw('/tools/trust', {
      method: 'POST',
      body: { tool_name: toolName },
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isTrustRuleResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async removeTrustRule(
    toolName: string,
    options: RequestOptions = {},
  ): Promise<TrustRevokeResponse> {
    const response = await this.fetchRaw(
      `/tools/trust/${encodeURIComponent(toolName)}`,
      { method: 'DELETE', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isTrustRevokeResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getMessageContext(
    conversationId: string,
    messageId: string,
    options: RequestOptions = {},
  ): Promise<MessageContext> {
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/context`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isRecord(payload) || !isMessageContext(payload.context)) {
      throw invalidResponse();
    }
    return payload.context;
  }

  async getToolPolicy(options: RequestOptions = {}): Promise<ToolPolicy> {
    const response = await this.fetchRaw('/tools/policy', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isToolPolicy(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async listToolApprovals(
    options: RequestOptions = {},
  ): Promise<ToolApprovalListResponse> {
    const response = await this.fetchRaw('/tools/approvals', {
      signal: options.signal,
    });
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isToolApprovalListResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async getToolApproval(
    approvalId: string,
    options: RequestOptions = {},
  ): Promise<ToolApproval> {
    const response = await this.fetchRaw(
      `/tools/approvals/${encodeURIComponent(approvalId)}`,
      { signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isToolApprovalActionResponse(payload)) {
      throw invalidResponse();
    }
    return payload.approval;
  }

  async approveToolApproval(
    approvalId: string,
    options: RequestOptions = {},
  ): Promise<ToolApprovalActionResponse> {
    const response = await this.fetchRaw(
      `/tools/approvals/${encodeURIComponent(approvalId)}/approve`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isToolApprovalActionResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async rejectToolApproval(
    approvalId: string,
    options: RequestOptions = {},
  ): Promise<ToolApprovalActionResponse> {
    const response = await this.fetchRaw(
      `/tools/approvals/${encodeURIComponent(approvalId)}/reject`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isToolApprovalActionResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }

  async executeToolApproval(
    approvalId: string,
    options: RequestOptions = {},
  ): Promise<ToolApprovalActionResponse> {
    const response = await this.fetchRaw(
      `/tools/approvals/${encodeURIComponent(approvalId)}/execute`,
      { method: 'POST', signal: options.signal },
    );
    if (!response.ok) {
      throw await this.errorFromResponse(response);
    }
    const payload = await this.readJson(response);
    if (!isToolApprovalActionResponse(payload)) {
      throw invalidResponse();
    }
    return payload;
  }
}
