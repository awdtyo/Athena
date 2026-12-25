import { describe, expect, it } from 'vitest';
import { ApiError } from './errors';
import { LiveAthenaApi } from './liveApi';
import {
  fakeBriefing,
  fakeDocumentAnalysis,
  fakeDocumentSearchResponse,
  fakeDocumentSummary,
  fakeFileDirectory,
  fakeFileRoots,
  fakeFetchedResearchSource,
  fakeProcessedDocument,
  fakeProcessedDocumentDetail,
  fakeReminder,
  fakeResearchRunDetail,
  fakeResearchRunSummary,
  fakeResearchStatus,
  fakeSearchUsage,
  fakeTask,
} from '../test/fakes';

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

function sseResponse(body: string): Response {
  const bytes = new TextEncoder().encode(body);
  return new Response(
    new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes);
        controller.close();
      },
    }),
    {
      status: 200,
      headers: { 'Content-Type': 'text/event-stream; charset=utf-8' },
    },
  );
}

function fakeResearchAskPayload(overrides: Record<string, unknown> = {}) {
  const source = fakeFetchedResearchSource;
  return {
    question: 'Synthetic research question?',
    mode: 'deep',
    answer: 'Synthetic research answer [S1].',
    sources: [{ ...source, provider: 'tavily' }],
    citations: [
      {
        marker: '[S1]',
        source_id: source.id,
        url: source.url,
        title: source.title,
        domain: source.domain,
        provider: 'tavily',
      },
    ],
    invalid_citations: [],
    warnings: [],
    attribution: {
      model_key: 'test-lite',
      provider_id: 'test-provider',
      model_id: 'synthetic/lite',
      route_mode: 'auto',
      task_category: 'research_analysis',
      fallback_used: false,
    },
    usage: fakeSearchUsage,
    plan: { queries: ['synthetic research query'], recency: false },
    grounding: {
      only_fetched_sources_used: true,
      untrusted_source_content: true,
      mode: 'deep',
      searches_used: 2,
      pages_attempted: 1,
      gap_rounds_used: 1,
      elapsed_seconds: 0.75,
    },
    ...overrides,
  };
}

const baseUrl = 'http://127.0.0.1:8000';

