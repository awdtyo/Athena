import type {
  ChatStreamEvent,
  Message,
  MessageRole,
  MessageStatus,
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
    (value.fallback_used === undefined || typeof value.fallback_used === 'boolean')
  );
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
