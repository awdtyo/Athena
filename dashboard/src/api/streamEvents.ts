import type { ChatStreamEvent, Message, MessageRole, MessageStatus } from './types';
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
