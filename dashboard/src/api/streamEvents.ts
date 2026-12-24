import type {
  ActivityEntry,
  ActivityListResponse,
  ActivityUndoResponse,
  ChatStreamEvent,
  ChatToolCall,
  ChatToolSource,
  Message,
  MessageContext,
  MessageContextResponse,
  MessageRole,
  MessageStatus,
  ToolApproval,
  ToolApprovalActionResponse,
  ToolApprovalListResponse,
  ToolPolicy,
  TrustOffer,
  TrustRevokeResponse,
  TrustRuleResponse,
  PermissionSummary,
  VoiceStreamEvent,
  VoiceTimings,
} from './types';
import { ApiError } from './errors';
import type { SseMessage } from '../lib/sse';

const ROLES: ReadonlySet<string> = new Set(['system', 'user', 'assistant']);
const STATUSES: ReadonlySet<string> = new Set(['streaming', 'complete', 'cancelled', 'error']);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isString(value: unknown): value is string {
  return typeof value === 'string';
}

function isNullableString(value: unknown): value is string | null {
  return value === null || isString(value);
}

function isOptionalNullableString(value: unknown): value is string | null | undefined {
  return value === undefined || value === null || isString(value);
}

function isOptionalString(value: unknown): value is string | undefined {
  return value === undefined || isString(value);
}

function isOptionalNullableValue(value: unknown): boolean {
  return value === undefined || value === null;
}

export function isChatToolSource(value: unknown): value is ChatToolSource {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.title) &&
    isString(value.url)
  );
}

export function isToolApproval(value: unknown): value is ToolApproval {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.tool_name) &&
    isString(value.tier) &&
    isRecord(value.arguments) &&
    isString(value.summary) &&
    isString(value.status) &&
    isString(value.created_at) &&
    isOptionalNullableString(value.expires_at) &&
    isOptionalNullableString(value.decided_at) &&
    isOptionalNullableString(value.executed_at) &&
    isOptionalNullableString(value.error_code)
  );
}

export function isChatToolCall(value: unknown): value is ChatToolCall {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.conversation_id) &&
    isString(value.user_message_id) &&
    isString(value.assistant_message_id) &&
    isString(value.tool_call_id) &&
    isFiniteNumber(value.round_index) &&
    isString(value.tool_name) &&
    isString(value.tier) &&
    isRecord(value.arguments) &&
    isString(value.status) &&
    isOptionalNullableString(value.summary) &&
    isOptionalNullableString(value.error_code) &&
    isOptionalNullableString(value.approval_id) &&
    (isOptionalNullableValue(value.approval) || isToolApproval(value.approval)) &&
    (value.sources === undefined ||
      (Array.isArray(value.sources) &&
        value.sources.every(isChatToolSource))) &&
    isString(value.created_at) &&
    isString(value.updated_at)
  );
}

export function isMessage(value: unknown): value is Message {
  if (!isRecord(value)) {
    return false;
  }
  return (
    isString(value.id) &&
    isString(value.conversation_id) &&
    isString(value.role) &&
    ROLES.has(value.role as MessageRole) &&
    isString(value.content) &&
    isString(value.status) &&
    STATUSES.has(value.status as MessageStatus) &&
    isString(value.created_at) &&
    isString(value.updated_at) &&
    isOptionalNullableString(value.model_key) &&
    isOptionalNullableString(value.provider_id) &&
    isOptionalNullableString(value.model_id) &&
    isOptionalNullableString(value.route_mode) &&
    isOptionalNullableString(value.task_category) &&
    isOptionalNullableString(value.route_reason) &&
    (value.fallback_used === undefined || typeof value.fallback_used === 'boolean') &&
    (value.tool_calls === undefined ||
      (Array.isArray(value.tool_calls) &&
        value.tool_calls.every(isChatToolCall))) &&
    (value.sources === undefined ||
      (Array.isArray(value.sources) &&
        value.sources.every(isChatToolSource))) &&
    (value.context === undefined ||
      value.context === null ||
      isMessageContext(value.context)) &&
    isOptionalString(value.notice)
  );
}

