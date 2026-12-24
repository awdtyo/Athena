import type { Message } from '../api/types';
import { formatRouteMode, formatTaskCategory } from '../lib/routing';
import { formatMessageTimestamp, fullTimestamp } from '../lib/time';
import { BrandMark } from './Icons';
import { Markdown } from './Markdown';

function providerModelLabel(message: Message): string | null {
  if (message.provider_id && message.model_id) {
    return `${message.provider_id} / ${message.model_id}`;
  }
  return message.model_key ?? message.provider_id ?? message.model_id ?? null;
}

function safeSourceUrl(url: string): boolean {
  return /^https?:\/\//i.test(url);
}

function googleActivityLabel(toolName: string): string {
  if (toolName.startsWith("google_gmail_search")) return "Searching Gmail";
  if (toolName.startsWith("google_gmail_read")) return "Reading Gmail";
  if (toolName.startsWith("google_calendar_find_conflicts")) {
    return "Checking Calendar conflicts";
  }
  if (toolName.startsWith("google_calendar_")) return "Checking Calendar";
  if (toolName.startsWith("google_classroom_")) return "Checking Classroom";
  if (toolName.startsWith("google_drive_search")) return "Searching Drive";
  if (toolName.startsWith("google_drive_read")) return "Reading Drive files";
  if (toolName.startsWith("google_drive_")) return "Checking Drive";
  if (toolName.startsWith("google_tasks_")) return "Checking Google Tasks";
  return "Using Google";
}

function toolStatusLabel(status: string): string {
  switch (status) {
    case 'pending_approval':
      return 'awaiting approval';
    case 'running':
      return 'running';
    case 'completed':
      return 'done';
    case 'rejected':
      return 'rejected';
    case 'executed':
      return 'executed';
    default:
      return status;
  }
}

function MessageItem({ message }: { message: Message }) {
  const isUser = message.role === 'user';
  const isStreaming = message.status === 'streaming';
  const isCancelled = message.status === 'cancelled';
  const isError = message.status === 'error';
  const time = formatMessageTimestamp(message.created_at);
  const modelLabel = isUser ? null : providerModelLabel(message);
  const hasAttribution = Boolean(
    modelLabel || message.route_mode || message.task_category || message.fallback_used,
  );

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
            title={message.model_key ? `Model key: ${message.model_key}` : undefined}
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
          </footer>
        )}

        {message.tool_calls && message.tool_calls.length > 0 && (
          <ul className="tool-activity" aria-label="Tool activity">
            {message.tool_calls.map((call) => (
              <li
                key={call.id}
                className={`tool-activity-chip tool-activity-chip--${call.status}`}
                title={call.tool_name}
              >
                <span className="tool-activity-name">
                  {call.tool_name.startsWith("google_")
                    ? call.label ?? googleActivityLabel(call.tool_name)
                    : call.tool_name}
                </span>
                <span className="tool-activity-status">{toolStatusLabel(call.status)}</span>
                {call.summary && (
                  <span className="tool-activity-summary">{call.summary}</span>
                )}
                {call.error_code && (
                  <span className="tool-activity-error">{call.error_code}</span>
                )}
              </li>
            ))}
          </ul>
        )}

        {message.sources && message.sources.length > 0 && (
          <div className="message-sources" aria-label="Sources">
            <span className="message-sources-label">Sources</span>
            <ul>
              {message.sources.map((source) => (
                <li key={source.id}>
                  {safeSourceUrl(source.url) ? (
                    <a
                      href={source.url}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {source.title || source.url}
                    </a>
                  ) : (
                    <span>{source.title || source.url}</span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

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
