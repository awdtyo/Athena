import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from './App';
import { FakeAthenaApi, fakeAssistantMessage } from './test/fakes';
import type { StreamMessageOptions } from './api/types';

async function openChatLanding() {
  const nav = await screen.findByRole('navigation', { name: 'Workspace' });
  fireEvent.click(within(nav).getByRole('button', { name: 'Chat' }));
  return screen.findByRole('heading', { name: 'A quiet space to think.' });
}


describe('App Google reconnect notice', () => {
  it('shows the reconnect notice and opens the Google page from the action', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.streamMessage.mockImplementation(
      async (
        _conversationId: string,
        _content: string,
        options: StreamMessageOptions,
      ) => {
        options.onEvent({
          type: 'start',
          conversation_id: 'conv-1',
          user_message_id: 'user-1',
          assistant_message_id: 'assistant-1',
        });
        options.onEvent({
          type: 'notice',
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          code: 'google_not_connected',
          message: 'Google is not connected.',
          reconnect_google: true,
        });
        options.onEvent({
          type: 'done',
          conversation_id: 'conv-1',
          user_message_id: 'user-1',
          assistant_message: {
            ...fakeAssistantMessage,
            id: 'assistant-1',
            content: 'Reconnect Google.',
          },
        });
      },
    );

    render(<App api={api} />);
    await openChatLanding();

    const composer = screen.getByLabelText('Message ATHENA');
    await user.type(composer, 'check my mail');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    expect(
      await screen.findByText('Reconnect Google'),
    ).toBeInTheDocument();
    expect(screen.getByText('Google is not connected.')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Open Google' }));
    expect(
      await screen.findByRole('heading', { name: 'Google integrations' }),
    ).toBeInTheDocument();
  });
});