function isOptionalStringArray(value: unknown): boolean {
  return value === undefined || (Array.isArray(value) && value.every(isString));
}

export function isMessageContext(value: unknown): value is MessageContext {
  return (
    isRecord(value) &&
    isRecord(value.route) &&
    isOptionalNullableString(value.route.mode) &&
    isOptionalNullableString(value.route.task_category) &&
    isOptionalNullableString(value.route.route_reason) &&
    (value.route.fallback_used === undefined ||
      typeof value.route.fallback_used === 'boolean') &&
    isRecord(value.model) &&
    isOptionalNullableString(value.model.provider_id) &&
    isOptionalNullableString(value.model.model_id) &&
    isOptionalNullableString(value.model.model_key) &&
    (value.space === null ||
      value.space === undefined ||
      (isRecord(value.space) &&
        isString(value.space.id) &&
        isString(value.space.name))) &&
    Array.isArray(value.memories) &&
    value.memories.every(
      (item) =>
        isRecord(item) &&
        isString(item.id) &&
        isString(item.category) &&
        isString(item.subject),
    ) &&
    isRecord(value.style_notes) &&
    isFiniteNumber(value.style_notes.count) &&
    Array.isArray(value.style_notes.preview) &&
    value.style_notes.preview.every(isString) &&
    Array.isArray(value.sources) &&
    value.sources.every(isChatToolSource) &&
    Array.isArray(value.tools) &&
    value.tools.every(
      (item) =>
        isRecord(item) &&
        isString(item.tool_name) &&
        isString(item.status) &&
        isString(item.summary),
    )
  );
}

export function isMessageContextResponse(
  value: unknown,
): value is MessageContextResponse {
  return isRecord(value) && isMessageContext(value.context);
}

function isActivityEntry(value: unknown): value is ActivityEntry {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.kind) &&
    isString(value.action) &&
    isString(value.target_type) &&
    isOptionalNullableString(value.target_id) &&
    isString(value.summary) &&
    typeof value.undoable === 'boolean' &&
    isString(value.undo_state) &&
    isString(value.source) &&
    isOptionalNullableString(value.expires_at) &&
    isString(value.created_at) &&
    isOptionalNullableString(value.undone_at)
  );
}

export function isActivityListResponse(
  value: unknown,
): value is ActivityListResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.activity) &&
    value.activity.every(isActivityEntry) &&
    isFiniteNumber(value.total)
  );
}

export function isActivityUndoResponse(
  value: unknown,
): value is ActivityUndoResponse {
  return isRecord(value) && isActivityEntry(value.activity);
}

export function isTrustOffer(value: unknown): value is TrustOffer {
  return (
    isRecord(value) &&
    isString(value.tool_name) &&
    isFiniteNumber(value.approvals_count) &&
    isFiniteNumber(value.threshold)
  );
}

export function isTrustRuleResponse(value: unknown): value is TrustRuleResponse {
  return (
    isRecord(value) &&
    isRecord(value.trust_rule) &&
    isString(value.trust_rule.tool_name) &&
    Array.isArray(value.trusted_tools) &&
    value.trusted_tools.every(isString) &&
    Array.isArray(value.trust_offers) &&
    value.trust_offers.every(isTrustOffer)
  );
}

export function isTrustRevokeResponse(
  value: unknown,
): value is TrustRevokeResponse {
  return (
    isRecord(value) &&
    typeof value.removed === 'boolean' &&
    isString(value.tool_name) &&
    Array.isArray(value.trusted_tools) &&
    value.trusted_tools.every(isString) &&
    Array.isArray(value.trust_offers) &&
    value.trust_offers.every(isTrustOffer)
  );
}

