import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { ApiError } from './api/errors';
import type {
  ActivityEntry,
  ActivityListResponse,
  ActivityUndoResponse,
  MessageContext,
  PermissionSummary,
  ToolPolicy,
  TrustOffer,
  TrustRevokeResponse,
  TrustRuleResponse,
} from './api/types';
import {
  FakeAthenaApi,
  NOW_ISO,
  fakeAssistantMessage,
  fakeConversation,
  fakeTask,
  fakeToolPolicy,
} from './test/fakes';

afterEach(() => {
  vi.restoreAllMocks();
});

function makeActivity(overrides: Partial<ActivityEntry> = {}): ActivityEntry {
  return {
    id: 'activity-1',
    kind: 'task',
    action: 'created',
    target_type: 'task',
    target_id: 'task-created',
    summary: 'Created task.',
    undoable: true,
    undo_state: 'available',
    source: 'user',
    expires_at: new Date(Date.now() + 60_000).toISOString(),
    created_at: NOW_ISO,
    undone_at: null,
    ...overrides,
  };
}

function makePermissions(): PermissionSummary {
  return {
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
        {
          id: 'calendar_write',
          service: 'calendar',
          enabled: true,
          available: true,
        },
        {
          id: 'tasks_write',
          service: 'tasks',
          enabled: false,
          available: false,
        },
      ],
    },
    telegram: { configured: false },
    voice: { enabled: true, stt_configured: false, tts_configured: true },
    capture: { gmail_enabled: true, drive_enabled: false },
    drive_delete_enabled: false,
    notifications: { telegram_configured: false },
  };
}

function makeContext(): MessageContext {
  return {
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
    memories: [
      { id: 'memory-1', category: 'preference', subject: 'response_style' },
    ],
    style_notes: { count: 1, preview: ['Keep answers concise.'] },
    sources: [
      { id: 'source-1', title: 'Example', url: 'https://example.invalid' },
    ],
    tools: [
      {
        tool_name: 'web_search',
        status: 'succeeded',
        summary: 'Searched the web.',
      },
    ],
  };
}

class Phase6FakeApi extends FakeAthenaApi {
  activity: ActivityEntry[] = [];
  trustedTools: string[] = ['create_reminder'];
  trustOffers: TrustOffer[] = [
    { tool_name: 'create_task', approvals_count: 10, threshold: 10 },
  ];

  listActivity = vi.fn(
    async (): Promise<ActivityListResponse> => ({
      activity: this.activity.map((item) => ({ ...item })),
      total: this.activity.length,
    }),
  );

  undoActivity = vi.fn(
    async (activityId: string): Promise<ActivityUndoResponse> => {
      const existing = this.activity.find((item) => item.id === activityId);
      if (!existing) {
        throw new ApiError({
          status: 404,
          code: 'activity_not_found',
          message: 'Activity entry not found.',
        });
      }
      const updated: ActivityEntry = {
        ...existing,
        undo_state: 'used',
        undone_at: NOW_ISO,
      };
      this.activity = this.activity.map((item) =>
        item.id === activityId ? updated : item,
      );
      return { activity: { ...updated } };
    },
  );

  getPermissions = vi.fn(async (): Promise<PermissionSummary> => makePermissions());

  addTrustRule = vi.fn(async (toolName: string): Promise<TrustRuleResponse> => {
    this.trustedTools = [...new Set([...this.trustedTools, toolName])].sort();
    this.trustOffers = this.trustOffers.filter(
      (offer) => offer.tool_name !== toolName,
    );
    return {
      trust_rule: { tool_name: toolName, created_at: NOW_ISO },
      trusted_tools: [...this.trustedTools],
      trust_offers: [...this.trustOffers],
    };
  });

  removeTrustRule = vi.fn(
    async (toolName: string): Promise<TrustRevokeResponse> => {
      this.trustedTools = this.trustedTools.filter((name) => name !== toolName);
      this.trustOffers = [
        ...this.trustOffers.filter((offer) => offer.tool_name !== toolName),
        { tool_name: toolName, approvals_count: 10, threshold: 10 },
      ];
      return {
        removed: true,
        tool_name: toolName,
        trusted_tools: [...this.trustedTools],
        trust_offers: [...this.trustOffers],
      };
    },
  );

