import { useEffect, useId, useRef } from 'react';
import type { AthenaNotification } from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { formatRelativeDate, fullTimestamp } from '../lib/time';
import { BellIcon, CloseIcon, RefreshIcon } from './Icons';

interface NotificationPanelProps {
  open: boolean;
  notifications: AthenaNotification[];
  status: LoadStatus;
  error: string | null;
  unreadCount: number;
  busyId: string | null;
  isMarkingAll: boolean;
  actionError: string | null;
  onClose: () => void;
  onRefresh: () => void;
  onMarkRead: (notificationId: string) => void | Promise<void>;
  onDismiss: (notificationId: string) => void | Promise<void>;
  onMarkAllRead: () => void | Promise<void>;
  onAction: (notification: AthenaNotification) => void;
}

const PRIORITY_LABELS: Record<AthenaNotification['priority'], string> = {
  low: 'Low',
  normal: 'Normal',
  urgent: 'Urgent',
};

export function NotificationPanel({
  open,
  notifications,
  status,
  error,
  unreadCount,
  busyId,
  isMarkingAll,
  actionError,
  onClose,
  onRefresh,
  onMarkRead,
  onDismiss,
  onMarkAllRead,
  onAction,
}: NotificationPanelProps) {
  const titleId = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const previous = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => closeRef.current?.focus(), 0);
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('keydown', handleKeyDown);
      previous?.focus?.();
    };
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  const loading = status === 'loading' && notifications.length === 0;
  const failed = status === 'error' && notifications.length === 0;

  return (
    <div
      className="notification-overlay"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <aside
        ref={panelRef}
        id="notification-panel"
        className="notification-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onKeyDown={(event) => {
          if (event.key !== 'Tab') {
            return;
          }
          const focusables = panelRef.current?.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])',
          );
          if (!focusables || focusables.length === 0) {
            return;
          }
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
          }
        }}
      >
        <div className="notification-head">
          <div className="notification-head-copy">
            <h2 id={titleId}>Notifications</h2>
            <p className="notification-summary" role="status">
              {unreadCount > 0
                ? `${unreadCount} unread`
                : 'No unread notifications'}
            </p>
          </div>
          <div className="notification-head-actions">
            <button
              type="button"
              className="button button--small button--quiet"
              onClick={onRefresh}
              aria-label="Refresh notifications"
            >
              <RefreshIcon size={14} />
              Refresh
            </button>
            <button
              type="button"
              className="button button--small button--quiet"
              onClick={() => void onMarkAllRead()}
              disabled={unreadCount === 0 || isMarkingAll}
            >
              Mark all read
            </button>
            <button
              ref={closeRef}
              type="button"
              className="icon-button icon-button--small"
              onClick={onClose}
              aria-label="Close notifications"
            >
              <CloseIcon size={17} />
            </button>
          </div>
        </div>

        {actionError && (
          <p className="notification-action-error" role="alert">
            {actionError}
          </p>
        )}

        <div className="notification-body">
          {loading ? (
            <p className="notification-state" role="status">
              Loading notifications…
            </p>
          ) : failed ? (
            <div className="notification-state" role="alert">
              <p>{error ?? 'Could not load notifications.'}</p>
              <button
                type="button"
                className="button button--small"
                onClick={onRefresh}
              >
                Retry
              </button>
            </div>
          ) : notifications.length === 0 ? (
            <div className="notification-empty">
              <BellIcon size={22} />
              <p>You&apos;re all caught up.</p>
              <span>New reminders, briefings and connection alerts appear here.</span>
            </div>
          ) : (
            <ul className="notification-list">
              {notifications.map((notification) => {
                const busy = busyId === notification.id;
                const unread = notification.status === 'unread';
                return (
                  <li
                    key={notification.id}
                    className={`notification-item is-${notification.priority} ${
                      unread ? 'is-unread' : ''
                    }`}
                  >
                    <div className="notification-item-head">
                      <span
                        className={`notification-priority is-${notification.priority}`}
                      >
                        {PRIORITY_LABELS[notification.priority]}
                      </span>
                      <time
                        dateTime={notification.created_at}
                        title={fullTimestamp(notification.created_at)}
                      >
                        {formatRelativeDate(notification.created_at)}
                      </time>
                    </div>
                    <p className="notification-title">
                      {unread && (
                        <span className="notification-unread-dot" aria-hidden="true" />
                      )}
                      {notification.title}
                    </p>
                    {notification.body && (
                      <p className="notification-body-text">{notification.body}</p>
                    )}
                    <div className="notification-item-actions">
                      {notification.action_label && notification.action_target && (
                        <button
                          type="button"
                          className="button button--small button--primary"
                          onClick={() => onAction(notification)}
                        >
                          {notification.action_label}
                        </button>
                      )}
                      {unread && (
                        <button
                          type="button"
                          className="button button--small button--quiet"
                          onClick={() => void onMarkRead(notification.id)}
                          disabled={busy}
                          aria-label={`Mark read: ${notification.title}`}
                        >
                          Mark read
                        </button>
                      )}
                      <button
                        type="button"
                        className="button button--small button--quiet"
                        onClick={() => void onDismiss(notification.id)}
                        disabled={busy}
                        aria-label={`Dismiss: ${notification.title}`}
                      >
                        Dismiss
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </aside>
    </div>
  );
}
