import { describe, expect, it, vi } from 'vitest';
import { LiveAthenaApi } from './liveApi';
import { MockAthenaApi } from './mockApi';
import { ApiError } from './errors';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createFetch(handler: (url: string, init: RequestInit) => Response) {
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

const baseUrl = 'http://127.0.0.1:8000';

const activity = {
  id: 'activity-1',
  kind: 'task',
  action: 'created',
  target_type: 'task',
  target_id: 'task-1',
  summary: 'Created task.',
  undoable: true,
  undo_state: 'available',
  source: 'user',
  expires_at: '2026-12-24T10:00:10.000Z',
  created_at: '2026-12-24T10:00:00.000Z',
  undone_at: null,
};

const permissions = {
  auth_configured: true,
  provider: { name: 'openai_compatible', configured: true },
  search: {
    provider: 'tavily',
    configured: true,
    order: ['tavily', 'exa'],
    providers: { tavily: true, exa: false, searxng: false, brave: false },
  },
  google: {
    enabled: true,
    configured: true,
    connected: true,
    needs_reauth: false,
    read_services: [
      { id: 'gmail', enabled: true, available: true },
      { id: 'calendar', enabled: true, available: true },
    ],
    write_features: [
      { id: 'calendar_write', service: 'calendar', enabled: true, available: true },
      { id: 'tasks_write', service: 'tasks', enabled: false, available: false },
    ],
  },
  telegram: { configured: false },
  voice: { enabled: true, stt_configured: false, tts_configured: true },
  capture: { gmail_enabled: true, drive_enabled: false },
  drive_delete_enabled: false,
  notifications: { telegram_configured: false },
};

const context = {
  route: {
    mode: 'auto',
    task_category: 'everyday_conversation',
    route_reason: 'Matched default route.',
    fallback_used: false,
  },
  model: {
    provider_id: 'openai_compatible',
    model_id: 'synthetic-model',
    model_key: 'balanced',
  },
  space: { id: 'space-1', name: 'Study' },
  memories: [{ id: 'memory-1', category: 'preference', subject: 'response_style' }],
  style_notes: { count: 1, preview: ['Keep answers concise.'] },
  sources: [{ id: 'source-1', title: 'Example', url: 'https://example.invalid' }],
  tools: [{ tool_name: 'web_search', status: 'succeeded', summary: 'Searched the web.' }],
};

describe('LiveAthenaApi UX Phase 6', () => {
  it('lists activity with pagination and parses activity entries', async () => {
    const { fetchImpl, calls } = createFetch((url) => {
      if (url.includes('/activity?')) {
        return jsonResponse({ activity: [activity], total: 3 });
      }
      throw new Error(`Unexpected request ${url}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const result = await api.listActivity({ limit: 5, offset: 10 });
    expect(result.total).toBe(3);
    expect(result.activity[0].summary).toBe('Created task.');
    expect(result.activity[0].undo_state).toBe('available');
    expect(calls[0].url).toBe(`${baseUrl}/activity?limit=5&offset=10`);
    expect(calls[0].init.credentials).toBe('include');
  });

  it('undoes activity and rejects malformed activity payloads', async () => {
    const { fetchImpl, calls } = createFetch((url, init) => {
      if (url.endsWith('/activity/activity-1/undo') && init.method === 'POST') {
        return jsonResponse({
          activity: { ...activity, undo_state: 'used', undone_at: '2026-12-24T10:00:02.000Z' },
        });
      }
      if (url.endsWith('/activity') || url.includes('/activity?')) {
        return jsonResponse({ activity: [{ id: 'broken' }], total: 1 });
      }
      throw new Error(`Unexpected request ${url}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const undone = await api.undoActivity('activity-1');
    expect(undone.activity.undo_state).toBe('used');
    expect(calls[0].url).toBe(`${baseUrl}/activity/activity-1/undo`);
    expect(calls[0].init.method).toBe('POST');
    await expect(api.listActivity()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });

  it('fetches and validates permissions without secrets', async () => {
    const { fetchImpl, calls } = createFetch((url) => {
      if (url.endsWith('/permissions')) {
        return jsonResponse(permissions);
      }
      throw new Error(`Unexpected request ${url}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const result = await api.getPermissions();
    expect(result.google.write_features[0]).toMatchObject({
      id: 'calendar_write',
      available: true,
    });
    expect(result.search.providers.tavily).toBe(true);
    expect(calls[0].url).toBe(`${baseUrl}/permissions`);

    const malformed = createFetch(() =>
      jsonResponse({ ...permissions, google: { ...permissions.google, connected: 'yes' } }),
    );
    const badApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: malformed.fetchImpl,
    });
    await expect(badApi.getPermissions()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });

  it('adds and revokes tool trust rules', async () => {
    const offer = { tool_name: 'create_task', approvals_count: 10, threshold: 10 };
    const { fetchImpl, calls } = createFetch((url, init) => {
      if (url.endsWith('/tools/trust') && init.method === 'POST') {
        return jsonResponse({
          trust_rule: { tool_name: 'create_task', created_at: '2026-12-24T10:00:00.000Z' },
          trusted_tools: ['create_task'],
          trust_offers: [],
        });
      }
      if (url.endsWith('/tools/trust/create_task') && init.method === 'DELETE') {
        return jsonResponse({
          removed: true,
          tool_name: 'create_task',
          trusted_tools: [],
          trust_offers: [offer],
        });
      }
      throw new Error(`Unexpected request ${url} ${init.method}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const granted = await api.addTrustRule('create_task');
    expect(granted.trust_rule.tool_name).toBe('create_task');
    expect(granted.trusted_tools).toEqual(['create_task']);
    expect(calls[0].url).toBe(`${baseUrl}/tools/trust`);
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      tool_name: 'create_task',
    });

    const revoked = await api.removeTrustRule('create_task');
    expect(revoked.removed).toBe(true);
    expect(revoked.trust_offers[0].tool_name).toBe('create_task');
    expect(calls[1].url).toBe(`${baseUrl}/tools/trust/create_task`);
    expect(calls[1].init.method).toBe('DELETE');
  });

  it('loads message context and validates the response shape', async () => {
    const { fetchImpl, calls } = createFetch((url) => {
      if (url.endsWith('/conversations/conv-1/messages/msg-1/context')) {
        return jsonResponse({ context });
      }
      throw new Error(`Unexpected request ${url}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const result = await api.getMessageContext('conv-1', 'msg-1');
    expect(result.route.mode).toBe('auto');
    expect(result.model.model_key).toBe('balanced');
    expect(result.tools[0].tool_name).toBe('web_search');
    expect(calls[0].url).toBe(
      `${baseUrl}/conversations/conv-1/messages/msg-1/context`,
    );

    const malformed = createFetch(() =>
      jsonResponse({ context: { ...context, tools: 'broken' } }),
    );
    const badApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: malformed.fetchImpl,
    });
    await expect(badApi.getMessageContext('conv-1', 'msg-1')).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });
});

describe('MockAthenaApi UX Phase 6', () => {
  it('records local mutations in activity and undoes tasks', async () => {
    const api = new MockAthenaApi({
      latencyMs: 0,
      now: () => new Date('2026-12-24T10:00:00.000Z'),
    });
    const before = await api.listTasks();
    const created = await api.createTask({ title: 'Synthetic undo task' });
    expect((await api.listTasks()).tasks.some((task) => task.id === created.id)).toBe(true);

    const listed = await api.listActivity();
    expect(listed.activity[0]).toMatchObject({
      kind: 'task',
      action: 'created',
      summary: 'Created task.',
      undoable: true,
      undo_state: 'available',
    });

    const undone = await api.undoActivity(listed.activity[0].id);
    expect(undone.activity.undo_state).toBe('used');
    const after = await api.listTasks();
    expect(after.tasks.some((task) => task.id === created.id)).toBe(false);
    expect(after.total).toBe(before.total);

    await expect(api.undoActivity(listed.activity[0].id)).rejects.toMatchObject({
      status: 409,
      code: 'activity_not_undoable',
    });
  });

  it('expires undo entries after the window and reports errors safely', async () => {
    let now = new Date('2026-12-24T10:00:00.000Z');
    const api = new MockAthenaApi({ latencyMs: 0, now: () => now });
    const created = await api.createMemory({
      category: 'user_preference',
      content: 'Synthetic preference for undo.',
      subject: 'undo_pref',
    });
    const listed = await api.listActivity();
    const entry = listed.activity.find((item) => item.kind === 'memory');
    expect(entry?.undoable).toBe(true);
    expect(entry?.summary).toBe('Saved memory.');

    now = new Date('2026-12-24T10:05:00.000Z');
    const refreshed = await api.listActivity();
    expect(refreshed.activity.find((item) => item.id === entry?.id)?.undo_state).toBe(
      'expired',
    );
    await expect(api.undoActivity(entry!.id)).rejects.toMatchObject({
      status: 409,
      code: 'activity_undo_expired',
    });
    const memories = await api.listMemories();
    expect(memories.memories.some((item) => item.id === created.id)).toBe(true);
  });

  it('manages trust rules for eligible tools and rejects ineligible ones', async () => {
    const api = new MockAthenaApi({ latencyMs: 0 });
    const initial = await api.getToolPolicy();
    expect(initial.trusted_tools).toEqual([]);

    const granted = await api.addTrustRule('create_reminder');
    expect(granted.trusted_tools).toEqual(['create_reminder']);
    expect((await api.getToolPolicy()).trusted_tools).toEqual(['create_reminder']);

    await expect(api.addTrustRule('send_email')).rejects.toMatchObject({
      status: 409,
      code: 'trust_not_eligible',
    });

    const revoked = await api.removeTrustRule('create_reminder');
    expect(revoked.removed).toBe(true);
    expect(revoked.trusted_tools).toEqual([]);
  });

  it('returns permissions and message context without network or secret values', async () => {
    const api = new MockAthenaApi({ latencyMs: 0 });
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('Demo mode must not contact the network'));

    const perms = await api.getPermissions();
    expect(perms.provider.configured).toBe(true);
    expect(perms.auth_configured).toBe(true);
    expect(JSON.stringify(perms)).not.toMatch(/token|secret|password/i);

    const context = await api.getMessageContext('demo-study-week', 'demo-message-2');
    expect(context.route.mode).toBe('auto');
    expect(context.model.model_key).toBe('demo-balanced');
    expect(context.tools).toEqual([]);
    expect(context.style_notes.count).toBe(0);

    await expect(
      api.getMessageContext('demo-study-week', 'missing'),
    ).rejects.toMatchObject({ status: 404, code: 'message_not_found' });
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('surfaces undo API errors as ApiError instances', async () => {
    const api = new MockAthenaApi({ latencyMs: 0 });
    const error = await api.undoActivity('missing-id').catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 404, code: 'activity_not_found' });
  });
});
