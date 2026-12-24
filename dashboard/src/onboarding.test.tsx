import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from './App';
import type {
  ChecklistResponse,
  PreferencesResponse,
  ProviderTestResult,
  SearchCacheClearResponse,
  SettingsOverviewResponse,
  SetupChecklist,
  SetupChecklistItem,
  StyleNotesResponse,
  TimezoneConfirmResponse,
  UserPreferences,
} from './api/types';
import { FakeAthenaApi, NOW_ISO, makeModelHealth } from './test/fakes';

interface OnboardingFakeOptions {
  providerConfigured?: boolean;
  googleConnected?: boolean;
}

class OnboardingFakeApi extends FakeAthenaApi {
  providerConfigured: boolean;
  providerTested = false;
  timezoneConfirmed = false;
  googleConnected: boolean;
  dismissed = false;
  onboardingCompleted = false;
  onboardingCompletedAt: string | null = null;
  onboardingVersion = 0;
  styleNotes: string[] = [];
  preferences: UserPreferences = {
    default_view: 'today',
    compact_mode: false,
  };

  constructor(options: OnboardingFakeOptions = {}) {
    super('demo');
    this.providerConfigured = options.providerConfigured ?? false;
    this.googleConnected = options.googleConnected ?? false;
  }

  buildChecklist(): SetupChecklist {
    const providerComplete = this.providerConfigured || this.providerTested;
    const items: SetupChecklistItem[] = [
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
        complete: providerComplete,
        optional: false,
        step: 2,
        action: { kind: 'command', target: 'test-provider' },
        detail: this.providerTested
          ? 'Configured and tested successfully.'
          : providerComplete
            ? 'Configured. Run a provider test to confirm the model responds.'
            : 'Not configured. Set provider credentials in .env or add a custom provider.',
      },
      {
        id: 'timezone',
        label: 'Confirm timezone',
        description: 'Check that reminders and briefings use your local timezone.',
        group: 'recommended',
        complete: this.timezoneConfirmed,
        optional: true,
        step: 3,
        action: { kind: 'command', target: 'confirm-timezone' },
        detail: this.timezoneConfirmed
          ? 'Timezone confirmed: UTC.'
          : 'App timezone is UTC. Confirm it or update TIMEZONE in .env.',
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
        detail:
          'No web search provider is configured. Add one in the backend environment.',
      },
      {
        id: 'first_action',
        label: 'Create your first item',
        description: 'Add a task, reminder or memory to make Athena useful right away.',
        group: 'recommended',
        complete: false,
        optional: true,
        step: 5,
        action: { kind: 'navigate', target: 'tasks:new' },
        detail: 'No tasks, reminders or memories yet.',
      },
      {
        id: 'style_notes',
        label: 'Answer style notes',
        description: 'Shape tone, length and formatting for future answers.',
        group: 'optional',
        complete: this.styleNotes.length > 0,
        optional: true,
        step: 6,
        action: { kind: 'focus', target: 'settings:style-notes' },
        detail: 'No style notes saved yet. Optional.',
      },
      {
        id: 'google',
        label: 'Google account',
        description: 'Connect Google for read-only Gmail, Calendar, Drive and Tasks.',
        group: 'optional',
        complete: this.googleConnected,
        optional: true,
        step: 7,
        action: { kind: 'command', target: 'connect-google' },
        detail: this.googleConnected
          ? 'Google account is connected.'
          : 'Google is not connected. Optional.',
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
        detail:
          'Telegram bot token and chat ID are not configured. Optional.',
      },
    ];
    const required = items.filter((item) => item.group === 'required');
    const requiredComplete = required.every((item) => item.complete);
    return {
      items,
      dismissed: this.dismissed,
      onboarding_completed: this.onboardingCompleted,
      onboarding_completed_at: this.onboardingCompletedAt,
      onboarding_version: this.onboardingVersion,
      onboarding_current_version: 1,
      required_complete: requiredComplete,
      ready: requiredComplete,
      completed_count: items.filter((item) => item.complete).length,
      total_count: items.length,
      required_remaining: required.filter((item) => !item.complete).length,
    };
  }

  getSettingsOverview = vi.fn(
    async (): Promise<SettingsOverviewResponse> => ({
      preferences: { ...this.preferences },
      style_notes: [...this.styleNotes],
      checklist: this.buildChecklist(),
      search_cache: { entries: 0, size_chars: 0, hits: 0 },
    }),
  );

  updatePreferences = vi.fn(
    async (preferences: UserPreferences): Promise<PreferencesResponse> => {
      this.preferences = { ...preferences };
      return { preferences: { ...this.preferences } };
    },
  );

  getStyleNotes = vi.fn(
    async (): Promise<StyleNotesResponse> => ({ notes: [...this.styleNotes] }),
  );

  saveStyleNotes = vi.fn(
    async (notes: string[]): Promise<StyleNotesResponse> => {
      this.styleNotes = [...notes];
      return { notes: [...this.styleNotes] };
    },
  );

  dismissChecklist = vi.fn(async (): Promise<ChecklistResponse> => {
    this.dismissed = true;
    return { checklist: this.buildChecklist() };
  });

  restoreChecklist = vi.fn(async (): Promise<ChecklistResponse> => {
    this.dismissed = false;
    return { checklist: this.buildChecklist() };
  });

  completeOnboarding = vi.fn(async (): Promise<ChecklistResponse> => {
    this.onboardingCompleted = true;
    this.onboardingCompletedAt = NOW_ISO;
    this.onboardingVersion = 1;
    return { checklist: this.buildChecklist() };
  });

  confirmTimezone = vi.fn(async (): Promise<TimezoneConfirmResponse> => {
    this.timezoneConfirmed = true;
    return { timezone_confirmed: true, checklist: this.buildChecklist() };
  });

  clearSearchCache = vi.fn(
    async (): Promise<SearchCacheClearResponse> => ({
      cleared: 0,
      cache: { entries: 0, size_chars: 0, hits: 0 },
    }),
  );

  testProviderFromSettings = vi.fn(
    async (modelKey: string): Promise<ProviderTestResult> => {
      this.providerTested = true;
      return {
        model_key: modelKey,
        ok: true,
        code: null,
        message: 'Model test succeeded.',
        latency_ms: 12,
        quota: 'unknown',
        health: makeModelHealth(modelKey),
      };
    },
  );

  startGoogleOAuth = vi.fn(async () => {
    this.googleConnected = true;
    return {
      authorization_url:
        'https://demo.athena.invalid/google/oauth/authorize?state=synthetic',
      scopes: [],
      expires_in: 600,
    };
  });
}

