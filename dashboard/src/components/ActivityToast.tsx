import type { ActivityEntry } from '../api/types';
import { CheckIcon, CloseIcon, RefreshIcon } from './Icons';

interface ActivityToastProps {
  entry: ActivityEntry | null;
  busy: boolean;
  error: string | null;
  onUndo: () => void;
  onDismiss: () => void;
}

export function ActivityToast({
  entry,
  busy,
  error,
  onUndo,
  onDismiss,
}: ActivityToastProps) {
  if (!entry) {
    return null;
  }
  return (
    <div className="activity-toast-region" role="status" aria-live="polite">
      <div className="activity-toast">
        <span className="activity-toast-icon" aria-hidden="true">
          <CheckIcon size={16} />
        </span>
        <div className="activity-toast-copy">
          <p className="activity-toast-summary">{entry.summary}</p>
          {error ? (
            <p className="activity-toast-error" role="alert">
              {error}
            </p>
          ) : (
            <p className="activity-toast-hint">You can undo this briefly.</p>
          )}
        </div>
        <div className="activity-toast-actions">
          {entry.undoable && entry.undo_state === 'available' && (
            <button
              type="button"
              className="button button--small button--primary"
              onClick={onUndo}
              disabled={busy}
            >
              {busy ? (
                <>
                  <RefreshIcon size={13} />
                  Undoing…
                </>
              ) : (
                'Undo'
              )}
            </button>
          )}
          <button
            type="button"
            className="icon-button icon-button--small"
            onClick={onDismiss}
            aria-label="Dismiss activity notice"
          >
            <CloseIcon size={15} />
          </button>
        </div>
      </div>
    </div>
  );
}
