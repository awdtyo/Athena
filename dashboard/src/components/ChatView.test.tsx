import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ChatView } from './ChatView';
import { fakeAssistantMessage } from '../test/fakes';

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

const baseProps = {
  messages: [fakeAssistantMessage, { ...fakeAssistantMessage, id: 'assistant-2', content: 'Second reply' }],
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
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe('ChatView scrolling', () => {
  it('offers a jump-to-latest control when reading older messages and scrolls back down', () => {
    const { container } = render(<ChatView {...baseProps} />);
    const scroll = container.querySelector('.messages-scroll') as HTMLElement;
    expect(screen.queryByRole('button', { name: 'Jump to latest message' })).toBeNull();

    Object.defineProperty(scroll, 'scrollHeight', { configurable: true, value: 1200 });
    Object.defineProperty(scroll, 'clientHeight', { configurable: true, value: 400 });
    scroll.scrollTop = 100;
    fireEvent.scroll(scroll);

    const jump = screen.getByRole('button', { name: 'Jump to latest message' });
    expect(jump).toBeInTheDocument();

    const scrollTo = vi.fn();
    Object.defineProperty(scroll, 'scrollTo', { configurable: true, value: scrollTo });
    fireEvent.click(jump);
    expect(scrollTo).toHaveBeenCalledWith(expect.objectContaining({ top: 1200 }));
    expect(screen.queryByRole('button', { name: 'Jump to latest message' })).toBeNull();
  });

  it('hides the jump control when already near the bottom', () => {
    const { container } = render(<ChatView {...baseProps} />);
    const scroll = container.querySelector('.messages-scroll') as HTMLElement;
    Object.defineProperty(scroll, 'scrollHeight', { configurable: true, value: 1200 });
    Object.defineProperty(scroll, 'clientHeight', { configurable: true, value: 400 });
    scroll.scrollTop = 780;
    fireEvent.scroll(scroll);
    expect(screen.queryByRole('button', { name: 'Jump to latest message' })).toBeNull();
  });
});
