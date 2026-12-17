import { describe, expect, it } from 'vitest';
import { MockAthenaApi } from './mockApi';
import type { ChatStreamEvent, TaskCategory } from './types';

const fixedNow = () => new Date('2026-12-17T10:00:00.000Z');

describe('MockAthenaApi', () => {
  it('seeds clearly synthetic demo conversations and readiness metadata', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    expect(api.mode).toBe('demo');
    const conversations = await api.listConversations();
    expect(conversations).toHaveLength(2);
    expect(conversations.every((item) => item.title.startsWith('Demo:'))).toBe(
      true,
    );

    const readiness = await api.getReadiness();
    expect(readiness.checks.llm_provider).toEqual({
      configured: true,
      provider: 'demo',
      model: 'synthetic-preview',
      reason: null,
    });
  });

  it('streams a synthetic reply and persists it for the session', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, chunkDelayMs: 0, now: fixedNow });
    const conversation = await api.createConversation();
    const events: ChatStreamEvent[] = [];

    await api.streamMessage(conversation.id, 'A synthetic prompt for testing', {
      onEvent: (event) => events.push(event),
    });

    expect(events[0]).toMatchObject({ type: 'start' });
    expect(events.filter((event) => event.type === 'delta').length).toBeGreaterThan(
      1,
    );
    const done = events.at(-1);
    expect(done).toMatchObject({ type: 'done' });

    const { conversation: updated, messages } = await api.getMessages(
      conversation.id,
    );
    expect(updated.title).toBe('A synthetic prompt for testing');
    expect(messages).toHaveLength(2);
    expect(messages[0]).toMatchObject({
      role: 'user',
      content: 'A synthetic prompt for testing',
      status: 'complete',
    });
    expect(messages[1]).toMatchObject({
      role: 'assistant',
      status: 'complete',
    });
    expect(messages[1].content).toContain('synthetic demo response');
    expect(messages[1].content).toContain('No live model or backend was contacted');
  });

  it('marks a cancelled demo response and preserves its partial text', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, chunkDelayMs: 10, now: fixedNow });
    const conversation = await api.createConversation();
    const controller = new AbortController();
    let partial = '';

    const pending = api.streamMessage(conversation.id, 'Stop this demo reply', {
      signal: controller.signal,
      onEvent: (event) => {
        if (event.type === 'delta') {
          partial += event.text;
          controller.abort();
        }
      },
    });

    await expect(pending).rejects.toMatchObject({ name: 'AbortError' });
    expect(partial.length).toBeGreaterThan(0);

    const { messages } = await api.getMessages(conversation.id);
    expect(messages).toHaveLength(2);
    expect(messages[1]).toMatchObject({
      role: 'assistant',
      status: 'cancelled',
      content: partial,
    });
  });

  it('rejects empty login attempts and unknown conversations', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    await expect(api.login('   ')).rejects.toMatchObject({
      status: 401,
      code: 'invalid_credentials',
    });
    await expect(api.getMessages('missing')).rejects.toMatchObject({
      status: 404,
      code: 'conversation_not_found',
    });
  });

  it('returns a synthetic demo registry with unknown quota and health', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });
    const intelligence = await api.getIntelligence();

    expect(
      intelligence.registry.providers.every(
        (provider) => provider.adapter === 'synthetic_demo',
      ),
    ).toBe(true);
    expect(intelligence.registry.models.map((model) => model.key)).toEqual([
      'demo-balanced',
      'demo-fast',
      'demo-optional',
    ]);
    expect(intelligence.mode).toMatchObject({
      mode: 'auto',
      manual_model_key: null,
    });
    expect(intelligence.routing.quota).toBe('unknown');
    expect(
      intelligence.registry.models.every((model) => model.health.quota === 'unknown'),
    ).toBe(true);
    expect(
      intelligence.registry.models.find((model) => model.key === 'demo-optional'),
    ).toMatchObject({
      enabled: false,
      available: false,
      availability_reason: 'model_disabled',
    });
  });

  it('switches manual and auto routing and attributes demo replies', async () => {
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: fixedNow,
    });

    await expect(api.setRoutingMode('manual', null)).rejects.toMatchObject({
      status: 422,
      code: 'invalid_model_selection',
    });
    await expect(
      api.setRoutingMode('manual', 'demo-optional'),
    ).rejects.toMatchObject({
      status: 409,
      code: 'model_unavailable',
    });

    const manual = await api.setRoutingMode('manual', 'demo-fast');
    expect(manual).toMatchObject({
      mode: 'manual',
      manual_model_key: 'demo-fast',
    });

    const conversation = await api.createConversation();
    const events: ChatStreamEvent[] = [];
    await api.streamMessage(conversation.id, 'Manual route test', {
      onEvent: (event) => events.push(event),
    });
    const done = events.at(-1);
    expect(done).toMatchObject({
      type: 'done',
      assistant_message: {
        model_key: 'demo-fast',
        provider_id: 'demo-provider',
        model_id: 'synthetic-fast',
        route_mode: 'manual',
        task_category: 'everyday_conversation',
        fallback_used: false,
      },
    });

    const auto = await api.setRoutingMode('auto', 'demo-fast');
    expect(auto).toMatchObject({ mode: 'auto', manual_model_key: null });

    const autoConversation = await api.createConversation();
    const autoEvents: ChatStreamEvent[] = [];
    await api.streamMessage(autoConversation.id, 'Auto route test', {
      onEvent: (event) => autoEvents.push(event),
    });
    expect(autoEvents.at(-1)).toMatchObject({
      type: 'done',
      assistant_message: { model_key: 'demo-balanced', route_mode: 'auto' },
    });
  });

  it('persists custom task fallback order and resets it to defaults', async () => {
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: fixedNow,
    });

    const custom = await api.setTaskRoute('reasoning', [
      'demo-fast',
      'demo-balanced',
    ]);
    expect(custom).toMatchObject({
      task_category: 'reasoning',
      model_keys: ['demo-fast', 'demo-balanced'],
      custom_model_keys: ['demo-fast', 'demo-balanced'],
    });
    await expect(
      api.setTaskRoute('unknown_task', ['demo-fast']),
    ).rejects.toMatchObject({
      status: 404,
      code: 'task_category_not_found',
    });
    await expect(
      api.setTaskRoute('reasoning', ['missing-model']),
    ).rejects.toMatchObject({
      status: 422,
      code: 'invalid_task_route',
    });

    const intelligence = await api.getIntelligence();
    expect(intelligence.task_routes.reasoning.model_keys).toEqual([
      'demo-fast',
      'demo-balanced',
    ]);

    const conversation = await api.createConversation();
    const events: ChatStreamEvent[] = [];
    await api.streamMessage(conversation.id, 'Reasoning prompt', {
      onEvent: (event) => events.push(event),
      taskCategory: 'reasoning',
    });
    expect(events.at(-1)).toMatchObject({
      type: 'done',
      assistant_message: {
        model_key: 'demo-fast',
        route_mode: 'auto',
        task_category: 'reasoning',
      },
    });

    const reset = await api.setTaskRoute('reasoning', []);
    expect(reset).toMatchObject({
      model_keys: ['demo-balanced', 'demo-fast', 'demo-optional'],
      custom_model_keys: null,
    });
    expect((await api.getIntelligence()).task_routes.reasoning.model_keys).toEqual([
      'demo-balanced',
      'demo-fast',
      'demo-optional',
    ]);
  });

  it('applies conversation and one-message overrides with documented precedence', async () => {
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: fixedNow,
    });
    const conversation = await api.createConversation();

    const updated = await api.setConversationOverride(conversation.id, 'demo-fast');
    expect(updated.override_model_key).toBe('demo-fast');
    await expect(
      api.setConversationOverride(conversation.id, 'demo-optional'),
    ).rejects.toMatchObject({
      status: 409,
      code: 'model_unavailable',
    });
    await expect(
      api.setConversationOverride('missing', 'demo-fast'),
    ).rejects.toMatchObject({
      status: 404,
      code: 'conversation_not_found',
    });

    const events: ChatStreamEvent[] = [];
    await api.streamMessage(conversation.id, 'Conversation override', {
      onEvent: (event) => events.push(event),
    });
    expect(events.at(-1)).toMatchObject({
      type: 'done',
      assistant_message: {
        model_key: 'demo-fast',
        route_mode: 'conversation_override',
      },
    });

    const tempEvents: ChatStreamEvent[] = [];
    await api.streamMessage(conversation.id, 'Temporary override', {
      onEvent: (event) => tempEvents.push(event),
      taskCategory: 'coding',
      temporaryModelKey: 'demo-balanced',
    });
    expect(tempEvents.at(-1)).toMatchObject({
      type: 'done',
      assistant_message: {
        model_key: 'demo-balanced',
        route_mode: 'temporary_override',
        task_category: 'coding',
      },
    });

    const before = (await api.getMessages(conversation.id)).messages.length;
    await expect(
      api.streamMessage(conversation.id, 'Should not persist', {
        onEvent: () => undefined,
        temporaryModelKey: 'demo-optional',
      }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'model_unavailable',
    });
    await expect(
      api.streamMessage(conversation.id, 'Bad task', {
        onEvent: () => undefined,
        taskCategory: 'unknown' as TaskCategory,
      }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'invalid_task_category',
    });
    const after = await api.getMessages(conversation.id);
    expect(after.messages).toHaveLength(before);
    expect(after.messages.some((message) => message.content === 'Should not persist')).toBe(
      false,
    );

    const cleared = await api.setConversationOverride(conversation.id, null);
    expect(cleared.override_model_key).toBeNull();
    const clearEvents: ChatStreamEvent[] = [];
    await api.streamMessage(conversation.id, 'Back to auto', {
      onEvent: (event) => clearEvents.push(event),
    });
    expect(clearEvents.at(-1)).toMatchObject({
      type: 'done',
      assistant_message: { model_key: 'demo-balanced', route_mode: 'auto' },
    });
  });

  it('runs a synthetic model test and records healthy status', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    const result = await api.testModel('demo-balanced');
    expect(result).toMatchObject({
      model_key: 'demo-balanced',
      ok: true,
      quota: 'unknown',
      sample: 'OK',
      latency_ms: 12,
    });
    expect(result.health).toMatchObject({
      status: 'healthy',
      quota: 'unknown',
      last_result: 'success',
      last_latency_ms: 12,
    });

    const intelligence = await api.getIntelligence();
    expect(
      intelligence.registry.models.find((model) => model.key === 'demo-balanced')?.health,
    ).toMatchObject({
      status: 'healthy',
      last_success_at: '2026-12-17T10:00:00.000Z',
    });

    await expect(api.testModel('demo-optional')).rejects.toMatchObject({
      status: 409,
      code: 'model_unavailable',
    });
    await expect(api.testModel('missing')).rejects.toMatchObject({
      status: 404,
      code: 'model_not_found',
    });
  });
});
