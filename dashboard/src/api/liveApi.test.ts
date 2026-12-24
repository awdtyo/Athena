import { describe, expect, it, vi } from 'vitest';
import { ApiError } from './errors';
import { LiveAthenaApi } from './liveApi';
import type {
  ChatStreamEvent,
  Conversation,
  Message,
  VoiceStreamEvent,
} from './types';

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

const modelHealth = {
  model_key: 'test-smart',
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

const intelligence = {
  registry: {
    version: 1,
    providers: [
      {
        id: 'test-provider',
        label: 'Test Provider',
        adapter: 'openai_compatible',
        base_url: 'https://provider.example.invalid/v1',
        enabled: true,
        configured: true,
        data_policy: 'Synthetic provider policy.',
        warnings: [],
      },
    ],
    models: [
      {
        key: 'test-smart',
        provider: 'test-provider',
        model_id: 'synthetic/smart',
        label: 'Test Smart',
        description: 'Synthetic model for tests.',
        enabled: true,
        billing: 'free',
        priority: 20,
        timeout_seconds: 30,
        capabilities: ['text', 'streaming', 'tool_calling'],
        tasks: ['everyday_conversation', 'coding'],
        warnings: [],
        configured: true,
        available: true,
        availability_reason: null,
        health: modelHealth,
      },
    ],
  },
  mode: {
    mode: 'auto',
    manual_model_key: null,
    updated_at: '2026-12-17T10:00:00.000Z',
  },
  task_categories: ['everyday_conversation', 'coding'],
  task_routes: {
    everyday_conversation: {
      task_category: 'everyday_conversation',
      model_keys: ['test-smart'],
      custom_model_keys: null,
      available_model_keys: ['test-smart'],
    },
    coding: {
      task_category: 'coding',
      model_keys: ['test-smart'],
      custom_model_keys: null,
      available_model_keys: ['test-smart'],
    },
  },
  routing: {
    max_attempts: 3,
    cooldown_seconds: 60,
    quota: 'unknown',
  },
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

  it('loads and validates the model registry from GET /intelligence', async () => {
    const { fetchImpl, calls } = createFetch(async () => jsonResponse(intelligence));
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const result = await api.getIntelligence();

    expect(calls[0].url).toBe('http://127.0.0.1:8000/intelligence');
    expect(calls[0].init.method).toBe('GET');
    expect(calls[0].init.credentials).toBe('include');
    expect(result).toEqual(intelligence);
  });

  it('rejects intelligence payloads with malformed model health', async () => {
    const malformed = {
      ...intelligence,
      registry: {
        ...intelligence.registry,
        models: [
          {
            ...intelligence.registry.models[0],
            health: { ...modelHealth, consecutive_failures: 'zero' },
          },
        ],
      },
    };
    const { fetchImpl } = createFetch(async () => jsonResponse(malformed));
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await expect(api.getIntelligence()).rejects.toMatchObject({
      status: 502,
      code: 'invalid_response',
    });
  });

  it('updates and clears a conversation override with PUT', async () => {
    const { fetchImpl, calls } = createFetch(async (_url, init) => {
      const body = JSON.parse(String(init.body)) as { model_key: string | null };
      return jsonResponse({
        conversation: { ...conversation, override_model_key: body.model_key },
      });
    });
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const updated = await api.setConversationOverride('conv/1', 'test-smart');
    const cleared = await api.setConversationOverride('conv/1', null);

    expect(calls[0].url).toBe(
      'http://127.0.0.1:8000/conversations/conv%2F1/override',
    );
    expect(calls[0].init.method).toBe('PUT');
    expect(calls[0].init.credentials).toBe('include');
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      model_key: 'test-smart',
    });
    expect(updated.override_model_key).toBe('test-smart');
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      model_key: null,
    });
    expect(cleared.override_model_key).toBeNull();
  });

  it('updates routing mode with explicit auto and manual payloads', async () => {
    const { fetchImpl, calls } = createFetch(async (_url, init) => {
      const body = JSON.parse(String(init.body)) as {
        mode: 'auto' | 'manual';
        manual_model_key: string | null;
      };
      return jsonResponse({
        mode: {
          mode: body.mode,
          manual_model_key: body.manual_model_key,
          updated_at: '2026-12-17T10:00:00.000Z',
        },
      });
    });
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const manual = await api.setRoutingMode('manual', 'test-smart');
    const auto = await api.setRoutingMode('auto', 'test-smart');

    expect(calls[0].url).toBe('http://127.0.0.1:8000/intelligence/mode');
    expect(calls[0].init.method).toBe('PUT');
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      mode: 'manual',
      manual_model_key: 'test-smart',
    });
    expect(manual).toMatchObject({
      mode: 'manual',
      manual_model_key: 'test-smart',
    });
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      mode: 'auto',
      manual_model_key: null,
    });
    expect(auto).toMatchObject({ mode: 'auto', manual_model_key: null });
  });

  it('updates a task route through the encoded category path', async () => {
    const taskRoute = {
      task_category: 'research/analysis',
      model_keys: ['test-lite', 'test-smart'],
      custom_model_keys: ['test-lite', 'test-smart'],
      available_model_keys: ['test-lite', 'test-smart'],
    };
    const { fetchImpl, calls } = createFetch(async () =>
      jsonResponse({ task_route: taskRoute }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const result = await api.setTaskRoute('research/analysis', [
      'test-lite',
      'test-smart',
    ]);

    expect(calls[0].url).toBe(
      'http://127.0.0.1:8000/intelligence/tasks/research%2Fanalysis',
    );
    expect(calls[0].init.method).toBe('PUT');
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      model_keys: ['test-lite', 'test-smart'],
    });
    expect(result).toEqual(taskRoute);
  });

  it('runs a model test through the protected POST endpoint', async () => {
    const resultPayload = {
      model_key: 'test/smart',
      ok: false,
      code: 'provider_rate_limited',
      message: 'The provider rate limit was reached.',
      latency_ms: 200,
      sample: '',
      quota: 'unknown',
      health: {
        ...modelHealth,
        model_key: 'test/smart',
        status: 'degraded',
        last_result: 'error',
        last_latency_ms: 200,
        last_failure_at: '2026-12-17T10:00:00.000Z',
        last_error_code: 'provider_rate_limited',
        consecutive_failures: 1,
        cooldown_until: '2026-12-17T10:01:00.000Z',
      },
    };
    const { fetchImpl, calls } = createFetch(async () =>
      jsonResponse(resultPayload),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const result = await api.testModel('test/smart');

    expect(calls[0].url).toBe(
      'http://127.0.0.1:8000/intelligence/models/test%2Fsmart/test',
    );
    expect(calls[0].init.method).toBe('POST');
    expect(calls[0].init.body).toBeUndefined();
    expect(result).toEqual(resultPayload);
  });

  it('sends task category and temporary model key only when supplied', async () => {
    const makeStream = () => {
      const encoder = new TextEncoder();
      return new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(
            encoder.encode(
              `event: start\ndata: ${JSON.stringify({
                conversation_id: 'conv-1',
                user_message_id: 'msg-user',
                assistant_message_id: 'msg-assistant',
              })}\n\n` +
                `event: done\ndata: ${JSON.stringify({
                  conversation_id: 'conv-1',
                  user_message_id: 'msg-user',
                  assistant_message: assistantMessage,
                })}\n\n`,
            ),
          );
          controller.close();
        },
      });
    };
    const { fetchImpl, calls } = createFetch(async () =>
      new Response(makeStream(), {
        status: 200,
        headers: { 'Content-Type': 'text/event-stream' },
      }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await api.streamMessage('conv-1', 'First prompt', {
      onEvent: () => undefined,
      taskCategory: 'coding',
      temporaryModelKey: 'test-lite',
    });
    await api.streamMessage('conv-1', 'Second prompt', {
      onEvent: () => undefined,
      taskCategory: 'everyday_conversation',
      temporaryModelKey: null,
    });

    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      content: 'First prompt',
      stream: true,
      task_category: 'coding',
      temporary_model_key: 'test-lite',
    });
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      content: 'Second prompt',
      stream: true,
      task_category: 'everyday_conversation',
    });
  });

  it('preserves optional message routing attribution and rejects malformed attribution', async () => {
    const attributed = {
      ...assistantMessage,
      model_key: 'test-smart',
      provider_id: 'test-provider',
      model_id: 'synthetic/smart',
      route_mode: 'auto',
      task_category: 'coding',
      fallback_used: true,
    };
    const { fetchImpl } = createFetch(async () =>
      jsonResponse({ conversation, messages: [attributed] }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const result = await api.getMessages('conv-1');
    expect(result.messages[0]).toEqual(attributed);

    const malformedApi = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl: async () =>
        jsonResponse({
          conversation,
          messages: [{ ...assistantMessage, fallback_used: 'yes' }],
        }),
    });
    await expect(malformedApi.getMessages('conv-1')).rejects.toMatchObject({
      status: 502,
      code: 'invalid_response',
    });
  });

  it('lists memories with query filters and parses the paginated response', async () => {
    const memory = {
      id: 'memory-1',
      category: 'user_preference',
      content: 'Synthetic preference: concise answers.',
      subject: 'response_style',
      source: 'user_explicit',
      source_ref: null,
      confidence: 0.9,
      status: 'active',
      supersedes_id: null,
      superseded_by: null,
      conversation_id: null,
      created_at: '2026-12-17T10:00:00.000Z',
      updated_at: '2026-12-17T10:00:00.000Z',
    };
    const { fetchImpl, calls } = createFetch(async () =>
      jsonResponse({ memories: [memory], total: 1, limit: 10, offset: 2 }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const result = await api.listMemories({
      query: '  concise ',
      category: 'user_preference',
      source: 'user_explicit',
      status: 'active',
      limit: 10,
      offset: 2,
    });
    await api.listMemories();

    expect(calls[0].url).toBe(
      'http://127.0.0.1:8000/memories?query=concise&category=user_preference&source=user_explicit&status=active&limit=10&offset=2',
    );
    expect(calls[0].init.method).toBe('GET');
    expect(calls[0].init.credentials).toBe('include');
    expect(calls[1].url).toBe('http://127.0.0.1:8000/memories');
    expect(result).toEqual({
      memories: [memory],
      total: 1,
      limit: 10,
      offset: 2,
    });
  });

  it('reads, creates, updates, deletes and exports memories through protected endpoints', async () => {
    const memory = {
      id: 'memory/1',
      category: 'project_goal',
      content: 'Synthetic goal: finish the memory dashboard.',
      subject: 'memory_goal',
      source: 'user_explicit',
      source_ref: null,
      confidence: 0.85,
      status: 'active',
      supersedes_id: null,
      superseded_by: null,
      conversation_id: null,
      created_at: '2026-12-17T10:00:00.000Z',
      updated_at: '2026-12-17T10:00:00.000Z',
    };
    const history = {
      id: 1,
      memory_id: memory.id,
      action: 'created',
      previous_content: null,
      new_content: memory.content,
      actor: 'user',
      created_at: '2026-12-17T10:00:00.000Z',
    };
    const { fetchImpl, calls } = createFetch(async (url, init) => {
      const method = init.method ?? 'GET';
      if (url.endsWith('/memories/export')) {
        return jsonResponse({
          version: 1,
          exported_at: '2026-12-17T10:00:00.000Z',
          memories: [memory],
          history: [history],
        });
      }
      if (url.endsWith('/memories/memory%2F1')) {
        if (method === 'DELETE') {
          return jsonResponse({ deleted: true, id: 'memory/1' });
        }
        if (method === 'PUT') {
          const body = JSON.parse(String(init.body)) as { content?: string };
          return jsonResponse({
            memory: { ...memory, content: body.content ?? memory.content },
          });
        }
        return jsonResponse({ memory, history: [history] });
      }
      if (url.endsWith('/memories') && method === 'POST') {
        const body = JSON.parse(String(init.body)) as { content: string };
        return jsonResponse({
          memory: { ...memory, id: 'memory-2', content: body.content },
        });
      }
      return jsonResponse({}, 404);
    });
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const detail = await api.getMemory('memory/1');
    const created = await api.createMemory({
      category: 'project_goal',
      content: 'Synthetic new goal.',
      confidence: 0.85,
    });
    const updated = await api.updateMemory('memory/1', {
      content: 'Synthetic corrected goal.',
    });
    const deleted = await api.deleteMemory('memory/1');
    const exported = await api.exportMemories();

    expect(calls[0].url).toBe('http://127.0.0.1:8000/memories/memory%2F1');
    expect(calls[0].init.method).toBe('GET');
    expect(detail).toEqual({ memory, history: [history] });

    expect(calls[1].url).toBe('http://127.0.0.1:8000/memories');
    expect(calls[1].init.method).toBe('POST');
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      category: 'project_goal',
      content: 'Synthetic new goal.',
      confidence: 0.85,
    });
    expect(created.id).toBe('memory-2');

    expect(calls[2].url).toBe('http://127.0.0.1:8000/memories/memory%2F1');
    expect(calls[2].init.method).toBe('PUT');
    expect(JSON.parse(String(calls[2].init.body))).toEqual({
      content: 'Synthetic corrected goal.',
    });
    expect(updated.content).toBe('Synthetic corrected goal.');

    expect(calls[3].url).toBe('http://127.0.0.1:8000/memories/memory%2F1');
    expect(calls[3].init.method).toBe('DELETE');
    expect(deleted).toEqual({ deleted: true, id: 'memory/1' });

    expect(calls[4].url).toBe('http://127.0.0.1:8000/memories/export');
    expect(calls[4].init.method).toBe('GET');
    expect(exported).toMatchObject({
      version: 1,
      memories: [memory],
      history: [history],
    });
  });

  it('rejects malformed memory payloads with a safe invalid_response error', async () => {
    const { fetchImpl } = createFetch(async () =>
      jsonResponse({
        memories: [{ id: 'memory-1', category: 'unknown_category' }],
        total: 1,
        limit: 50,
        offset: 0,
      }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await expect(api.listMemories()).rejects.toMatchObject({
      status: 502,
      code: 'invalid_response',
    });
  });

  it('surfaces model_unavailable errors from the streaming message endpoint', async () => {
    const { fetchImpl } = createFetch(async () =>
      jsonResponse(
        {
          error: {
            code: 'model_unavailable',
            message: 'Selected model is unavailable.',
          },
        },
        409,
      ),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await expect(
      api.streamMessage('conv-1', 'Hi', {
        onEvent: () => undefined,
        temporaryModelKey: 'test-disabled',
      }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'model_unavailable',
      message: 'Selected model is unavailable.',
    });
  });
  it('posts raw voice audio and parses the typed speech SSE pipeline', async () => {
    const encoder = new TextEncoder();
    const userMessage: Message = {
      id: 'msg-user',
      conversation_id: 'conv-1',
      role: 'user',
      content: 'Synthetic voice transcript.',
      status: 'complete',
      created_at: '2026-12-17T10:00:00.000Z',
      updated_at: '2026-12-17T10:00:00.000Z',
    };
    const voiceAssistant: Message = {
      ...assistantMessage,
      content: 'A spoken synthetic reply.',
    };
    const frames = [
      `event: session\ndata: ${JSON.stringify({
        session_id: 'voice-1',
        conversation_id: 'conv-1',
        tts: {
          provider: 'browser',
          mode: 'browser',
          model: 'browser-speech-synthesis',
          voice: 'autumn',
        },
        max_session_seconds: 90,
        max_recording_seconds: 60,
      })}\n\n`,
      `event: state\ndata: ${JSON.stringify({ state: 'transcribing' })}\n\n`,
      `event: transcript\ndata: ${JSON.stringify({
        text: 'Synthetic voice transcript.',
        conversation_id: 'conv-1',
      })}\n\n`,
      `event: state\ndata: ${JSON.stringify({ state: 'thinking' })}\n\n`,
      `event: turn\ndata: ${JSON.stringify({
        conversation_id: 'conv-1',
        user_message: userMessage,
        assistant_message: { ...voiceAssistant, content: '' },
        task_category: 'coding',
      })}\n\n`,
      `event: assistant\ndata: ${JSON.stringify({
        conversation_id: 'conv-1',
        assistant_message_id: 'msg-assistant',
        delta: 'A spoken ',
      })}\n\n`,
      `event: state\ndata: ${JSON.stringify({ state: 'speaking' })}\n\n`,
      `event: speech\ndata: ${JSON.stringify({
        kind: 'browser',
        index: 0,
        text: 'A spoken synthetic reply.',
        voice: 'autumn',
      })}\n\n`,
      `event: speech\ndata: ${JSON.stringify({
        kind: 'server',
        index: 1,
        media_type: 'audio/wav',
        audio_base64: 'c3ludGhldGlj',
      })}\n\n`,
      `event: done\ndata: ${JSON.stringify({
        session_id: 'voice-1',
        conversation_id: 'conv-1',
        user_message_id: 'msg-user',
        assistant_message: voiceAssistant,
        timings: {
          stt_ms: 120,
          llm_ms: 420,
          tts_first_chunk_ms: 180,
          total_ms: 900,
        },
        speech_error: {
          code: 'tts_failed',
          message: 'Optional speech was unavailable.',
        },
      })}\n\n`,
    ].join('');
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(frames));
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
    const audio = new Blob(['synthetic audio'], { type: 'audio/webm' });
    const events: VoiceStreamEvent[] = [];

    await api.streamVoiceTurn({
      audio,
      conversationId: 'conv/1',
      taskCategory: 'coding',
      temporaryModelKey: 'test-smart',
      onEvent: (event) => events.push(event),
    });

    expect(calls[0].url).toBe(
      'http://127.0.0.1:8000/voice/turns?conversation_id=conv%2F1&task_category=coding&temporary_model_key=test-smart',
    );
    expect(calls[0].init.method).toBe('POST');
    expect(calls[0].init.body).toBe(audio);
    expect(new Headers(calls[0].init.headers).get('Content-Type')).toBe(
      'audio/webm',
    );
    expect(new Headers(calls[0].init.headers).get('Accept')).toBe(
      'text/event-stream',
    );
    expect(events.map((event) => event.type)).toEqual([
      'session',
      'state',
      'transcript',
      'state',
      'turn',
      'assistant',
      'state',
      'speech',
      'speech',
      'done',
    ]);
    expect(events[0]).toMatchObject({
      type: 'session',
      session_id: 'voice-1',
      tts: { mode: 'browser', voice: 'autumn' },
    });
    expect(events[7]).toMatchObject({
      type: 'speech',
      kind: 'browser',
      text: 'A spoken synthetic reply.',
    });
    expect(events[8]).toMatchObject({
      type: 'speech',
      kind: 'server',
      media_type: 'audio/wav',
      audio_base64: 'c3ludGhldGlj',
    });
    expect(events[9]).toMatchObject({
      type: 'done',
      assistant_message: { content: 'A spoken synthetic reply.' },
      timings: { stt_ms: 120, total_ms: 900 },
      speech_error: { code: 'tts_failed' },
    });
  });

  it('rejects malformed voice events and cancels an owner-bound session', async () => {
    const encoder = new TextEncoder();
    const malformed = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode(
            `event: state\ndata: ${JSON.stringify({ state: 'listening' })}\n\n`,
          ),
        );
        controller.close();
      },
    });
    const { fetchImpl, calls } = createFetch(async (url) =>
      url.includes('/voice/sessions/')
        ? jsonResponse({ session_id: 'voice/1', cancelled: true })
        : new Response(malformed, {
            status: 200,
            headers: { 'Content-Type': 'text/event-stream' },
          }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await expect(
      api.streamVoiceTurn({
        audio: new Blob(['audio'], { type: 'audio/webm' }),
        onEvent: () => undefined,
      }),
    ).rejects.toMatchObject({ status: 502, code: 'invalid_stream' });

    const cancelled = await api.cancelVoiceSession('voice/1');
    expect(cancelled).toEqual({ session_id: 'voice/1', cancelled: true });
    expect(calls[1].url).toBe(
      'http://127.0.0.1:8000/voice/sessions/voice%2F1',
    );
    expect(calls[1].init.method).toBe('DELETE');
  });

  it('manages custom connections and models through the granular custom provider endpoints', async () => {
    const customProvider = {
      configured: true,
      provider_id: 'custom-openai',
      connections: [
        {
          id: 'conn/a',
          name: 'Synthetic Connection',
          base_url: 'https://provider.example.invalid/v1',
          api_key_configured: true,
          model_count: 1,
          created_at: '2026-12-17T10:00:00.000Z',
          updated_at: '2026-12-17T10:00:00.000Z',
        },
      ],
      models: [
        {
          key: 'custom/abc',
          connection_id: 'conn/a',
          model_id: 'synthetic-model',
          label: 'Synthetic Model',
          timeout_seconds: 45,
          supports_tool_calling: true,
          created_at: '2026-12-17T10:00:00.000Z',
          updated_at: '2026-12-17T10:00:00.000Z',
        },
      ],
      model_key: 'custom/abc',
      label: 'Synthetic Model',
      base_url: 'https://provider.example.invalid/v1',
      model_id: 'synthetic-model',
      timeout_seconds: 45,
      supports_tool_calling: true,
      api_key_configured: true,
      updated_at: '2026-12-17T10:00:00.000Z',
    };
    const { fetchImpl, calls } = createFetch(async (url) =>
      url.endsWith('/fetch-models')
        ? jsonResponse({
            models: ['synthetic-model', 'synthetic-model-fast'],
          })
        : jsonResponse({ custom_provider: customProvider }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const created = await api.createCustomProviderConnection({
      name: 'Synthetic Connection',
      base_url: 'https://provider.example.invalid/v1',
      api_key: 'synthetic-connection-key',
    });
    await api.updateCustomProviderConnection('conn/a', {
      name: 'Renamed Connection',
      base_url: 'https://provider.example.invalid/v1',
      api_key: 'synthetic-replacement-key',
    });
    await api.updateCustomProviderConnection('conn/a', {
      name: 'Renamed Connection',
    });
    await api.addCustomProviderModels('conn/a', {
      model_ids: ['synthetic-model', 'synthetic-model-fast'],
      timeout_seconds: 45,
      supports_tool_calling: true,
    });
    await api.updateCustomProviderModel('custom/abc', {
      label: 'Updated Model',
      timeout_seconds: 60,
      supports_tool_calling: false,
    });
    const fetched = await api.fetchCustomProviderModels({
      base_url: 'https://provider.example.invalid/v1',
      connection_id: 'conn/a',
    });
    const fetchedWithKey = await api.fetchCustomProviderModels({
      base_url: 'https://provider.example.invalid/v1',
      api_key: 'synthetic-one-off-key',
    });
    await api.removeCustomProviderModel('custom/abc');
    await api.removeCustomProviderConnection('conn/a');

    expect(created.connections).toEqual(customProvider.connections);
    expect(calls.map((call) => [call.init.method, call.url])).toEqual([
      [
        'POST',
        'http://127.0.0.1:8000/intelligence/custom-provider/connections',
      ],
      [
        'PUT',
        'http://127.0.0.1:8000/intelligence/custom-provider/connections/conn%2Fa',
      ],
      [
        'PUT',
        'http://127.0.0.1:8000/intelligence/custom-provider/connections/conn%2Fa',
      ],
      [
        'POST',
        'http://127.0.0.1:8000/intelligence/custom-provider/connections/conn%2Fa/models',
      ],
      [
        'PUT',
        'http://127.0.0.1:8000/intelligence/custom-provider/models/custom%2Fabc',
      ],
      [
        'POST',
        'http://127.0.0.1:8000/intelligence/custom-provider/fetch-models',
      ],
      [
        'POST',
        'http://127.0.0.1:8000/intelligence/custom-provider/fetch-models',
      ],
      [
        'DELETE',
        'http://127.0.0.1:8000/intelligence/custom-provider/models/custom%2Fabc',
      ],
      [
        'DELETE',
        'http://127.0.0.1:8000/intelligence/custom-provider/connections/conn%2Fa',
      ],
    ]);
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      name: 'Synthetic Connection',
      base_url: 'https://provider.example.invalid/v1',
      api_key: 'synthetic-connection-key',
    });
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      name: 'Renamed Connection',
      base_url: 'https://provider.example.invalid/v1',
      api_key: 'synthetic-replacement-key',
    });
    expect(JSON.parse(String(calls[2].init.body))).toEqual({
      name: 'Renamed Connection',
    });
    expect(JSON.parse(String(calls[3].init.body))).toEqual({
      model_ids: ['synthetic-model', 'synthetic-model-fast'],
      timeout_seconds: 45,
      supports_tool_calling: true,
    });
    expect(JSON.parse(String(calls[4].init.body))).toEqual({
      label: 'Updated Model',
      timeout_seconds: 60,
      supports_tool_calling: false,
    });
    expect(JSON.parse(String(calls[5].init.body))).toEqual({
      base_url: 'https://provider.example.invalid/v1',
      connection_id: 'conn/a',
    });
    expect(JSON.parse(String(calls[6].init.body))).toEqual({
      base_url: 'https://provider.example.invalid/v1',
      api_key: 'synthetic-one-off-key',
    });
    expect(fetched).toEqual({
      models: ['synthetic-model', 'synthetic-model-fast'],
    });
    expect(fetchedWithKey).toEqual({
      models: ['synthetic-model', 'synthetic-model-fast'],
    });
  });

  it('supports the legacy custom provider save, delete and fetch endpoints', async () => {
    const customProvider = {
      configured: true,
      provider_id: 'custom-openai',
      connections: [],
      models: [],
      model_key: 'custom-openai',
      label: 'Legacy Model',
      base_url: 'https://legacy.example.invalid/v1',
      model_id: 'legacy-model',
      timeout_seconds: 30,
      supports_tool_calling: false,
      api_key_configured: true,
      updated_at: '2026-12-17T10:00:00.000Z',
    };
    const { fetchImpl, calls } = createFetch(async (url) =>
      url.endsWith('/fetch-models')
        ? jsonResponse({ models: ['legacy-model'] })
        : jsonResponse({ custom_provider: customProvider }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    await api.saveCustomProvider({
      base_url: 'https://legacy.example.invalid/v1',
      model_id: 'legacy-model',
      label: 'Legacy Model',
      timeout_seconds: 30,
      supports_tool_calling: false,
    });
    await api.fetchCustomProviderModels({
      base_url: 'https://legacy.example.invalid/v1',
      api_key: 'synthetic-legacy-key',
    });
    await api.removeCustomProvider();

    expect(calls.map((call) => [call.init.method, call.url])).toEqual([
      ['PUT', 'http://127.0.0.1:8000/intelligence/custom-provider'],
      [
        'POST',
        'http://127.0.0.1:8000/intelligence/custom-provider/fetch-models',
      ],
      ['DELETE', 'http://127.0.0.1:8000/intelligence/custom-provider'],
    ]);
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      base_url: 'https://legacy.example.invalid/v1',
      model_id: 'legacy-model',
      label: 'Legacy Model',
      timeout_seconds: 30,
      supports_tool_calling: false,
    });
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      base_url: 'https://legacy.example.invalid/v1',
      api_key: 'synthetic-legacy-key',
    });
  });

});
