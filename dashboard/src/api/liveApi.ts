import type {
  AthenaApi,
  ChatStreamEvent,
  Conversation,
  HealthResponse,
  LogoutResponse,
  Message,
  ReadyResponse,
  RequestOptions,
  SessionResponse,
  StreamMessageOptions,
} from './types';
import { ApiError, createAbortError, isAbortError, toApiError } from './errors';
import { parseChatStreamEvent, isMessage } from './streamEvents';
import { SseParser } from '../lib/sse';

interface FetchOptions {
  method?: 'GET' | 'POST';
  body?: unknown;
  signal?: AbortSignal;
  accept?: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isString(value: unknown): value is string {
  return typeof value === 'string';
}

function isConversation(value: unknown): value is Conversation {
  return (
    isRecord(value) &&
    isString(value.id) &&
    isString(value.title) &&
    isString(value.created_at) &&
    isString(value.updated_at)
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

function isReadyResponse(value: unknown): value is ReadyResponse {
  if (!isRecord(value) || !isString(value.status) || !isRecord(value.checks)) {
    return false;
  }
  const { database, auth, llm_provider: provider } = value.checks;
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
    (provider.reason === null || isString(provider.reason))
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
    if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(options.body);
    }

    try {
      return await this.fetchImpl(`${this.baseUrl}${path}`, {
        method: options.method ?? 'GET',
        headers,
        credentials: 'include',
        signal: options.signal,
        body,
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

  async streamMessage(
    conversationId: string,
    content: string,
    options: StreamMessageOptions,
  ): Promise<void> {
    const response = await this.fetchRaw(
      `/conversations/${encodeURIComponent(conversationId)}/messages`,
      {
        method: 'POST',
        body: { content, stream: true },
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
}
