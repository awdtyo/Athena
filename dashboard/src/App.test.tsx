import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { MockAthenaApi } from './api/mockApi';
import { ApiError } from './api/errors';
import {
  EXPIRES_ISO,
  FakeAthenaApi,
  fakeAssistantMessage,
  fakeConversation,
  fakeMemory,
  makeIntelligence,
  makeModelHealth,
  makeReadiness,
  NOW_ISO,
} from './test/fakes';

afterEach(() => {
  vi.unstubAllGlobals();
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: undefined,
  });
});

async function openChatLanding() {
  const nav = await screen.findByRole('navigation', { name: 'Workspace' });
  fireEvent.click(within(nav).getByRole('button', { name: 'Chat' }));
  return screen.findByRole('heading', { name: 'A quiet space to think.' });
}


describe('App demo mode', () => {
  it('clearly labels demo mode, streams a synthetic reply and never calls fetch', async () => {
    const user = userEvent.setup();
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('Demo mode must not contact the network'));
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });

    render(<App api={api} />);

    expect(await screen.findByText('Demo mode')).toBeInTheDocument();
    expect(
      screen.getByText(/synthetic conversations and replies only/i),
    ).toBeInTheDocument();
    expect(screen.getByText('Demo', { selector: '.status-pill span:last-child' })).toBeInTheDocument();
    expect(
      await screen.findByRole('button', { name: /Demo: Exploring the workspace/ }),
    ).toBeInTheDocument();
    expect(await openChatLanding()).toBeInTheDocument();

    const composer = screen.getByLabelText('Message ATHENA');
    await user.type(composer, 'Hello demo workspace');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    const assistant = await screen.findByRole('article', {
      name: 'ATHENA message',
    });
    await waitFor(() =>
      expect(assistant).toHaveTextContent(/synthetic demo response/i),
    );
    expect(
      screen.getByRole('article', { name: 'Your message' }),
    ).toHaveTextContent('Hello demo workspace');
    await waitFor(() =>
      expect(screen.queryByText('Generating')).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole('button', { name: 'Send message' }),
    ).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });

  it('stops a streaming demo reply and marks the partial message as Stopped', async () => {
    const user = userEvent.setup();
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 30,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });

    render(<App api={api} />);
    await openChatLanding();

    await user.type(screen.getByLabelText('Message ATHENA'), 'Please stop');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    const stopButton = await screen.findByRole('button', { name: 'Stop' });
    const assistant = await screen.findByRole('article', {
      name: 'ATHENA message',
    });
    await waitFor(() =>
      expect(assistant).toHaveTextContent(/This is a synthetic/i),
    );
    await user.click(stopButton);

    await waitFor(() => expect(assistant).toHaveTextContent('Stopped'));
    expect(
      screen.queryByRole('button', { name: 'Stop' }),
    ).not.toBeInTheDocument();
    expect(
      await screen.findByRole('button', { name: 'Send message' }),
    ).toBeInTheDocument();
    expect(assistant).not.toHaveTextContent(
      'Demo data lives only in this browser tab',
    );
  });
});

