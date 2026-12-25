import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from './App';
import { ApiError } from './api/errors';
import {
  FakeAthenaApi,
  fakeFetchedResearchSource,
  fakeResearchRunDetail,
  fakeResearchRunSummary,
  fakeResearchSource,
  fakeSearchUsage,
} from './test/fakes';

describe('Phase 6 Tasks page', () => {
  it('shows briefings, creates tasks, confirms archive and reminder cancellation', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Tasks' }));

    expect(
      await screen.findByRole('heading', { name: 'Tasks and reminders' }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole('article', { name: 'Task: Synthetic test task' }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('Synthetic daily briefing summary.'),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Synthetic weekly briefing summary.'),
    ).toBeInTheDocument();
    expect(api.listTasks).toHaveBeenCalled();
    expect(api.listReminders).toHaveBeenCalled();
    expect(api.getDailyBriefing).toHaveBeenCalled();

    await user.type(screen.getByLabelText('Title'), 'Synthetic new task');
    await user.selectOptions(screen.getByLabelText('Priority'), 'high');
    await user.click(screen.getByRole('button', { name: 'Add task' }));
    await waitFor(() =>
      expect(api.createTask).toHaveBeenCalledWith(
        expect.objectContaining({
          title: 'Synthetic new task',
          priority: 'high',
        }),
      ),
    );

    const taskCard = screen.getByRole('article', {
      name: 'Task: Synthetic test task',
    });
    await user.click(within(taskCard).getByRole('button', { name: 'Complete' }));
    await waitFor(() => expect(api.completeTask).toHaveBeenCalledWith('task-1'));

    await user.click(within(taskCard).getByRole('button', { name: 'Archive' }));
    expect(api.archiveTask).not.toHaveBeenCalled();
    expect(
      within(taskCard).getByText(/Archived tasks cannot be edited/),
    ).toBeInTheDocument();
    await user.click(
      within(taskCard).getByRole('button', { name: 'Confirm archive' }),
    );
    await waitFor(() => expect(api.archiveTask).toHaveBeenCalledWith('task-1'));

    const reminderCard = screen.getByRole('article', {
      name: 'Reminder: Synthetic test reminder',
    });
    await user.click(
      within(reminderCard).getByRole('button', { name: 'Cancel reminder' }),
    );
    expect(api.cancelReminder).not.toHaveBeenCalled();
    expect(
      within(reminderCard).getByText(/will not be delivered/),
    ).toBeInTheDocument();
    await user.click(
      within(reminderCard).getByRole('button', { name: 'Confirm cancel' }),
    );
    await waitFor(() =>
      expect(api.cancelReminder).toHaveBeenCalledWith('reminder-1'),
    );
  });

  it('shows task list errors with a retry action', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);
    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await waitFor(() => expect(api.listTasks).toHaveBeenCalledTimes(1));
    api.listTasks.mockRejectedValueOnce(
      new ApiError({
        status: 500,
        code: 'internal_error',
        message: 'Task store unavailable.',
      }),
    );
    await user.click(within(nav).getByRole('button', { name: 'Tasks' }));

    expect(
      await screen.findByText('Could not refresh tasks'),
    ).toBeInTheDocument();
    expect(screen.getByText('Task store unavailable.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() =>
      expect(screen.queryByText('Could not refresh tasks')).toBeNull(),
    );
    expect(
      await screen.findByRole('article', { name: 'Task: Synthetic test task' }),
    ).toBeInTheDocument();
    expect(api.listTasks).toHaveBeenCalledTimes(3);
  });
});

