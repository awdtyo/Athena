import type { Message } from '../api/types';
import { formatMessageTimestamp, fullTimestamp } from '../lib/time';
import { BrandMark } from './Icons';

function MessageItem({ message }: { message: Message }) {
  const isUser = message.role === 'user';
  const isStreaming = message.status === 'streaming';
  const isCancelled = message.status === 'cancelled';
  const isError = message.status === 'error';
  const time = formatMessageTimestamp(message.created_at);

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
          {message.content ? (
            <p className="message-text">
              {message.content}
              {isStreaming && <span className="stream-cursor" aria-hidden="true" />}
            </p>
          ) : (
            <p className="message-text message-placeholder">
              {isStreaming
                ? 'Thinking…'
                : isError
                  ? 'No response was saved.'
                  : isCancelled
                    ? 'Generation stopped before a reply was written.'
                    : 'No text was returned.'}
            </p>
          )}
        </div>

        {isError && message.notice && (
          <p className="message-notice" role="alert">
            {message.notice}
          </p>
        )}
      </div>
    </article>
  );
}

export function MessageList({ messages }: { messages: Message[] }) {
  return (
    <div className="message-list" role="log" aria-label="Conversation messages" aria-live="off">
      {messages.map((message) => (
        <MessageItem key={message.id} message={message} />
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