export function isPermissionSummary(value: unknown): value is PermissionSummary {
  if (!isRecord(value)) {
    return false;
  }
  const search = value.search;
  const google = value.google;
  const voice = value.voice;
  const capture = value.capture;
  const notifications = value.notifications;
  const provider = value.provider;
  const telegram = value.telegram;
  return (
    typeof value.auth_configured === 'boolean' &&
    isRecord(provider) &&
    isString(provider.name) &&
    typeof provider.configured === 'boolean' &&
    isRecord(search) &&
    isString(search.provider) &&
    typeof search.configured === 'boolean' &&
    Array.isArray(search.order) &&
    search.order.every(isString) &&
    isRecord(search.providers) &&
    typeof search.providers.tavily === 'boolean' &&
    typeof search.providers.exa === 'boolean' &&
    typeof search.providers.searxng === 'boolean' &&
    typeof search.providers.brave === 'boolean' &&
    isRecord(google) &&
    typeof google.enabled === 'boolean' &&
    typeof google.configured === 'boolean' &&
    typeof google.connected === 'boolean' &&
    typeof google.needs_reauth === 'boolean' &&
    Array.isArray(google.read_services) &&
    google.read_services.every(
      (item) =>
        isRecord(item) &&
        isString(item.id) &&
        typeof item.enabled === 'boolean' &&
        typeof item.available === 'boolean',
    ) &&
    Array.isArray(google.write_features) &&
    google.write_features.every(
      (item) =>
        isRecord(item) &&
        isString(item.id) &&
        isString(item.service) &&
        typeof item.enabled === 'boolean' &&
        typeof item.available === 'boolean',
    ) &&
    isRecord(telegram) &&
    typeof telegram.configured === 'boolean' &&
    isRecord(voice) &&
    typeof voice.enabled === 'boolean' &&
    typeof voice.stt_configured === 'boolean' &&
    typeof voice.tts_configured === 'boolean' &&
    isRecord(capture) &&
    typeof capture.gmail_enabled === 'boolean' &&
    typeof capture.drive_enabled === 'boolean' &&
    typeof value.drive_delete_enabled === 'boolean' &&
    isRecord(notifications) &&
    typeof notifications.telegram_configured === 'boolean'
  );
}

function isToolPolicyLimits(value: unknown): boolean {
  return (
    isRecord(value) &&
    isFiniteNumber(value.max_tool_calls_per_turn) &&
    isFiniteNumber(value.max_model_round_trips_per_turn) &&
    isFiniteNumber(value.max_web_searches_per_turn) &&
    isFiniteNumber(value.max_web_searches_per_day) &&
    isFiniteNumber(value.per_tool_timeout_seconds) &&
    isFiniteNumber(value.turn_timeout_seconds) &&
    isFiniteNumber(value.max_tool_result_chars)
  );
}

export function isToolPolicy(value: unknown): value is ToolPolicy {
  return (
    isRecord(value) &&
    isFiniteNumber(value.version) &&
    typeof value.chat_tools_enabled === 'boolean' &&
    typeof value.voice_chat_tools_enabled === 'boolean' &&
    Array.isArray(value.auto_approve) &&
    value.auto_approve.every(isString) &&
    Array.isArray(value.read_webpage_auto_approve_scope) &&
    value.read_webpage_auto_approve_scope.every(isString) &&
    isToolPolicyLimits(value.limits) &&
    isString(value.timezone) &&
    isOptionalStringArray(value.trusted_tools) &&
    (value.trust_offers === undefined ||
      (Array.isArray(value.trust_offers) &&
        value.trust_offers.every(isTrustOffer))) &&
    (value.trust_threshold === undefined ||
      isFiniteNumber(value.trust_threshold))
  );
}

export function isToolApprovalListResponse(
  value: unknown,
): value is ToolApprovalListResponse {
  return (
    isRecord(value) &&
    Array.isArray(value.approvals) &&
    value.approvals.every(isToolApproval) &&
    isFiniteNumber(value.total)
  );
}

export function isToolApprovalActionResponse(
  value: unknown,
): value is ToolApprovalActionResponse {
  return isRecord(value) && isToolApproval(value.approval);
}

function invalidStream(message = 'The backend sent an unreadable stream event.'): ApiError {
  return new ApiError({ status: 502, code: 'invalid_stream', message });
}

/**
 * Convert a parsed SSE frame into a typed chat event.
 * Returns null for stream keepalive/[DONE]/unknown events.
 */
