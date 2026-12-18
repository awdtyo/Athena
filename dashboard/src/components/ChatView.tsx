import { useEffect, useRef, useState } from 'react';
import type { Message } from '../api/types';
import type { ChatErrorState, LoadStatus } from '../hooks/useAthenaApp';
import { ChatErrorBanner, InlineError } from './Feedback';
import { BrandMark } from './Icons';
import { Composer } from './Composer';
import { MessageList, MessageSkeleton } from './Messages';
import { RoutingControls } from './RoutingControls';
import {
  VoiceMicButton,
  VoiceStatus,
  type VoiceControlsProps,
} from './VoiceControls';
import type { RoutingControlsProps } from './RoutingControls';

interface ChatViewProps {
  messages: Message[];
  messagesStatus: LoadStatus;
  messagesError: string | null;
  isStreaming: boolean;
  isStarting: boolean;
  canChat: boolean;
  unavailableReason: string | null;
  chatError: ChatErrorState | null;
  routing: RoutingControlsProps;
  voice: VoiceControlsProps;
  onSend: (content: string) => void;
  onStop: () => void;
  onRetryMessages: () => void;
  onRetryChat: () => void;
  onReloadChat: () => void;
  onDismissChatError: () => void;
}

export function ChatView({
  messages,
  messagesStatus,
  messagesError,
  isStreaming,
  isStarting,
  canChat,
  unavailableReason,
  chatError,
  routing,
  voice,
  onSend,
  onStop,
  onRetryMessages,
  onRetryChat,
  onReloadChat,
  onDismissChatError,
}: ChatViewProps) {
  const [draft, setDraft] = useState('');
  const voiceActive = voice.state !== 'idle' && voice.state !== 'error';
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottomRef = useRef(true);

  useEffect(() => {
    const element = scrollRef.current;
    if (element && stickToBottomRef.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages, messagesStatus]);

  const handleScroll = () => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    stickToBottomRef.current =
      element.scrollHeight - element.scrollTop - element.clientHeight < 120;
  };

  const handleSend = (content: string) => {
    setDraft('');
    onSend(content);
  };

  return (
    <section className="chat-view" aria-labelledby="main-title">
      <div className="messages-scroll" ref={scrollRef} onScroll={handleScroll}>
        <div className="messages-inner">
          {messagesStatus === 'loading' && <MessageSkeleton />}

          {messagesStatus === 'error' && (
            <div className="thread-state">
              <InlineError
                title="Could not load this conversation"
                message={messagesError ?? 'Try again in a moment.'}
                onRetry={onRetryMessages}
              />
            </div>
          )}

          {messagesStatus === 'ready' && messages.length === 0 && (
            <div className="empty-thread">
              <span className="empty-thread-mark" aria-hidden="true">
                <BrandMark size={34} />
              </span>
              <h2>This conversation is empty</h2>
              <p>Write a message below to begin.</p>
            </div>
          )}

          {messagesStatus === 'ready' && messages.length > 0 && (
            <MessageList messages={messages} />
          )}
        </div>
      </div>

      <div className="composer-dock">
        <div className="composer-dock-inner">
          {chatError && (
            <ChatErrorBanner
              error={chatError}
              onRetrySend={onRetryChat}
              onReload={onReloadChat}
              onDismiss={onDismissChatError}
            />
          )}
          <VoiceStatus {...voice} />
          <RoutingControls variant="thread" {...routing} />
          <Composer
            variant="thread"
            value={draft}
            onChange={setDraft}
            onSubmit={handleSend}
            onStop={onStop}
            isStreaming={isStreaming}
            isStarting={isStarting}
            disabled={!canChat}
            unavailableReason={unavailableReason}
            voiceSlot={<VoiceMicButton {...voice} />}
            voiceActive={voiceActive}
          />
        </div>
      </div>
    </section>
  );
}
