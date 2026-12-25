import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import type {
  Memory,
  MemoryCategory,
  MemoryExport,
  MemoryHistoryEntry,
  MemorySource,
  MemoryStatus,
} from '../api/types';
import type { LoadStatus, MemoryFilters } from '../hooks/useAthenaApp';
import {
  formatConfidence,
  MEMORY_CATEGORY_LABELS,
  MEMORY_CATEGORY_OPTIONS,
  MEMORY_SOURCE_LABELS,
  MEMORY_SOURCE_OPTIONS,
  memoryCategoryLabel,
  memoryExcerpt,
  memorySourceLabel,
} from '../lib/memory';
import { fullTimestamp } from '../lib/time';
import { InlineEmpty, InlineError, NoticeBanner } from './Feedback';
import {
  AlertIcon,
  CloseIcon,
  MemoryIcon,
  PlusIcon,
  RefreshIcon,
  ShieldIcon,
} from './Icons';

interface MemoryFormValues {
  category: MemoryCategory;
  content: string;
  subject: string | null;
  confidence: number;
}

interface MemoryPageProps {
  memories: Memory[];
  total: number;
  filters: MemoryFilters;
  status: LoadStatus;
  error: string | null;
  actionError: string | null;
  selectedMemory: Memory | null;
  selectedHistory: MemoryHistoryEntry[];
  detailStatus: LoadStatus;
  detailError: string | null;
  isSaving: boolean;
  isDeletingMemoryId: string | null;
  isExporting: boolean;
  onFiltersChange: (patch: Partial<MemoryFilters>) => void;
  onRefresh: () => void;
  onSelectMemory: (memory: Memory) => Promise<void> | void;
  onClearSelection: () => void;
  onCreate: (input: MemoryFormValues) => Promise<Memory | null>;
  onUpdate: (
    memoryId: string,
    input: MemoryFormValues,
  ) => Promise<Memory | null>;
  onDelete: (memoryId: string) => Promise<boolean>;
  onExport: () => Promise<MemoryExport | null>;
  onClearActionError: () => void;
}

function MemoryForm({
  initial,
  submitLabel,
  isSaving,
  onSubmit,
  onCancel,
}: {
  initial?: Memory;
  submitLabel: string;
  isSaving: boolean;
  onSubmit: (values: MemoryFormValues) => Promise<boolean>;
  onCancel?: () => void;
}) {
  const categoryId = useId();
  const contentId = useId();
  const subjectId = useId();
  const confidenceId = useId();
  const [category, setCategory] = useState<MemoryCategory>(
    initial?.category ?? 'user_fact',
  );
  const [content, setContent] = useState(initial?.content ?? '');
  const [subject, setSubject] = useState(initial?.subject ?? '');
  const [confidence, setConfidence] = useState(
    String(initial?.confidence ?? 1),
  );
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleanedContent = content.trim();
    if (!cleanedContent) {
      setFormError('Memory content must not be empty.');
      return;
    }
    const numericConfidence = Number(confidence);
    if (
      !Number.isFinite(numericConfidence) ||
      numericConfidence < 0 ||
      numericConfidence > 1
    ) {
      setFormError('Confidence must be a number between 0 and 1.');
      return;
    }
    setFormError(null);
    const ok = await onSubmit({
      category,
      content: cleanedContent,
      subject: subject.trim() ? subject.trim() : null,
      confidence: numericConfidence,
    });
    if (ok && !initial) {
      setCategory('user_fact');
      setContent('');
      setSubject('');
      setConfidence('1');
    }
  };

  return (
    <form className="memory-form" onSubmit={(event) => void handleSubmit(event)}>
      <div className="memory-form-grid">
        <label className="memory-field" htmlFor={categoryId}>
          <span>Category</span>
          <select
            id={categoryId}
            className="intel-select"
            value={category}
            onChange={(event) => setCategory(event.target.value as MemoryCategory)}
            disabled={isSaving}
          >
            {MEMORY_CATEGORY_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {MEMORY_CATEGORY_LABELS[option]}
              </option>
            ))}
          </select>
        </label>

        <label className="memory-field" htmlFor={subjectId}>
          <span>Subject (optional)</span>
          <input
            id={subjectId}
            className="memory-input"
            type="text"
            value={subject}
            maxLength={120}
            placeholder="e.g. preferred_editor"
            onChange={(event) => setSubject(event.target.value)}
            disabled={isSaving}
          />
        </label>

        <label className="memory-field" htmlFor={confidenceId}>
          <span>Confidence</span>
          <input
            id={confidenceId}
            className="memory-input"
            type="number"
            min="0"
            max="1"
            step="0.05"
            value={confidence}
            onChange={(event) => setConfidence(event.target.value)}
            disabled={isSaving}
          />
        </label>
      </div>

      <label className="memory-field" htmlFor={contentId}>
        <span>Memory content</span>
        <textarea
          id={contentId}
          className="memory-textarea"
          value={content}
          rows={3}
          maxLength={4000}
          placeholder="Synthetic example: I prefer concise answers with concrete examples."
          onChange={(event) => setContent(event.target.value)}
          disabled={isSaving}
          required
        />
      </label>

      <p className="memory-form-hint">
        Do not store passwords, API keys, OAuth tokens or other secrets. The backend
        rejects secret-like content before it is saved.
      </p>

      {formError && (
        <p className="memory-form-error" role="alert">
          {formError}
        </p>
      )}

      <div className="memory-form-actions">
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