export function parseChatStreamEvent(frame: SseMessage): ChatStreamEvent | null {
  if (frame.data === '[DONE]') {
    return null;
  }

  let payload: unknown;
  try {
    payload = JSON.parse(frame.data);
  } catch {
    throw invalidStream();
  }

  if (!isRecord(payload)) {
    throw invalidStream();
  }

  switch (frame.event) {
    case 'start':
      if (
        !isString(payload.conversation_id) ||
        !isString(payload.user_message_id) ||
        !isString(payload.assistant_message_id)
      ) {
        throw invalidStream();
      }
      return {
        type: 'start',
        conversation_id: payload.conversation_id,
        user_message_id: payload.user_message_id,
        assistant_message_id: payload.assistant_message_id,
      };
    case 'delta':
      if (!isString(payload.text)) {
        throw invalidStream();
      }
      return { type: 'delta', text: payload.text };
    case 'done':
      if (
        !isString(payload.conversation_id) ||
        !isString(payload.user_message_id) ||
        !isMessage(payload.assistant_message)
      ) {
        throw invalidStream();
      }
      return {
        type: 'done',
        conversation_id: payload.conversation_id,
        user_message_id: payload.user_message_id,
        assistant_message: payload.assistant_message,
      };
    case 'error':
      if (
        !isString(payload.code) ||
        !isString(payload.message) ||
        !isString(payload.conversation_id) ||
        !isString(payload.assistant_message_id) ||
        !isMessage(payload.assistant_message)
      ) {
        throw invalidStream();
      }
      return {
        type: 'error',
        code: payload.code,
        message: payload.message,
        conversation_id: payload.conversation_id,
        assistant_message_id: payload.assistant_message_id,
        assistant_message: payload.assistant_message,
      };
    case 'cancelled':
      if (
        !isString(payload.conversation_id) ||
        !isString(payload.assistant_message_id) ||
        !isMessage(payload.assistant_message)
      ) {
        throw invalidStream();
      }
      return {
        type: 'cancelled',
        conversation_id: payload.conversation_id,
        assistant_message_id: payload.assistant_message_id,
        assistant_message: payload.assistant_message,
      };
    case 'tool_started':
    case 'tool_finished': {
      if (
        !isString(payload.conversation_id) ||
        !isString(payload.assistant_message_id) ||
        !isString(payload.tool_call_id) ||
        !isString(payload.tool_name) ||
        !isOptionalNullableString(payload.label) ||
        !isOptionalNullableString(payload.status) ||
        !isOptionalNullableString(payload.summary) ||
        !isOptionalNullableString(payload.error_code)
      ) {
        throw invalidStream();
      }
      return {
        type: frame.event,
        conversation_id: payload.conversation_id,
        assistant_message_id: payload.assistant_message_id,
        tool_call_id: payload.tool_call_id,
        tool_name: payload.tool_name,
        label: isString(payload.label) ? payload.label : undefined,
        status: isString(payload.status) ? payload.status : undefined,
        summary: isString(payload.summary) ? payload.summary : undefined,
        error_code: isString(payload.error_code) ? payload.error_code : undefined,
      };
    }
    case 'approval_required':
      if (
        !isString(payload.conversation_id) ||
        !isString(payload.assistant_message_id) ||
        !isString(payload.tool_call_id) ||
        !isString(payload.tool_name) ||
        !isOptionalNullableString(payload.label) ||
        !isOptionalNullableString(payload.status) ||
        !isOptionalNullableString(payload.summary) ||
        !isOptionalNullableString(payload.error_code) ||
        !isToolApproval(payload.approval)
      ) {
        throw invalidStream();
      }
      return {
        type: 'approval_required',
        conversation_id: payload.conversation_id,
        assistant_message_id: payload.assistant_message_id,
        tool_call_id: payload.tool_call_id,
        tool_name: payload.tool_name,
        label: isString(payload.label) ? payload.label : undefined,
        status: isString(payload.status) ? payload.status : undefined,
        summary: isString(payload.summary) ? payload.summary : undefined,
        error_code: isString(payload.error_code) ? payload.error_code : undefined,
        approval: payload.approval,
      };
    case 'sources':
      if (
        !isString(payload.conversation_id) ||
        !isString(payload.assistant_message_id) ||
        !Array.isArray(payload.sources) ||
        !payload.sources.every(isChatToolSource)
      ) {
        throw invalidStream();
      }
      return {
        type: 'sources',
        conversation_id: payload.conversation_id,
        assistant_message_id: payload.assistant_message_id,
        sources: payload.sources,
      };
    case 'notice':
      if (
        !isString(payload.conversation_id) ||
        !isString(payload.assistant_message_id) ||
        !isString(payload.code) ||
        !isString(payload.message)
      ) {
        throw invalidStream();
      }
      return {
        type: 'notice',
        conversation_id: payload.conversation_id,
        assistant_message_id: payload.assistant_message_id,
        code: payload.code,
        message: payload.message,
        reconnect_google: payload.reconnect_google === true,
      };
    default:
      return null;
  }
}


