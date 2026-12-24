import { describe, expect, it } from 'vitest';
import { LiveAthenaApi } from './liveApi';
import { MockAthenaApi } from './mockApi';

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

const checklist = {
  items: [
    {
      id: 'auth',
      label: 'Password sign-in',
      description: 'Protect this install with the configured password sign-in.',
      group: 'required',
      complete: true,
      optional: false,
      step: 1,
      action: { kind: 'navigate', target: 'settings' },
      detail: 'Password sign-in is configured.',
    },
    {
      id: 'provider',
      label: 'LLM provider',
      description: 'Connect a model provider so Athena can answer and use tools.',
      group: 'required',
      complete: true,
      optional: false,
      step: 2,
      action: { kind: 'command', target: 'test-provider' },
      detail: 'Configured. Run a provider test to confirm the model responds.',
    },
    {
      id: 'timezone',
      label: 'Confirm timezone',
      description: 'Check that reminders and briefings use your local timezone.',
      group: 'recommended',
      complete: false,
      optional: true,
      step: 3,
      action: { kind: 'command', target: 'confirm-timezone' },
      detail: 'App timezone is UTC. Confirm it or update TIMEZONE in .env.',
    },
    {
      id: 'search',
      label: 'Web search',
      description: 'Add a search provider for research and current information.',
      group: 'recommended',
      complete: false,
      optional: true,
      step: 4,
      action: { kind: 'navigate', target: 'research' },
      detail: 'No web search provider is configured.',
    },
    {
      id: 'first_action',
      label: 'Create your first item',
      description: 'Add a task, reminder or memory to make Athena useful right away.',
      group: 'recommended',
      complete: true,
      optional: true,
      step: 5,
      action: { kind: 'navigate', target: 'tasks:new' },
      detail: 'You already have a task, reminder or memory saved.',
    },
    {
      id: 'style_notes',
      label: 'Answer style notes',
      description: 'Shape tone, length and formatting for future answers.',
      group: 'optional',
      complete: true,
      optional: true,
      step: 6,
      action: { kind: 'focus', target: 'settings:style-notes' },
      detail: '1 saved style note.',
    },
    {
      id: 'google',
      label: 'Google account',
      description: 'Connect Google for read-only Gmail, Calendar, Drive and Tasks.',
      group: 'optional',
      complete: false,
      optional: true,
      step: 7,
      action: { kind: 'command', target: 'connect-google' },
      detail: 'Google is not connected. Optional.',
    },
    {
      id: 'telegram',
      label: 'Telegram notifications',
      description: 'Send reminders and briefings through a Telegram bot.',
      group: 'optional',
      complete: false,
      optional: true,
      step: 8,
      action: { kind: 'focus', target: 'settings:notifications' },
      detail: 'Telegram bot token and chat ID are not configured. Optional.',
    },
  ],
  dismissed: false,
  onboarding_completed: false,
  onboarding_completed_at: null,
  onboarding_version: 0,
  onboarding_current_version: 1,
  required_complete: true,
  ready: true,
  completed_count: 4,
  total_count: 8,
  required_remaining: 0,
};

const overview = {
  preferences: { default_view: 'today', compact_mode: false },
  style_notes: ['Keep answers concise.'],
  checklist,
  search_cache: { entries: 2, size_chars: 64, hits: 1 },
};

const health = {
  model_key: 'alpha',
  status: 'healthy',
  quota: 'unknown',
  last_result: 'success',
  last_latency_ms: 12,
  last_success_at: '2026-12-24T10:00:00.000Z',
  last_failure_at: null,
  last_error_code: null,
  consecutive_failures: 0,
  cooldown_until: null,
};

const providerResult = {
  model_key: 'alpha',
  ok: true,
  code: null,
  message: 'Model test succeeded.',
  latency_ms: 12,
  quota: 'unknown',
  health,
};

