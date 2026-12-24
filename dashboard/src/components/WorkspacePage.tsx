import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import type {
  BriefingItem,
  CaptureSettings,
  CaptureStatusResponse,
  InboxItem,
  Space,
  SpaceInput,
} from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { fullTimestamp } from '../lib/time';
import { InlineEmpty, InlineError } from './Feedback';
import {
  AlertIcon,
  CheckIcon,
  CloseIcon,
  FilesIcon,
  GoogleIcon,
  MemoryIcon,
  RefreshIcon,
  SparkIcon,
} from './Icons';

interface WorkspacePageProps {
  spaces: Space[];
  spacesStatus: LoadStatus;
  spacesError: string | null;
  activeSpaceId: string | null;
  actionError: string | null;
  isSavingSpace: boolean;
  spaceBusyId: string | null;
  onClearActionError: () => void;
  onRefreshSpaces: () => void;
  onSelectActiveSpace: (spaceId: string | null) => void | Promise<void>;
  onCreateSpace: (input: SpaceInput) => Promise<boolean>;
  onUpdateSpace: (spaceId: string, input: Partial<SpaceInput>) => Promise<boolean>;
  onDeleteSpace: (spaceId: string) => void | Promise<void>;

  captureStatus: CaptureStatusResponse | null;
  captureLoadStatus: LoadStatus;
  captureError: string | null;
  captureNotice: string | null;
  isUpdatingCapture: boolean;
  isPollingCapture: boolean;
  onRefreshCapture: () => void;
  onUpdateCaptureSettings: (input: Partial<CaptureSettings>) => void | Promise<void>;
  onPollCapture: (source?: 'gmail' | 'drive') => void | Promise<void>;
  onClearCaptureNotice: () => void;

  inboxItems: InboxItem[];
  inboxStatus: LoadStatus;
  inboxError: string | null;
  inboxBusyId: string | null;
  onRefreshInbox: () => void;
  onUpdateInboxItem: (itemId: string, status: InboxItem['status']) => void | Promise<void>;

  briefingItems: BriefingItem[];
  briefingItemsStatus: LoadStatus;
  briefingItemsError: string | null;
  isRefreshingBriefingItems: boolean;
  briefingItemsBusyId: string | null;
  onRefreshBriefingItems: () => void | Promise<void>;
  onDismissBriefingItem: (briefingId: string) => void | Promise<void>;
}

