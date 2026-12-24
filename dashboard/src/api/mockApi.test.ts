import { describe, expect, it } from 'vitest';
import { MockAthenaApi } from './mockApi';
import type { ChatStreamEvent, TaskCategory, VoiceStreamEvent } from './types';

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

  it('seeds synthetic memories that can be searched and filtered', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    const all = await api.listMemories();
    expect(all.total).toBe(3);
    expect(all.memories.every((memory) => memory.content.startsWith('Demo') || memory.content.startsWith('Compact summary'))).toBe(true);

    const searched = await api.listMemories({ query: 'concise' });
    expect(searched.total).toBe(1);
    expect(searched.memories[0]).toMatchObject({
      id: 'demo-memory-1',
      category: 'user_preference',
      source: 'user_explicit',
    });

    const goals = await api.listMemories({ category: 'project_goal' });
    expect(goals.memories.map((memory) => memory.id)).toEqual(['demo-memory-2']);

    const summaries = await api.listMemories({ source: 'conversation_summary' });
    expect(summaries.memories.map((memory) => memory.id)).toEqual([
      'demo-memory-3',
    ]);

    const superseded = await api.listMemories({ status: 'superseded' });
    expect(superseded.total).toBe(0);
  });

  it('creates, corrects, supersedes, deletes and exports demo memories without secrets', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    const created = await api.createMemory({
      category: 'user_preference',
      content: 'Synthetic preference: include short diagrams.',
      subject: 'diagram_style',
      confidence: 0.8,
    });
    expect(created).toMatchObject({
      category: 'user_preference',
      content: 'Synthetic preference: include short diagrams.',
      subject: 'diagram_style',
      source: 'user_explicit',
      confidence: 0.8,
      status: 'active',
    });

    const duplicate = await api.createMemory({
      category: 'user_preference',
      content: 'Synthetic preference: include short diagrams.',
      subject: 'diagram_style',
      confidence: 0.8,
    });
    expect(duplicate.id).toBe(created.id);
    // Matching category and subject with new content supersedes the old row.

    const conflicting = await api.createMemory({
      category: 'user_preference',
      content: 'Synthetic preference: include detailed diagrams.',
      subject: 'diagram_style',
      confidence: 0.9,
    });
    expect(conflicting.id).not.toBe(created.id);
    expect(conflicting.supersedes_id).toBe(created.id);
    const oldDetail = await api.getMemory(created.id);
    expect(oldDetail.memory.status).toBe('superseded');
    expect(oldDetail.memory.superseded_by).toBe(conflicting.id);
    expect(oldDetail.history.map((entry) => entry.action)).toContain('superseded');

    const corrected = await api.updateMemory(conflicting.id, {
      content: 'Synthetic preference: include labeled diagrams.',
    });
    expect(corrected.source).toBe('memory_correction');
    const correctedDetail = await api.getMemory(conflicting.id);
    expect(correctedDetail.history.map((entry) => entry.action)).toEqual([
      'corrected',
      'corrected',
    ]);
    expect(correctedDetail.history.at(-1)).toMatchObject({
      previous_content: 'Synthetic preference: include detailed diagrams.',
      new_content: 'Synthetic preference: include labeled diagrams.',
      actor: 'user',
    });

    await expect(
      api.createMemory({
        category: 'user_fact',
        content: 'Synthetic secret: gsk_abcdefghijklmnop',
      }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'sensitive_memory_rejected',
    });
    await expect(
      api.updateMemory(conflicting.id, {
        content: 'Synthetic secret: password=hunter2',
      }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'sensitive_memory_rejected',
    });

    const exported = await api.exportMemories();
    expect(exported.version).toBe(1);
    expect(exported.exported_at).toBe('2026-12-17T10:00:00.000Z');
    expect(exported.memories.map((memory) => memory.id)).toContain(conflicting.id);
    expect(exported.history.some((entry) => entry.memory_id === conflicting.id)).toBe(true);

    await expect(api.deleteMemory(conflicting.id)).resolves.toEqual({
      deleted: true,
      id: conflicting.id,
    });
    await expect(api.getMemory(conflicting.id)).rejects.toMatchObject({
      status: 404,
      code: 'memory_not_found',
    });
    const afterDelete = await api.listMemories();
    expect(afterDelete.memories.map((memory) => memory.id)).not.toContain(
      conflicting.id,
    );
    const afterExport = await api.exportMemories();
    expect(afterExport.memories.map((memory) => memory.id)).not.toContain(
      conflicting.id,
    );
    expect(
      afterExport.history.some((entry) => entry.memory_id === corrected.id),
    ).toBe(false);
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
  it('advertises synthetic voice readiness and streams a full voice turn', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, chunkDelayMs: 0, now: fixedNow });
    const readiness = await api.getReadiness();
    expect(readiness.checks.voice).toMatchObject({
      enabled: true,
      ready: true,
      stt: { configured: true, provider: 'demo' },
      tts: { configured: true, provider: 'browser', mode: 'browser' },
    });

    const conversation = await api.createConversation();
    const events: VoiceStreamEvent[] = [];
    await api.streamVoiceTurn({
      audio: new Blob(['synthetic audio'], { type: 'audio/webm' }),
      conversationId: conversation.id,
      taskCategory: 'reasoning',
      onEvent: (event) => events.push(event),
    });

    expect(events[0]).toMatchObject({
      type: 'session',
      tts: { mode: 'browser' },
      max_session_seconds: 90,
      max_recording_seconds: 60,
    });
    expect(events[1]).toEqual({ type: 'state', state: 'transcribing' });
    const transcript = events.find((event) => event.type === 'transcript');
    expect(transcript).toMatchObject({
      type: 'transcript',
      text: expect.stringMatching(/synthetic voice note/i),
    });
    expect(events.some((event) => event.type === 'state' && event.state === 'thinking')).toBe(
      true,
    );
    expect(events.some((event) => event.type === 'turn')).toBe(true);
    expect(events.some((event) => event.type === 'assistant')).toBe(true);
    expect(
      events.some((event) => event.type === 'speech' && event.kind === 'browser'),
    ).toBe(true);
    expect(events.at(-1)).toMatchObject({
      type: 'done',
      timings: {
        stt_ms: 120,
        llm_ms: 420,
        tts_first_chunk_ms: 180,
        total_ms: 900,
      },
    });

    const { messages } = await api.getMessages(conversation.id);
    expect(messages).toHaveLength(2);
    expect(messages[0]).toMatchObject({
      role: 'user',
      content: expect.stringMatching(/synthetic voice note/i),
    });
    expect(messages[1]).toMatchObject({ role: 'assistant', status: 'complete' });
  });

  it('cancels a synthetic voice session and preserves the partial reply', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, chunkDelayMs: 5, now: fixedNow });
    const conversation = await api.createConversation();
    const events: VoiceStreamEvent[] = [];

    await api.streamVoiceTurn({
      audio: new Blob(['synthetic audio'], { type: 'audio/webm' }),
      conversationId: conversation.id,
      onEvent: (event) => {
        events.push(event);
        if (event.type === 'session') {
          void api.cancelVoiceSession(event.session_id);
        }
      },
    });

    expect(events.some((event) => event.type === 'cancelled')).toBe(true);
    expect(events.at(-1)).toMatchObject({
      type: 'cancelled',
      reason: 'cancelled',
      assistant_message: { status: 'cancelled' },
    });
  });

  it('rejects empty voice audio, missing conversations and unknown tasks', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    await expect(
      api.streamVoiceTurn({
        audio: new Blob([], { type: 'audio/webm' }),
        onEvent: () => undefined,
      }),
    ).rejects.toMatchObject({ status: 422, code: 'empty_audio' });
    await expect(
      api.streamVoiceTurn({
        audio: new Blob(['audio'], { type: 'audio/webm' }),
        conversationId: 'missing',
        onEvent: () => undefined,
      }),
    ).rejects.toMatchObject({ status: 404, code: 'conversation_not_found' });
    await expect(
      api.streamVoiceTurn({
        audio: new Blob(['audio'], { type: 'audio/webm' }),
        taskCategory: 'unknown_task' as TaskCategory,
        onEvent: () => undefined,
      }),
    ).rejects.toMatchObject({ status: 422, code: 'invalid_task_category' });
  });

  it('manages multiple custom connections and models and cleans removed model references', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });
    const conversation = await api.createConversation();

    const first = await api.createCustomProviderConnection({
      name: 'Synthetic One',
      base_url: 'https://one.example.invalid/v1',
      api_key: 'synthetic-one-key',
    });
    const connectionA = first.connections?.[0];
    expect(connectionA).toBeDefined();
    if (!connectionA) return;
    expect(JSON.stringify(first)).not.toContain('synthetic-one-key');
    expect(first.connections).toHaveLength(1);
    expect(first.connections?.[0]).toMatchObject({
      name: 'Synthetic One',
      base_url: 'https://one.example.invalid/v1',
      api_key_configured: true,
      model_count: 0,
    });

    await expect(
      api.createCustomProviderConnection({
        base_url: 'https://two.example.invalid/v1',
        api_key: '   ',
      }),
    ).rejects.toMatchObject({ status: 422, code: 'api_key_required' });
    const second = await api.createCustomProviderConnection({
      name: 'Synthetic Two',
      base_url: 'https://two.example.invalid/v1',
      api_key: 'synthetic-two-key',
    });
    const connectionB = second.connections?.find(
      (connection) => connection.id !== connectionA.id,
    );
    expect(connectionB).toBeDefined();

    const afterAdd = await api.addCustomProviderModels(connectionA.id, {
      model_ids: ['model-a', 'model-b'],
      timeout_seconds: 45,
      supports_tool_calling: true,
    });
    expect(afterAdd.connections?.find((c) => c.id === connectionA.id)).toMatchObject({
      model_count: 2,
    });
    const modelsA = (afterAdd.models ?? []).filter(
      (model) => model.connection_id === connectionA.id,
    );
    expect(modelsA).toHaveLength(2);
    expect(modelsA.every((model) => model.timeout_seconds === 45)).toBe(true);
    expect(modelsA.every((model) => model.supports_tool_calling)).toBe(true);
    expect(JSON.stringify(afterAdd)).not.toContain('synthetic-two-key');
    const modelA = modelsA.find((model) => model.model_id === 'model-a');
    expect(modelA).toBeDefined();
    if (!modelA) return;

    await expect(
      api.addCustomProviderModels(connectionA.id, {
        model_ids: ['model-a'],
      }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'model_already_configured',
    });
    await expect(
      api.fetchCustomProviderModels({
        base_url: 'https://one.example.invalid/v1',
        connection_id: connectionA.id,
      }),
    ).resolves.toEqual({
      models: ['synthetic-custom-model', 'synthetic-custom-model-fast'],
    });
    await expect(
      api.fetchCustomProviderModels({
        base_url: 'https://changed.example.invalid/v1',
        connection_id: connectionA.id,
      }),
    ).rejects.toMatchObject({ status: 422, code: 'api_key_required' });
    await expect(
      api.fetchCustomProviderModels({
        base_url: 'https://changed.example.invalid/v1',
        connection_id: connectionA.id,
        api_key: 'synthetic-new-key',
      }),
    ).resolves.toEqual({
      models: ['synthetic-custom-model', 'synthetic-custom-model-fast'],
    });

    const renamed = await api.updateCustomProviderConnection(connectionA.id, {
      name: 'Renamed One',
    });
    expect(renamed.connections?.find((c) => c.id === connectionA.id)).toMatchObject({
      name: 'Renamed One',
      base_url: 'https://one.example.invalid/v1',
    });
    await expect(
      api.fetchCustomProviderModels({
        base_url: 'https://one.example.invalid/v1',
        connection_id: connectionA.id,
      }),
    ).resolves.toBeDefined();

    const updatedModel = await api.updateCustomProviderModel(modelA.key, {
      label: 'Model A Label',
      timeout_seconds: 60,
      supports_tool_calling: false,
    });
    expect(
      updatedModel.models?.find((model) => model.key === modelA.key),
    ).toMatchObject({
      label: 'Model A Label',
      timeout_seconds: 60,
      supports_tool_calling: false,
    });

    await api.setRoutingMode('manual', modelA.key);
    await api.setTaskRoute('coding', [modelA.key]);
    await api.setConversationOverride(conversation.id, modelA.key);

    const afterRemoveModel = await api.removeCustomProviderModel(modelA.key);
    expect(
      afterRemoveModel.models?.some((model) => model.key === modelA.key),
    ).toBe(false);
    expect(afterRemoveModel.connections?.[0]).toBeDefined();
    const intelligenceAfterRemoveModel = await api.getIntelligence();
    expect(intelligenceAfterRemoveModel.mode).toMatchObject({
      mode: 'auto',
      manual_model_key: null,
    });
    expect(
      intelligenceAfterRemoveModel.task_routes.coding.model_keys,
    ).not.toContain(modelA.key);
    expect(
      (await api.getMessages(conversation.id)).conversation.override_model_key,
    ).toBeNull();

    const withExtraModel = await api.addCustomProviderModels(connectionA.id, {
      model_ids: ['model-c'],
    });
    const modelC = (withExtraModel.models ?? []).find(
      (model) => model.model_id === 'model-c',
    );
    expect(modelC).toBeDefined();
    if (!modelC) return;
    await api.setConversationOverride(conversation.id, modelC.key);

    const afterRemoveConnection = await api.removeCustomProviderConnection(
      connectionA.id,
    );
    expect(
      afterRemoveConnection.connections?.some((c) => c.id === connectionA.id),
    ).toBe(false);
    expect(
      afterRemoveConnection.models?.some(
        (model) => model.connection_id === connectionA.id,
      ),
    ).toBe(false);
    expect(
      (await api.getMessages(conversation.id)).conversation.override_model_key,
    ).toBeNull();
    expect(
      (await api.getIntelligence()).registry.models.some(
        (model) => model.key === modelC.key,
      ),
    ).toBe(false);
    expect(afterRemoveConnection.connections).toHaveLength(1);
    expect(afterRemoveConnection.connections?.[0]).toMatchObject({
      name: 'Synthetic Two',
      api_key_configured: true,
    });

    if (connectionB) {
      const afterRemoveLast = await api.removeCustomProviderConnection(
        connectionB.id,
      );
      expect(afterRemoveLast).toMatchObject({
        configured: false,
        connections: [],
        models: [],
        api_key_configured: false,
      });
    }
  });

  it('keeps the legacy single custom provider methods working with saved-key reuse', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    const saved = await api.saveCustomProvider({
      base_url: 'https://legacy.example.invalid/v1',
      model_id: 'legacy-model',
      api_key: 'synthetic-legacy-key',
      label: 'Legacy Model',
      timeout_seconds: 30,
    });
    expect(saved).toMatchObject({
      configured: true,
      model_key: 'custom-openai',
      label: 'Legacy Model',
      base_url: 'https://legacy.example.invalid/v1',
      model_id: 'legacy-model',
      api_key_configured: true,
    });
    expect(JSON.stringify(saved)).not.toContain('synthetic-legacy-key');
    expect(saved.connections?.[0]).toMatchObject({
      id: 'custom-openai',
      model_count: 1,
    });
    expect(saved.models?.[0]).toMatchObject({
      key: 'custom-openai',
      connection_id: 'custom-openai',
      model_id: 'legacy-model',
    });

    await expect(
      api.saveCustomProvider({
        base_url: 'https://changed.example.invalid/v1',
        model_id: 'legacy-model',
      }),
    ).rejects.toMatchObject({ status: 422, code: 'api_key_required' });
    const reused = await api.saveCustomProvider({
      base_url: 'https://legacy.example.invalid/v1',
      model_id: 'legacy-model-2',
      label: 'Legacy Model Two',
    });
    expect(reused.models).toHaveLength(1);
    expect(reused).toMatchObject({
      model_key: 'custom-openai',
      label: 'Legacy Model Two',
      model_id: 'legacy-model-2',
    });
    await expect(
      api.fetchCustomProviderModels({
        base_url: 'https://legacy.example.invalid/v1',
      }),
    ).resolves.toBeDefined();

    const removed = await api.removeCustomProvider();
    expect(removed).toMatchObject({
      configured: false,
      connections: [],
      models: [],
      api_key_configured: false,
    });
  });

});