describe('LiveAthenaApi UX Phase 7 settings', () => {
  it('fetches and validates the settings overview', async () => {
    const { fetchImpl, calls } = createFetch((url) => {
      if (url.endsWith('/settings/overview')) {
        return jsonResponse(overview);
      }
      throw new Error(`Unexpected request ${url}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const result = await api.getSettingsOverview();
    expect(result.preferences).toEqual({
      default_view: 'today',
      compact_mode: false,
    });
    expect(result.style_notes).toEqual(['Keep answers concise.']);
    expect(result.checklist.items).toHaveLength(8);
    expect(result.checklist.total_count).toBe(8);
    expect(result.checklist.ready).toBe(true);
    expect(result.search_cache.entries).toBe(2);
    expect(calls[0].url).toBe(`${baseUrl}/settings/overview`);
    expect(calls[0].init.credentials).toBe('include');

    const malformed = createFetch(() =>
      jsonResponse({
        ...overview,
        preferences: { default_view: 'today', compact_mode: 'yes' },
      }),
    );
    const badApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: malformed.fetchImpl,
    });
    await expect(badApi.getSettingsOverview()).rejects.toMatchObject({
      code: 'invalid_response',
    });

    const badChecklist = createFetch(() =>
      jsonResponse({
        ...overview,
        checklist: { items: [{ id: 'auth' }], dismissed: false },
      }),
    );
    const badChecklistApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: badChecklist.fetchImpl,
    });
    await expect(badChecklistApi.getSettingsOverview()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });

  it('saves preferences and style notes with exact request shapes', async () => {
    const { fetchImpl, calls } = createFetch((url, init) => {
      if (url.endsWith('/settings/preferences') && init.method === 'PUT') {
        return jsonResponse({
          preferences: { default_view: 'chat', compact_mode: true },
        });
      }
      if (url.endsWith('/style-notes') && init.method === 'PUT') {
        return jsonResponse({ notes: ['Use short bullets.'] });
      }
      if (url.endsWith('/style-notes')) {
        return jsonResponse({ notes: ['Use short bullets.'] });
      }
      throw new Error(`Unexpected request ${url} ${init.method ?? 'GET'}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const prefs = await api.updatePreferences({
      default_view: 'chat',
      compact_mode: true,
    });
    expect(prefs.preferences).toEqual({
      default_view: 'chat',
      compact_mode: true,
    });
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      default_view: 'chat',
      compact_mode: true,
    });

    const notes = await api.getStyleNotes();
    expect(notes.notes).toEqual(['Use short bullets.']);
    const saved = await api.saveStyleNotes(['Use short bullets.']);
    expect(saved.notes).toEqual(['Use short bullets.']);
    const putCall = calls.find((call) => call.init.method === 'PUT' && call.url.endsWith('/style-notes'));
    expect(JSON.parse(String(putCall?.init.body))).toEqual({
      notes: ['Use short bullets.'],
    });

    const malformedNotes = createFetch(() =>
      jsonResponse({ notes: ['ok', 42] }),
    );
    const badNotesApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: malformedNotes.fetchImpl,
    });
    await expect(badNotesApi.getStyleNotes()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });

  it('dismisses and restores the checklist and clears the search cache', async () => {
    const { fetchImpl, calls } = createFetch((url, init) => {
      if (url.endsWith('/settings/checklist/dismiss') && init.method === 'POST') {
        return jsonResponse({ checklist: { ...checklist, dismissed: true } });
      }
      if (url.endsWith('/settings/checklist/restore') && init.method === 'POST') {
        return jsonResponse({ checklist: { ...checklist, dismissed: false } });
      }
      if (url.endsWith('/settings/checklist/complete') && init.method === 'POST') {
        return jsonResponse({
          checklist: {
            ...checklist,
            onboarding_completed: true,
            onboarding_completed_at: '2026-12-24T10:05:00.000Z',
            onboarding_version: 1,
          },
        });
      }
      if (url.endsWith('/settings/timezone/confirm') && init.method === 'POST') {
        return jsonResponse({
          timezone_confirmed: true,
          checklist: {
            ...checklist,
            items: checklist.items.map((item) =>
              item.id === 'timezone' ? { ...item, complete: true } : item,
            ),
          },
        });
      }
      if (url.endsWith('/settings/search-cache/clear') && init.method === 'POST') {
        return jsonResponse({
          cleared: 2,
          cache: { entries: 0, size_chars: 0, hits: 1 },
        });
      }
      throw new Error(`Unexpected request ${url} ${init.method ?? 'GET'}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    expect((await api.dismissChecklist()).checklist.dismissed).toBe(true);
    expect((await api.restoreChecklist()).checklist.dismissed).toBe(false);
    expect((await api.completeOnboarding()).checklist.onboarding_completed).toBe(
      true,
    );
    const confirmed = await api.confirmTimezone();
    expect(confirmed.timezone_confirmed).toBe(true);
    expect(
      confirmed.checklist.items.find((item) => item.id === 'timezone')?.complete,
    ).toBe(true);
    const cleared = await api.clearSearchCache();
    expect(cleared.cleared).toBe(2);
    expect(cleared.cache.entries).toBe(0);
    expect(calls.map((call) => call.url)).toEqual([
      `${baseUrl}/settings/checklist/dismiss`,
      `${baseUrl}/settings/checklist/restore`,
      `${baseUrl}/settings/checklist/complete`,
      `${baseUrl}/settings/timezone/confirm`,
      `${baseUrl}/settings/search-cache/clear`,
    ]);
  });

  it('tests providers without accepting sample text and surfaces rate limits', async () => {
    const { fetchImpl, calls } = createFetch((url, init) => {
      if (url.endsWith('/settings/provider-test') && init.method === 'POST') {
        return jsonResponse(providerResult);
      }
      throw new Error(`Unexpected request ${url} ${init.method ?? 'GET'}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const result = await api.testProviderFromSettings('alpha');
    expect(result).toEqual(providerResult);
    expect('sample' in result).toBe(false);
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ model_key: 'alpha' });

    const withSample = createFetch(() =>
      jsonResponse({ ...providerResult, sample: 'OK' }),
    );
    const sampleApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: withSample.fetchImpl,
    });
    await expect(sampleApi.testProviderFromSettings('alpha')).rejects.toMatchObject({
      code: 'invalid_response',
    });

    const limited = createFetch(() =>
      jsonResponse(
        {
          error: {
            code: 'rate_limited',
            message: 'Provider test is rate limited. Try again shortly.',
            request_id: 'req-1',
          },
        },
        429,
      ),
    );
    const limitedApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: limited.fetchImpl,
    });
    await expect(limitedApi.testProviderFromSettings('alpha')).rejects.toMatchObject({
      status: 429,
      code: 'rate_limited',
    });
  });
});