  getToolPolicy = vi.fn(async (): Promise<ToolPolicy> => ({
    ...fakeToolPolicy,
    auto_approve: [...fakeToolPolicy.auto_approve],
    read_webpage_auto_approve_scope: [
      ...fakeToolPolicy.read_webpage_auto_approve_scope,
    ],
    limits: { ...fakeToolPolicy.limits },
    trusted_tools: [...this.trustedTools],
    trust_offers: this.trustOffers.map((offer) => ({ ...offer })),
    trust_threshold: 10,
  }));

  getMessageContext = vi.fn(async (): Promise<MessageContext> => makeContext());
}

describe('UX Phase 6 Permissions and trust', () => {
  it('shows connections, grants and revokes trust and confirms Google disconnect', async () => {
    const user = userEvent.setup();
    const api = new Phase6FakeApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Permissions' }));

    expect(
      await screen.findByRole('heading', { name: 'Permissions', level: 1 }),
    ).toBeInTheDocument();
    await waitFor(() => expect(api.getPermissions).toHaveBeenCalled());

    expect(screen.getByText('Connections and services')).toBeInTheDocument();
    expect(screen.getByText('openai_compatible')).toBeInTheDocument();
    expect(screen.getAllByText('tavily').length).toBeGreaterThan(0);
    expect(screen.getByText('calendar_write')).toBeInTheDocument();
    expect(screen.getByText('tasks_write')).toBeInTheDocument();
    expect(screen.getByText('Preferred order: tavily → exa')).toBeInTheDocument();

    const offerRow = screen.getByText('create_task').closest('li');
    expect(offerRow).not.toBeNull();
    expect(offerRow).toHaveTextContent('10 approvals in a row');
    await user.click(
      within(offerRow as HTMLElement).getByRole('button', {
        name: 'Enable auto-run',
      }),
    );
    await waitFor(() => expect(api.addTrustRule).toHaveBeenCalledWith('create_task'));

    const trustedRow = (await screen.findByText('create_task')).closest('li');
    expect(trustedRow).not.toBeNull();
    expect(
      within(trustedRow as HTMLElement).getByText('Runs automatically without asking'),
    ).toBeInTheDocument();
    await user.click(
      within(trustedRow as HTMLElement).getByRole('button', {
        name: 'Require approval',
      }),
    );
    await waitFor(() =>
      expect(api.removeTrustRule).toHaveBeenCalledWith('create_task'),
    );
    const offerAgain = (await screen.findByText('create_task')).closest('li');
    expect(offerAgain).not.toBeNull();
    await waitFor(() =>
      expect(
        within(offerAgain as HTMLElement).getByRole('button', {
          name: 'Enable auto-run',
        }),
      ).toBeInTheDocument(),
    );

    await user.click(
      screen.getByRole('button', { name: 'Disconnect Google' }),
    );
    const confirm = screen.getByRole('alertdialog', {
      name: 'Confirm Google disconnect',
    });
    expect(confirm).toHaveTextContent('Disconnect Google?');
    await user.click(within(confirm).getByRole('button', { name: 'Cancel' }));
    expect(
      screen.queryByRole('alertdialog', { name: 'Confirm Google disconnect' }),
    ).toBeNull();
    expect(api.disconnectGoogle).not.toHaveBeenCalled();

    await user.click(
      screen.getByRole('button', { name: 'Disconnect Google' }),
    );
    await user.click(screen.getByRole('button', { name: 'Confirm disconnect' }));
    await waitFor(() => expect(api.disconnectGoogle).toHaveBeenCalledTimes(1));
  });
});

