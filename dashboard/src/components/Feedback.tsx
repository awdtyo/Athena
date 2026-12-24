import type { ReactNode } from 'react';
import type { ChatErrorState } from '../hooks/useAthenaApp';
import { Brand } from './Brand';
import { BOOT_COPY } from '../lib/copy';
import {
  AlertIcon,
  CloseIcon,
  LockIcon,
  RefreshIcon,
  SparkIcon,
} from './Icons';

export function BootScreen({
  error,
  onRetry,
}: {
  error: string | null;
  onRetry: () => void;
}) {
  return (
    <main className="boot-screen" id="main-content">
      <div className="boot-card">
        <Brand size="large" />
        {error ? (
          <div className="boot-error" role="alert">
            <span className="boot-icon boot-icon--danger">
              <AlertIcon size={22} />
            </span>
            <h1>{BOOT_COPY.title}</h1>
            <p>{error}</p>
            <button type="button" className="button button--primary" onClick={onRetry}>
              <RefreshIcon size={16} />
              {BOOT_COPY.retry}
            </button>
          </div>
        ) : (
          <div className="boot-loading" role="status" aria-live="polite">
            <div className="boot-skeleton" aria-hidden="true">
              <span className="skeleton skeleton-line skeleton-line--wide" />
              <span className="skeleton skeleton-line skeleton-line--medium" />
              <span className="skeleton skeleton-line skeleton-line--short" />
            </div>
            <p>{BOOT_COPY.checking}</p>
          </div>
        )}
      </div>
    </main>
  );
}

export function NoticeBanner({
  tone,
  title,
  message,
  actionLabel,
  onAction,
  icon,
}: {
  tone: 'danger' | 'warning' | 'info';
  title: string;
  message: string;
  actionLabel?: string;
  onAction?: () => void;
  icon?: ReactNode;
}) {
  return (
    <div className={`notice notice--${tone}`} role={tone === 'danger' ? 'alert' : 'status'}>
      <span className="notice-icon" aria-hidden="true">
        {icon ?? <AlertIcon size={18} />}
      </span>
      <div className="notice-copy">
        <strong>{title}</strong>
        <p>{message}</p>
      </div>
      {actionLabel && onAction && (
        <button type="button" className="button button--small button--quiet" onClick={onAction}>
          <RefreshIcon size={14} />
          {actionLabel}
        </button>
      )}
    </div>
  );
}

export function DemoBanner() {
  return (
    <div className="demo-banner" role="status">
      <SparkIcon size={17} />
      <p>
        <strong>Demo mode</strong> — synthetic conversations and replies only. No backend or
        LLM provider is connected.
      </p>
    </div>
  );
}

export function AccessDeniedView({
  message,
  code,
  onRetry,
}: {
  message: string;
  code: string;
  onRetry: () => void;
}) {
  return (
    <section className="centered-state" aria-labelledby="access-denied-title">
      <span className="state-icon state-icon--danger">
        <LockIcon size={24} />
      </span>
      <p className="eyebrow">Permission denied</p>
      <h1 id="access-denied-title">Access blocked by the backend</h1>
      <p className="state-description">{message}</p>
      <code className="code-chip">{code}</code>
      <button type="button" className="button button--primary" onClick={onRetry}>
        <RefreshIcon size={16} />
        Retry connection
      </button>
    </section>
  );
}

export function ChatErrorBanner({
  error,
  onRetrySend,
  onReload,
  onDismiss,
}: {
  error: ChatErrorState;
  onRetrySend: () => void;
  onReload: () => void;
  onDismiss: () => void;
}) {
  const title = error.canReload ? 'Response interrupted' : 'Message not sent';
  return (
    <div className="chat-error" role="alert">
      <AlertIcon size={18} />
      <div className="chat-error-copy">
        <strong>{title}</strong>
        <p>{error.message}</p>
        {error.code === 'model_unavailable' && (
          <p className="chat-error-hint">
            The selected model can't serve this request right now (it may be cooling
            down after a rate limit, lack credentials, or not support this task).
            Choose another model beside the send button, switch routing to auto, or
            wait a moment and retry.
          </p>
        )}
      </div>
      <div className="chat-error-actions">
        {error.retryContent && (
          <button type="button" className="button button--small" onClick={onRetrySend}>
            <RefreshIcon size={14} />
            Retry
          </button>
        )}
        {error.canReload && (
          <button type="button" className="button button--small" onClick={onReload}>
            <RefreshIcon size={14} />
            Reload conversation
          </button>
        )}
        <button
          type="button"
          className="icon-button icon-button--small"
          onClick={onDismiss}
          aria-label="Dismiss error"
          title="Dismiss"
        >
          <CloseIcon size={16} />
        </button>
      </div>
    </div>
  );
}

export function InlineEmpty({
  icon,
  title,
  description,
  actionLabel,
  onAction,
}: {
  icon?: ReactNode;
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <div className="inline-empty">
      {icon && (
        <span className="state-icon" aria-hidden="true">
          {icon}
        </span>
      )}
      <h3>{title}</h3>
      <p>{description}</p>
      {actionLabel && onAction && (
        <button type="button" className="button button--small" onClick={onAction}>
          {actionLabel}
        </button>
      )}
    </div>
  );
}

export function InlineError({
  title,
  message,
  onRetry,
}: {
  title: string;
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="inline-error" role="alert">
      <span className="inline-error-icon" aria-hidden="true">
        <AlertIcon size={18} />
      </span>
      <strong>{title}</strong>
      <p>{message}</p>
      <button type="button" className="button button--small" onClick={onRetry}>
        <RefreshIcon size={14} />
        Retry
      </button>
    </div>
  );
}