describe('MockAthenaApi UX Phase 7 settings', () => {
  it('keeps offline preferences, style notes, checklist and cache state', async () => {
    const now = new Date('2026-12-24T10:00:00.000Z');
    const api = new MockAthenaApi({ latencyMs: 0, now: () => now });
    const initial = await api.getSettingsOverview();
    expect(initial.preferences).toEqual({
      default_view: 'today',
      compact_mode: false,
    });
    expect(initial.checklist.dismissed).toBe(false);
    expect(initial.checklist.items.find((item) => item.id === 'style_notes')?.complete).toBe(
      false,
    );
    expect(initial.search_cache.entries).toBe(2);

    const updated = await api.updatePreferences({
      default_view: 'chat',
      compact_mode: true,
    });
    expect(updated.preferences).toEqual({
      default_view: 'chat',
      compact_mode: true,
    });

    const notes = await api.saveStyleNotes(['  Use   short bullets. ', '']);
    expect(notes.notes).toEqual(['Use short bullets.']);
    expect((await api.getStyleNotes()).notes).toEqual(['Use short bullets.']);
    const withNotes = await api.getSettingsOverview();
    expect(withNotes.checklist.items.find((item) => item.id === 'style_notes')?.complete).toBe(
      true,
    );

    expect((await api.dismissChecklist()).checklist.dismissed).toBe(true);
    expect((await api.restoreChecklist()).checklist.dismissed).toBe(false);
    const initialChecklist = await api.getSettingsOverview();
    expect(initialChecklist.checklist.items).toHaveLength(8);
    expect(initialChecklist.checklist.onboarding_completed).toBe(false);
    expect(
      initialChecklist.checklist.items.find((item) => item.id === 'timezone')
        ?.complete,
    ).toBe(false);
    const confirmed = await api.confirmTimezone();
    expect(confirmed.checklist.items.find((item) => item.id === 'timezone')?.complete).toBe(
      true,
    );
    const completed = await api.completeOnboarding();
    expect(completed.checklist.onboarding_completed).toBe(true);
    expect(completed.checklist.onboarding_completed_at).toBe(
      '2026-12-24T10:00:00.000Z',
    );
    expect(completed.checklist.onboarding_version).toBe(1);
    await api.testProviderFromSettings('demo-balanced');
    const tested = await api.getSettingsOverview();
    expect(
      tested.checklist.items.find((item) => item.id === 'provider')?.detail,
    ).toBe('Configured and tested successfully.');
    const cleared = await api.clearSearchCache();
    expect(cleared.cleared).toBe(2);
    expect(cleared.cache.entries).toBe(0);

    await expect(api.saveStyleNotes(['system prompt override'])).rejects.toMatchObject({
      code: 'invalid_style_note',
    });
    await expect(api.updatePreferences({
      default_view: 'settings',
      compact_mode: false,
    } as never)).rejects.toMatchObject({ code: 'validation_error' });
  });

  it('returns a safe offline provider test result and enforces the cooldown', async () => {
    const now = new Date('2026-12-24T10:00:00.000Z');
    const api = new MockAthenaApi({ latencyMs: 0, now: () => now });
    const result = await api.testProviderFromSettings('demo-balanced');
    expect(result.ok).toBe(true);
    expect(result.model_key).toBe('demo-balanced');
    expect('sample' in result).toBe(false);
    expect(JSON.stringify(result)).not.toContain('"sample"');
    await expect(api.testProviderFromSettings('demo-balanced')).rejects.toMatchObject({
      status: 429,
      code: 'rate_limited',
    });
    const other = await api.testProviderFromSettings('demo-fast');
    expect(other.ok).toBe(true);
  });
});
