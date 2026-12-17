import { describe, expect, it, vi } from 'vitest';
import { ApiError } from './errors';
import { LiveAthenaApi } from './liveApi';
import type { ChatStreamEvent, Conversation, Message } from './types';

const conversation: Conversation = {
  id: 'conv-1',
  title: 'Synthetic test conversation',
  created_at: '2026-12-17T10:00:00.000Z',
  updated_at: '2026-12-17T10:01:00.000Z',
};

const assistantMessage: Message = {
  id: 'msg-assistant',
  conversation_id: 'conv-1',
  role: 'assistant',
  content: 'Hello from the test stream.',
  status: 'complete',
  created_at: '2026-12-17T10:00:01.000Z',
  updated_at: '2026-12-17T10:00:02.000Z',
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createFetch(
  handler: (url: string, init: RequestInit) => Promise<Response>,
) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl: typeof fetch = async (input, init = {}) => {
    const url =
      typeof input === 'string'
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    calls.push({ url, init });
    return handler(url, init);
  };
  return { fetchImpl, calls };
}

describe('LiveAthenaApi', () => {
  it('normalizes the base URL and sends credentialed JSON login requests', async () => {
    const { fetchImpl, calls } = createFetch(async () =>
      jsonResponse({
        authenticated: true,
        expires_at: '2026-12-24T10:00:00.000Z',
      }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000/',
      fetchImpl,
    });

    const session = await api.login('local-test-password');

    expect(session.authenticated).toBe(true);
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe('http://127.0.0.1:8000/auth/login');
    expect(calls[0].init.method).toBe('POST');
    expect(calls[0].init.credentials).toBe('include');
    expect(new Headers(calls[0].init.headers).get('Content-Type')).toBe(
      'application/json',
    );
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      password: 'local-test-password',
    });
  });

  it('reads the documented 503 readiness body instead of treating it as an error', async () => {
    const notReady = {
      status: 'not_ready',
      checks: {
        database: { ok: true },
        auth: { configured: true, reason: null },
        llm_provider: {
          configured: false,
          provider: 'groq',
          model: 'test-model',
          reason: 'provider_not_configured',
        },
      },
    };
    const { fetchImpl } = createFetch(async () => jsonResponse(notReady, 503));
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await expect(api.getReadiness()).resolves.toEqual(notReady);
  });

  it('normalizes backend error envelopes including request id and fields', async () => {
    const { fetchImpl } = createFetch(async () =>
      jsonResponse(
        {
          error: {
            code: 'invalid_credentials',
            message: 'Invalid credentials.',
            request_id: 'req-123',
            fields: [{ loc: ['body', 'password'], type: 'string_too_short' }],
          },
        },
        401,
      ),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const error = await api.login('wrong').catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 401,
      code: 'invalid_credentials',
      message: 'Invalid credentials.',
      requestId: 'req-123',
      fields: [{ loc: ['body', 'password'], type: 'string_too_short' }],
    });
  });

  it('maps non-JSON failures to a safe default message and network failures to status 0', async () => {
    const { fetchImpl } = createFetch(async () => new Response('oops', { status: 500 }));
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await expect(api.getHealth()).rejects.toMatchObject({
      status: 500,
      code: 'http_500',
      message: 'The backend encountered an error.',
    });

    const offlineApi = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')),
    });
    await expect(offlineApi.getHealth()).rejects.toMatchObject({
      status: 0,
      code: 'network_error',
    });
  });

  it('streams typed start, delta and done events from split chunks', async () => {
    const encoder = new TextEncoder();
    const frames = [
      `event: start\ndata: ${JSON.stringify({
        conversation_id: 'conv-1',
        user_message_id: 'msg-user',
        assistant_message_id: 'msg-assistant',
      })}\n\n`,
      `event: delta\ndata: ${JSON.stringify({ text: 'Hello ' })}\n\n`,
      `event: delta\ndata: ${JSON.stringify({ text: 'world.' })}\n\n`,
      `event: done\ndata: ${JSON.stringify({
        conversation_id: 'conv-1',
        user_message_id: 'msg-user',
        assistant_message: assistantMessage,
      })}\n\n`,
    ].join('');
    const splitAt = frames.indexOf('event: delta') + 9;
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(frames.slice(0, splitAt)));
        controller.enqueue(encoder.encode(frames.slice(splitAt, splitAt + 17)));
        controller.enqueue(encoder.encode(frames.slice(splitAt + 17)));
        controller.close();
      },
    });
    const { fetchImpl, calls } = createFetch(async () =>
      new Response(stream, {
        status: 200,
        headers: { 'Content-Type': 'text/event-stream; charset=utf-8' },
      }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });
    const events: ChatStreamEvent[] = [];

    await api.streamMessage('conv/1', 'Hi there', {
      onEvent: (event) => events.push(event),
    });

    expect(calls[0].url).toBe(
      'http://127.0.0.1:8000/conversations/conv%2F1/messages',
    );
    expect(calls[0].init.method).toBe('POST');
    expect(calls[0].init.credentials).toBe('include');
    expect(new Headers(calls[0].init.headers).get('Accept')).toBe(
      'text/event-stream',
    );
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      content: 'Hi there',
      stream: true,
    });
    expect(events.map((event) => event.type)).toEqual([
      'start',
      'delta',
      'delta',
      'done',
    ]);
    expect(events[3]).toEqual({
      type: 'done',
      conversation_id: 'conv-1',
      user_message_id: 'msg-user',
      assistant_message: assistantMessage,
    });
  });

  it('cancels an active stream and rejects with AbortError when aborted', async () => {
    const encoder = new TextEncoder();
    let cancelled = false;
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            `event: start\ndata: ${JSON.stringify({
              conversation_id: 'conv-1',
              user_message_id: 'msg-user',
              assistant_message_id: 'msg-assistant',
            })}\n\n`,
          ),
        );
      },
      cancel() {
        cancelled = true;
      },
    });
    const { fetchImpl } = createFetch(async () =>
      new Response(stream, {
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
      }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });
    const controller = new AbortController();
    let sawStart: (() => void) | undefined;
    const started = new Promise<void>((resolve) => {
      sawStart = resolve;
    });

    const pending = api.streamMessage('conv-1', 'Hi', {
      signal: controller.signal,
      onEvent: (event) => {
        if (event.type === 'start') {
          sawStart?.();
        }
      },
    });
    await started;
    controller.abort();

    await expect(pending).rejects.toMatchObject({ name: 'AbortError' });
    expect(cancelled).toBe(true);
  });

  it('rejects streams that end before a terminal event', async () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            `event: start\ndata: ${JSON.stringify({
              conversation_id: 'conv-1',
              user_message_id: 'msg-user',
              assistant_message_id: 'msg-assistant',
            })}\n\n`,
          ),
        );
        controller.close();
      },
    });
    const { fetchImpl } = createFetch(async () =>
      new Response(stream, {
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
      }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await expect(
      api.streamMessage('conv-1', 'Hi', { onEvent: () => undefined }),
    ).rejects.toMatchObject({ code: 'incomplete_stream', status: 502 });
  });

  it('returns typed messages for a conversation', async () => {
    const { fetchImpl, calls } = createFetch(async () =>
      jsonResponse({
        conversation,
        messages: [assistantMessage],
      }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const result = await api.getMessages('conv-1');

    expect(calls[0].url).toBe(
      'http://127.0.0.1:8000/conversations/conv-1/messages',
    );
    expect(result).toEqual({ conversation, messages: [assistantMessage] });
  });
});