function MemoryDetailPanel({
  memory,
  history,
  detailStatus,
  detailError,
  panelMode,
  isSaving,
  isDeleting,
  onEdit,
  onCancelEdit,
  onRequestDelete,
  onCancelDelete,
  onConfirmDelete,
  onClose,
  onRetryDetail,
  onSaveEdit,
}: {
  memory: Memory;
  history: MemoryHistoryEntry[];
  detailStatus: LoadStatus;
  detailError: string | null;
  panelMode: 'inspect' | 'edit' | 'confirm-delete';
  isSaving: boolean;
  isDeleting: boolean;
  onEdit: () => void;
  onCancelEdit: () => void;
  onRequestDelete: () => void;
  onCancelDelete: () => void;
  onConfirmDelete: () => void;
  onClose: () => void;
  onRetryDetail: () => void;
  onSaveEdit: (values: MemoryFormValues) => Promise<boolean>;
}) {
  return (
    <aside className="memory-detail" aria-label="Selected memory details">
      <header className="memory-detail-head">
        <div>
          <p className="eyebrow">Inspect memory</p>
          <h2>Selected memory</h2>
        </div>
        <button
          type="button"
          className="icon-button icon-button--small"
          onClick={onClose}
          aria-label="Close memory details"
          title="Close memory details"
        >
          <CloseIcon size={15} />
        </button>
      </header>

      {panelMode === 'confirm-delete' ? (
        <div className="memory-confirm" role="alert">
          <AlertIcon size={18} />
          <h3>Delete this stored memory?</h3>
          <p className="memory-confirm-quote">“{memoryExcerpt(memory.content, 140)}”</p>
          <p>
            This permanently removes the memory from long-term storage and cannot be
            undone. Conversation history in the sidebar is not affected.
          </p>
          <div className="memory-form-actions">
            <button
              type="button"
              className="button button--small button--danger"
              onClick={onConfirmDelete}
              disabled={isDeleting}
            >
              {isDeleting ? 'Deleting…' : 'Confirm delete'}
            </button>
            <button
              type="button"
              className="button button--small button--quiet"
              onClick={onCancelDelete}
              disabled={isDeleting}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : panelMode === 'edit' ? (
        <MemoryForm
          key={memory.id}
          initial={memory}
          submitLabel="Save changes"
          isSaving={isSaving}
          onSubmit={onSaveEdit}
          onCancel={onCancelEdit}
        />
      ) : (
        <>
          <p className="memory-detail-content">{memory.content}</p>
          <dl className="model-facts memory-facts">
            <div>
              <dt>Category</dt>
              <dd>{memoryCategoryLabel(memory.category)}</dd>
            </div>
            <div>
              <dt>Source</dt>
              <dd>{memorySourceLabel(memory.source)}</dd>
            </div>
            <div>
              <dt>Source reference</dt>
              <dd>{memory.source_ref ?? 'none'}</dd>
            </div>
            <div>
              <dt>Confidence</dt>
              <dd>{formatConfidence(memory.confidence)}</dd>
            </div>
            <div>
              <dt>Subject</dt>
              <dd>{memory.subject ?? 'none'}</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>{memory.status}</dd>
            </div>
            <div>
              <dt>Created</dt>
              <dd>{fullTimestamp(memory.created_at) || 'unknown'}</dd>
            </div>
            <div>
              <dt>Updated</dt>
              <dd>{fullTimestamp(memory.updated_at) || 'unknown'}</dd>
            </div>
            {memory.conversation_id && (
              <div>
                <dt>Conversation</dt>
                <dd>{memory.conversation_id}</dd>
              </div>
            )}
            {memory.supersedes_id && (
              <div>
                <dt>Supersedes</dt>
                <dd>{memory.supersedes_id}</dd>
              </div>
            )}
            {memory.superseded_by && (
              <div>
                <dt>Superseded by</dt>
                <dd>{memory.superseded_by}</dd>
              </div>
            )}
          </dl>
          <div className="memory-detail-actions">
            <button type="button" className="button button--small" onClick={onEdit}>
              Edit memory
            </button>
            <button
              type="button"
              className="button button--small button--danger"
              onClick={onRequestDelete}
            >
              Delete memory
            </button>
          </div>
        </>
      )}

      <section className="memory-history" aria-labelledby="memory-history-heading">
        <h3 id="memory-history-heading">Correction and change history</h3>
        {detailStatus === 'loading' && (
          <p className="memory-history-status" role="status">
            Loading history…
          </p>
        )}
        {detailStatus === 'error' && (
          <InlineError
            title="Could not load memory history"
            message={detailError ?? 'Try again in a moment.'}
            onRetry={onRetryDetail}
          />
        )}
        {detailStatus === 'ready' && history.length === 0 && (
          <p className="memory-history-status">No history entries recorded.</p>
        )}
        {history.length > 0 && (
          <ol className="memory-history-list">
            {history.map((entry) => (
              <li key={entry.id} className="memory-history-item">
                <div className="memory-history-head">
                  <span className="badge">{entry.action}</span>
                  <span className="memory-history-actor">
                    {entry.actor} · {fullTimestamp(entry.created_at) || 'unknown'}
                  </span>
                </div>
                {entry.previous_content && (
                  <p className="memory-history-previous">
                    Previous: {entry.previous_content}
                  </p>
                )}
                <p className="memory-history-new">New: {entry.new_content}</p>
              </li>
            ))}
          </ol>
        )}
      </section>
    </aside>
  );
}

export function MemoryPage({
  memories,
  total,
  filters,
  status,
  error,
  actionError,
  selectedMemory,
  selectedHistory,
  detailStatus,
  detailError,
  isSaving,
  isDeletingMemoryId,
  isExporting,
  onFiltersChange,
  onRefresh,
  onSelectMemory,
  onClearSelection,
  onCreate,
  onUpdate,
  onDelete,
  onExport,
  onClearActionError,
}: MemoryPageProps) {
  const searchId = useId();
  const categoryFilterId = useId();
  const sourceFilterId = useId();
  const statusFilterId = useId();
  const [searchText, setSearchText] = useState(filters.query);
  const [showCreate, setShowCreate] = useState(false);
  const [panelMode, setPanelMode] = useState<'inspect' | 'edit' | 'confirm-delete'>(
    'inspect',
  );

  const hasActiveFilters =
    filters.query !== '' ||
    filters.category !== '' ||
    filters.source !== '' ||
    filters.status !== 'active';

  const openMemory = (
    memory: Memory,
    mode: 'inspect' | 'edit' | 'confirm-delete',
  ) => {
    setPanelMode(mode);
    void onSelectMemory(memory);
  };

  const closePanel = () => {
    setPanelMode('inspect');
    onClearSelection();
  };

  const handleSaveEdit = async (values: MemoryFormValues): Promise<boolean> => {
    if (!selectedMemory) {
      return false;
    }
    const updated = await onUpdate(selectedMemory.id, values);
    if (updated) {
      setPanelMode('inspect');
      return true;
    }
    return false;
  };

  const handleConfirmDelete = async (): Promise<void> => {
    if (!selectedMemory) {
      return;
    }
    const deleted = await onDelete(selectedMemory.id);
    if (deleted) {
      setPanelMode('inspect');
    }
  };

  const handleExport = async (): Promise<void> => {
    const payload = await onExport();
    if (!payload) {
      return;
    }
    if (typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') {
      return;
    }
    const filename = `athena-memories-${payload.exported_at.slice(0, 10)}.json`;
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="intelligence-view memory-view" aria-labelledby="memory-heading">
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Long-term memory</p>
            <h1 id="memory-heading">Memory</h1>
            <p className="intelligence-lede">
              Inspect, correct and delete what ATHENA remembers across chats and
              models. Memories are stored locally in SQLite, with provenance and
              change history. Only relevant memories are added to a model request.
            </p>
          </div>
          <div className="memory-header-actions">
            <button
              type="button"
              className="button button--small button--primary"
              onClick={() => setShowCreate((previous) => !previous)}
              aria-expanded={showCreate}
            >
              <PlusIcon size={14} />
              {showCreate ? 'Close add form' : 'Add memory'}
            </button>
            <button
              type="button"
              className="button button--small"
              onClick={onRefresh}
              disabled={status === 'loading'}
            >
              <RefreshIcon size={14} />
              {status === 'loading' ? 'Refreshing…' : 'Refresh'}
            </button>
            <button
              type="button"
              className="button button--small"
              onClick={() => void handleExport()}
              disabled={isExporting}
            >
              {isExporting ? 'Exporting…' : 'Export memories'}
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
              aria-label="Dismiss memory error"
            >
              <CloseIcon size={15} />
            </button>
          </div>
        )}

        <section
          className="intel-section memory-distinction"
          aria-label="Stored memories vs conversation history"
        >
          <div className="memory-distinction-icon" aria-hidden="true">
            <ShieldIcon size={20} />
          </div>
          <div>
            <h2>Stored memories are separate from conversation history</h2>
            <p>
              Chats and their messages remain in the sidebar under{' '}
              <strong>Recent conversations</strong>. Editing or deleting a memory
              here changes only ATHENA&apos;s long-term memory and does not remove
              conversations or messages.
            </p>
          </div>
        </section>

        {showCreate && (
          <section className="intel-section" aria-labelledby="memory-create-heading">
            <header className="intel-section-head">
              <h2 id="memory-create-heading">Add a stored memory</h2>
              <p>
                Save a preference, fact, goal or active context item. This is stored
                directly in local memory without contacting an LLM.
              </p>
            </header>
            <MemoryForm
              submitLabel="Save memory"
              isSaving={isSaving}
              onSubmit={async (values) => {
                const created = await onCreate(values);
                if (created) {
                  setShowCreate(false);
                  return true;
                }
                return false;
              }}
            />
          </section>
        )}

        <section className="intel-section" aria-labelledby="memory-filters-heading">
          <header className="intel-section-head">
            <h2 id="memory-filters-heading">Search and filter</h2>
            <p>
              Search stored memory content and subjects with SQLite full-text search,
              or narrow by category, provenance source and status.
            </p>
          </header>
          <form
            className="memory-filters"
            onSubmit={(event) => {
              event.preventDefault();
              onFiltersChange({ query: searchText.trim() });
            }}
          >
            <div className="memory-search-row">
              <label className="memory-field memory-field--search" htmlFor={searchId}>
                <span>Search memories</span>
                <input
                  id={searchId}
                  className="memory-input"
                  type="search"
                  value={searchText}
                  maxLength={200}
                  placeholder="Search saved memories"
                  onChange={(event) => setSearchText(event.target.value)}
                />
              </label>
              <div className="memory-search-actions">
                <button type="submit" className="button button--small">
                  Search
                </button>
                <button
                  type="button"
                  className="button button--small button--quiet"
                  onClick={() => {
                    setSearchText('');
                    onFiltersChange({
                      query: '',
                      category: '',
                      source: '',
                      status: 'active',
                    });
                  }}
                  disabled={!hasActiveFilters}
                >
                  Clear filters
                </button>
              </div>
            </div>

            <div className="memory-filter-grid">
              <label className="memory-field" htmlFor={categoryFilterId}>
                <span>Category filter</span>
                <select
                  id={categoryFilterId}
                  className="intel-select"
                  value={filters.category}
                  onChange={(event) =>
                    onFiltersChange({
                      category: event.target.value as MemoryCategory | '',
                    })
                  }
                >
                  <option value="">All categories</option>
                  {MEMORY_CATEGORY_OPTIONS.map((category) => (
                    <option key={category} value={category}>
                      {MEMORY_CATEGORY_LABELS[category]}
                    </option>
                  ))}
                </select>
              </label>

              <label className="memory-field" htmlFor={sourceFilterId}>
                <span>Source filter</span>
                <select
                  id={sourceFilterId}
                  className="intel-select"
                  value={filters.source}
                  onChange={(event) =>
                    onFiltersChange({
                      source: event.target.value as MemorySource | '',
                    })
                  }
                >
                  <option value="">All sources</option>
                  {MEMORY_SOURCE_OPTIONS.map((source) => (
                    <option key={source} value={source}>
                      {MEMORY_SOURCE_LABELS[source]}
                    </option>
                  ))}
                </select>
              </label>

              <label className="memory-field" htmlFor={statusFilterId}>
                <span>Status filter</span>
                <select
                  id={statusFilterId}
                  className="intel-select"
                  value={filters.status}
                  onChange={(event) =>
                    onFiltersChange({
                      status: event.target.value as MemoryStatus,
                    })
                  }
                >
                  <option value="active">Active</option>
                  <option value="superseded">Superseded</option>
                </select>
              </label>
            </div>
          </form>
        </section>

        {status === 'loading' && memories.length === 0 && (
          <div className="intelligence-loading" role="status" aria-label="Loading memories">
            <span className="skeleton intelligence-skeleton" />
            <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
          </div>
        )}

        {status === 'error' && memories.length === 0 && (
          <InlineError
            title="Could not load stored memories"
            message={error ?? 'Try again in a moment.'}
            onRetry={onRefresh}
          />
        )}

        {status === 'error' && memories.length > 0 && error && (
          <NoticeBanner
            tone="warning"
            title="Could not refresh stored memories"
            message={error}
            actionLabel="Retry"
            onAction={onRefresh}
          />
        )}

        <div className={`memory-layout ${selectedMemory ? 'memory-layout--with-detail' : ''}`}>
          <section className="memory-list-section" aria-labelledby="memory-list-heading">
            <header className="intel-section-head memory-list-head">
              <h2 id="memory-list-heading">Stored memories</h2>
              <p>
                {total} {total === 1 ? 'memory' : 'memories'} match the current
                filters. Each entry shows its category, source and timestamps.
              </p>
            </header>

            {status === 'ready' && memories.length === 0 && (
              <InlineEmpty
                icon={<MemoryIcon size={20} />}
                title="No stored memories found"
                description={
                  hasActiveFilters
                    ? 'Try clearing the filters or searching for different words.'
                    : 'Ask in chat with an explicit phrase such as “Remember that…”, or add a memory directly.'
                }
                actionLabel={hasActiveFilters ? undefined : 'Add memory'}
                onAction={hasActiveFilters ? undefined : () => setShowCreate(true)}
              />
            )}

            {memories.length > 0 && (
              <div className="memory-list">
                {memories.map((memory) => {
                  const isSelected = selectedMemory?.id === memory.id;
                  const isDeleting = isDeletingMemoryId === memory.id;
                  return (
                    <article
                      key={memory.id}
                      className={`memory-card ${isSelected ? 'is-active' : ''}`}
                      data-category={memory.category}
                      aria-label={`Memory: ${memoryExcerpt(memory.content, 60)}`}
                    >
                      <div className="memory-card-top">
                        <p className="memory-card-content">{memory.content}</p>
                        <div className="badge-row">
                          <span className="badge badge--accent">
                            {memoryCategoryLabel(memory.category)}
                          </span>
                          <span className="badge">
                            {memorySourceLabel(memory.source)}
                          </span>
                          <span
                            className={`badge ${
                              memory.status === 'active'
                                ? 'badge--ok'
                                : 'badge--warning'
                            }`}
                          >
                            {memory.status}
                          </span>
                        </div>
                      </div>
                      <div className="memory-card-meta">
                        <span>Confidence {formatConfidence(memory.confidence)}</span>
                        {memory.subject && <span>Subject: {memory.subject}</span>}
                        <time
                          dateTime={memory.updated_at}
                          title={fullTimestamp(memory.updated_at)}
                        >
                          Updated {fullTimestamp(memory.updated_at) || 'unknown'}
                        </time>
                      </div>
                      <div className="memory-card-actions">
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => openMemory(memory, 'inspect')}
                        >
                          Inspect
                        </button>
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => openMemory(memory, 'edit')}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="button button--small button--danger"
                          onClick={() => openMemory(memory, 'confirm-delete')}
                          disabled={isDeleting}
                        >
                          Delete
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          {selectedMemory && (
            <MemoryDetailPanel
              memory={selectedMemory}
              history={selectedHistory}
              detailStatus={detailStatus}
              detailError={detailError}
              panelMode={panelMode}
              isSaving={isSaving}
              isDeleting={isDeletingMemoryId === selectedMemory.id}
              onEdit={() => setPanelMode('edit')}
              onCancelEdit={() => setPanelMode('inspect')}
              onRequestDelete={() => setPanelMode('confirm-delete')}
              onCancelDelete={() => setPanelMode('inspect')}
              onConfirmDelete={() => void handleConfirmDelete()}
              onClose={closePanel}
              onRetryDetail={() => void onSelectMemory(selectedMemory)}
              onSaveEdit={handleSaveEdit}
            />
          )}
        </div>
      </div>
    </section>
  );
}