describe('Phase 6 Research page', () => {
  it('runs search, opens a result, synthesizes fetched sources and displays citations', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));

    expect(
      await screen.findByRole('heading', { name: 'Research', level: 1 }),
    ).toBeInTheDocument();
    expect(await screen.findByText('Provider: tavily')).toBeInTheDocument();
    expect(screen.getByText('Synthetic provider privacy note.')).toBeInTheDocument();
    expect(await screen.findByText('Synthetic fetched result')).toBeInTheDocument();
    expect(screen.getByText('Synthetic unverified result')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Search query'), 'synthetic query');
    await user.click(screen.getByRole('button', { name: 'Run search' }));
    await waitFor(() =>
      expect(api.researchSearch).toHaveBeenCalledWith({
        query: 'synthetic query',
        max_results: 5,
      }),
    );

    const resultCard = await screen.findByRole('article', {
      name: 'Search result: Synthetic unverified result',
    });
    expect(
      within(resultCard).getByText(/Unverified search snippet/),
    ).toBeInTheDocument();
    await user.click(
      within(resultCard).getByRole('button', { name: 'Open & extract' }),
    );
    await waitFor(() =>
      expect(api.researchRead).toHaveBeenCalledWith(
        'https://example.invalid/synthetic-article',
      ),
    );

    expect(
      screen.queryByText('Synthetic synthesis answer [S1].'),
    ).not.toBeInTheDocument();
    await user.type(
      screen.getByLabelText('Question (optional)'),
      'Synthetic synthesis question?',
    );
    await user.click(
      screen.getByRole('button', { name: 'Synthesize 1 selected' }),
    );
    await waitFor(() =>
      expect(api.synthesizeResearch).toHaveBeenCalledWith({
        question: 'Synthetic synthesis question?',
        source_ids: ['source-fetched-1'],
      }),
    );
    const synthesisCard = await screen.findByRole('article', {
      name: 'Research synthesis result',
    });
    expect(synthesisCard.querySelector('.p6-answer')?.textContent).toBe(
      'Synthetic synthesis answer S1.',
    );
    expect(synthesisCard.querySelector('.p6-answer .citation-pill')).not.toBeNull();
    expect(
      within(synthesisCard).getAllByRole('link', { name: /Source S1:/ }).length,
    ).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Synthetic synthesis warning\./)).toBeInTheDocument();
  });

  it('sends search filters, renders applied filters and warnings, and shows provider diagnostics', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.researchSearch.mockResolvedValueOnce({
      query: 'synthetic query',
      provider: 'tavily',
      privacy_note: 'Synthetic provider privacy note.',
      cache_hit: false,
      result_count: 1,
      results: [
        {
          ...fakeResearchSource,
          id: 'source-scoped',
          url: 'https://example.org/scoped-result',
          title: 'Scoped synthetic result',
          domain: 'example.org',
          provider: 'tavily',
          published_date: '2026-12-01',
          rank: 1,
        },
      ],
      filters: {
        domains: ['example.org'],
        freshness: 'week',
        start_date: null,
        end_date: null,
        topic: null,
        language: null,
        region: null,
      },
      warnings: ['tavily does not support a language filter; it was ignored.'],
      notice: 'Synthetic scoped search notice.',
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));
    await screen.findByRole('heading', { name: 'Research', level: 1 });

    expect(
      await screen.findByText(/Chat web tools: Enabled\./),
    ).toBeInTheDocument();
    const usageCard = await screen.findByRole('article', {
      name: 'Search provider usage: tavily',
    });
    expect(
      within(usageCard).getByText(
        'Supported filters: site/domain, freshness, date range, topic.',
      ),
    ).toBeInTheDocument();

    const searchForm = screen.getByRole('form', { name: 'Web search form' });
    await user.type(
      within(searchForm).getByLabelText('Search query'),
      'synthetic query',
    );
    await user.type(
      within(searchForm).getByLabelText('Site or domain'),
      'example.org',
    );
    await user.selectOptions(
      within(searchForm).getByLabelText('Freshness'),
      'week',
    );
    await user.click(
      within(searchForm).getByRole('button', { name: 'Run search' }),
    );

    await waitFor(() =>
      expect(api.researchSearch).toHaveBeenCalledWith({
        query: 'synthetic query',
        max_results: 5,
        site: 'example.org',
        freshness: 'week',
      }),
    );
    expect(
      await screen.findByText('Applied filters: site example.org · freshness week.'),
    ).toBeInTheDocument();
    expect(
      screen.getByText('tavily does not support a language filter; it was ignored.'),
    ).toBeInTheDocument();
    const resultCard = await screen.findByRole('article', {
      name: 'Search result: Scoped synthetic result',
    });
    expect(
      within(resultCard).getByText(
        'example.org · 2026-12-01 · result 1 · provider tavily',
      ),
    ).toBeInTheDocument();
    expect(
      within(resultCard).getByRole('link', { name: 'Scoped synthetic result' }),
    ).toHaveAttribute('href', 'https://example.org/scoped-result');
  });

  it('runs links-only research with filters and labels unverified links clearly', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.researchAsk.mockImplementationOnce(async (input, options) => {
      const mode = input.mode ?? 'quick';
      options.onEvent({
        type: 'final',
        response: {
          run_id: 'run-links-only',
          question: input.question,
          mode,
          answer:
            'Search results (links only; pages were not opened):\n\n[S1] Synthetic links result — https://example.org/links',
          sources: [
            {
              ...fakeResearchSource,
              id: 'source-links',
              url: 'https://example.org/links',
              title: 'Synthetic links result',
              domain: 'example.org',
              provider: 'tavily',
              rank: 1,
            },
          ],
          citations: [
            {
              marker: '[S1]',
              source_id: 'source-links',
              url: 'https://example.org/links',
              title: 'Synthetic links result',
              domain: 'example.org',
              provider: 'tavily',
            },
          ],
          invalid_citations: [],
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
          usage: fakeSearchUsage,
          plan: { queries: [input.question], recency: false },
          filters: {
            domains: ['example.org'],
            freshness: null,
            start_date: null,
            end_date: null,
            topic: null,
            language: null,
            region: null,
          },
          links_only: true,
          grounding: {
            only_fetched_sources_used: false,
            untrusted_source_content: true,
            mode,
            searches_used: 1,
            pages_attempted: 0,
            gap_rounds_used: 0,
            elapsed_seconds: 0,
            snippet_only: true,
            links_only: true,
          },
        },
      });
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));
    await screen.findByRole('heading', { name: 'Research', level: 1 });

    const askForm = screen.getByRole('form', { name: 'Ask research form' });
    await user.type(
      within(askForm).getByLabelText('Research question'),
      'Links without pages?',
    );
    await user.selectOptions(
      within(askForm).getByLabelText('Research mode'),
      'quick',
    );
    const siteInput = within(askForm).getByLabelText('Site or domain');
    await user.type(siteInput, 'example.org');
    expect(siteInput).toHaveValue('example.org');
    const linksOnlyCheckbox = within(askForm).getByRole('checkbox', {
      name: /Links only/,
    });
    await user.click(linksOnlyCheckbox);
    expect(linksOnlyCheckbox).toBeChecked();
    await user.click(
      within(askForm).getByRole('button', { name: 'Run research' }),
    );

    await waitFor(() =>
      expect(api.researchAsk).toHaveBeenCalledWith(
        {
          question: 'Links without pages?',
          mode: 'quick',
          site: 'example.org',
          links_only: true,
        },
        expect.objectContaining({ onEvent: expect.any(Function) }),
      ),
    );
    const answerCard = await screen.findByRole('article', {
      name: 'Research answer',
    });
    expect(
      within(answerCard).getByText('Links only — pages not opened'),
    ).toBeInTheDocument();
    expect(
      within(answerCard).getByText('Applied filters: site example.org.'),
    ).toBeInTheDocument();
    expect(
      within(answerCard).getByText(
        'Links-only mode returned search results without opening the pages; these results are unverified snippets.',
      ),
    ).toBeInTheDocument();
    const sourceCard = within(answerCard).getByRole('article', {
      name: 'Research source: Synthetic links result',
    });
    expect(
      within(sourceCard).getByText('example.org · result 1'),
    ).toBeInTheDocument();
  });

  it('shows synthesis errors without claiming success', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.synthesizeResearch.mockRejectedValueOnce(
      new ApiError({
        status: 422,
        code: 'source_not_read',
        message: 'Only fetched sources can be synthesized.',
      }),
    );
    render(<App api={api} />);
    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));
    await screen.findByText('Synthetic fetched result');

    await user.click(
      screen.getByRole('button', { name: 'Synthesize 1 selected' }),
    );
    expect(
      await screen.findByText('Only fetched sources can be synthesized.'),
    ).toBeInTheDocument();
    expect(
      screen.queryByText('Synthetic synthesis answer [S1].'),
    ).not.toBeInTheDocument();
  });

  it('runs mode-based ask research with live progress, plain-text answer, sources and usage panel', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    let release: (() => void) | null = null;
    api.researchAsk.mockImplementationOnce(async (input, options) => {
      options.onEvent({
        type: 'progress',
        progress: {
          stage: 'searching',
          message: 'Searching with exa...',
          provider: 'exa',
          query_count: 2,
        },
      });
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      options.onEvent({
        type: 'final',
        response: {
          question: input.question,
          mode: input.mode ?? 'deep',
          answer:
            '<script>alert("x")</script> Synthetic safe answer [S1].',
          sources: [
            {
              ...fakeFetchedResearchSource,
              provider: 'tavily',
            },
          ],
          citations: [
            {
              marker: '[S1]',
              source_id: fakeFetchedResearchSource.id,
              url: fakeFetchedResearchSource.url,
              title: fakeFetchedResearchSource.title,
              domain: fakeFetchedResearchSource.domain,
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
            mode: input.mode ?? 'deep',
            searches_used: 2,
            pages_attempted: 1,
            gap_rounds_used: 1,
            elapsed_seconds: 0.75,
          },
        },
      });
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));
    expect(
      await screen.findByRole('heading', { name: 'Search budgets & cache' }),
    ).toBeInTheDocument();
    const usageCard = await screen.findByRole('article', {
      name: 'Search provider usage: tavily',
    });
    expect(within(usageCard).getByText('Configured')).toBeInTheDocument();
    expect(within(usageCard).getByText('4')).toBeInTheDocument();
    expect(within(usageCard).getByText('996')).toBeInTheDocument();

    const modeSelect = screen.getByLabelText('Research mode');
    await user.selectOptions(modeSelect, 'deep');
    await user.type(
      screen.getByLabelText('Research question'),
      'What is synthetic alpha?',
    );
    await user.click(screen.getByRole('button', { name: 'Run research' }));
    expect(
      await screen.findByText(/Searching with exa\.\.\./),
    ).toBeInTheDocument();
    expect(screen.getByText('Searching (exa):')).toBeInTheDocument();
    expect(release).not.toBeNull();
    await act(async () => {
      release?.();
    });

    const answerCard = await screen.findByRole('article', {
      name: 'Research answer',
    });
    expect(api.researchAsk).toHaveBeenCalledWith(
      { question: 'What is synthetic alpha?', mode: 'deep' },
      expect.objectContaining({ onEvent: expect.any(Function) }),
    );
    expect(answerCard.querySelector('.p6-answer')?.textContent).toBe(
      '<script>alert("x")</script> Synthetic safe answer S1.',
    );
    expect(answerCard.querySelector('.p6-answer .citation-pill')).not.toBeNull();
    expect(
      within(answerCard).getAllByRole('link', { name: /Source S1:/ }).length,
    ).toBeGreaterThanOrEqual(2);
    expect(answerCard.querySelector('script')).toBeNull();
    expect(within(answerCard).getByText('deep')).toBeInTheDocument();
    expect(within(answerCard).getByText('Provider: tavily')).toBeInTheDocument();
    const sourceLinks = within(answerCard).getAllByRole('link', {
      name: 'Synthetic fetched result',
    });
    expect(sourceLinks).toHaveLength(2);
    expect(sourceLinks[0]).toHaveAttribute(
      'href',
      'https://example.invalid/synthetic-article',
    );
    expect(
      within(answerCard).getByText(/Planned queries: synthetic research query/),
    ).toBeInTheDocument();
  });

  it('reopens saved research runs as plain text from history', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getResearchRun.mockResolvedValueOnce({
      run: {
        ...fakeResearchRunDetail,
        answer:
          '<script>alert("saved")</script> Saved plain-text answer [S1].',
      },
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));
    expect(
      await screen.findByRole('heading', { name: 'Recent runs' }),
    ).toBeInTheDocument();
    const runCard = await screen.findByRole('article', {
      name: 'Saved research run: Synthetic saved research question?',
    });
    expect(within(runCard).getByText('Completed')).toBeInTheDocument();

    await user.click(
      within(runCard).getByRole('button', { name: 'Open saved run' }),
    );
    await waitFor(() =>
      expect(api.getResearchRun).toHaveBeenCalledWith('run-1'),
    );

    const answerCard = await screen.findByRole('article', {
      name: 'Research answer',
    });
    expect(answerCard.querySelector('.p6-answer')?.textContent).toBe(
      '<script>alert("saved")</script> Saved plain-text answer S1.',
    );
    expect(answerCard.querySelector('script')).toBeNull();
    expect(
      within(answerCard).getByText(/Planned queries: synthetic saved query/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Reopened saved research run/)).toBeInTheDocument();
  });

  it('keeps links-only grounding labels when reopening a saved research run', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getResearchRun.mockResolvedValueOnce({
      run: {
        ...fakeResearchRunDetail,
        sources: [{ ...fakeResearchSource, id: 'source-links' }],
        grounding: {
          only_fetched_sources_used: false,
          untrusted_source_content: true,
          snippet_only: true,
          links_only: true,
          mode: 'quick',
          searches_used: 1,
          pages_attempted: 0,
          gap_rounds_used: 0,
          elapsed_seconds: 0,
        },
        attribution: {
          ...fakeResearchRunDetail.attribution,
          model_key: null,
          provider_id: null,
          model_id: null,
          route_mode: 'links_only',
        },
        warnings: [
          'Links-only mode returned search results without opening the pages; these results are unverified snippets.',
        ],
      },
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));
    const runCard = await screen.findByRole('article', {
      name: 'Saved research run: Synthetic saved research question?',
    });
    await user.click(
      within(runCard).getByRole('button', { name: 'Open saved run' }),
    );

    const answerCard = await screen.findByRole('article', {
      name: 'Research answer',
    });
    expect(
      within(answerCard).getByText('Links only — pages not opened'),
    ).toBeInTheDocument();
    expect(
      within(answerCard).getByText(
        'Links-only mode returned search results without opening the pages; these results are unverified snippets.',
      ),
    ).toBeInTheDocument();
  });

  it('shows safe failure details when reopening a failed saved run', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.listResearchRuns.mockResolvedValueOnce({
      runs: [
        {
          ...fakeResearchRunSummary,
          id: 'run-failed',
          question: 'Failed synthetic question?',
          status: 'failed',
          error_code: 'provider_auth_failed',
          error_message: 'The provider authentication failed.',
          source_count: 0,
          citation_count: 0,
        },
      ],
      total: 1,
    });
    api.getResearchRun.mockResolvedValueOnce({
      run: {
        ...fakeResearchRunDetail,
        id: 'run-failed',
        question: 'Failed synthetic question?',
        status: 'failed',
        answer: '',
        plan: {},
        queries: [],
        sources: [],
        citations: [],
        invalid_citations: [],
        warnings: [],
        grounding: {},
        attribution: {},
        usage: {},
        error_code: 'provider_auth_failed',
        error_message: 'The provider authentication failed.',
        source_count: 0,
        citation_count: 0,
      },
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));
    const runCard = await screen.findByRole('article', {
      name: 'Saved research run: Failed synthetic question?',
    });
    expect(within(runCard).getByText('Failed')).toBeInTheDocument();
    expect(
      within(runCard).getByText('The provider authentication failed.'),
    ).toBeInTheDocument();
    await user.click(
      within(runCard).getByRole('button', { name: 'Open saved run' }),
    );
    expect(
      await screen.findByText(
        /Saved research run failed: The provider authentication failed\./,
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('article', { name: 'Research answer' }),
    ).not.toBeInTheDocument();
  });

  it('shows a clear research ask error when no search provider is configured', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    const message =
      'No search provider configured: add ATHENA_TAVILY_API_KEY; the Groq key is only for the language model.';
    api.researchAsk.mockRejectedValueOnce(
      new ApiError({
        status: 503,
        code: 'search_not_configured',
        message,
      }),
    );
    render(<App api={api} />);
    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Research' }));
    await user.type(
      screen.getByLabelText('Research question'),
      'What is synthetic alpha?',
    );
    await user.click(screen.getByRole('button', { name: 'Run research' }));
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(
      screen.queryByRole('article', { name: 'Research answer' }),
    ).not.toBeInTheDocument();
  });
});