describe('LiveAthenaApi Phase 6 productivity endpoints', () => {
  it('sends task filters, CRUD payloads and reminder/briefing queries', async () => {
    const { fetchImpl, calls } = createFetch(async (url, init) => {
      const method = init.method ?? 'GET';
      if (url.includes('/tasks?')) {
        return jsonResponse({ tasks: [fakeTask], total: 1 });
      }
      if (url.endsWith('/tasks') && method === 'POST') {
        return jsonResponse({ task: fakeTask });
      }
      if (url.endsWith('/tasks/task-1') && method === 'PATCH') {
        return jsonResponse({ task: { ...fakeTask, title: 'Updated' } });
      }
      if (url.endsWith('/tasks/task-1/complete')) {
        return jsonResponse({ task: { ...fakeTask, status: 'done' } });
      }
      if (url.endsWith('/tasks/task-1/archive')) {
        return jsonResponse({ task: { ...fakeTask, status: 'archived' } });
      }
      if (url.includes('/reminders?')) {
        return jsonResponse({ reminders: [fakeReminder], total: 1 });
      }
      if (url.endsWith('/reminders') && method === 'POST') {
        return jsonResponse({ reminder: fakeReminder });
      }
      if (url.endsWith('/reminders/reminder-1/cancel')) {
        return jsonResponse({
          reminder: { ...fakeReminder, status: 'cancelled' },
        });
      }
      if (url.includes('/briefings/daily')) {
        return jsonResponse({ briefing: fakeBriefing });
      }
      if (url.includes('/briefings/weekly')) {
        return jsonResponse({
          briefing: { ...fakeBriefing, briefing_type: 'weekly' },
        });
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    const list = await api.listTasks({
      query: 'plan',
      status: 'open',
      priority: 'high',
      limit: 10,
      offset: 5,
    });
    expect(list.total).toBe(1);
    expect(calls[0].url).toBe(
      `${baseUrl}/tasks?query=plan&status=open&priority=high&limit=10&offset=5`,
    );

    await api.createTask({
      title: 'Synthetic task',
      description: 'Synthetic description',
      priority: 'high',
      due_at: '2026-12-18T09:00:00.000Z',
    });
    expect(calls[1].url).toBe(`${baseUrl}/tasks`);
    expect(calls[1].init.method).toBe('POST');
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      title: 'Synthetic task',
      description: 'Synthetic description',
      priority: 'high',
      due_at: '2026-12-18T09:00:00.000Z',
    });

    const updated = await api.updateTask('task-1', {
      title: 'Updated',
      status: 'in_progress',
    });
    expect(updated.title).toBe('Updated');
    expect(calls[2].url).toBe(`${baseUrl}/tasks/task-1`);
    expect(calls[2].init.method).toBe('PATCH');

    await api.completeTask('task-1');
    expect(calls[3].url).toBe(`${baseUrl}/tasks/task-1/complete`);
    expect(calls[3].init.method).toBe('POST');

    await api.archiveTask('task-1');
    expect(calls[4].url).toBe(`${baseUrl}/tasks/task-1/archive`);
    expect(calls[4].init.method).toBe('POST');

    await api.listReminders({
      status: 'pending',
      upcoming_before: '2026-12-19T00:00:00.000Z',
      limit: 20,
      offset: 2,
    });
    expect(calls[5].url).toBe(
      `${baseUrl}/reminders?status=pending&upcoming_before=2026-12-19T00%3A00%3A00.000Z&limit=20&offset=2`,
    );

    await api.createReminder({
      title: 'Synthetic reminder',
      note: 'Synthetic note',
      remind_at: '2026-12-18T09:00:00.000Z',
      timezone: 'Asia/Kolkata',
      recurrence: 'daily',
      task_id: 'task-1',
    });
    expect(JSON.parse(String(calls[6].init.body))).toEqual({
      title: 'Synthetic reminder',
      note: 'Synthetic note',
      remind_at: '2026-12-18T09:00:00.000Z',
      timezone: 'Asia/Kolkata',
      recurrence: 'daily',
      task_id: 'task-1',
    });

    await api.cancelReminder('reminder-1');
    expect(calls[7].url).toBe(`${baseUrl}/reminders/reminder-1/cancel`);
    expect(calls[7].init.method).toBe('POST');

    await api.getDailyBriefing({ timezone: 'Asia/Kolkata' });
    expect(calls[8].url).toBe(
      `${baseUrl}/briefings/daily?timezone=Asia%2FKolkata`,
    );

    await api.getWeeklyBriefing({ timezone: 'UTC' });
    expect(calls[9].url).toBe(`${baseUrl}/briefings/weekly?timezone=UTC`);
  });
});

describe('LiveAthenaApi Phase 6 research endpoints', () => {
  it('maps search, read, source and synthesis requests and responses', async () => {
    const source = fakeFetchedResearchSource;
    const { fetchImpl, calls } = createFetch(async (url, init) => {
      const method = init.method ?? 'GET';
      if (url.endsWith('/research/status')) {
        return jsonResponse(fakeResearchStatus);
      }
      if (url.endsWith('/research/search')) {
        return jsonResponse({
          query: 'synthetic query',
          provider: 'tavily',
          privacy_note: 'Synthetic privacy note.',
          result_count: 1,
          results: [source],
          notice: 'Synthetic notice.',
        });
      }
      if (url.endsWith('/research/read')) {
        return jsonResponse({
          read: true,
          source,
          final_url: source.url,
          truncated: false,
        });
      }
      if (url.includes('/research/sources?')) {
        return jsonResponse({ sources: [source], total: 1 });
      }
      if (url.endsWith(`/research/sources/${encodeURIComponent(source.id)}`)) {
        return jsonResponse({ source });
      }
      if (url.endsWith('/research/synthesize') && method === 'POST') {
        return jsonResponse({
          question: 'Synthetic question',
          answer: 'Synthetic answer [S1].',
          sources: [source],
          citations: [
            {
              marker: '[S1]',
              source_id: source.id,
              url: source.url,
              title: source.title,
            },
          ],
          invalid_citations: [],
          warnings: [],
          attribution: {
            model_key: 'test-lite',
            provider_id: 'test-provider',
            model_id: 'synthetic/lite',
            route_mode: 'auto',
            task_category: 'research_analysis',
            fallback_used: false,
          },
          grounding: {
            only_fetched_sources_used: true,
            untrusted_source_content: true,
          },
        });
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    await api.getResearchStatus();
    expect(calls[0].url).toBe(`${baseUrl}/research/status`);

    await api.researchSearch({ query: 'synthetic query', max_results: 3 });
    expect(calls[1].url).toBe(`${baseUrl}/research/search`);
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      query: 'synthetic query',
      max_results: 3,
    });

    await api.researchRead(source.url);
    expect(JSON.parse(String(calls[2].init.body))).toEqual({ url: source.url });

    await api.listResearchSources({ status: 'fetched', limit: 10, offset: 0 });
    expect(calls[3].url).toBe(
      `${baseUrl}/research/sources?status=fetched&limit=10&offset=0`,
    );

    const detail = await api.getResearchSource(source.id);
    expect(detail.source.id).toBe(source.id);

    const synthesis = await api.synthesizeResearch({
      question: 'Synthetic question',
      source_ids: [source.id],
    });
    expect(JSON.parse(String(calls[5].init.body))).toEqual({
      question: 'Synthetic question',
      source_ids: [source.id],
    });
    expect(synthesis.grounding.only_fetched_sources_used).toBe(true);
    expect(synthesis.citations[0].marker).toBe('[S1]');
  });

  it('lists saved research runs and fetches a run detail', async () => {
    const { fetchImpl, calls } = createFetch(async (url) => {
      if (url.includes('/research/runs?')) {
        return jsonResponse({ runs: [fakeResearchRunSummary], total: 1 });
      }
      if (url.endsWith('/research/runs/run-1')) {
        return jsonResponse({ run: fakeResearchRunDetail });
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    const listed = await api.listResearchRuns({ limit: 5, offset: 0 });
    expect(calls[0].url).toBe(`${baseUrl}/research/runs?limit=5&offset=0`);
    expect(listed.total).toBe(1);
    expect(listed.runs[0].id).toBe('run-1');

    const detail = await api.getResearchRun('run-1');
    expect(calls[1].url).toBe(`${baseUrl}/research/runs/run-1`);
    expect(detail.run.answer).toBe('Synthetic saved research answer [S1].');

    const brokenList = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        jsonResponse({ runs: [{ id: 'bad' }], total: 1 }),
      ).fetchImpl,
    });
    await expect(brokenList.listResearchRuns()).rejects.toMatchObject({
      code: 'invalid_response',
    });

    const brokenDetail = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        jsonResponse({ run: { id: 'run-1' } }),
      ).fetchImpl,
    });
    await expect(brokenDetail.getResearchRun('run-1')).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });

  it('fetches search usage and rejects malformed usage payloads', async () => {
    const { fetchImpl, calls } = createFetch(async (url) => {
      if (url.endsWith('/search/usage')) {
        return jsonResponse(fakeSearchUsage);
      }
      return jsonResponse({ broken: true });
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    const usage = await api.getSearchUsage();
    expect(calls[0].url).toBe(`${baseUrl}/search/usage`);
    expect(usage.configured).toBe(true);
    expect(usage.order).toEqual(['tavily', 'exa', 'searxng']);
    expect(usage.providers[0].used_month).toBe(4);
    expect(usage.providers[0].capabilities).toMatchObject({
      site: true,
      freshness: true,
      date_range: true,
      topic: true,
      language: false,
      region: false,
    });
    expect(usage.chat_tools_enabled).toBe(true);
    expect(usage.chat_tools).toEqual({
      enabled: true,
      web_tools_available: true,
      tool_calling_available: true,
      notice: null,
    });

    const brokenApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () => jsonResponse({ providers: 'bad' }))
        .fetchImpl,
    });
    await expect(brokenApi.getSearchUsage()).rejects.toBeInstanceOf(ApiError);
    await expect(brokenApi.getSearchUsage()).rejects.toMatchObject({
      code: 'invalid_response',
    });

    const brokenCapabilitiesApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        jsonResponse({
          ...fakeSearchUsage,
          providers: [
            {
              ...fakeSearchUsage.providers[0],
              capabilities: { site: 'yes' },
            },
          ],
        }),
      ).fetchImpl,
    });
    await expect(brokenCapabilitiesApi.getSearchUsage()).rejects.toMatchObject({
      code: 'invalid_response',
    });

    const brokenChatToolsApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        jsonResponse({
          ...fakeSearchUsage,
          chat_tools: {
            enabled: 'yes',
            web_tools_available: true,
            tool_calling_available: true,
            notice: null,
          },
        }),
      ).fetchImpl,
    });
    await expect(brokenChatToolsApi.getSearchUsage()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });

  it('sends research filters only when supplied and validates filtered search responses', async () => {
    const filteredSearch = {
      query: 'synthetic query',
      provider: 'tavily',
      privacy_note: 'Synthetic privacy note.',
      cache_hit: false,
      result_count: 1,
      results: [{ ...fakeFetchedResearchSource, provider: 'tavily' }],
      filters: {
        domains: ['example.org', 'one.org'],
        freshness: 'month',
        start_date: '2026-01-01',
        end_date: '2026-02-01',
        topic: 'news',
        language: 'en-us',
        region: 'US',
      },
      warnings: ['tavily does not support a language filter; it was ignored.'],
      notice: 'Synthetic filtered notice.',
    };
    const { fetchImpl, calls } = createFetch(async (url, init) => {
      if (url.endsWith('/research/search')) {
        const body = JSON.parse(String(init.body));
        if (body.query === 'unfiltered query') {
          return jsonResponse({
            query: 'unfiltered query',
            provider: 'tavily',
            privacy_note: 'Synthetic privacy note.',
            result_count: 1,
            results: [fakeFetchedResearchSource],
            notice: 'Synthetic notice.',
          });
        }
        return jsonResponse(filteredSearch);
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    const filtered = await api.researchSearch({
      query: 'synthetic query',
      max_results: 4,
      site: 'example.org',
      domains: ['one.org'],
      freshness: 'month',
      start_date: '2026-01-01',
      end_date: '2026-02-01',
      topic: 'news',
      language: 'en-US',
      region: 'US',
    });
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      query: 'synthetic query',
      max_results: 4,
      site: 'example.org',
      domains: ['one.org'],
      freshness: 'month',
      start_date: '2026-01-01',
      end_date: '2026-02-01',
      topic: 'news',
      language: 'en-US',
      region: 'US',
    });
    expect(filtered.cache_hit).toBe(false);
    expect(filtered.filters).toEqual(filteredSearch.filters);
    expect(filtered.warnings).toEqual(filteredSearch.warnings);

    const legacy = await api.researchSearch({
      query: 'unfiltered query',
      site: '',
      domains: [],
    });
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      query: 'unfiltered query',
    });
    expect(legacy.filters).toBeUndefined();
    expect(legacy.warnings).toBeUndefined();

    const brokenApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        jsonResponse({
          ...filteredSearch,
          filters: { ...filteredSearch.filters, freshness: 'hour' },
        }),
      ).fetchImpl,
    });
    await expect(
      brokenApi.researchSearch({ query: 'synthetic query' }),
    ).rejects.toMatchObject({ code: 'invalid_response' });
  });

  it('streams links-only research with filters and validates grounding flags', async () => {
    const linksOnlyFilters = {
      domains: ['example.org'],
      freshness: 'week',
      start_date: null,
      end_date: null,
      topic: null,
      language: null,
      region: null,
    };
    const linksOnlyPayload = fakeResearchAskPayload({
      filters: linksOnlyFilters,
      links_only: true,
      warnings: [
        'Links-only mode returned search results without opening the pages; these results are unverified snippets.',
      ],
      attribution: {
        model_key: null,
        provider_id: null,
        model_id: null,
        route_mode: 'links_only',
        task_category: 'research_analysis',
        fallback_used: false,
      },
      grounding: {
        only_fetched_sources_used: false,
        untrusted_source_content: true,
        mode: 'quick',
        searches_used: 1,
        pages_attempted: 0,
        gap_rounds_used: 0,
        elapsed_seconds: 0,
        snippet_only: true,
        links_only: true,
      },
    });
    const { fetchImpl, calls } = createFetch(async (url) => {
      if (url.endsWith('/research/ask')) {
        return sseResponse(
          `event: final\ndata: ${JSON.stringify(linksOnlyPayload)}\n\n`,
        );
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const events: Array<{ type: string; [key: string]: unknown }> = [];

    await api.researchAsk(
      {
        question: 'Links without pages?',
        mode: 'quick',
        site: 'example.org',
        freshness: 'week',
        links_only: true,
      },
      { onEvent: (event) => events.push(event) },
    );

    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      question: 'Links without pages?',
      mode: 'quick',
      site: 'example.org',
      freshness: 'week',
      links_only: true,
    });
    expect(events).toHaveLength(1);
    expect(events[0]).toMatchObject({
      type: 'final',
      response: {
        links_only: true,
        filters: linksOnlyFilters,
        grounding: {
          only_fetched_sources_used: false,
          untrusted_source_content: true,
          snippet_only: true,
          links_only: true,
        },
      },
    });

    const malformedApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        sseResponse(
          `event: final\ndata: ${JSON.stringify({
            ...linksOnlyPayload,
            grounding: {
              ...linksOnlyPayload.grounding,
              snippet_only: 'yes',
            },
          })}\n\n`,
        ),
      ).fetchImpl,
    });
    await expect(
      malformedApi.researchAsk(
        { question: 'Links without pages?', mode: 'quick', links_only: true },
        { onEvent: () => undefined },
      ),
    ).rejects.toMatchObject({ status: 502, code: 'invalid_stream' });
  });

  it('streams research progress and final events over SSE', async () => {
    const finalPayload = fakeResearchAskPayload();
    const { fetchImpl, calls } = createFetch(async (url, init) => {
      if (url.endsWith('/research/ask')) {
        expect(init.method).toBe('POST');
        return sseResponse(
          `event: progress\ndata: ${JSON.stringify({
            stage: 'searching',
            message: 'Searching with exa...',
            provider: 'exa',
            query_count: 2,
          })}\n\n` +
            `event: progress\ndata: ${JSON.stringify({
              stage: 'checking_gaps',
              message: 'Checking for missing information...',
              round: 1,
            })}\n\n` +
            `event: final\ndata: ${JSON.stringify(finalPayload)}\n\n`,
        );
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const events: Array<{ type: string; [key: string]: unknown }> = [];

    await api.researchAsk(
      { question: 'Synthetic research question?', mode: 'deep' },
      { onEvent: (event) => events.push(event) },
    );

    expect(calls[0].url).toBe(`${baseUrl}/research/ask`);
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      question: 'Synthetic research question?',
      mode: 'deep',
    });
    expect(events).toHaveLength(3);
    expect(events[0]).toEqual({
      type: 'progress',
      progress: {
        stage: 'searching',
        message: 'Searching with exa...',
        provider: 'exa',
        query_count: 2,
      },
    });
    expect(events[1]).toMatchObject({
      type: 'progress',
      progress: { stage: 'checking_gaps', round: 1 },
    });
    expect(events[2]).toMatchObject({
      type: 'final',
      response: {
        mode: 'deep',
        answer: 'Synthetic research answer [S1].',
      },
    });
  });

  it('reports SSE error events and rejects malformed or incomplete streams', async () => {
    const errorApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        sseResponse(
          'event: error\ndata: {"code":"provider_auth_failed","message":"Authentication failed."}\n\n',
        ),
      ).fetchImpl,
    });
    const events: Array<{ type: string; [key: string]: unknown }> = [];
    await errorApi.researchAsk(
      { question: 'Synthetic?', mode: 'quick' },
      { onEvent: (event) => events.push(event) },
    );
    expect(events).toEqual([
      {
        type: 'error',
        error: {
          code: 'provider_auth_failed',
          message: 'Authentication failed.',
        },
      },
    ]);

    const malformedApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        sseResponse('event: progress\ndata: {not-json}\n\n'),
      ).fetchImpl,
    });
    await expect(
      malformedApi.researchAsk(
        { question: 'Synthetic?', mode: 'quick' },
        { onEvent: () => undefined },
      ),
    ).rejects.toMatchObject({ status: 502, code: 'invalid_stream' });

    const incompleteApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        sseResponse(
          'event: progress\ndata: {"stage":"planning","message":"Planning..."}\n\n',
        ),
      ).fetchImpl,
    });
    await expect(
      incompleteApi.researchAsk(
        { question: 'Synthetic?', mode: 'standard' },
        { onEvent: () => undefined },
      ),
    ).rejects.toMatchObject({ status: 502, code: 'incomplete_stream' });

    const preflightApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(async () =>
        jsonResponse(
          {
            error: {
              code: 'search_not_configured',
              message:
                'No search provider configured: add ATHENA_TAVILY_API_KEY; the Groq key is only for the language model.',
            },
          },
          503,
        ),
      ).fetchImpl,
    });
    await expect(
      preflightApi.researchAsk(
        { question: 'Synthetic?', mode: 'quick' },
        { onEvent: () => undefined },
      ),
    ).rejects.toMatchObject({
      status: 503,
      code: 'search_not_configured',
      message:
        'No search provider configured: add ATHENA_TAVILY_API_KEY; the Groq key is only for the language model.',
    });
  });

  it('surfaces research error envelopes and rejects malformed payloads', async () => {
    const { fetchImpl } = createFetch(async (url) => {
      if (url.endsWith('/research/synthesize')) {
        return jsonResponse(
          {
            error: {
              code: 'source_not_read',
              message: 'Only fetched sources can be synthesized.',
            },
          },
          422,
        );
      }
      return jsonResponse({ broken: true });
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    await expect(
      api.synthesizeResearch({ source_ids: ['source-1'] }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'source_not_read',
      message: 'Only fetched sources can be synthesized.',
    });

    const error = await api.getResearchStatus().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ code: 'invalid_response' });
  });
});

