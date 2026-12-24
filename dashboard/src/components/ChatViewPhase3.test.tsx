import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ChatView } from './ChatView';
import { fakeAssistantMessage } from '../test/fakes';
import type { Message } from '../api/types';

const fakeUserMessage: Message = {
  ...fakeAssistantMessage,
  id: 'user-1',
  role: 'user',
  content: 'Question',
};

const voice = {
  state: 'idle' as const,
  level: 0,
  transcript: null,
  notice: null,
  error: null,
  ttsMode: null,
  timings: null,
  canUseVoice: true,
  unavailableReason: null,
  onPress: () => {},
  onCancel: () => {},
  onDismissError: () => {},
};

function props(messages: Message[], overrides: Record<string, unknown> = {}) {
  return {
    messages,
    messagesStatus: 'ready' as const,
    messagesError: null,
    isStreaming: false,
    isStarting: false,
    canChat: true,
    unavailableReason: null,
    chatError: null,
    routing: {
      intelligence: null,
      temporaryModelKey: null,
      onSelectTemporaryModel: () => {},
      isBusy: false,
    },
    voice,
    toolsEnabled: true,
    onToggleTools: () => {},
    toolApprovals: [],
    approvalBusyId: null,
    approvalActionError: null,
    onApproveApproval: () => {},
    onRejectApproval: () => {},
    onExecuteApproval: () => {},
    onExpireApproval: () => {},
    onSend: () => {},
    onStop: () => {},
    onRetryMessages: () => {},
    onRetryChat: () => {},
    onReloadChat: () => {},
    onDismissChatError: () => {},
    ...overrides,
  };
}

describe('ChatView Phase 3 interactions', () => {
  it('clarifying question buttons prefill the composer and never send', () => {
    const onSend = vi.fn();
    const onDraftChange = vi.fn();
    const content =
      'Which day works?\n```athena-questions\n{"question":"Which day?","options":["Today","Tomorrow"]}\n```';
    render(
      <ChatView
        {...props([fakeUserMessage, { ...fakeAssistantMessage, content }], {
          onSend,
          onDraftChange,
          draft: '',
        })}
      />,
    );
    expect(screen.queryByText(/athena-questions/)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Tomorrow' }));
    expect(onDraftChange).toHaveBeenLastCalledWith('Tomorrow');
    expect(onSend).not.toHaveBeenCalled();
  });

  it('invalid question blocks remain plain message content', () => {
    const content =
      'Plain\n```athena-questions\n{"question":"Bad","options":["only-one"]}\n```';
    render(
      <ChatView
        {...props([fakeUserMessage, { ...fakeAssistantMessage, content }])}
      />,
    );
    expect(screen.getByText(/athena-questions/)).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Clarifying question' })).toBeNull();
  });

  it('next-step chips prefill the composer without sending', () => {
    const onSend = vi.fn();
    const onDraftChange = vi.fn();
    render(
      <ChatView
        {...props(
          [
            fakeUserMessage,
            {
              ...fakeAssistantMessage,
              content: 'Here is code:\n```js\nconst value = 1;\n```',
              status: 'complete',
            },
          ],
          { onSend, onDraftChange, draft: '' },
        )}
      />,
    );
    const chip = screen.getByRole('button', { name: 'Explain the code' });
    fireEvent.click(chip);
    expect(onDraftChange).toHaveBeenLastCalledWith(
      'Explain the code in your reply, step by step.',
    );
    expect(onSend).not.toHaveBeenCalled();
  });

  it('shows non-error fallback notices and route reasons', () => {
    render(
      <ChatView
        {...props([
          fakeUserMessage,
          {
            ...fakeAssistantMessage,
            fallback_used: true,
            route_reason: 'Short conversational message; using the lightweight route.',
            notice: 'Provider A was unavailable (rate_limited); switched to Provider B.',
          },
        ])}
      />,
    );
    expect(screen.getByText(/switched to Provider B/)).toBeInTheDocument();
    expect(
      screen.getByText('Short conversational message; using the lightweight route.'),
    ).toBeInTheDocument();
  });
});
