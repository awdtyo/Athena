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
  fakeResearchStatus,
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
