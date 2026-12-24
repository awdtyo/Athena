import type { Message } from '../api/types';
import { formatRouteMode, formatTaskCategory } from '../lib/routing';
import { formatMessageTimestamp, fullTimestamp } from '../lib/time';
import { parseClarifyingQuestion } from '../lib/questions';
import { ActivityChipList } from './ActivityChip';
import { ClarifyingQuestion } from './ClarifyingQuestion';
import { BrandMark } from './Icons';
import { Markdown } from './Markdown';
import { SourceList } from './SourceList';

function providerModelLabel(message: Message): string | null {
  if (message.provider_id && message.model_id) {
    return `${message.provider_id} / ${message.model_id}`;
  }
  return message.model_key ?? message.provider_id ?? message.model_id ?? null;
}

function MessageItem({
  message,
  onQuestionOption,
}: {
  message: Message;
  onQuestionOption?: (option: string) => void;
}) {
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

  return (
    <article
      className={`message message--${isUser ? 'user' : 'assistant'} message--${message.status}`}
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
              <span className="typing-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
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
                <BrandMark size={20} />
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
      </div>
    </article>
  );
}

export function MessageList({
  messages,
  onQuestionOption,
}: {
  messages: Message[];
  onQuestionOption?: (option: string) => void;
}) {
  return (
    <div className="message-list" role="log" aria-label="Conversation messages" aria-live="off">
      {messages.map((message) => (
        <MessageItem
          key={message.id}
          message={message}
          onQuestionOption={onQuestionOption}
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
