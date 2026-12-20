import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from './App';
import { ApiError } from './api/errors';
import { FakeAthenaApi } from './test/fakes';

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
    api.listTasks.mockRejectedValueOnce(
      new ApiError({
        status: 500,
        code: 'internal_error',
        message: 'Task store unavailable.',
      }),
    );
    render(<App api={api} />);
    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Tasks' }));

    expect(
      await screen.findByText('Could not load tasks'),
    ).toBeInTheDocument();
    expect(screen.getByText('Task store unavailable.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(
      await screen.findByRole('article', { name: 'Task: Synthetic test task' }),
    ).toBeInTheDocument();
    expect(api.listTasks).toHaveBeenCalledTimes(2);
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
    expect(
      await screen.findByText('Synthetic synthesis answer [S1].'),
    ).toBeInTheDocument();
    expect(screen.getByText('[S1]')).toBeInTheDocument();
    expect(screen.getByText(/Synthetic synthesis warning\./)).toBeInTheDocument();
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
