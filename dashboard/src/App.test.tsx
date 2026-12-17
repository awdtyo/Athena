import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { MockAthenaApi } from './api/mockApi';
import { ApiError } from './api/errors';
import {
  EXPIRES_ISO,
  FakeAthenaApi,
  fakeAssistantMessage,
  fakeConversation,
  makeReadiness,
} from './test/fakes';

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
    expect(
      screen.getByRole('heading', { name: 'A quiet space to think.' }),
    ).toBeInTheDocument();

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

    expect(
      await screen.findByRole('heading', { name: 'A quiet space to think.' }),
    ).toBeInTheDocument();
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

    expect(
      await screen.findByRole('heading', { name: 'A quiet space to think.' }),
    ).toBeInTheDocument();
    expect(api.getSession).toHaveBeenCalledTimes(2);
  });

  it('disables chat and explains when the backend has no configured provider', async () => {
    const api = new FakeAthenaApi('live');
    api.getReadiness.mockResolvedValue(
      makeReadiness({ configured: false, reason: 'provider_not_configured' }),
    );

    render(<App api={api} />);

    expect(
      await screen.findByRole('heading', { name: 'A quiet space to think.' }),
    ).toBeInTheDocument();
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

    expect(
      await screen.findByRole('heading', { name: 'A quiet space to think.' }),
    ).toBeInTheDocument();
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

    await screen.findByRole('heading', { name: 'A quiet space to think.' });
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

    await screen.findByRole('heading', { name: 'A quiet space to think.' });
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