describe('UX Phase 6 activity toast', () => {
  it('presents an undo toast after a local mutation and undoes it', async () => {
    const user = userEvent.setup();
    const api = new Phase6FakeApi('live');
    api.createTask.mockImplementation(async (input) => {
      api.activity = [makeActivity()];
      return {
        ...fakeTask,
        id: 'task-created',
        title: input.title,
        description: input.description ?? '',
        priority: input.priority ?? 'medium',
        due_at: input.due_at ?? null,
      };
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Tasks' }));
    await screen.findByRole('heading', { name: 'Tasks and reminders' });
    await waitFor(() => expect(api.listActivity).toHaveBeenCalled());

    await user.type(screen.getByLabelText('Title'), 'Synthetic undo task');
    await user.click(screen.getByRole('button', { name: 'Add task' }));

    expect(await screen.findByText('Created task.')).toBeInTheDocument();
    const toast = screen
      .getByText('Created task.')
      .closest('[role="status"]') as HTMLElement;
    expect(toast).toHaveTextContent('You can undo this briefly.');
    await user.click(within(toast).getByRole('button', { name: 'Undo' }));

    await waitFor(() =>
      expect(api.undoActivity).toHaveBeenCalledWith('activity-1'),
    );
    await waitFor(() =>
      expect(screen.queryByText('Created task.')).toBeNull(),
    );
  });

  it('auto-dismisses the toast when the undo window has elapsed', async () => {
    const user = userEvent.setup();
    const api = new Phase6FakeApi('live');
    api.createTask.mockImplementation(async (input) => {
      api.activity = [
        makeActivity({
          id: 'activity-auto',
          expires_at: new Date(Date.now() + 800).toISOString(),
        }),
      ];
      return {
        ...fakeTask,
        id: 'task-created',
        title: input.title,
      };
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Tasks' }));
    await screen.findByRole('heading', { name: 'Tasks and reminders' });
    await waitFor(() => expect(api.listActivity).toHaveBeenCalled());

    await user.type(screen.getByLabelText('Title'), 'Auto dismiss task');
    await user.click(screen.getByRole('button', { name: 'Add task' }));
    expect(await screen.findByText('Created task.')).toBeInTheDocument();
    await waitFor(
      () => expect(screen.queryByText('Created task.')).toBeNull(),
      { timeout: 3000 },
    );
  });
});

describe('UX Phase 6 why this answer', () => {
  async function openConversation(api: Phase6FakeApi) {
    api.listConversations.mockResolvedValue([
      { ...fakeConversation, title: 'Saved thread' },
    ]);
    api.getMessages.mockResolvedValue({
      conversation: { ...fakeConversation, title: 'Saved thread' },
      messages: [{ ...fakeAssistantMessage, content: 'Earlier answer' }],
    });
  }

  it('shows context details, handles Escape and returns focus to the trigger', async () => {
    const user = userEvent.setup();
    const api = new Phase6FakeApi('live');
    await openConversation(api);
    render(<App api={api} />);

    await user.click(
      await screen.findByRole('button', { name: /Saved thread/ }),
    );
    expect(
      await screen.findByRole('article', { name: 'ATHENA message' }),
    ).toHaveTextContent('Earlier answer');

    const trigger = screen.getByRole('button', { name: 'Why this answer' });
    await user.click(trigger);

    const dialog = await screen.findByRole('dialog', { name: 'Why this answer' });
    await waitFor(() =>
      expect(api.getMessageContext).toHaveBeenCalledWith('conv-1', 'assistant-1'),
    );
    expect(within(dialog).getByText('auto')).toBeInTheDocument();
    expect(within(dialog).getByText('everyday_conversation')).toBeInTheDocument();
    expect(within(dialog).getByText('Matched default route.')).toBeInTheDocument();
    expect(within(dialog).getByText('balanced')).toBeInTheDocument();
    expect(within(dialog).getByText('Study')).toBeInTheDocument();
    expect(within(dialog).getByText('Keep answers concise.')).toBeInTheDocument();
    expect(within(dialog).getByText('preference: response_style')).toBeInTheDocument();
    expect(within(dialog).getByText('Example')).toBeInTheDocument();
    expect(within(dialog).getByText('web_search')).toBeInTheDocument();
    expect(within(dialog).getByText('Searched the web.')).toBeInTheDocument();

    await user.keyboard('{Escape}');
    await waitFor(() =>
      expect(
        screen.queryByRole('dialog', { name: 'Why this answer' }),
      ).toBeNull(),
    );
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it('shows a safe error when the context cannot be loaded', async () => {
    const user = userEvent.setup();
    const api = new Phase6FakeApi('live');
    await openConversation(api);
    api.getMessageContext.mockRejectedValue(
      new ApiError({
        status: 404,
        code: 'message_not_found',
        message: 'Message not found.',
      }),
    );
    render(<App api={api} />);

    await user.click(
      await screen.findByRole('button', { name: /Saved thread/ }),
    );
    await screen.findByRole('article', { name: 'ATHENA message' });
    await user.click(screen.getByRole('button', { name: 'Why this answer' }));

    const dialog = await screen.findByRole('dialog', { name: 'Why this answer' });
    expect(
      await within(dialog).findByRole('alert'),
    ).toHaveTextContent('Could not load the context for this reply.');
    await user.click(
      within(dialog).getByRole('button', { name: 'Close why this answer' }),
    );
    expect(
      screen.queryByRole('dialog', { name: 'Why this answer' }),
    ).toBeNull();
  });
});
