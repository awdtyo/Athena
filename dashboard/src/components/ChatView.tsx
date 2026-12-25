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
import { AlertIcon, ArrowDownIcon, BrandMark } from './Icons';
import { Composer } from './Composer';
import type { PendingImageAttachment } from '../lib/imageAttach';
import type { MentionDocument, SmartInputTarget } from '../lib/smartInput';
import { MessageList, MessageSkeleton } from './Messages';
import {
  VoiceMicButton,
  VoiceStatus,
  type VoiceControlsProps,
} from './VoiceControls';

interface ChatRouting {
  intelligence: IntelligenceResponse | null;
  selectedModelKey: string | null;
  onSelectModel: (modelKey: string | null) => void;
  isBusy: boolean;
  isUpdatingModel?: boolean;
  overrideError?: string | null;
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
  focusMessageId?: string | null;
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
  documentMentions?: MentionDocument[];
  onUploadDocument?: (file: File) => void | Promise<unknown>;
  uploadBusy?: boolean;
  uploadError?: string | null;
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
  focusMessageId = null,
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
  documentMentions,
  onUploadDocument,
  uploadBusy,
  uploadError,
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

  useEffect(() => {
    if (!focusMessageId || messagesStatus !== 'ready') {
      return;
    }
    const element = scrollRef.current;
    if (!element) {
      return;
    }
    const target = Array.from(
      element.querySelectorAll<HTMLElement>('[data-message-id]'),
    ).find((node) => node.dataset.messageId === focusMessageId);
    if (!target) {
      return;
    }
    stickToBottomRef.current = false;
    setAtBottom(false);
    if (typeof target.scrollIntoView === 'function') {
      target.scrollIntoView({ block: 'center', behavior: 'auto' });
    } else {
      element.scrollTop = Math.max(0, target.offsetTop - element.offsetTop - 60);
    }
  }, [focusMessageId, messages, messagesStatus]);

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

  const providerLabels = useMemo(
    () =>
      Object.fromEntries(
        (routing.intelligence?.registry.providers ?? []).map((provider) => [
          provider.id,
          provider.label,
        ]),
      ),
    [routing.intelligence],
  );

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
              highlightMessageId={focusMessageId}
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
          {routing.overrideError && (
            <div className="chat-error" role="alert">
              <AlertIcon size={18} />
              <div className="chat-error-copy">
                <strong>Could not update conversation model</strong>
                <p>{routing.overrideError}</p>
              </div>
            </div>
          )}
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
            providerLabels={providerLabels}
            selectedModelKey={routing.selectedModelKey}
            onSelectModel={routing.onSelectModel}
            modelDisabled={
              !canChat ||
              !routing.intelligence ||
              routing.isBusy ||
              routing.isUpdatingModel === true
            }
            focusSignal={focusNonce > 0 ? focusNonce : undefined}
            onNavigate={onNavigate}
            pendingImages={pendingImages}
            onAddImages={onAddImages}
            onRemoveImage={onRemoveImage}
            imageError={imageError}
            imageHint={imageHint}
            imageBusy={imageBusy}
            documentMentions={documentMentions}
            onUploadDocument={onUploadDocument}
            uploadBusy={uploadBusy}
            uploadError={uploadError}
          />
        </div>
      </div>
    </section>
  );
}