describe('Onboarding Today card', () => {
  it('shows required progress, prioritized next steps and handles optimistic dismiss', async () => {
    const user = userEvent.setup();
    const api = new OnboardingFakeApi({ providerConfigured: false });
    const gate = { release: () => {} };
    const dismissBarrier = new Promise<void>((resolve) => {
      gate.release = resolve;
    });
    const originalDismiss = api.dismissChecklist.getMockImplementation();
    api.dismissChecklist.mockImplementationOnce(async () => {
      await dismissBarrier;
      return originalDismiss
        ? originalDismiss()
        : { checklist: api.buildChecklist() };
    });
    render(<App api={api} />);

    expect(
      await screen.findByRole('heading', { name: 'Finish setting up Athena' }),
    ).toBeInTheDocument();
    const card = screen.getByRole('region', {
      name: 'Finish setting up Athena',
    });
    expect(
      within(card).getByText('1 required step left · 1 of 8 complete'),
    ).toBeInTheDocument();
    const progress = within(card).getByRole('progressbar', {
      name: 'Setup progress',
    });
    expect(progress).toHaveAttribute('aria-valuenow', '1');
    expect(progress).toHaveAttribute('aria-valuemax', '8');

    const steps = within(card).getByRole('list', { name: 'Next setup steps' });
    const rows = within(steps).getAllByRole('listitem');
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveTextContent('LLM provider');
    expect(rows[0]).toHaveTextContent('Required');
    expect(rows[1]).toHaveTextContent('Confirm timezone');
    expect(rows[2]).toHaveTextContent('Web search');

    await user.click(within(card).getByRole('button', { name: 'Dismiss' }));
    expect(
      screen.queryByRole('heading', { name: 'Finish setting up Athena' }),
    ).toBeNull();
    gate.release();
    await waitFor(() => expect(api.dismissChecklist).toHaveBeenCalled());

    const nav = screen.getByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Settings' }));
    expect(
      await screen.findByRole('heading', { name: 'First-run checklist' }),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole('button', { name: 'Show on Today' }),
    );
    await waitFor(() => expect(api.restoreChecklist).toHaveBeenCalled());
    await user.click(within(nav).getByRole('button', { name: 'Today' }));
    expect(
      await screen.findByRole('heading', { name: 'Finish setting up Athena' }),
    ).toBeInTheDocument();
  });

  it('tests the provider inline, marks it tested and shows the ready state with Done', async () => {
    const user = userEvent.setup();
    const api = new OnboardingFakeApi({ providerConfigured: false });
    render(<App api={api} />);

    const card = await screen.findByRole('region', {
      name: 'Finish setting up Athena',
    });
    await user.click(
      within(card).getByRole('button', { name: 'Test provider' }),
    );

    await waitFor(() =>
      expect(api.testProviderFromSettings).toHaveBeenCalledWith('test-smart'),
    );
    expect(
      await screen.findByText('Configured and tested successfully.'),
    ).toBeInTheDocument();
    expect(
      await screen.findByText('LLM provider', {
        selector: '.settings-checklist-label',
      }),
    ).toBeInTheDocument();
    expect(await screen.findByText('Test passed')).toBeInTheDocument();
    expect(
      screen.getByText('Model test succeeded.'),
    ).toBeInTheDocument();

    const nav = screen.getByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Today' }));
    const readyCard = await screen.findByRole('region', {
      name: 'You’re ready to use Athena',
    });
    expect(
      within(readyCard).getByText('You’re ready to use Athena'),
    ).toBeInTheDocument();
    expect(
      within(readyCard).getByRole('button', { name: 'Done' }),
    ).toBeInTheDocument();

    await user.click(within(readyCard).getByRole('button', { name: 'Done' }));
    await waitFor(() => expect(api.completeOnboarding).toHaveBeenCalled());
    await waitFor(() =>
      expect(
        screen.queryByRole('heading', { name: 'You’re ready to use Athena' }),
      ).toBeNull(),
    );
  });

  it('confirms timezone from the ready card and opens the first task composer', async () => {
    const user = userEvent.setup();
    const api = new OnboardingFakeApi({ providerConfigured: true });
    render(<App api={api} />);

    const readyCard = await screen.findByRole('region', {
      name: 'You’re ready to use Athena',
    });
    await user.click(
      within(readyCard).getByRole('button', { name: 'Confirm timezone' }),
    );
    await waitFor(() => expect(api.confirmTimezone).toHaveBeenCalled());
    expect(
      await screen.findByText('Timezone confirmed.'),
    ).toBeInTheDocument();

    const updatedCard = await screen.findByRole('region', {
      name: 'You’re ready to use Athena',
    });
    await user.click(
      within(updatedCard).getByRole('button', { name: 'Create a task' }),
    );
    expect(
      await screen.findByRole('heading', { name: 'Tasks and reminders' }),
    ).toBeInTheDocument();
    await waitFor(() => {
      const section = document.activeElement?.closest('section');
      expect(section).toHaveAttribute(
        'aria-labelledby',
        'task-create-heading',
      );
    });
  });

  it('shows grouped settings steps, deep-links to sections and connects Google', async () => {
    const user = userEvent.setup();
    const api = new OnboardingFakeApi({
      providerConfigured: true,
      googleConnected: false,
    });
    render(<App api={api} />);
    await screen.findByRole('heading', { name: 'You’re ready to use Athena' });

    const nav = screen.getByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Settings' }));
    expect(
      await screen.findByRole('heading', { name: 'First-run checklist' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Required' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Recommended' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Optional' }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        'Connect Google for read-only Gmail, Calendar, Drive and Tasks.',
      ),
    ).toBeInTheDocument();
    expect(document.getElementById('settings-provider')).not.toBeNull();
    expect(document.getElementById('settings-integrations')).not.toBeNull();
    expect(document.getElementById('settings-notifications')).not.toBeNull();
    expect(document.getElementById('settings-style-notes')).not.toBeNull();

    const optionalList = screen.getByRole('list', {
      name: 'Optional setup steps',
    });
    await user.click(
      within(optionalList).getByRole('button', { name: 'Edit style notes' }),
    );
    await waitFor(() =>
      expect(document.activeElement).toHaveAttribute(
        'id',
        'settings-style-notes',
      ),
    );

    const googleRow = screen
      .getByText('Google account', { selector: '.settings-checklist-label' })
      .closest('li');
    if (!googleRow) {
      throw new Error('No Google checklist row found');
    }
    await user.click(
      within(googleRow).getByRole('button', { name: 'Connect Google' }),
    );
    await waitFor(() => expect(api.startGoogleOAuth).toHaveBeenCalled());
    expect(
      await screen.findByText('Google account is connected.'),
    ).toBeInTheDocument();
  });
});
