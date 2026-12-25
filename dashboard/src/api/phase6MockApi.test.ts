import { describe, expect, it, vi } from 'vitest';
import { MockAthenaApi } from './mockApi';
import type { ResearchAskStreamEvent } from './types';

const fixedNow = () => new Date('2026-12-17T10:00:00.000Z');

describe('MockAthenaApi Phase 6 productivity', () => {
  it('creates, filters, completes and archives synthetic tasks and reminders', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('Demo mode must not contact the network'));

    const created = await api.createTask({
      title: 'Synthetic demo task',
      description: 'Synthetic description',
      priority: 'high',
      due_at: '2026-12-18T09:00:00.000Z',
    });
    expect(created.title).toBe('Synthetic demo task');
    expect(created.status).toBe('open');

    const filtered = await api.listTasks({ query: 'Synthetic demo task' });
    expect(filtered.total).toBe(1);
    expect(filtered.tasks[0].id).toBe(created.id);

    const completed = await api.completeTask(created.id);
    expect(completed.status).toBe('done');
    expect(completed.completed_at).not.toBeNull();

    const archived = await api.archiveTask(created.id);
    expect(archived.status).toBe('archived');

    await expect(
      api.updateTask(created.id, { title: 'Cannot edit archived' }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'invalid_productivity_state',
    });
    await expect(api.completeTask(created.id)).rejects.toMatchObject({
      status: 409,
      code: 'invalid_productivity_state',
    });
    await expect(
      api.createTask({ title: 'Bad due', due_at: '2026-12-18T09:00:00' }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'invalid_productivity_request',
    });

    const reminder = await api.createReminder({
      title: 'Synthetic reminder',
      remind_at: '2026-12-18T09:00:00.000Z',
      timezone: 'Asia/Kolkata',
      recurrence: 'daily',
      task_id: created.id,
    });
    expect(reminder.status).toBe('pending');
    const cancelled = await api.cancelReminder(reminder.id);
    expect(cancelled.status).toBe('cancelled');

    await expect(api.cancelReminder('reminder-3')).rejects.toMatchObject({
      status: 409,
      code: 'invalid_productivity_state',
    });
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('builds synthetic briefings in the requested timezone', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    const daily = await api.getDailyBriefing({ timezone: 'Asia/Kolkata' });
    expect(daily.briefing_type).toBe('daily');
    expect(daily.timezone).toBe('Asia/Kolkata');
    expect(daily.summary).toContain('Daily briefing');
    expect(daily.counts.overdue_tasks).toBeGreaterThan(0);
    expect(daily.tasks_due.length).toBeGreaterThan(0);

    const weekly = await api.getWeeklyBriefing({ timezone: 'UTC' });
    expect(weekly.briefing_type).toBe('weekly');
    expect(weekly.timezone).toBe('UTC');
    expect(weekly.summary).toContain('Weekly briefing');

    await expect(
      api.getDailyBriefing({ timezone: 'Not/AZone' }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'invalid_productivity_request',
    });
  });
});

