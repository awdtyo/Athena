import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from './App';
import { ApiError } from './api/errors';
import { MockAthenaApi } from './api/mockApi';
import {
  FakeAthenaApi,
  fakeBriefing,
  fakeGoogleStatus,
  fakeSearchUsage,
} from './test/fakes';

function demoApi() {
  return new MockAthenaApi({
    latencyMs: 0,
    chunkDelayMs: 0,
    now: () => new Date('2026-12-17T10:00:00.000Z'),
  });
}

const greeting = /Good (morning|afternoon|evening), sir\./;

describe('Today home', () => {
  it('lands on Today with a greeting and a populated demo overview', async () => {
    render(<App api={demoApi()} />);

    expect(
      await screen.findByRole('heading', { name: greeting }),
    ).toBeInTheDocument();
    expect(screen.getByText('Daily overview')).toBeInTheDocument();
    expect(
      await screen.findByText(/Daily briefing for/),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('Demo task: outline the week'),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('Demo task: review synthetic research notes'),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('Demo reminder: check the plan'),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('Demo reminder: overdue follow-up'),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('demo.student@example.invalid'),
    ).toBeInTheDocument();
    expect(
      await screen.findByText(/1 service ready for reading/),
    ).toBeInTheDocument();
    expect(await screen.findByText('21%')).toBeInTheDocument();
    expect(await screen.findByText(/^30%/)).toBeInTheDocument();
    expect(await screen.findByText('tavily')).toBeInTheDocument();
  });

  it('shows loading skeletons before the briefing and cards resolve', async () => {
    const api = new FakeAthenaApi('live');
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    api.getDailyBriefing.mockImplementationOnce(async () => {
      await gate;
      return { ...fakeBriefing };
    });
    render(<App api={api} />);

    expect(
      await screen.findByRole('status', { name: 'Loading daily briefing' }),
    ).toBeInTheDocument();
    release();
    expect(
      await screen.findByText('Synthetic daily briefing summary.'),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('status', { name: 'Loading daily briefing' }),
    ).toBeNull();
  });

  it('shows error states with retry for the briefing and tasks cards', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getDailyBriefing.mockRejectedValueOnce(
      new ApiError({
        status: 503,
        code: 'briefing_unavailable',
        message: 'Briefing temporarily unavailable.',
      }),
    );
    api.listTasks.mockRejectedValueOnce(
      new ApiError({
        status: 503,
        code: 'tasks_unavailable',
        message: 'Task store temporarily unavailable.',
      }),
    );
    render(<App api={api} />);
    await screen.findByRole('heading', { name: greeting });

    const briefingCard = screen.getByRole('region', { name: 'The day ahead' });
    expect(
      await within(briefingCard).findByText('Could not load the briefing'),
    ).toBeInTheDocument();
    expect(
      within(briefingCard).getByText('Briefing temporarily unavailable.'),
    ).toBeInTheDocument();
    await user.click(within(briefingCard).getByRole('button', { name: 'Retry' }));
    expect(
      await within(briefingCard).findByText('Synthetic daily briefing summary.'),
    ).toBeInTheDocument();

    const tasksCard = screen.getByRole('region', {
      name: /on the docket|The docket/,
    });
    expect(
      await within(tasksCard).findByText('Could not load tasks'),
    ).toBeInTheDocument();
    expect(
      within(tasksCard).getByText('Task store temporarily unavailable.'),
    ).toBeInTheDocument();
    await user.click(within(tasksCard).getByRole('button', { name: 'Retry' }));
    expect(
      await within(tasksCard).findByText('Synthetic test task'),
    ).toBeInTheDocument();
    await waitFor(() => expect(api.listTasks).toHaveBeenCalledTimes(2));
    expect(api.listTasks.mock.calls[1][0]).toEqual(
      expect.objectContaining({
        query: undefined,
        status: undefined,
        priority: undefined,
      }),
    );
  });

  it('shows gentle empty states when there is nothing to report', async () => {
    const api = new FakeAthenaApi('live');
    api.listTasks.mockResolvedValue({ tasks: [], total: 0 });
    api.listReminders.mockResolvedValue({ reminders: [], total: 0 });
    api.getGoogleStatus.mockResolvedValue({
      ...fakeGoogleStatus,
      enabled: false,
      connected: false,
    });
    api.getSearchUsage.mockResolvedValue({
      ...fakeSearchUsage,
      configured: false,
      providers: fakeSearchUsage.providers.map((provider) => ({
        ...provider,
        configured: false,
      })),
    });
    render(<App api={api} />);
    await screen.findByRole('heading', { name: greeting });

    expect(
      await screen.findByText('Nothing is due, sir. A rare and welcome quiet.'),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('No reminders are waiting, sir.'),
    ).toBeInTheDocument();
    expect(
      await screen.findByText(
        'Google services are not enabled on this backend, sir.',
      ),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('No search provider is configured, sir.'),
    ).toBeInTheDocument();
  });

  it('supports quick actions, mobile tabs and palette navigation back to Today', async () => {
    const user = userEvent.setup();
    render(<App api={demoApi()} />);
    await screen.findByRole('heading', { name: greeting });

    const main = screen.getByRole('main');
    await user.click(
      within(main).getByRole('button', { name: 'New conversation' }),
    );
    expect(
      await screen.findByRole('heading', { name: 'A quiet space to think.' }),
    ).toBeInTheDocument();

    const tabbar = screen.getByRole('navigation', { name: 'Primary' });
    const todayTab = within(tabbar).getByRole('button', { name: 'Today' });
    await user.click(todayTab);
    expect(
      await screen.findByRole('heading', { name: greeting }),
    ).toBeInTheDocument();
    expect(todayTab).toHaveAttribute('aria-current', 'page');

    await user.click(
      within(screen.getByRole('main')).getByRole('button', {
        name: 'View tasks',
      }),
    );
    expect(
      await screen.findByRole('heading', { name: 'Tasks and reminders' }),
    ).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
    const dialog = await screen.findByRole('dialog', {
      name: 'Command palette',
    });
    const input = within(dialog).getByRole('combobox');
    await waitFor(() => expect(input).toHaveFocus());
    await user.type(input, 'Today');
    const option = within(dialog).getByRole('option', { name: /Today/ });
    await user.click(option);
    expect(
      await screen.findByRole('heading', { name: greeting }),
    ).toBeInTheDocument();
  });
});