describe('App live mode', () => {
  it('checks the session, shows the backend provider, handles bad credentials and signs in', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getSession.mockRejectedValueOnce(
      new ApiError({
        status: 401,
        code: 'unauthenticated',
        message: 'Authentication required.',
      }),
    );
    api.login.mockRejectedValueOnce(
      new ApiError({
        status: 401,
        code: 'invalid_credentials',
        message: 'Invalid credentials.',
      }),
    );

    render(<App api={api} />);

    expect(
      await screen.findByRole('heading', { name: 'Unlock ATHENA' }),
    ).toBeInTheDocument();
    expect(await screen.findAllByText('groq / test-model')).not.toHaveLength(0);

    const passwordInput = screen.getByLabelText('Password');
    await user.type(passwordInput, 'wrong-password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(
      await screen.findByText('That password did not match. Check it and try again.'),
    ).toBeInTheDocument();

    await user.clear(passwordInput);
    await user.type(passwordInput, 'local-test-password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await openChatLanding()).toBeInTheDocument();
    expect(api.login).toHaveBeenLastCalledWith('local-test-password');
    expect(await screen.findByText('No conversations yet')).toBeInTheDocument();
  });

  it('shows an offline login state and retries backend status checks', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    const offline = new ApiError({
      status: 0,
      code: 'network_error',
      message: 'Could not reach the ATHENA backend.',
    });
    api.getSession.mockRejectedValue(
      new ApiError({
        status: 401,
        code: 'unauthenticated',
        message: 'Authentication required.',
      }),
    );
    api.getHealth.mockRejectedValue(offline);
    api.getReadiness.mockRejectedValue(offline);

    render(<App api={api} />);

    expect(await screen.findByText("Can't reach the backend")).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled();
    expect(api.getHealth).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Retry' }));

    await waitFor(() => expect(api.getHealth).toHaveBeenCalledTimes(2));
  });

  it('shows a boot error and recovers when the session check is retried', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getSession
      .mockRejectedValueOnce(
        new ApiError({
          status: 0,
          code: 'network_error',
          message: 'Could not reach the ATHENA backend.',
        }),
      )
      .mockResolvedValueOnce({
        authenticated: true,
        expires_at: EXPIRES_ISO,
      });

    render(<App api={api} />);

    expect(
      await screen.findByRole('heading', { name: 'Could not open ATHENA' }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Try again' }));

    expect(await openChatLanding()).toBeInTheDocument();
    expect(api.getSession).toHaveBeenCalledTimes(2);
  });

  it('disables chat and explains when the backend has no configured provider', async () => {
    const api = new FakeAthenaApi('live');
    api.getReadiness.mockResolvedValue(
      makeReadiness({ configured: false, reason: 'provider_not_configured' }),
    );

    render(<App api={api} />);

    expect(await openChatLanding()).toBeInTheDocument();
    expect(
      await screen.findByText('LLM provider not configured'),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/The backend reports groq \/ test-model/),
    ).toBeInTheDocument();
    const composer = screen.getByLabelText('Message ATHENA');
    expect(composer).toBeDisabled();
    expect(composer).toHaveAttribute('placeholder', 'Chat is unavailable');
    expect(
      screen.getByText(/No LLM provider is configured on the backend/),
    ).toBeInTheDocument();
  });

  it('shows permission denied with a safe reason and recovers on retry', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.listConversations.mockRejectedValueOnce(
      new ApiError({
        status: 403,
        code: 'origin_not_allowed',
        message: 'Origin not allowed.',
      }),
    );

    render(<App api={api} />);

    expect(
      await screen.findByRole('heading', {
        name: 'Access blocked by the backend',
      }),
    ).toBeInTheDocument();
    expect(screen.getByText('origin_not_allowed')).toBeInTheDocument();
    expect(
      screen.getByText(/ATHENA_ALLOWED_ORIGINS/),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Retry connection' }));

    expect(await openChatLanding()).toBeInTheDocument();
  });

  it('removes a failed optimistic message and retries the exact prompt', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.streamMessage
      .mockRejectedValueOnce(
        new ApiError({
          status: 502,
          code: 'provider_error',
          message: 'The provider request failed.',
        }),
      )
      .mockImplementationOnce(async (conversationId, _content, options) => {
        options.onEvent({
          type: 'start',
          conversation_id: conversationId,
          user_message_id: 'user-1',
          assistant_message_id: 'assistant-1',
        });
        options.onEvent({ type: 'delta', text: 'Recovered ' });
        options.onEvent({
          type: 'done',
          conversation_id: conversationId,
          user_message_id: 'user-1',
          assistant_message: {
            ...fakeAssistantMessage,
            conversation_id: conversationId,
          },
        });
      });

    render(<App api={api} />);

    await openChatLanding();
    await user.type(
      screen.getByLabelText('Message ATHENA'),
      'Please retry this prompt',
    );
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    expect(await screen.findByText('Message not sent')).toBeInTheDocument();
    expect(
      screen.getByText('The provider request failed.'),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole('article', { name: 'Your message' }),
    ).not.toBeInTheDocument();
    expect(api.createConversation).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Retry' }));

    const assistant = await screen.findByRole('article', {
      name: 'ATHENA message',
    });
    await waitFor(() => expect(assistant).toHaveTextContent('Recovered reply'));
    expect(
      screen.getByRole('article', { name: 'Your message' }),
    ).toHaveTextContent('Please retry this prompt');
    expect(api.streamMessage).toHaveBeenCalledTimes(2);
    expect(api.createConversation).toHaveBeenCalledTimes(1);
  });

  it('returns to login with a session-ended notice when a request gets 401', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.streamMessage.mockRejectedValueOnce(
      new ApiError({
        status: 401,
        code: 'unauthenticated',
        message: 'Authentication required.',
      }),
    );

    render(<App api={api} />);

    await openChatLanding();
    await user.type(screen.getByLabelText('Message ATHENA'), 'Trigger expiry');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    expect(
      await screen.findByRole('heading', { name: 'Unlock ATHENA' }),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Your session has ended. Sign in again to continue.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Session ended')).toBeInTheDocument();
  });

  it('loads an existing conversation when selected from the sidebar', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.listConversations.mockResolvedValue([{ ...fakeConversation, title: 'Saved thread' }]);
    api.getMessages.mockResolvedValue({
      conversation: { ...fakeConversation, title: 'Saved thread' },
      messages: [
        {
          id: 'user-1',
          conversation_id: 'conv-1',
          role: 'user',
          content: 'Earlier question',
          status: 'complete',
          created_at: '2026-12-17T10:00:00.000Z',
          updated_at: '2026-12-17T10:00:00.000Z',
        },
        {
          ...fakeAssistantMessage,
          content: 'Earlier answer',
        },
      ],
    });

    render(<App api={api} />);

    await user.click(
      await screen.findByRole('button', { name: /Saved thread/ }),
    );

    expect(
      await screen.findByRole('article', { name: 'Your message' }),
    ).toHaveTextContent('Earlier question');
    expect(
      screen.getByRole('article', { name: 'ATHENA message' }),
    ).toHaveTextContent('Earlier answer');
    expect(api.getMessages).toHaveBeenCalledWith('conv-1');
    expect(screen.getByRole('heading', { name: 'Saved thread' })).toBeInTheDocument();
  });
});

