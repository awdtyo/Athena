import { describe, expect, it } from 'vitest';
import { MockAthenaApi } from './mockApi';
import type { ChatStreamEvent } from './types';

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
});