describe('MockAthenaApi Phase 6 research', () => {
  it('keeps snippets unverified, fetches pages locally, and synthesizes only fetched sources', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    const search = await api.researchSearch({
      query: 'synthetic study methods',
      max_results: 2,
    });
    expect(search.result_count).toBe(2);
    expect(search.results.every((item) => item.status === 'unverified')).toBe(
      true,
    );
    expect(search.results[0].excerpt).toBe('');

    const sourceId = search.results[0].id;
    await expect(
      api.synthesizeResearch({ source_ids: [sourceId] }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'source_not_read',
    });

    const read = await api.researchRead(search.results[0].url);
    expect(read.read).toBe(true);
    expect(read.source.status).toBe('fetched');
    expect(read.source.text).toContain('Synthetic demo page');

    const synthesis = await api.synthesizeResearch({
      question: 'What does the synthetic page say?',
      source_ids: [sourceId],
    });
    expect(synthesis.grounding).toEqual({
      only_fetched_sources_used: true,
      untrusted_source_content: true,
    });
    expect(synthesis.citations).toHaveLength(1);
    expect(synthesis.citations[0].marker).toBe('[S1]');
    expect(synthesis.answer).toContain('[S1]');
  });

  it('saves synthetic ask runs for history and reopens them locally', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });
    let runId: string | undefined;
    await api.researchAsk(
      { question: 'Synthetic history question?', mode: 'quick' },
      {
        onEvent: (event) => {
          if (event.type === 'final') {
            runId = event.response.run_id;
          }
        },
      },
    );
    expect(runId).toBeTruthy();

    const listed = await api.listResearchRuns();
    expect(listed.total).toBe(1);
    expect(listed.runs[0].question).toBe('Synthetic history question?');
    expect(listed.runs[0].status).toBe('completed');
    expect(listed.runs[0]).not.toHaveProperty('answer');

    const detail = await api.getResearchRun(runId ?? '');
    expect(detail.run.answer).toContain('[S1]');
    expect(detail.run.sources[0].text).toBeUndefined();
    expect(detail.run.citations).toHaveLength(1);

    await expect(api.getResearchRun('missing')).rejects.toMatchObject({
      status: 404,
      code: 'research_run_not_found',
    });
  });

  it('scopes mock search by site/domains, reports warnings and validates filters', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });
    const filtered = await api.researchSearch({
      query: 'synthetic scoped study',
      max_results: 2,
      site: 'Example.ORG.',
      domains: ['two.example'],
      freshness: 'week',
      topic: 'news',
      language: 'en',
    });
    expect(filtered.filters).toEqual({
      domains: ['example.org', 'two.example'],
      freshness: 'week',
      start_date: null,
      end_date: null,
      topic: 'news',
      language: 'en',
      region: null,
    });
    expect(filtered.result_count).toBe(2);
    expect(filtered.results.every((item) => item.domain === 'example.org')).toBe(
      true,
    );
    expect(filtered.results[0].url).toContain('https://example.org/search/');
    expect(
      filtered.warnings?.some((item) => item.includes('language filter')),
    ).toBe(true);

    await expect(
      api.researchSearch({
        query: 'synthetic',
        site: 'https://example.org/path',
      }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'invalid_research_request',
    });
    await expect(
      api.researchSearch({
        query: 'synthetic',
        start_date: '2026-02-01',
        end_date: '2026-01-01',
      }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'invalid_research_request',
    });
    await expect(
      api.researchSearch({ query: 'synthetic', freshness: 'hour' as 'week' }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'invalid_research_request',
    });
  });

  it('returns links-only mock research without reading stages or fetched claims', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });
    const events: ResearchAskStreamEvent[] = [];
    await api.researchAsk(
      {
        question: 'What is synthetic links alpha?',
        mode: 'quick',
        site: 'example.org',
        links_only: true,
      },
      { onEvent: (event) => events.push(event) },
    );
    const stages = events
      .filter((event) => event.type === 'progress')
      .map((event) =>
        event.type === 'progress' ? event.progress.stage : 'unexpected',
      );
    expect(stages).not.toContain('reading');
    const finalEvent = events.find((event) => event.type === 'final');
    expect(finalEvent?.type).toBe('final');
    if (!finalEvent || finalEvent.type !== 'final') {
      throw new Error('Expected final research event.');
    }
    const final = finalEvent.response;
    expect(final.links_only).toBe(true);
    expect(final.filters?.domains).toEqual(['example.org']);
    expect(final.grounding).toMatchObject({
      only_fetched_sources_used: false,
      untrusted_source_content: true,
      snippet_only: true,
      links_only: true,
      pages_attempted: 0,
    });
    expect(final.attribution.route_mode).toBe('links_only');
    expect(final.attribution.model_key).toBeNull();
    expect(final.sources[0]).toMatchObject({
      status: 'unverified',
      readable: false,
      domain: 'example.org',
    });
    expect(final.answer).toContain('[S1]');
    expect(final.answer).toContain('pages were not opened');
    expect(
      final.warnings.some((item) => item.includes('Links-only mode')),
    ).toBe(true);

    const saved = await api.getResearchRun(final.run_id ?? '');
    expect(saved.run.grounding).toMatchObject({
      snippet_only: true,
      links_only: true,
    });
    expect(saved.run.attribution.route_mode).toBe('links_only');
    expect(saved.run.sources[0].status).toBe('unverified');
    expect(saved.run.warnings.some((item) => item.includes('Links-only mode'))).toBe(
      true,
    );
  });

  it('rejects private URLs and reports failed fetches without claiming success', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    await expect(api.researchRead('http://127.0.0.1/admin')).rejects.toMatchObject({
      status: 422,
      code: 'url_not_allowed',
    });
    await expect(api.researchRead('http://localhost:8000/')).rejects.toMatchObject({
      status: 422,
      code: 'url_not_allowed',
    });

    await expect(
      api.researchRead('https://offline.athena.invalid/missing-page'),
    ).rejects.toMatchObject({
      status: 502,
      code: 'fetch_failed',
    });

    const sources = await api.listResearchSources({ status: 'failed' });
    expect(sources.sources.length).toBeGreaterThanOrEqual(1);
    expect(sources.sources.every((item) => item.readable === false)).toBe(true);
    expect(sources.sources.every((item) => item.text === undefined)).toBe(true);
  });
});