describe('App model routing and Intelligence page', () => {
  it('navigates to Intelligence and shows registry, providers, health and unknown quota', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    await openChatLanding();
    await user.click(
      within(screen.getByRole('navigation', { name: 'Workspace' })).getByRole(
        'button',
        { name: 'Intelligence' },
      ),
    );

    expect(
      await screen.findByRole('heading', { name: 'Intelligence' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Model registry' }),
    ).toBeInTheDocument();

    const smartCard = await screen.findByRole('article', {
      name: 'Test Smart model',
    });
    expect(
      within(smartCard).getByText(/test-provider \/ synthetic\/smart/),
    ).toBeInTheDocument();
    const quotaFact = within(smartCard).getByText('Quota').closest('div');
    expect(quotaFact).not.toBeNull();
    expect(quotaFact).toHaveTextContent('unknown');
    expect(within(smartCard).getByText('Capabilities')).toBeInTheDocument();

    const disabledCard = screen.getByRole('article', {
      name: 'Test Disabled model',
    });
    expect(within(disabledCard).getByText('Unavailable')).toBeInTheDocument();
    expect(
      within(disabledCard).getByText(/Model is disabled in the registry/),
    ).toBeInTheDocument();
    expect(
      within(disabledCard).getByRole('button', { name: 'Test model' }),
    ).toBeDisabled();

    const providerCard = await screen.findByRole('article', {
      name: 'Test Provider provider',
    });
    expect(within(providerCard).getByText('Configured')).toBeInTheDocument();
    expect(
      within(providerCard).getByText(/Synthetic test provider policy/),
    ).toBeInTheDocument();
    const optionalProvider = screen.getByRole('article', {
      name: 'Test Optional Provider provider',
    });
    expect(
      within(optionalProvider).getByText('Not configured'),
    ).toBeInTheDocument();

    const policy = screen.getByText('Max attempts').closest('.policy-grid');
    expect(policy).not.toBeNull();
    expect(within(policy as HTMLElement).getByText('unknown')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Auto routing active' }),
    ).toBeDisabled();
    expect(api.getIntelligence).toHaveBeenCalled();
  });

  it('changes routing mode, reorders and resets task routes, and runs model tests', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    const current = makeIntelligence();
    const defaultOrder = [...current.task_routes.everyday_conversation.model_keys];
    const cloneCurrent = () => JSON.parse(JSON.stringify(current)) as typeof current;
    api.getIntelligence.mockImplementation(async () => cloneCurrent());
    api.setRoutingMode.mockImplementation(async (mode, manualModelKey) => {
      current.mode = {
        mode,
        manual_model_key: mode === 'manual' ? manualModelKey : null,
        updated_at: NOW_ISO,
      };
      return current.mode;
    });
    api.setTaskRoute.mockImplementation(async (taskCategory, modelKeys) => {
      const updated = {
        task_category: taskCategory,
        model_keys: modelKeys.length > 0 ? [...modelKeys] : [...defaultOrder],
        custom_model_keys: modelKeys.length > 0 ? [...modelKeys] : null,
        available_model_keys:
          modelKeys.length > 0 ? [...modelKeys] : [...defaultOrder],
      };
      current.task_routes[taskCategory] = updated;
      return updated;
    });
    api.testModel.mockImplementation(async (modelKey) => {
      const health = makeModelHealth(modelKey, {
        status: 'healthy',
        last_result: 'success',
        last_latency_ms: 25,
        last_success_at: NOW_ISO,
      });
      const model = current.registry.models.find((item) => item.key === modelKey);
      if (model) {
        model.health = health;
      }
      return {
        model_key: modelKey,
        ok: true,
        code: null,
        message: 'Model test succeeded.',
        latency_ms: 25,
        sample: 'OK',
        quota: 'unknown',
        health,
      };
    });

    render(<App api={api} />);

    await openChatLanding();
    await user.click(
      within(screen.getByRole('navigation', { name: 'Workspace' })).getByRole(
        'button',
        { name: 'Intelligence' },
      ),
    );
    await screen.findByRole('article', { name: 'Test Smart model' });

    await user.selectOptions(screen.getByLabelText('Manual model'), 'test-lite');
    await user.click(screen.getByRole('button', { name: 'Use manual routing' }));
    await waitFor(() =>
      expect(api.setRoutingMode).toHaveBeenCalledWith('manual', 'test-lite'),
    );
    expect(
      await screen.findByRole('button', { name: 'Manual routing active' }),
    ).toBeDisabled();
    expect(await screen.findByText('Manual: Test Lite')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Use Auto routing' }));
    await waitFor(() =>
      expect(api.setRoutingMode).toHaveBeenCalledWith('auto', null),
    );
    expect(
      await screen.findByRole('button', { name: 'Auto routing active' }),
    ).toBeDisabled();

    const everydayCard = screen.getByRole('article', {
      name: 'Everyday conversation task route',
    });
    await user.click(
      within(everydayCard).getByRole('button', {
        name: 'Move Test Lite up in Everyday conversation',
      }),
    );
    await waitFor(() =>
      expect(api.setTaskRoute).toHaveBeenCalledWith('everyday_conversation', [
        'test-lite',
        'test-smart',
      ]),
    );
    expect(
      await within(
        screen.getByRole('article', {
          name: 'Everyday conversation task route',
        }),
      ).findByText('Custom order'),
    ).toBeInTheDocument();

    await user.click(
      within(
        screen.getByRole('article', {
          name: 'Everyday conversation task route',
        }),
      ).getByRole('button', {
        name: 'Reset Everyday conversation route to defaults',
      }),
    );
    await waitFor(() =>
      expect(api.setTaskRoute).toHaveBeenLastCalledWith(
        'everyday_conversation',
        [],
      ),
    );
    expect(
      await within(
        screen.getByRole('article', {
          name: 'Everyday conversation task route',
        }),
      ).findByText('Registry default order'),
    ).toBeInTheDocument();

    const smartCard = screen.getByRole('article', { name: 'Test Smart model' });
    await user.click(
      within(smartCard).getByRole('button', { name: 'Test model' }),
    );
    await waitFor(() => expect(api.testModel).toHaveBeenCalledWith('test-smart'));
    expect(await within(smartCard).findByText('Test passed')).toBeInTheDocument();
    expect(
      within(smartCard).getByText('Model test succeeded.'),
    ).toBeInTheDocument();
    expect(
      within(smartCard).getByText(/25 ms · quota unknown/),
    ).toBeInTheDocument();

    const liteCard = screen.getByRole('article', { name: 'Test Lite model' });
    api.testModel.mockResolvedValueOnce({
      model_key: 'test-lite',
      ok: false,
      code: 'provider_timeout',
      message: 'The provider timed out.',
      latency_ms: 30000,
      sample: '',
      quota: 'unknown',
      health: makeModelHealth('test-lite', {
        status: 'degraded',
        last_result: 'error',
        last_latency_ms: 30000,
        last_failure_at: NOW_ISO,
        last_error_code: 'provider_timeout',
        consecutive_failures: 1,
        cooldown_until: '2026-12-17T10:01:00.000Z',
      }),
    });
    await user.click(within(liteCard).getByRole('button', { name: 'Test model' }));
    await waitFor(() => expect(api.testModel).toHaveBeenCalledWith('test-lite'));
    expect(await within(liteCard).findByText('Test failed')).toBeInTheDocument();
    expect(
      within(liteCard).getByText('The provider timed out.'),
    ).toBeInTheDocument();
    expect(
      within(liteCard).getByText(/30000 ms · quota unknown · provider_timeout/),
    ).toBeInTheDocument();
  });

  it('shows a routing action error and allows dismissing it', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.setRoutingMode.mockRejectedValueOnce(
      new ApiError({
        status: 409,
        code: 'model_unavailable',
        message: 'Selected model is unavailable.',
      }),
    );
    render(<App api={api} />);

    await openChatLanding();
    await user.click(
      within(screen.getByRole('navigation', { name: 'Workspace' })).getByRole(
        'button',
        { name: 'Intelligence' },
      ),
    );
    await screen.findByRole('article', { name: 'Test Smart model' });

    await user.selectOptions(screen.getByLabelText('Manual model'), 'test-lite');
    await user.click(screen.getByRole('button', { name: 'Use manual routing' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Selected model is unavailable.',
    );
    await user.click(
      screen.getByRole('button', { name: 'Dismiss routing error' }),
    );
    expect(
      screen.queryByText('Selected model is unavailable.'),
    ).not.toBeInTheDocument();
  });

  it('explains an invalid model registry and recovers on retry', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getIntelligence.mockRejectedValueOnce(
      new ApiError({
        status: 503,
        code: 'model_registry_invalid',
        message: 'The model registry is unavailable or invalid.',
      }),
    );
    render(<App api={api} />);

    await openChatLanding();
    await user.click(
      within(screen.getByRole('navigation', { name: 'Workspace' })).getByRole(
        'button',
        { name: 'Intelligence' },
      ),
    );

    expect(
      await screen.findByText('Invalid model registry configuration'),
    ).toBeInTheDocument();
    expect(screen.getByText(/Check config\/models.yaml/)).toBeInTheDocument();
    expect(
      screen.getByText('Could not load model registry'),
    ).toBeInTheDocument();
    expect(
      screen.getByText('The model registry is unavailable or invalid.'),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Retry' }));

    expect(
      await screen.findByRole('article', { name: 'Test Smart model' }),
    ).toBeInTheDocument();
    expect(api.getIntelligence).toHaveBeenCalledTimes(2);
  });

  it('shows a tailored registry-invalid readiness banner and disables chat', async () => {
    const api = new FakeAthenaApi('live');
    api.getReadiness.mockResolvedValue(
      makeReadiness({ configured: false, reason: 'invalid_model_registry' }),
    );
    render(<App api={api} />);
    await openChatLanding();

    expect(
      await screen.findByText('Model registry invalid'),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText(/Fix config\/models.yaml and restart the backend/).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByText(/model registry is invalid/i).length,
    ).toBeGreaterThan(0);
    expect(screen.getByLabelText('Message ATHENA')).toBeDisabled();
  });

  it('persists a new conversation model override before the first turn and keeps it after sending', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    const callOrder: string[] = [];
    api.setConversationOverride.mockImplementation(
      async (conversationId, modelKey) => {
        callOrder.push('override');
        return {
          ...fakeConversation,
          id: conversationId,
          override_model_key: modelKey,
        };
      },
    );
    api.streamMessage.mockImplementation(async (conversationId, _content, options) => {
      callOrder.push('stream');
      options.onEvent({
        type: 'start',
        conversation_id: conversationId,
        user_message_id: 'user-1',
        assistant_message_id: 'assistant-1',
      });
      options.onEvent({ type: 'delta', text: 'Routing reply' });
      options.onEvent({
        type: 'done',
        conversation_id: conversationId,
        user_message_id: 'user-1',
        assistant_message: {
          id: 'assistant-1',
          conversation_id: conversationId,
          role: 'assistant',
          content: 'Routing reply',
          status: 'complete',
          created_at: NOW_ISO,
          updated_at: NOW_ISO,
          model_key: 'test-lite',
          provider_id: 'test-provider',
          model_id: 'synthetic/lite',
          route_mode: 'conversation_override',
          task_category: 'everyday_conversation',
          fallback_used: false,
        },
      });
    });

    render(<App api={api} />);

    await openChatLanding();
    await screen.findByRole('option', { name: /Test Lite/ });
    await user.selectOptions(
      screen.getByLabelText('Model for this conversation'),
      'test-lite',
    );
    expect(
      await screen.findByText('New conversation: Test Lite'),
    ).toBeInTheDocument();
    expect(
      screen.getByLabelText('Model for this conversation'),
    ).toHaveValue('test-lite');
    expect(api.setConversationOverride).not.toHaveBeenCalled();

    await user.type(
      screen.getByLabelText('Message ATHENA'),
      'Route this request',
    );
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    await waitFor(() => expect(api.streamMessage).toHaveBeenCalled());
    expect(api.createConversation).toHaveBeenCalled();
    expect(api.setConversationOverride).toHaveBeenCalledWith(
      'conv-1',
      'test-lite',
    );
    expect(callOrder).toEqual(['override', 'stream']);
    const streamOptions = api.streamMessage.mock.calls[0][2];
    expect(streamOptions).toMatchObject({
      taskCategory: 'everyday_conversation',
    });
    expect(streamOptions).not.toHaveProperty('temporaryModelKey');

    const assistant = await screen.findByRole('article', {
      name: 'ATHENA message',
    });
    await waitFor(() => expect(assistant).toHaveTextContent('Routing reply'));
    expect(
      within(assistant).getByText('test-provider / synthetic/lite'),
    ).toBeInTheDocument();
    expect(
      within(assistant).getByText('Conversation override'),
    ).toBeInTheDocument();
    expect(within(assistant).getByText('Everyday conversation')).toBeInTheDocument();

    expect(
      screen.getByLabelText('Model for this conversation'),
    ).toHaveValue('test-lite');
    expect(await screen.findByText('Conversation: Test Lite')).toBeInTheDocument();
    expect(screen.queryByText(/This message:/)).not.toBeInTheDocument();
  });

  it('persists a conversation model override across conversation switches and clears it to Active route', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    let saved = { ...fakeConversation, title: 'Saved thread' };
    const other = {
      ...fakeConversation,
      id: 'conv-2',
      title: 'Other thread',
    };
    api.listConversations.mockResolvedValue([saved, other]);
    api.getMessages.mockImplementation(async (conversationId) => {
      if (conversationId === other.id) {
        return { conversation: other, messages: [] };
      }
      return {
        conversation: saved,
        messages: [
          {
            id: 'user-1',
            conversation_id: 'conv-1',
            role: 'user',
            content: 'Earlier question',
            status: 'complete',
            created_at: NOW_ISO,
            updated_at: NOW_ISO,
          },
          {
            ...fakeAssistantMessage,
            content: 'Earlier answer',
            model_key: 'test-smart',
            provider_id: 'test-provider',
            model_id: 'synthetic/smart',
            route_mode: 'auto',
            task_category: 'coding',
            fallback_used: true,
          },
        ],
      };
    });
    api.setConversationOverride.mockImplementation(
      async (conversationId, modelKey) => {
        if (conversationId === saved.id) {
          saved = { ...saved, override_model_key: modelKey };
          return saved;
        }
        return { ...other, override_model_key: modelKey };
      },
    );

    render(<App api={api} />);

    await user.click(
      await screen.findByRole('button', { name: /Saved thread/ }),
    );
    const assistant = await screen.findByRole('article', {
      name: 'ATHENA message',
    });
    await waitFor(() => expect(assistant).toHaveTextContent('Earlier answer'));
    expect(
      within(assistant).getByText('test-provider / synthetic/smart'),
    ).toBeInTheDocument();
    expect(within(assistant).getByText('Auto')).toBeInTheDocument();
    expect(within(assistant).getByText('Coding')).toBeInTheDocument();
    expect(within(assistant).getByText('Fallback used')).toBeInTheDocument();

    await screen.findByRole('option', { name: /Test Smart/ });
    const modelSelect = screen.getByLabelText('Model for this conversation');
    expect(modelSelect).toHaveValue('');
    await user.selectOptions(modelSelect, 'test-lite');
    await waitFor(() =>
      expect(api.setConversationOverride).toHaveBeenCalledWith(
        'conv-1',
        'test-lite',
      ),
    );
    await waitFor(() => expect(modelSelect).toHaveValue('test-lite'));
    expect(await screen.findByText('Conversation: Test Lite')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Other thread/ }));
    await waitFor(() =>
      expect(api.getMessages).toHaveBeenCalledWith('conv-2'),
    );
    await waitFor(() =>
      expect(
        screen.getByLabelText('Model for this conversation'),
      ).toHaveValue(''),
    );
    expect(screen.queryByText('Conversation: Test Lite')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Saved thread/ }));
    await waitFor(() =>
      expect(
        screen.getByLabelText('Model for this conversation'),
      ).toHaveValue('test-lite'),
    );
    expect(screen.getByText('Conversation: Test Lite')).toBeInTheDocument();

    await user.selectOptions(
      screen.getByLabelText('Model for this conversation'),
      '',
    );
    await waitFor(() =>
      expect(api.setConversationOverride).toHaveBeenLastCalledWith(
        'conv-1',
        null,
      ),
    );
    await waitFor(() =>
      expect(
        screen.getByLabelText('Model for this conversation'),
      ).toHaveValue(''),
    );
    expect(screen.queryByText('Conversation: Test Lite')).not.toBeInTheDocument();
  });

  it('blocks sending a new conversation and surfaces an error when override persistence fails', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.setConversationOverride.mockRejectedValueOnce(
      new ApiError({
        status: 409,
        code: 'model_unavailable',
        message: 'Selected model is unavailable.',
      }),
    );

    render(<App api={api} />);

    await openChatLanding();
    await screen.findByRole('option', { name: /Test Lite/ });
    await user.selectOptions(
      screen.getByLabelText('Model for this conversation'),
      'test-lite',
    );
    await user.type(
      screen.getByLabelText('Message ATHENA'),
      'Do not fall back silently',
    );
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    expect(
      await screen.findByText('Could not update conversation model'),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Selected model is unavailable.'),
    ).toBeInTheDocument();
    expect(api.createConversation).toHaveBeenCalledTimes(1);
    expect(api.setConversationOverride).toHaveBeenCalledWith(
      'conv-1',
      'test-lite',
    );
    expect(api.streamMessage).not.toHaveBeenCalled();
    expect(
      screen.getByLabelText('Model for this conversation'),
    ).toHaveValue('test-lite');
    expect(screen.queryByText('Do not fall back silently')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Message ATHENA')).not.toBeDisabled();
    expect(
      screen.queryByRole('button', { name: 'Stop' }),
    ).not.toBeInTheDocument();
  });

  it('disables conversation model changes while a reply is streaming', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    const streamGate: { finish?: () => void } = {};
    api.streamMessage.mockImplementation(async (conversationId, _content, options) => {
      options.onEvent({
        type: 'start',
        conversation_id: conversationId,
        user_message_id: 'user-1',
        assistant_message_id: 'assistant-1',
      });
      options.onEvent({ type: 'delta', text: 'Partial reply' });
      await new Promise<void>((resolve) => {
        streamGate.finish = resolve;
      });
      options.onEvent({
        type: 'done',
        conversation_id: conversationId,
        user_message_id: 'user-1',
        assistant_message: {
          id: 'assistant-1',
          conversation_id: conversationId,
          role: 'assistant',
          content: 'Partial reply',
          status: 'complete',
          created_at: NOW_ISO,
          updated_at: NOW_ISO,
          model_key: 'test-smart',
          provider_id: 'test-provider',
          model_id: 'synthetic/smart',
          route_mode: 'auto',
          task_category: 'everyday_conversation',
          fallback_used: false,
        },
      });
    });

    render(<App api={api} />);

    await openChatLanding();
    await user.type(screen.getByLabelText('Message ATHENA'), 'Keep streaming');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    await screen.findByRole('button', { name: 'Stop' });
    expect(
      screen.getByLabelText('Model for this conversation'),
    ).toBeDisabled();
    expect(streamGate.finish).toBeDefined();
    streamGate.finish?.();
    await waitFor(() =>
      expect(
        screen.getByLabelText('Model for this conversation'),
      ).not.toBeDisabled(),
    );
  });

  it('shows synthetic demo intelligence data and runs a synthetic model test without fetching', async () => {
    const user = userEvent.setup();
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('Demo mode must not contact the network'));
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });

    render(<App api={api} />);

    expect(await screen.findByText('Demo mode')).toBeInTheDocument();
    await user.click(
      within(screen.getByRole('navigation', { name: 'Workspace' })).getByRole(
        'button',
        { name: 'Intelligence' },
      ),
    );

    expect(
      await screen.findByRole('heading', { name: 'Intelligence' }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole('article', { name: 'Demo Balanced model' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('article', { name: 'Demo Optional (disabled) model' }),
    ).toBeInTheDocument();
    const providerCard = screen.getByRole('article', {
      name: 'Demo provider provider',
    });
    expect(
      within(providerCard).getByText(/Synthetic demo provider/),
    ).toBeInTheDocument();
    const policy = screen.getByText('Max attempts').closest('.policy-grid');
    expect(policy).not.toBeNull();
    expect(within(policy as HTMLElement).getByText('unknown')).toBeInTheDocument();

    const balancedCard = screen.getByRole('article', {
      name: 'Demo Balanced model',
    });
    await user.click(
      within(balancedCard).getByRole('button', { name: 'Test model' }),
    );
    const refreshedCard = await screen.findByRole('article', {
      name: 'Demo Balanced model',
    });
    expect(
      await within(refreshedCard).findByText('Test passed'),
    ).toBeInTheDocument();
    expect(
      within(refreshedCard).getByText(
        'Model test succeeded (synthetic demo result).',
      ),
    ).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});

describe('App memory page', () => {
  it('navigates to Memory, shows provenance, and searches, creates, corrects and deletes stored memories', async () => {
    const user = userEvent.setup();
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });
    const exportSpy = vi.spyOn(api, 'exportMemories');
    const createObjectUrlSpy = vi
      .spyOn(URL, 'createObjectURL')
      .mockReturnValue('blob:synthetic-export');
    const revokeObjectUrlSpy = vi
      .spyOn(URL, 'revokeObjectURL')
      .mockImplementation(() => undefined);
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined);
    render(<App api={api} />);

    expect(await screen.findByText('Demo mode')).toBeInTheDocument();
    await user.click(
      within(screen.getByRole('navigation', { name: 'Workspace' })).getByRole(
        'button',
        { name: 'Memory' },
      ),
    );

    expect(
      await screen.findByRole('heading', { name: 'Memory', level: 1 }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', {
        name: 'Stored memories are separate from conversation history',
      }),
    ).toBeInTheDocument();
    const goalCard = (
      await screen.findByText(/Demo goal: explore how ATHENA stores/)
    ).closest('article');
    expect(goalCard).not.toBeNull();
    expect(within(goalCard as HTMLElement).getByText('Project or goal')).toBeInTheDocument();
    expect(
      within(goalCard as HTMLElement).getByText('Explicit chat request'),
    ).toBeInTheDocument();

    const search = screen.getByLabelText('Search memories');
    await user.type(search, 'concise');
    await user.click(screen.getByRole('button', { name: 'Search' }));
    expect(
      await screen.findByText(/1 memory match the current filters/),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/Demo goal: explore how ATHENA stores/),
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Clear filters' }));
    expect(
      await screen.findByText(/Demo goal: explore how ATHENA stores/),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Add memory' }));
    await user.selectOptions(screen.getByLabelText('Category'), 'user_preference');
    await user.type(screen.getByLabelText('Subject (optional)'), 'heading_style');
    await user.type(
      screen.getByLabelText('Memory content'),
      'Synthetic preference: use short headings.',
    );
    await user.click(screen.getByRole('button', { name: 'Save memory' }));
    expect(
      await screen.findByText('Synthetic preference: use short headings.'),
    ).toBeInTheDocument();

    const createdCard = screen
      .getByText('Synthetic preference: use short headings.')
      .closest('article') as HTMLElement;
    await user.click(
      within(createdCard).getByRole('button', { name: 'Inspect' }),
    );
    const detail = await screen.findByRole('complementary', {
      name: 'Selected memory details',
    });
    expect(await within(detail).findByText('created')).toBeInTheDocument();
    expect(within(detail).getByText('User entry')).toBeInTheDocument();

    await user.click(
      within(detail).getByRole('button', { name: 'Edit memory' }),
    );
    const editContent = within(detail).getByLabelText('Memory content');
    await user.clear(editContent);
    await user.type(
      editContent,
      'Synthetic preference: use short descriptive headings.',
    );
    await user.click(
      within(detail).getByRole('button', { name: 'Save changes' }),
    );
    expect(
      await within(detail).findByText(
        'Synthetic preference: use short descriptive headings.',
      ),
    ).toBeInTheDocument();
    expect(await within(detail).findByText('Memory correction')).toBeInTheDocument();
    expect(
      await within(detail).findByText(
        /Previous: Synthetic preference: use short headings\./,
      ),
    ).toBeInTheDocument();

    const updatedCard = screen.getByRole('article', {
      name: /Memory: Synthetic preference: use short descriptive headings\./,
    });
    await user.click(
      within(updatedCard).getByRole('button', { name: 'Delete' }),
    );
    expect(
      await within(detail).findByRole('heading', {
        name: 'Delete this stored memory?',
      }),
    ).toBeInTheDocument();
    await user.click(within(detail).getByRole('button', { name: 'Cancel' }));
    expect(
      within(detail).queryByRole('heading', {
        name: 'Delete this stored memory?',
      }),
    ).not.toBeInTheDocument();
    await user.click(
      within(updatedCard).getByRole('button', { name: 'Delete' }),
    );
    await user.click(
      await within(detail).findByRole('button', { name: 'Confirm delete' }),
    );
    await waitFor(() =>
      expect(
        screen.queryByText(
          'Synthetic preference: use short descriptive headings.',
        ),
      ).not.toBeInTheDocument(),
    );
    expect(
      await screen.findByRole('button', {
        name: /Demo: Exploring the workspace/,
      }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Export memories' }));
    await waitFor(() => expect(exportSpy).toHaveBeenCalledTimes(1));
    expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
    expect(anchorClickSpy).toHaveBeenCalledTimes(1);
    exportSpy.mockRestore();
    createObjectUrlSpy.mockRestore();
    revokeObjectUrlSpy.mockRestore();
    anchorClickSpy.mockRestore();
  });

  it('loads, filters and inspects memories through the live API', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    await openChatLanding();
    await user.click(
      within(screen.getByRole('navigation', { name: 'Workspace' })).getByRole(
        'button',
        { name: 'Memory' },
      ),
    );

    expect(
      await screen.findByRole('heading', { name: 'Memory', level: 1 }),
    ).toBeInTheDocument();
    expect(await screen.findByText(fakeMemory.content)).toBeInTheDocument();
    await waitFor(() =>
      expect(api.listMemories).toHaveBeenCalledWith(
        expect.objectContaining({ status: 'active' }),
      ),
    );

    const card = screen
      .getByText(fakeMemory.content)
      .closest('article') as HTMLElement;
    await user.click(within(card).getByRole('button', { name: 'Inspect' }));
    await waitFor(() => expect(api.getMemory).toHaveBeenCalledWith('memory-1'));
    const detail = await screen.findByRole('complementary', {
      name: 'Selected memory details',
    });
    expect(await within(detail).findByText('created')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Search memories'), 'concise');
    await user.click(screen.getByRole('button', { name: 'Search' }));
    await waitFor(() =>
      expect(api.listMemories).toHaveBeenLastCalledWith(
        expect.objectContaining({ query: 'concise', status: 'active' }),
      ),
    );
  });
});