function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function isNullableNumber(value: unknown): value is number | null {
  return value === null || isFiniteNumber(value);
}

function isVoiceTimings(value: unknown): value is VoiceTimings {
  return (
    isRecord(value) &&
    isNullableNumber(value.stt_ms) &&
    isNullableNumber(value.llm_ms) &&
    isNullableNumber(value.tts_first_chunk_ms) &&
    isNullableNumber(value.total_ms)
  );
}

function hasOptionalTimings(payload: Record<string, unknown>): boolean {
  return payload.timings === undefined || isVoiceTimings(payload.timings);
}

/**
 * Convert a parsed SSE frame from POST /voice/turns into a typed voice event.
 * Returns null for unknown keepalive events.
 */
export function parseVoiceStreamEvent(frame: SseMessage): VoiceStreamEvent | null {
  if (frame.data === '[DONE]') {
    return null;
  }

  let payload: unknown;
  try {
    payload = JSON.parse(frame.data);
  } catch {
    throw invalidStream();
  }
  if (!isRecord(payload)) {
    throw invalidStream();
  }

  switch (frame.event) {
    case 'session': {
      const tts = payload.tts;
      if (
        !isString(payload.session_id) ||
        !isOptionalNullableString(payload.conversation_id) ||
        !isRecord(tts) ||
        !isString(tts.provider) ||
        !isString(tts.mode) ||
        (tts.mode !== 'browser' && tts.mode !== 'server') ||
        !isString(tts.model) ||
        !isString(tts.voice) ||
        !isFiniteNumber(payload.max_session_seconds) ||
        !isFiniteNumber(payload.max_recording_seconds)
      ) {
        throw invalidStream();
      }
      return {
        type: 'session',
        session_id: payload.session_id,
        conversation_id: isNullableString(payload.conversation_id)
          ? payload.conversation_id
          : null,
        tts: {
          provider: tts.provider,
          mode: tts.mode,
          model: tts.model,
          voice: tts.voice,
        },
        max_session_seconds: payload.max_session_seconds,
        max_recording_seconds: payload.max_recording_seconds,
      };
    }
    case 'state':
      if (
        !isString(payload.state) ||
        !['transcribing', 'thinking', 'speaking'].includes(payload.state)
      ) {
        throw invalidStream();
      }
      return {
        type: 'state',
        state: payload.state as 'transcribing' | 'thinking' | 'speaking',
      };
    case 'transcript':
      if (!isString(payload.text) || !isString(payload.conversation_id)) {
        throw invalidStream();
      }
      return {
        type: 'transcript',
        text: payload.text,
        conversation_id: payload.conversation_id,
      };
    case 'turn':
      if (
        !isString(payload.conversation_id) ||
        !isMessage(payload.user_message) ||
        !isMessage(payload.assistant_message)
      ) {
        throw invalidStream();
      }
      return {
        type: 'turn',
        conversation_id: payload.conversation_id,
        user_message: payload.user_message,
        assistant_message: payload.assistant_message,
        task_category: isString(payload.task_category)
          ? payload.task_category
          : undefined,
      };
    case 'assistant':
      if (
        !isString(payload.conversation_id) ||
        !isString(payload.assistant_message_id) ||
        !isString(payload.delta)
      ) {
        throw invalidStream();
      }
      return {
        type: 'assistant',
        conversation_id: payload.conversation_id,
        assistant_message_id: payload.assistant_message_id,
        delta: payload.delta,
      };
    case 'speech': {
      if (!isFiniteNumber(payload.index)) {
        throw invalidStream();
      }
      if (payload.kind === 'browser') {
        if (!isString(payload.text) || !isOptionalNullableString(payload.voice)) {
          throw invalidStream();
        }
        return {
          type: 'speech',
          kind: 'browser',
          index: payload.index,
          text: payload.text,
          voice: isString(payload.voice) ? payload.voice : undefined,
        };
      }
      if (payload.kind === 'server') {
        if (!isString(payload.media_type) || !isString(payload.audio_base64)) {
          throw invalidStream();
        }
        return {
          type: 'speech',
          kind: 'server',
          index: payload.index,
          media_type: payload.media_type,
          audio_base64: payload.audio_base64,
        };
      }
      throw invalidStream();
    }
    case 'done': {
      if (
        !isString(payload.conversation_id) ||
        !isMessage(payload.assistant_message) ||
        !hasOptionalTimings(payload)
      ) {
        throw invalidStream();
      }
      if (
        payload.speech_error !== undefined &&
        (!isRecord(payload.speech_error) ||
          !isString(payload.speech_error.code) ||
          !isString(payload.speech_error.message))
      ) {
        throw invalidStream();
      }
      return {
        type: 'done',
        session_id: isString(payload.session_id) ? payload.session_id : undefined,
        conversation_id: payload.conversation_id,
        user_message_id: isString(payload.user_message_id)
          ? payload.user_message_id
          : undefined,
        assistant_message: payload.assistant_message,
        timings: isVoiceTimings(payload.timings) ? payload.timings : undefined,
        speech_error: isRecord(payload.speech_error)
          ? {
              code: String(payload.speech_error.code),
              message: String(payload.speech_error.message),
            }
          : undefined,
      };
    }
    case 'error': {
      if (
        !isString(payload.code) ||
        !isString(payload.message) ||
        !isOptionalNullableString(payload.conversation_id) ||
        !hasOptionalTimings(payload)
      ) {
        throw invalidStream();
      }
      if (
        payload.assistant_message !== undefined &&
        !isMessage(payload.assistant_message)
      ) {
        throw invalidStream();
      }
      return {
        type: 'error',
        code: payload.code,
        message: payload.message,
        conversation_id: isString(payload.conversation_id)
          ? payload.conversation_id
          : null,
        session_id: isString(payload.session_id) ? payload.session_id : undefined,
        assistant_message_id: isString(payload.assistant_message_id)
          ? payload.assistant_message_id
          : undefined,
        assistant_message: isMessage(payload.assistant_message)
          ? payload.assistant_message
          : undefined,
        timings: isVoiceTimings(payload.timings) ? payload.timings : undefined,
      };
    }
    case 'cancelled': {
      if (!hasOptionalTimings(payload)) {
        throw invalidStream();
      }
      if (
        payload.assistant_message !== undefined &&
        payload.assistant_message !== null &&
        !isMessage(payload.assistant_message)
      ) {
        throw invalidStream();
      }
      return {
        type: 'cancelled',
        session_id: isString(payload.session_id) ? payload.session_id : undefined,
        conversation_id: isOptionalNullableString(payload.conversation_id)
          ? (payload.conversation_id ?? null)
          : undefined,
        reason: isString(payload.reason) ? payload.reason : undefined,
        assistant_message_id: isString(payload.assistant_message_id)
          ? payload.assistant_message_id
          : undefined,
        assistant_message: isMessage(payload.assistant_message)
          ? payload.assistant_message
          : null,
        timings: isVoiceTimings(payload.timings) ? payload.timings : undefined,
      };
    }
    default:
      return null;
  }
}