describe('MockAthenaApi Phase 6 files', () => {
  it('browses allowlisted roots, processes supported files and rejects unsafe requests', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    const roots = await api.listFileRoots();
    expect(roots.enabled).toBe(true);
    expect(roots.roots.some((root) => !root.available)).toBe(true);

    const listing = await api.listFiles({ rootId: 'root-demo-notes' });
    expect(listing.entries.some((entry) => entry.kind === 'directory')).toBe(
      true,
    );
    const reports = await api.listFiles({
      rootId: 'root-demo-notes',
      relativePath: 'reports',
    });
    const unsupported = reports.entries.find(
      (entry) => entry.name === 'archive.zip',
    );
    expect(unsupported).toMatchObject({ supported: false });

    await expect(
      api.processFile({
        root_id: 'root-demo-notes',
        relative_path: 'reports/archive.zip',
      }),
    ).rejects.toMatchObject({ status: 422, code: 'unsupported_file_type' });

    await expect(
      api.processFile({
        root_id: 'root-demo-notes',
        relative_path: '../secret.txt',
      }),
    ).rejects.toMatchObject({ status: 422, code: 'file_path_not_allowed' });

    await expect(
      api.processFile({
        root_id: 'root-demo-notes',
        relative_path: 'reports/huge-notes.txt',
      }),
    ).rejects.toMatchObject({ status: 413, code: 'file_too_large' });

    await expect(
      api.listFiles({ rootId: 'root-demo-archive' }),
    ).rejects.toMatchObject({ status: 409, code: 'file_root_unavailable' });

    const processed = await api.processFile({
      root_id: 'root-demo-notes',
      relative_path: 'reports/budget.csv',
    });
    expect(processed.document.display_name).toBe('budget.csv');
    expect(processed.document).not.toHaveProperty('extracted_text');

    const detail = await api.getDocument(processed.document.id);
    expect(detail.document.extracted_text).toContain('Books');
    expect(detail.document.tables).toHaveLength(1);
  });

  it('requires explicit consent for external summaries and confirmation for record deletion', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    const documents = await api.listDocuments();
    expect(documents.total).toBeGreaterThanOrEqual(1);
    expect(documents.documents[0]).not.toHaveProperty('extracted_text');

    const local = await api.summarizeDocument({
      document_id: 'demo-document-1',
      mode: 'local',
    });
    expect(local.external_processing).toBe(false);
    expect(local.sent_chars).toBe(0);

    await expect(
      api.summarizeDocument({
        document_id: 'demo-document-1',
        mode: 'external',
      }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'external_processing_consent_required',
    });

    const external = await api.summarizeDocument({
      document_id: 'demo-document-1',
      mode: 'external',
      confirm_external: true,
    });
    expect(external.external_processing).toBe(true);
    expect(external.consent_confirmed).toBe(true);
    expect(external.notice).toContain('no document text was sent');

    const analysis = await api.analyzeDocument({
      document_id: 'demo-document-2',
      table_index: 0,
      operation: 'aggregate',
      function: 'sum',
      column: 'amount',
      group_by: 'category',
    });
    expect(analysis.operation).toBe('aggregate');
    if (analysis.operation === 'aggregate') {
      expect(analysis.groups.length).toBeGreaterThan(0);
    }

    await expect(
      api.deleteDocument('demo-document-1', false),
    ).rejects.toMatchObject({ status: 409, code: 'confirmation_required' });

    const deleted = await api.deleteDocument('demo-document-1', true);
    expect(deleted.original_file_modified).toBe(false);
    await expect(api.getDocument('demo-document-1')).rejects.toMatchObject({
      status: 404,
      code: 'document_not_found',
    });
  });
});