describe('App voice interaction', () => {
  it('waits for an explicit click before capturing and completes a demo voice turn', async () => {
    const user = userEvent.setup();
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });
    const voiceSpy = vi.spyOn(api, 'streamVoiceTurn');

    render(<App api={api} />);
    await openChatLanding();

    const startButton = screen.getByRole('button', { name: 'Start voice input' });
    expect(voiceSpy).not.toHaveBeenCalled();

    await user.click(startButton);
    expect(
      await screen.findByRole('button', { name: 'Send voice recording' }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('Message ATHENA')).toBeDisabled();

    await user.click(screen.getByRole('button', { name: 'Send voice recording' }));

    expect(
      await screen.findByRole('article', { name: 'Your message' }),
    ).toHaveTextContent(/Synthetic voice note/);
    const assistant = await screen.findByRole('article', {
      name: 'ATHENA message',
    });
    await waitFor(() =>
      expect(assistant).toHaveTextContent(/synthetic demo response/i),
    );
    expect(voiceSpy).toHaveBeenCalledTimes(1);
    expect(voiceSpy.mock.calls[0][0].audio).toBeInstanceOf(Blob);

    await waitFor(() =>
      expect(screen.getByLabelText('Message ATHENA')).toBeEnabled(),
    );
  });

  it('cancels a recording without sending audio', async () => {
    const user = userEvent.setup();
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });
    const voiceSpy = vi.spyOn(api, 'streamVoiceTurn');

    render(<App api={api} />);
    await openChatLanding();
    await user.click(
      await screen.findByRole('button', { name: 'Start voice input' }),
    );
    expect(
      await screen.findByRole('button', { name: 'Send voice recording' }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Cancel voice' }));

    expect(
      await screen.findByRole('button', { name: 'Start voice input' }),
    ).toBeInTheDocument();
    expect(voiceSpy).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Message ATHENA')).toBeEnabled();
  });

  it('barge-in interrupts speaking playback and starts a new recording', async () => {
    const user = userEvent.setup();
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 20,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });
    const voiceSpy = vi.spyOn(api, 'streamVoiceTurn');
    const cancelSpy = vi.spyOn(api, 'cancelVoiceSession');

    render(<App api={api} />);
    await openChatLanding();
    await user.click(
      await screen.findByRole('button', { name: 'Start voice input' }),
    );
    await user.click(
      await screen.findByRole('button', { name: 'Send voice recording' }),
    );

    expect(
      await screen.findByText('Speaking… press the microphone to interrupt'),
    ).toBeInTheDocument();
    const interrupt = await screen.findByRole('button', {
      name: 'Interrupt and speak again',
    });
    expect(interrupt).toBeEnabled();
    await user.click(interrupt);

    expect(
      await screen.findByRole('button', { name: 'Send voice recording' }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(cancelSpy).toHaveBeenCalledWith('demo-voice-session-1'),
    );
    expect(voiceSpy).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Cancel voice' }));
    await screen.findByRole('button', { name: 'Start voice input' });
    expect(voiceSpy).toHaveBeenCalledTimes(1);
  });

  it('keeps text chat usable when speech-to-text is not configured', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getReadiness.mockResolvedValue(
      makeReadiness({
        voiceSttConfigured: false,
        voiceSttReason: 'missing_provider_credentials',
      }),
    );
    api.streamMessage.mockImplementation(async (conversationId, _content, options) => {
      options.onEvent({
        type: 'start',
        conversation_id: conversationId,
        user_message_id: 'live-user-1',
        assistant_message_id: 'live-assistant-1',
      });
      options.onEvent({ type: 'delta', text: 'Text chat still works.' });
      options.onEvent({
        type: 'done',
        conversation_id: conversationId,
        user_message_id: 'live-user-1',
        assistant_message: {
          ...fakeAssistantMessage,
          id: 'live-assistant-1',
          conversation_id: conversationId,
          content: 'Text chat still works.',
        },
      });
    });

    render(<App api={api} />);
    await openChatLanding();

    const voiceButton = screen.getByRole('button', {
      name: 'Voice input unavailable',
    });
    expect(voiceButton).toBeDisabled();
    expect(
      screen.getByText(/Speech-to-text is not configured on the backend/),
    ).toBeInTheDocument();

    const composer = screen.getByLabelText('Message ATHENA');
    expect(composer).toBeEnabled();
    await user.type(composer, 'Hello without voice');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    const assistant = await screen.findByRole('article', {
      name: 'ATHENA message',
    });
    expect(assistant).toHaveTextContent('Text chat still works.');
    expect(api.streamMessage).toHaveBeenCalledTimes(1);
  });

  it('records live audio only after pressing start and surfaces a TTS fallback notice', async () => {
    const user = userEvent.setup();
    const stopTrack = vi.fn();
    const getUserMedia = vi.fn(async () => ({
      getTracks: () => [{ stop: stopTrack }],
    }));
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia },
    });
    class FakeMediaRecorder {
      static isTypeSupported = () => true;
      state = 'inactive';
      mimeType = 'audio/webm';
      ondataavailable: ((event: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      onerror: (() => void) | null = null;

      constructor(
        _stream: unknown,
        options?: { mimeType?: string },
      ) {
        if (options?.mimeType) {
          this.mimeType = options.mimeType;
        }
      }

      start(): void {
        this.state = 'recording';
      }

      stop(): void {
        this.state = 'inactive';
        this.ondataavailable?.({
          data: new Blob(['live-synthetic-audio'], { type: this.mimeType }),
        });
        this.onstop?.();
      }
    }
    vi.stubGlobal('MediaRecorder', FakeMediaRecorder);

    const api = new FakeAthenaApi('live');
    const transcriptText = 'Live synthetic transcript.';
    const finalAssistant = {
      ...fakeAssistantMessage,
      id: 'voice-assistant-1',
      conversation_id: fakeConversation.id,
      content: 'Live synthetic reply.',
    };
    const userMessage = {
      id: 'voice-user-1',
      conversation_id: fakeConversation.id,
      role: 'user' as const,
      content: transcriptText,
      status: 'complete' as const,
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    };
    api.streamVoiceTurn.mockImplementation(async (options) => {
      options.onEvent({
        type: 'session',
        session_id: 'voice-1',
        conversation_id: null,
        tts: {
          provider: 'groq',
          mode: 'server',
          model: 'canopylabs/orpheus-v1-english',
          voice: 'autumn',
        },
        max_session_seconds: 90,
        max_recording_seconds: 60,
      });
      options.onEvent({ type: 'state', state: 'transcribing' });
      options.onEvent({
        type: 'transcript',
        text: transcriptText,
        conversation_id: fakeConversation.id,
      });
      options.onEvent({ type: 'state', state: 'thinking' });
      options.onEvent({
        type: 'turn',
        conversation_id: fakeConversation.id,
        user_message: userMessage,
        assistant_message: {
          ...finalAssistant,
          content: '',
          status: 'streaming',
        },
      });
      options.onEvent({
        type: 'assistant',
        conversation_id: fakeConversation.id,
        assistant_message_id: finalAssistant.id,
        delta: 'Live synthetic reply.',
      });
      options.onEvent({
        type: 'done',
        session_id: 'voice-1',
        conversation_id: fakeConversation.id,
        user_message_id: userMessage.id,
        assistant_message: finalAssistant,
        timings: {
          stt_ms: 80,
          llm_ms: 240,
          tts_first_chunk_ms: null,
          total_ms: 360,
        },
        speech_error: {
          code: 'tts_failed',
          message: 'Speech output was unavailable.',
        },
      });
    });

    render(<App api={api} />);
    await openChatLanding();
    expect(getUserMedia).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: 'Start voice input' }));
    expect(
      await screen.findByRole('button', { name: 'Send voice recording' }),
    ).toBeInTheDocument();
    expect(getUserMedia).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: 'Send voice recording' }));

    const assistant = await screen.findByRole('article', {
      name: 'ATHENA message',
    });
    expect(assistant).toHaveTextContent('Live synthetic reply.');
    expect(api.streamVoiceTurn).toHaveBeenCalledTimes(1);
    expect(api.streamVoiceTurn.mock.calls[0][0].audio).toBeInstanceOf(Blob);
    expect(api.streamVoiceTurn.mock.calls[0][0].conversationId).toBeNull();
    expect(stopTrack).toHaveBeenCalledTimes(1);
    expect(
      await screen.findByText(
        /Spoken audio was unavailable; the assistant reply is shown/,
      ),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByLabelText('Message ATHENA')).toBeEnabled(),
    );
  });
});