describe('LiveAthenaApi Phase 6 file endpoints', () => {
  it('maps file roots, listing, processing, documents and analysis requests', async () => {
    const { fetchImpl, calls } = createFetch(async (url, init) => {
      const body = init.body ? JSON.parse(String(init.body)) : null;
      if (url.endsWith('/files/roots')) {
        return jsonResponse(fakeFileRoots);
      }
      if (url.includes('/files/list?')) {
        return jsonResponse(fakeFileDirectory);
      }
      if (url.endsWith('/files/process')) {
        return jsonResponse({ document: fakeProcessedDocument });
      }
      if (url.includes('/files/documents?')) {
        return jsonResponse({ documents: [fakeProcessedDocument], total: 1 });
      }
      if (url.endsWith(`/files/documents/${fakeProcessedDocument.id}`)) {
        return jsonResponse({ document: fakeProcessedDocumentDetail });
      }
      if (url.endsWith('/files/search')) {
        return jsonResponse(fakeDocumentSearchResponse);
      }
      if (url.endsWith('/files/analyze')) {
        return jsonResponse(fakeDocumentAnalysis);
      }
      if (url.endsWith('/files/summarize')) {
        if (body?.mode === 'external' && body?.confirm_external !== true) {
          return jsonResponse(
            {
              error: {
                code: 'external_processing_consent_required',
                message: 'Consent is required.',
              },
            },
            409,
          );
        }
        return jsonResponse(fakeDocumentSummary);
      }
      if (url.endsWith('/files/delete')) {
        if (body?.confirm !== true) {
          return jsonResponse(
            {
              error: {
                code: 'confirmation_required',
                message: 'Confirmation is required.',
              },
            },
            409,
          );
        }
        return jsonResponse({
          deleted: true,
          document_id: body.document_id,
          original_file_modified: false,
        });
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    await api.listFileRoots();
    expect(calls[0].url).toBe(`${baseUrl}/files/roots`);

    await api.listFiles({
      rootId: 'root-demo-notes',
      relativePath: 'notes',
      limit: 25,
    });
    expect(calls[1].url).toBe(
      `${baseUrl}/files/list?root_id=root-demo-notes&relative_path=notes&limit=25`,
    );

    await api.processFile({
      root_id: 'root-demo-notes',
      relative_path: 'plan.md',
    });
    expect(calls[2].url).toBe(`${baseUrl}/files/process`);
    expect(JSON.parse(String(calls[2].init.body))).toEqual({
      root_id: 'root-demo-notes',
      relative_path: 'plan.md',
    });

    await api.listDocuments({ rootId: 'root-demo-notes', limit: 10, offset: 0 });
    expect(calls[3].url).toBe(
      `${baseUrl}/files/documents?root_id=root-demo-notes&limit=10&offset=0`,
    );

    const detail = await api.getDocument(fakeProcessedDocument.id);
    expect(detail.document.extracted_text).toContain('Synthetic extracted text');
    expect(calls[4].url).toBe(
      `${baseUrl}/files/documents/${fakeProcessedDocument.id}`,
    );

    await api.searchDocuments({ query: 'synthetic', limit: 5 });
    expect(JSON.parse(String(calls[5].init.body))).toEqual({
      query: 'synthetic',
      limit: 5,
    });

    await api.analyzeDocument({
      document_id: fakeProcessedDocument.id,
      table_index: 0,
      operation: 'aggregate',
      function: 'sum',
      column: 'amount',
      group_by: 'category',
      filter_column: 'category',
      filter_value: 'Books',
      limit: 20,
    });
    expect(calls[6].url).toBe(`${baseUrl}/files/analyze`);
    expect(JSON.parse(String(calls[6].init.body))).toEqual({
      document_id: fakeProcessedDocument.id,
      table_index: 0,
      operation: 'aggregate',
      function: 'sum',
      column: 'amount',
      group_by: 'category',
      filter_column: 'category',
      filter_value: 'Books',
      limit: 20,
    });

    const summary = await api.summarizeDocument({
      document_id: fakeProcessedDocument.id,
      mode: 'local',
      focus: 'time management',
      max_sentences: 3,
    });
    expect(summary.mode).toBe('local');
    expect(calls[7].url).toBe(`${baseUrl}/files/summarize`);

    await expect(
      api.summarizeDocument({
        document_id: fakeProcessedDocument.id,
        mode: 'external',
      }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'external_processing_consent_required',
    });

    await expect(
      api.deleteDocument(fakeProcessedDocument.id, false),
    ).rejects.toMatchObject({
      status: 409,
      code: 'confirmation_required',
    });

    const deleted = await api.deleteDocument(fakeProcessedDocument.id, true);
    expect(deleted).toEqual({
      deleted: true,
      document_id: fakeProcessedDocument.id,
      original_file_modified: false,
    });
    const lastBody = JSON.parse(
      String(calls[calls.length - 1].init.body),
    ) as Record<string, unknown>;
    expect(lastBody).toEqual({
      document_id: fakeProcessedDocument.id,
      confirm: true,
    });
  });
});