describe('Phase 6 Files page', () => {
  it('browses roots, processes files, analyzes tables and gates external summaries', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Files' }));

    expect(
      await screen.findByRole('heading', { name: 'Files and documents' }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole('button', { name: /Synthetic notes root/ }),
    ).toBeInTheDocument();
    await waitFor(() => expect(api.listFiles).toHaveBeenCalled());

    expect(await screen.findByText('archive.zip')).toBeInTheDocument();
    expect(screen.getByText('Unsupported type')).toBeInTheDocument();
    const browserTable = screen.getByRole('table');
    await user.click(
      within(browserTable).getByRole('button', { name: 'Process' }),
    );
    await waitFor(() =>
      expect(api.processFile).toHaveBeenCalledWith({
        root_id: 'root-demo-notes',
        relative_path: 'plan.md',
      }),
    );

    const documentCard = await screen.findByRole('article', {
      name: 'Processed document: plan.md',
    });
    await user.click(within(documentCard).getByRole('button', { name: 'Inspect' }));
    await waitFor(() => expect(api.getDocument).toHaveBeenCalledWith('document-1'));
    const detail = await screen.findByRole('complementary', {
      name: 'Selected processed document',
    });
    expect(await within(detail).findByText('Table analysis')).toBeInTheDocument();

    await user.click(within(detail).getByRole('button', { name: 'Preview' }));
    await waitFor(() =>
      expect(api.analyzeDocument).toHaveBeenCalledWith({
        document_id: 'document-1',
        table_index: 0,
        operation: 'preview',
        limit: 10,
      }),
    );
    expect(await within(detail).findByText('Table preview')).toBeInTheDocument();

    const externalButton = within(detail).getByRole('button', {
      name: 'Summarize externally',
    });
    expect(externalButton).toBeDisabled();
    await user.click(
      within(detail).getByRole('checkbox', {
        name: /I confirm that extracted text from this document may be sent/,
      }),
    );
    expect(externalButton).toBeEnabled();
    await user.click(externalButton);
    await waitFor(() =>
      expect(api.summarizeDocument).toHaveBeenCalledWith(
        expect.objectContaining({
          document_id: 'document-1',
          mode: 'external',
          confirm_external: true,
        }),
      ),
    );
    expect(
      await within(detail).findByText('Synthetic external summary.'),
    ).toBeInTheDocument();
    expect(
      within(detail).getByText(/External processing used/),
    ).toBeInTheDocument();

    await user.click(
      within(documentCard).getByRole('button', { name: 'Delete record' }),
    );
    expect(api.deleteDocument).not.toHaveBeenCalled();
    expect(
      within(documentCard).getByText(/original file is never modified/),
    ).toBeInTheDocument();
    await user.click(
      within(documentCard).getByRole('button', {
        name: 'Confirm delete record',
      }),
    );
    await waitFor(() =>
      expect(api.deleteDocument).toHaveBeenCalledWith('document-1', true),
    );
  });

  it('shows file processing errors and disables external summary without consent', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.processFile.mockRejectedValueOnce(
      new ApiError({
        status: 413,
        code: 'file_too_large',
        message: 'The file exceeds the configured size limit.',
      }),
    );
    render(<App api={api} />);
    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Files' }));
    await screen.findByText('archive.zip');
    await user.click(
      within(screen.getByRole('table')).getByRole('button', { name: 'Process' }),
    );
    expect(
      await screen.findByText('The file exceeds the configured size limit.'),
    ).toBeInTheDocument();

    const documentCard = await screen.findByRole('article', {
      name: 'Processed document: plan.md',
    });
    await user.click(within(documentCard).getByRole('button', { name: 'Inspect' }));
    const detail = await screen.findByRole('complementary', {
      name: 'Selected processed document',
    });
    const externalButton = await within(detail).findByRole('button', {
      name: 'Summarize externally',
    });
    expect(externalButton).toBeDisabled();
    await user.click(externalButton);
    expect(api.summarizeDocument).not.toHaveBeenCalled();
  });
});
