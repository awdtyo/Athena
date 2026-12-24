import { useEffect, useMemo, useRef, useState } from 'react';
import type {
  IntelligenceResponse,
  Message,
  MessageContext,
  ToolApproval,
} from '../api/types';
import type { ChatErrorState, LoadStatus } from '../hooks/useAthenaApp';
import { ApprovalCards } from './ApprovalCards';
import { ChatErrorBanner, InlineError } from './Feedback';
import { ArrowDownIcon, BrandMark } from './Icons';
import { Composer } from './Composer';
import type { PendingImageAttachment } from '../lib/imageAttach';
import { buildNextSteps } from '../lib/nextSteps';
import { parseClarifyingQuestion } from '../lib/questions';
import type { SmartInputTarget } from '../lib/smartInput';
import { MessageList, MessageSkeleton } from './Messages';
import { NextSteps } from './NextSteps';
import {
  VoiceMicButton,
  VoiceStatus,
  type VoiceControlsProps,
} from './VoiceControls';

interface ChatRouting {
  intelligence: IntelligenceResponse | null;
  temporaryModelKey: string | null;
  onSelectTemporaryModel: (modelKey: string | null) => void;
  isBusy: boolean;
}

interface ChatViewProps {
  messages: Message[];
  messagesStatus: LoadStatus;
  messagesError: string | null;
  isStreaming: boolean;
  isStarting: boolean;
  canChat: boolean;
  unavailableReason: string | null;
  chatError: ChatErrorState | null;
  routing: ChatRouting;
  voice: VoiceControlsProps;
  toolsEnabled: boolean;
  onToggleTools: () => void;
  toolApprovals: ToolApproval[];
  approvalBusyId: string | null;
  approvalActionError: string | null;
  onApproveApproval: (approvalId: string) => void;
  onRejectApproval: (approvalId: string) => void;
  onExecuteApproval: (approvalId: string) => void;
  onExpireApproval: (approvalId: string) => void;
  draft?: string;
  onDraftChange?: (value: string) => void;
  initialScrollTop?: number;
  onScrollOffset?: (offset: number) => void;
  onSend: (content: string) => void;
  onStop: () => void;
  onRetryMessages: () => void;
  onRetryChat: () => void;
  onReloadChat: () => void;
  onDismissChatError: () => void;
  onNavigate?: (target: SmartInputTarget) => void;
  pendingImages?: PendingImageAttachment[];
  onAddImages?: (files: File[]) => void;
  onRemoveImage?: (id: string) => void;
  imageError?: string | null;
  imageHint?: string | null;
  imageBusy?: boolean;
  onLoadMessageContext?: (
    messageId: string,
  ) => Promise<MessageContext | null>;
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
  toolsEnabled,
  onToggleTools,
  toolApprovals,
  approvalBusyId,
  approvalActionError,
  onApproveApproval,
  onRejectApproval,
  onExecuteApproval,
  onExpireApproval,
  draft: controlledDraft,
  onDraftChange: setControlledDraft,
  initialScrollTop = 0,
  onScrollOffset,
  onSend,
  onStop,
  onRetryMessages,
  onRetryChat,
  onReloadChat,
  onDismissChatError,
  onNavigate,
  pendingImages,
  onAddImages,
  onRemoveImage,
  imageError,
  imageHint,
  imageBusy,
  onLoadMessageContext,
}: ChatViewProps) {
  const [localDraft, setLocalDraft] = useState('');
  const [focusNonce, setFocusNonce] = useState(0);
  const draft = controlledDraft ?? localDraft;
  const onDraftChange = setControlledDraft ?? setLocalDraft;
  const voiceActive = voice.state !== 'idle' && voice.state !== 'error';
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottomRef = useRef(true);
  const [atBottom, setAtBottom] = useState(true);

  const restoredRef = useRef(false);

  useEffect(() => {
    const element = scrollRef.current;
    if (!element || messagesStatus !== 'ready' || restoredRef.current) {
      return;
    }
    restoredRef.current = true;
    if (initialScrollTop > 0) {
      stickToBottomRef.current = false;
      element.scrollTop = initialScrollTop;
      return;
    }
    if (stickToBottomRef.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages, messagesStatus, initialScrollTop]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element && stickToBottomRef.current && messagesStatus === 'ready') {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages, messagesStatus]);

  const handleScroll = () => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    const nearBottom =
      element.scrollHeight - element.scrollTop - element.clientHeight < 120;
    stickToBottomRef.current = nearBottom;
    setAtBottom(nearBottom);
    onScrollOffset?.(element.scrollTop);
  };

  const jumpToLatest = () => {
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    stickToBottomRef.current = true;
    setAtBottom(true);
    const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    element.scrollTo({
      top: element.scrollHeight,
      behavior: reduceMotion ? 'auto' : 'smooth',
    });
  };

  const handleSend = (content: string) => {
    onDraftChange('');
    onSend(content);
  };

  const fillComposer = (text: string) => {
    onDraftChange(text);
    setFocusNonce((nonce) => nonce + 1);
  };

  const nextSteps = useMemo(() => {
    if (
      isStreaming ||
      isStarting ||
      messagesStatus !== 'ready' ||
      messages.length === 0
    ) {
      return [];
    }
    const lastAssistant = [...messages]
      .reverse()
      .find((message) => message.role === 'assistant');
    if (lastAssistant && parseClarifyingQuestion(lastAssistant.content ?? '').question) {
      return [];
    }
    return buildNextSteps(messages);
  }, [messages, messagesStatus, isStreaming, isStarting]);

  return (
    <section className="chat-view" aria-labelledby="main-title">
      <div className="chat-scroll-region">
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
            <MessageList
              messages={messages}
              onQuestionOption={fillComposer}
              onLoadContext={onLoadMessageContext}
            />
          )}
        </div>
      </div>
      {!atBottom && messages.length > 0 && (
        <button
          type="button"
          className="jump-latest"
          onClick={jumpToLatest}
          aria-label="Jump to latest message"
        >
          <ArrowDownIcon size={14} />
          <span>Latest</span>
        </button>
      )}
      </div>

      <div className="composer-dock">
        <div className="composer-dock-inner">
          <NextSteps
            steps={nextSteps}
            onSelect={fillComposer}
            disabled={!canChat || voiceActive}
          />
          {chatError && (
            <ChatErrorBanner
              error={chatError}
              onRetrySend={onRetryChat}
              onReload={onReloadChat}
              onDismiss={onDismissChatError}
            />
          )}
          <VoiceStatus {...voice} />
          <ApprovalCards
            approvals={toolApprovals}
            busyId={approvalBusyId}
            actionError={approvalActionError}
            onApprove={onApproveApproval}
            onReject={onRejectApproval}
            onExecute={onExecuteApproval}
            onExpire={onExpireApproval}
          />
          <Composer
            variant="thread"
            value={draft}
            onChange={onDraftChange}
            onSubmit={handleSend}
            onStop={onStop}
            isStreaming={isStreaming}
            isStarting={isStarting}
            disabled={!canChat}
            unavailableReason={unavailableReason}
            voiceSlot={<VoiceMicButton {...voice} />}
            voiceActive={voiceActive}
            toolsEnabled={toolsEnabled}
            onToggleTools={onToggleTools}
            models={routing.intelligence?.registry.models ?? []}
            selectedModelKey={routing.temporaryModelKey}
            onSelectModel={routing.onSelectTemporaryModel}
            modelDisabled={!canChat || !routing.intelligence || routing.isBusy}
            focusSignal={focusNonce > 0 ? focusNonce : undefined}
            onNavigate={onNavigate}
            pendingImages={pendingImages}
            onAddImages={onAddImages}
            onRemoveImage={onRemoveImage}
            imageError={imageError}
            imageHint={imageHint}
            imageBusy={imageBusy}
          />
        </div>
      </div>
    </section>
  );
}