function SpaceForm({
  initial,
  isSaving,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial?: Space;
  isSaving: boolean;
  submitLabel: string;
  onSubmit: (input: SpaceInput) => Promise<boolean>;
  onCancel?: () => void;
}) {
  const nameId = useId();
  const instructionsId = useId();
  const [name, setName] = useState(initial?.name ?? '');
  const [instructions, setInstructions] = useState(initial?.instructions ?? '');
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = name.trim();
    if (!cleaned) {
      setFormError('Space name must not be empty.');
      return;
    }
    setFormError(null);
    const ok = await onSubmit({
      name: cleaned,
      instructions: instructions.trim(),
    });
    if (ok && !initial) {
      setName('');
      setInstructions('');
    }
  };

  return (
    <form className="workspace-form" onSubmit={(event) => void handleSubmit(event)}>
      <div className="workspace-form-grid">
        <label className="workspace-field" htmlFor={nameId}>
          <span>Space name</span>
          <input
            id={nameId}
            type="text"
            value={name}
            maxLength={80}
            onChange={(event) => setName(event.target.value)}
            placeholder="For example: Thesis"
            disabled={isSaving}
            required
          />
        </label>
        <label className="workspace-field" htmlFor={instructionsId}>
          <span>Space instructions (optional)</span>
          <textarea
            id={instructionsId}
            value={instructions}
            maxLength={2000}
            rows={3}
            onChange={(event) => setInstructions(event.target.value)}
            placeholder="Project context or preferences for conversations in this space."
            disabled={isSaving}
          />
        </label>
      </div>
      {formError && (
        <p className="workspace-field-error" role="alert">
          {formError}
        </p>
      )}
      <div className="workspace-form-actions">
        <button
          type="submit"
          className="button button--small button--primary"
          disabled={isSaving}
        >
          {isSaving ? 'Saving…' : submitLabel}
        </button>
        {onCancel && (
          <button
            type="button"
            className="button button--small button--quiet"
            onClick={onCancel}
            disabled={isSaving}
          >
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}

function inboxStatusLabel(status: InboxItem['status']): string {
  switch (status) {
    case 'accepted':
      return 'Accepted';
    case 'dismissed':
      return 'Dismissed';
    default:
      return 'New';
  }
}

function briefingKindLabel(kind: BriefingItem['kind']): string {
  return kind === 'calendar_event' ? 'Calendar event' : 'Task deadline';
}

export function WorkspacePage({
  spaces,
  spacesStatus,
  spacesError,
  activeSpaceId,
  actionError,
  isSavingSpace,
  spaceBusyId,
  onClearActionError,
  onRefreshSpaces,
  onSelectActiveSpace,
  onCreateSpace,
  onUpdateSpace,
  onDeleteSpace,
  captureStatus,
  captureLoadStatus,
  captureError,
  captureNotice,
  isUpdatingCapture,
  isPollingCapture,
  onRefreshCapture,
  onUpdateCaptureSettings,
  onPollCapture,
  onClearCaptureNotice,
  inboxItems,
  inboxStatus,
  inboxError,
  inboxBusyId,
  onRefreshInbox,
  onUpdateInboxItem,
  briefingItems,
  briefingItemsStatus,
  briefingItemsError,
  isRefreshingBriefingItems,
  briefingItemsBusyId,
  onRefreshBriefingItems,
  onDismissBriefingItem,
}: WorkspacePageProps) {
  const gmailToggleId = useId();
  const driveToggleId = useId();
  const inboxFilterId = useId();
  const [editingSpaceId, setEditingSpaceId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [inboxFilter, setInboxFilter] = useState<'all' | InboxItem['status']>('all');

  const visibleInbox =
    inboxFilter === 'all'
      ? inboxItems
      : inboxItems.filter((item) => item.status === inboxFilter);
  const pendingBriefingCount = briefingItems.filter(
    (item) => item.status !== 'dismissed',
  ).length;

  return (
    <section className="intelligence-view workspace-view" aria-labelledby="workspace-heading">
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Spaces, capture and briefings</p>
            <h1 id="workspace-heading">Workspace</h1>
            <p className="intelligence-lede">
              Keep separate projects in spaces, pull selected Gmail messages and Drive
              files into a review inbox, and see upcoming deadlines and events as
              briefings. Capture is opt-in and nothing is accepted automatically.
            </p>
          </div>
          <div className="workspace-header-actions">
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshSpaces}
              disabled={spacesStatus === 'loading'}
            >
              <RefreshIcon size={14} />
              {spacesStatus === 'loading' ? 'Refreshing…' : 'Refresh spaces'}
            </button>
          </div>
        </header>

        {actionError && (
          <div className="intel-action-error" role="alert">
            <AlertIcon size={17} />
            <p>{actionError}</p>
            <button
              type="button"
              className="icon-button icon-button--small"
              onClick={onClearActionError}
              aria-label="Dismiss workspace error"
            >
              <CloseIcon size={15} />
            </button>
          </div>
        )}

        <section className="intel-section" aria-labelledby="workspace-spaces-heading">
          <header className="intel-section-head">
            <h2 id="workspace-spaces-heading">Spaces</h2>
            <p>
              Each space has its own instructions and memories. The active space is used
              as the default for new conversations and included with global memory.
            </p>
          </header>

          <div className="workspace-active-space">
            <span className="workspace-active-label">Active space</span>
            <strong>
              {activeSpaceId
                ? spaces.find((space) => space.id === activeSpaceId)?.name ?? 'Unknown space'
                : 'Global only (no space)'}
            </strong>
            {activeSpaceId && (
              <button
                type="button"
                className="button button--small button--quiet"
                onClick={() => void onSelectActiveSpace(null)}
              >
                Clear active space
              </button>
            )}
          </div>

          {spacesStatus === 'loading' && (
            <p className="workspace-hint" role="status">
              Loading spaces…
            </p>
          )}
          {spacesStatus === 'error' && (
            <InlineError
              title="Could not load spaces"
              message={spacesError ?? 'Try again in a moment.'}
              onRetry={onRefreshSpaces}
            />
          )}
          {spacesStatus === 'ready' && spaces.length === 0 && (
            <InlineEmpty
              icon={<MemoryIcon size={20} />}
              title="No spaces yet"
              description="Create a space for a project, course or area of life to keep its context separate."
            />
          )}
          {spaces.length > 0 && (
            <ul className="workspace-list" aria-label="Spaces">
              {spaces.map((space) => {
                const isActive = space.id === activeSpaceId;
                const isEditing = editingSpaceId === space.id;
                const isConfirming = confirmDeleteId === space.id;
                return (
                  <li key={space.id} className="workspace-item">
                    {isEditing ? (
                      <SpaceForm
                        key={space.id}
                        initial={space}
                        isSaving={spaceBusyId === space.id}
                        submitLabel="Save space"
                        onSubmit={async (input) => {
                          const ok = await onUpdateSpace(space.id, input);
                          if (ok) {
                            setEditingSpaceId(null);
                          }
                          return ok;
                        }}
                        onCancel={() => setEditingSpaceId(null)}
                      />
                    ) : (
                      <>
                        <div className="workspace-item-head">
                          <div>
                            <h3>{space.name}</h3>
                            {space.instructions && (
                              <p className="workspace-item-body">{space.instructions}</p>
                            )}
                          </div>
                          {isActive && (
                            <span className="badge badge--ok">
                              <CheckIcon size={12} />
                              Active
                            </span>
                          )}
                        </div>
                        <div className="workspace-item-actions">
                          {!isActive && (
                            <button
                              type="button"
                              className="button button--small"
                              onClick={() => void onSelectActiveSpace(space.id)}
                            >
                              Use as active space
                            </button>
                          )}
                          <button
                            type="button"
                            className="button button--small button--quiet"
                            onClick={() => {
                              setEditingSpaceId(space.id);
                              setConfirmDeleteId(null);
                            }}
                          >
                            Edit
                          </button>
                          {isConfirming ? (
                            <>
                              <button
                                type="button"
                                className="button button--small button--danger"
                                onClick={() => {
                                  setConfirmDeleteId(null);
                                  void onDeleteSpace(space.id);
                                }}
                                disabled={spaceBusyId === space.id}
                              >
                                {spaceBusyId === space.id
                                  ? 'Deleting…'
                                  : 'Confirm delete'}
                              </button>
                              <button
                                type="button"
                                className="button button--small button--quiet"
                                onClick={() => setConfirmDeleteId(null)}
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="button button--small button--quiet"
                              onClick={() => setConfirmDeleteId(space.id)}
                            >
                              Delete
                            </button>
                          )}
                        </div>
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          <div className="workspace-create">
            <h3>Create a space</h3>
            <SpaceForm
              isSaving={isSavingSpace}
              submitLabel="Create space"
              onSubmit={onCreateSpace}
            />
          </div>
        </section>

        <section className="intel-section" aria-labelledby="workspace-capture-heading">
          <header className="intel-section-head">
            <h2 id="workspace-capture-heading">Capture and inbox</h2>
            <p>
              Capture reads only an allowlisted Gmail label or Drive folder and adds short
              summaries to the inbox for review. Raw message and file content is never
              shown here, and nothing is accepted without your action.
            </p>
          </header>

          {captureLoadStatus === 'loading' && !captureStatus && (
            <p className="workspace-hint" role="status">
              Checking capture settings…
            </p>
          )}
          {captureLoadStatus === 'error' && (
            <InlineError
              title="Could not load capture settings"
              message={captureError ?? 'Try again in a moment.'}
              onRetry={onRefreshCapture}
            />
          )}

          {captureStatus && (
            <div className="workspace-capture-grid">
              <div className="workspace-capture-card">
                <div className="workspace-capture-head">
                  <GoogleIcon size={17} />
                  <strong>Gmail</strong>
                  <span
                    className={`badge ${
                      captureStatus.gmail_available ? 'badge--ok' : 'badge--warning'
                    }`}
                  >
                    {captureStatus.gmail_available ? 'Connected' : 'Not connected'}
                  </span>
                </div>
                <label className="workspace-toggle" htmlFor={gmailToggleId}>
                  <input
                    id={gmailToggleId}
                    type="checkbox"
                    checked={captureStatus.enabled.gmail_enabled}
                    onChange={(event) =>
                      void onUpdateCaptureSettings({
                        gmail_enabled: event.target.checked,
                      })
                    }
                    disabled={isUpdatingCapture || !captureStatus.gmail_available}
                  />
                  <span>Capture from Gmail label “{captureStatus.gmail_label}”</span>
                </label>
                <button
                  type="button"
                  className="button button--small"
                  onClick={() => void onPollCapture('gmail')}
                  disabled={
                    isPollingCapture ||
                    !captureStatus.enabled.gmail_enabled ||
                    !captureStatus.gmail_available
                  }
                >
                  {isPollingCapture ? 'Polling…' : 'Poll Gmail now'}
                </button>
              </div>

              <div className="workspace-capture-card">
                <div className="workspace-capture-head">
                  <FilesIcon size={17} />
                  <strong>Google Drive</strong>
                  <span
                    className={`badge ${
                      captureStatus.drive_available ? 'badge--ok' : 'badge--warning'
                    }`}
                  >
                    {captureStatus.drive_available ? 'Connected' : 'Not connected'}
                  </span>
                </div>
                <label className="workspace-toggle" htmlFor={driveToggleId}>
                  <input
                    id={driveToggleId}
                    type="checkbox"
                    checked={captureStatus.enabled.drive_enabled}
                    onChange={(event) =>
                      void onUpdateCaptureSettings({
                        drive_enabled: event.target.checked,
                      })
                    }
                    disabled={isUpdatingCapture || !captureStatus.drive_available}
                  />
                  <span>Capture from Drive folder “{captureStatus.drive_folder}”</span>
                </label>
                <button
                  type="button"
                  className="button button--small"
                  onClick={() => void onPollCapture('drive')}
                  disabled={
                    isPollingCapture ||
                    !captureStatus.enabled.drive_enabled ||
                    !captureStatus.drive_available
                  }
                >
                  {isPollingCapture ? 'Polling…' : 'Poll Drive now'}
                </button>
              </div>
            </div>
          )}

          {captureStatus && (
            <p className="workspace-hint">
              Automatic polling waits at least {captureStatus.min_poll_interval_seconds}{' '}
              seconds between runs per source. Auto-accept is off.
            </p>
          )}
          {captureError && captureLoadStatus !== 'error' && (
            <p className="workspace-field-error" role="alert">
              {captureError}
            </p>
          )}
          {captureNotice && (
            <div className="workspace-notice" role="status">
              <SparkIcon size={15} />
              <span>{captureNotice}</span>
              <button
                type="button"
                className="icon-button icon-button--small"
                onClick={onClearCaptureNotice}
                aria-label="Dismiss capture result"
              >
                <CloseIcon size={14} />
              </button>
            </div>
          )}

          <div className="workspace-inbox">
            <div className="workspace-inbox-head">
              <h3>Review inbox</h3>
              <div className="workspace-inbox-controls">
                <label htmlFor={inboxFilterId}>
                  <span className="sr-only">Filter inbox by status</span>
                  <select
                    id={inboxFilterId}
                    value={inboxFilter}
                    onChange={(event) =>
                      setInboxFilter(event.target.value as 'all' | InboxItem['status'])
                    }
                    aria-label="Filter inbox by status"
                  >
                    <option value="all">All items</option>
                    <option value="new">New</option>
                    <option value="accepted">Accepted</option>
                    <option value="dismissed">Dismissed</option>
                  </select>
                </label>
                <button
                  type="button"
                  className="button button--small"
                  onClick={onRefreshInbox}
                  disabled={inboxStatus === 'loading'}
                >
                  <RefreshIcon size={14} />
                  {inboxStatus === 'loading' ? 'Refreshing…' : 'Refresh inbox'}
                </button>
              </div>
            </div>

            {inboxStatus === 'loading' && inboxItems.length === 0 && (
              <p className="workspace-hint" role="status">
                Loading inbox…
              </p>
            )}
            {inboxStatus === 'error' && (
              <InlineError
                title="Could not load the inbox"
                message={inboxError ?? 'Try again in a moment.'}
                onRetry={onRefreshInbox}
              />
            )}
            {inboxStatus === 'ready' && visibleInbox.length === 0 && (
              <InlineEmpty
                icon={<FilesIcon size={20} />}
                title="Inbox is empty"
                description="Captured messages and files will appear here for review."
              />
            )}
            {visibleInbox.length > 0 && (
              <ul className="workspace-list" aria-label="Inbox items">
                {visibleInbox.map((item) => (
                  <li key={item.id} className="workspace-item">
                    <div className="workspace-item-head">
                      <div>
                        <h3>{item.title}</h3>
                        <p className="workspace-item-meta">
                          {item.source === 'gmail' ? 'Gmail' : 'Google Drive'} ·{' '}
                          {fullTimestamp(item.updated_at)}
                        </p>
                        <p className="workspace-item-body">{item.summary}</p>
                      </div>
                      <span
                        className={`badge ${
                          item.status === 'accepted'
                            ? 'badge--ok'
                            : item.status === 'dismissed'
                              ? ''
                              : 'badge--accent'
                        }`}
                      >
                        {inboxStatusLabel(item.status)}
                      </span>
                    </div>
                    <div className="workspace-item-actions">
                      <button
                        type="button"
                        className="button button--small"
                        onClick={() => void onUpdateInboxItem(item.id, 'accepted')}
                        disabled={inboxBusyId === item.id || item.status === 'accepted'}
                      >
                        {inboxBusyId === item.id ? 'Saving…' : 'Accept'}
                      </button>
                      <button
                        type="button"
                        className="button button--small button--quiet"
                        onClick={() => void onUpdateInboxItem(item.id, 'dismissed')}
                        disabled={inboxBusyId === item.id || item.status === 'dismissed'}
                      >
                        Dismiss
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {inboxError && inboxStatus !== 'error' && (
              <p className="workspace-field-error" role="alert">
                {inboxError}
              </p>
            )}
          </div>
        </section>

        <section className="intel-section" aria-labelledby="workspace-briefings-heading">
          <header className="intel-section-head">
            <h2 id="workspace-briefings-heading">
              Briefings{' '}
              {pendingBriefingCount > 0 && (
                <span className="count-badge">{pendingBriefingCount}</span>
              )}
            </h2>
            <p>
              Briefings surface upcoming task deadlines and calendar events at a useful
              time before they are due. Refresh checks for new items now.
            </p>
          </header>

          <div className="workspace-briefing-actions">
            <button
              type="button"
              className="button button--small button--primary"
              onClick={() => void onRefreshBriefingItems()}
              disabled={isRefreshingBriefingItems}
            >
              <RefreshIcon size={14} />
              {isRefreshingBriefingItems ? 'Refreshing…' : 'Refresh briefings'}
            </button>
          </div>

          {briefingItemsStatus === 'loading' && briefingItems.length === 0 && (
            <p className="workspace-hint" role="status">
              Loading briefings…
            </p>
          )}
          {briefingItemsStatus === 'error' && (
            <InlineError
              title="Could not load briefings"
              message={briefingItemsError ?? 'Try again in a moment.'}
              onRetry={onRefreshBriefingItems}
            />
          )}
          {briefingItemsStatus === 'ready' && briefingItems.length === 0 && (
            <InlineEmpty
              icon={<SparkIcon size={20} />}
              title="No briefings yet"
              description="Upcoming task deadlines and calendar events will be prepared here."
            />
          )}
          {briefingItems.length > 0 && (
            <ul className="workspace-list" aria-label="Briefings">
              {briefingItems.map((item) => (
                <li key={item.id} className="workspace-item">
                  <div className="workspace-item-head">
                    <div>
                      <h3>{item.title}</h3>
                      <p className="workspace-item-meta">
                        {briefingKindLabel(item.kind)} · Due{' '}
                        {fullTimestamp(item.due_at)}
                      </p>
                      <p className="workspace-item-body">{item.body}</p>
                    </div>
                    <span
                      className={`badge ${
                        item.status === 'delivered'
                          ? 'badge--ok'
                          : item.status === 'pending'
                            ? 'badge--accent'
                            : ''
                      }`}
                    >
                      {item.status === 'delivered'
                        ? 'Delivered'
                        : item.status === 'pending'
                          ? 'Pending'
                          : 'Dismissed'}
                    </span>
                  </div>
                  {item.status !== 'dismissed' && (
                    <div className="workspace-item-actions">
                      <button
                        type="button"
                        className="button button--small button--quiet"
                        onClick={() => void onDismissBriefingItem(item.id)}
                        disabled={briefingItemsBusyId === item.id}
                      >
                        {briefingItemsBusyId === item.id
                          ? 'Saving…'
                          : 'Dismiss briefing'}
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
          {briefingItemsError && briefingItemsStatus !== 'error' && (
            <p className="workspace-field-error" role="alert">
              {briefingItemsError}
            </p>
          )}
        </section>
      </div>
    </section>
  );
}
