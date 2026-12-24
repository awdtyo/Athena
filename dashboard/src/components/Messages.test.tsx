import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { MessageList } from './Messages';
import { fakeAssistantMessage } from '../test/fakes';
import type { ChatToolCall, Message } from '../api/types';

function messageWithToolCall(call: ChatToolCall): Message {
  return {
    ...fakeAssistantMessage,
    id: 'assistant-tools',
    tool_calls: [call],
  };
}

describe('Messages activity chips', () => {
  it('shows a readable Google label and never message bodies or arguments', () => {
    const call: ChatToolCall = {
      id: 'call-1',
      conversation_id: 'conv-1',
      user_message_id: 'user-1',
      assistant_message_id: 'assistant-tools',
      tool_call_id: 'call-1',
      round_index: 0,
      tool_name: 'google_gmail_read_message',
      tier: 'free',
      label: 'Reading Gmail',
      arguments: {
        message_id: 'message-1',
        body: 'SECRET-BODY-MARKER',
      },
      status: 'completed',
      result: { message: { body_text: 'SECRET-BODY-MARKER' } },
      summary: 'Tool completed.',
      created_at: '2026-12-22T06:00:00.000Z',
      updated_at: '2026-12-22T06:00:00.000Z',
    };

    render(<MessageList messages={[messageWithToolCall(call)]} />);

    expect(screen.getByText('Reading Gmail')).toBeInTheDocument();
    expect(screen.queryByText('SECRET-BODY-MARKER')).not.toBeInTheDocument();
    expect(screen.queryByText('google_gmail_read_message')).not.toBeInTheDocument();
  });
});

describe('Message streaming state', () => {
  it('shows a calm thinking indicator while the first token is pending', () => {
    const { container } = render(
      <MessageList
        messages={[
          {
            ...fakeAssistantMessage,
            id: 'assistant-thinking',
            content: '',
            status: 'streaming',
          },
        ]}
      />,
    );
    expect(screen.getByText('Thinking…')).toBeInTheDocument();
    expect(container.querySelector('.thinking-mark .orb-indicator')).not.toBeNull();
    expect(container.querySelector('.message')).toHaveAttribute('aria-busy', 'true');
  });

  it('shows an orb alongside Generating while streaming and hides it from screen readers', () => {
    const { container } = render(
      <MessageList
        messages={[
          {
            ...fakeAssistantMessage,
            id: 'assistant-streaming',
            content: 'Partial answer',
            status: 'streaming',
          },
        ]}
      />,
    );
    expect(screen.getByText('Generating')).toBeInTheDocument();
    const orb = container.querySelector('.message-status--streaming .orb-indicator');
    expect(orb).not.toBeNull();
    expect(orb).toHaveAttribute('aria-hidden', 'true');
  });
});
