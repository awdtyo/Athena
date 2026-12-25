import { useState } from 'react';
import type { Message, MessageContext } from '../api/types';
import { formatRouteMode, formatTaskCategory } from '../lib/routing';
import { formatMessageTimestamp, fullTimestamp } from '../lib/time';
import { parseClarifyingQuestion } from '../lib/questions';
import { ActivityChipList } from './ActivityChip';
import { ClarifyingQuestion } from './ClarifyingQuestion';
import { BrandMark } from './Icons';
import { Markdown } from './Markdown';
import { OrbIndicator } from './OrbIndicator';
import { SourceList } from './SourceList';
import { WhyAnswerPanel } from './WhyAnswerPanel';

function providerModelLabel(message: Message): string | null {
  if (message.provider_id && message.model_id) {
    return `${message.provider_id} / ${message.model_id}`;
  }
  return message.model_key ?? message.provider_id ?? message.model_id ?? null;
}

function MessageItem({
  message,
  highlighted = false,
  onQuestionOption,
  onLoadContext,
}: {
  message: Message;
  highlighted?: boolean;
  onQuestionOption?: (option: string) => void;
  onLoadContext?: (messageId: string) => Promise<MessageContext | null>;
}) {
  const [contextOpen, setContextOpen] = useState(false);
  const [contextLoading, setContextLoading] = useState(false);
  const [contextError, setContextError] = useState<string | null>(null);
  const [context, setContext] = useState<MessageContext | null>(
    message.context ?? null,
  );
  const isUser = message.role === 'user';
  const isStreaming = message.status === 'streaming';
  const isCancelled = message.status === 'cancelled';
  const isError = message.status === 'error';
  const time = formatMessageTimestamp(message.created_at);
  const modelLabel = isUser ? null : providerModelLabel(message);
  const hasAttribution = Boolean(
    modelLabel ||
      message.route_mode ||
      message.task_category ||
      message.route_reason ||
      message.fallback_used,
  );
  const parsed = isUser
    ? { question: null, content: message.content }
    : parseClarifyingQuestion(message.content ?? '');
  const canShowContext =
    !isUser &&
    message.status !== 'streaming' &&
    typeof onLoadContext === 'function';

  const openContext = async () => {
    setContextOpen(true);
    setContextError(null);
    if (context || !onLoadContext) {
      return;
    }
    setContextLoading(true);
    try {
      const loaded = await onLoadContext(message.id);
      if (loaded) {
        setContext(loaded);
      } else {
        setContextError('Could not load the context for this reply.');
      }
    } catch {
      setContextError('Could not load the context for this reply.');
    } finally {
      setContextLoading(false);
    }
  };

  return (
    <article
      id={`message-${message.id}`}
      data-message-id={message.id}
      className={`message message--${isUser ? 'user' : 'assistant'} message--${message.status} ${
        highlighted ? 'message--highlight' : ''
      }`}
      aria-label={isUser ? 'Your message' : 'ATHENA message'}
      aria-busy={isStreaming || undefined}
    >
      {!isUser && (
        <span className="message-avatar" aria-hidden="true">
          <BrandMark size={19} />
        </span>
      )}
      <div className="message-shell">
        <header className="message-meta">
          <span className="message-author">{isUser ? 'You' : 'ATHENA'}</span>
          <time
            className="message-time"
            dateTime={message.created_at}
            title={fullTimestamp(message.created_at)}
          >
            {time}
          </time>
          {isStreaming && (
            <span className="message-status message-status--streaming">
              <OrbIndicator activity="generating" size={12} />
              Generating
            </span>
          )}
          {isCancelled && (
            <span className="message-status message-status--cancelled">Stopped</span>
          )}
          {isError && <span className="message-status message-status--error">Failed</span>}
        </header>

        <div className="message-content">
          {parsed.question ? (
            <>
              {parsed.content && (
                <div className="message-text markdown-body">
                  <Markdown content={parsed.content} />
                </div>
              )}
              <ClarifyingQuestion
                question={parsed.question}
                onSelectOption={onQuestionOption}
              />
            </>
          ) : message.content ? (
            <div className="message-text markdown-body">
              <Markdown content={message.content} />
              {isStreaming && <span className="stream-cursor" aria-hidden="true" />}
            </div>
          ) : isStreaming ? (
            <p className="message-text message-placeholder message-thinking">
              <span className="thinking-mark" aria-hidden="true">
                <OrbIndicator activity="thinking" size={20} />
              </span>
              <span className="thinking-label">Thinking…</span>
            </p>
          ) : (
            <p className="message-text message-placeholder">
              {isError
                ? 'No response was saved.'
                : isCancelled
                  ? 'Generation stopped before a reply was written.'
                  : 'No text was returned.'}
            </p>
          )}
        </div>

        {hasAttribution && (
          <footer
            className="message-attribution"
            aria-label="Response model routing"
            title={
              message.route_reason
                ? message.route_reason
                : message.model_key
                  ? `Model key: ${message.model_key}`
                  : undefined
            }
          >
            {modelLabel && <span className="message-model">{modelLabel}</span>}
            {message.route_mode && (
              <span className={`attribution-pill attribution-pill--${message.route_mode}`}>
                {formatRouteMode(message.route_mode)}
              </span>
            )}
            {message.task_category && (
              <span className="attribution-task">
                {formatTaskCategory(message.task_category)}
              </span>
            )}
            {message.fallback_used && (
              <span className="attribution-pill attribution-pill--fallback">
                Fallback used
              </span>
            )}
            {message.route_reason && (
              <span className="attribution-reason">{message.route_reason}</span>
            )}
          </footer>
        )}

        {message.tool_calls && message.tool_calls.length > 0 && (
          <ActivityChipList calls={message.tool_calls} />
        )}

        {message.sources && message.sources.length > 0 && (
          <SourceList sources={message.sources} />
        )}

        {(isError || message.fallback_used) && message.notice && (
          <p
            className={`message-notice ${isError ? '' : 'message-notice--info'}`}
            role={isError ? 'alert' : 'status'}
          >
            {message.notice}
          </p>
        )}

        {canShowContext && (
          <div className="message-context-action">
            <button
              type="button"
              className="button button--small button--quiet"
              onClick={() => void openContext()}
              aria-haspopup="dialog"
            >
              Why this answer
            </button>
          </div>
        )}
        {contextOpen && (
          <WhyAnswerPanel
            open={contextOpen}
            loading={contextLoading}
            error={contextError}
            context={context}
            onClose={() => setContextOpen(false)}
          />
        )}
      </div>
    </article>
  );
}

export function MessageList({
  messages,
  highlightMessageId,
  onQuestionOption,
  onLoadContext,
}: {
  messages: Message[];
  highlightMessageId?: string | null;
  onQuestionOption?: (option: string) => void;
  onLoadContext?: (messageId: string) => Promise<MessageContext | null>;
}) {
  return (
    <div className="message-list" role="log" aria-label="Conversation messages" aria-live="off">
      {messages.map((message) => (
        <MessageItem
          key={message.id}
          message={message}
          highlighted={highlightMessageId === message.id}
          onQuestionOption={onQuestionOption}
          onLoadContext={onLoadContext}
        />
      ))}
    </div>
  );
}

export function MessageSkeleton() {
  return (
    <div className="messages-skeleton" role="status" aria-label="Loading messages">
      {[0, 1].map((index) => (
        <div className="message-skeleton-row" key={index} aria-hidden="true">
          <span className="skeleton skeleton-avatar" />
          <div className="message-skeleton-copy">
            <span className="skeleton skeleton-line skeleton-line--short" />
            <span className="skeleton skeleton-line skeleton-line--wide" />
            <span className="skeleton skeleton-line skeleton-line--medium" />
          </div>
        </div>
      ))}
    </div>
  );
}
