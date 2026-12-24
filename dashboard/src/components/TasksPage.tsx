import { useEffect, useId, useState } from 'react';
import type { FormEvent } from 'react';
import type {
  Briefing,
  Reminder,
  ReminderCreateInput,
  ReminderRecurrence,
  TaskCreateInput,
  TaskItem,
  TaskPriority,
  TaskStatus,
  TaskUpdateInput,
} from '../api/types';
import type { LoadStatus, TaskFilters } from '../hooks/useAthenaApp';
import { fullTimestamp } from '../lib/time';
import { InlineEmpty, InlineError, NoticeBanner } from './Feedback';
import {
  AlertIcon,
  CalendarIcon,
  CheckIcon,
  CloseIcon,
  RefreshIcon,
  TaskIcon,
} from './Icons';

const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  open: 'Open',
  in_progress: 'In progress',
  done: 'Done',
  archived: 'Archived',
};

const TASK_STATUS_OPTIONS: readonly TaskStatus[] = [
  'open',
  'in_progress',
  'done',
  'archived',
];

const TASK_PRIORITY_LABELS: Record<TaskPriority, string> = {
  low: 'Low',
  medium: 'Medium',
  high: 'High',
  urgent: 'Urgent',
};

const TASK_PRIORITY_OPTIONS: readonly TaskPriority[] = [
  'low',
  'medium',
  'high',
  'urgent',
];

const REMINDER_RECURRENCE_LABELS: Record<ReminderRecurrence, string> = {
  none: 'One-time',
  daily: 'Daily',
  weekly: 'Weekly',
  monthly: 'Monthly',
};

const REMINDER_RECURRENCE_OPTIONS: readonly ReminderRecurrence[] = [
  'none',
  'daily',
  'weekly',
  'monthly',
];

interface TasksPageProps {
  tasks: TaskItem[];
  total: number;
  status: LoadStatus;
  error: string | null;
  filters: TaskFilters;
  actionError: string | null;
  isSavingTask: boolean;
  taskBusyId: string | null;
  reminders: Reminder[];
  reminderTotal: number;
  reminderStatus: LoadStatus;
  reminderError: string | null;
  isSavingReminder: boolean;
  reminderBusyId: string | null;
  dailyBriefing: Briefing | null;
  weeklyBriefing: Briefing | null;
  briefingStatus: LoadStatus;
  briefingError: string | null;
  timezone: string;
  focusNewTaskNonce?: number;
  onFiltersChange: (patch: Partial<TaskFilters>) => void;
  onRefreshTasks: () => void;
  onRefreshReminders: () => void;
  onRefreshBriefings: () => void;
  onClearActionError: () => void;
  onCreateTask: (input: TaskCreateInput) => Promise<TaskItem | null>;
  onUpdateTask: (
    taskId: string,
    input: TaskUpdateInput,
  ) => Promise<TaskItem | null>;
  onCompleteTask: (taskId: string) => Promise<TaskItem | null>;
  onArchiveTask: (taskId: string) => Promise<TaskItem | null>;
  onCreateReminder: (
    input: ReminderCreateInput,
  ) => Promise<Reminder | null>;
  onCancelReminder: (reminderId: string) => Promise<Reminder | null>;
}

function isoToLocalInput(value: string | null): string {
  if (!value) {
    return '';
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return '';
  }
  const pad = (part: number) => part.toString().padStart(2, '0');
  return `${parsed.getFullYear()}-${pad(parsed.getMonth() + 1)}-${pad(
    parsed.getDate(),
  )}T${pad(parsed.getHours())}:${pad(parsed.getMinutes())}`;
}

function localInputToIso(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) {
    return null;
  }
  const parsed = new Date(trimmed);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  return parsed.toISOString();
}

function formatDateTime(value: string | null): string {
  if (!value) {
    return 'No due date';
  }
  const ts = fullTimestamp(value);
  return ts || value;
}

interface TaskFormValues {
  title: string;
  description: string;
  priority: TaskPriority;
  dueAt: string;
}

function TaskForm({
  initial,
  submitLabel,
  isSaving,
  onSubmit,
  onCancel,
}: {
  initial?: TaskItem;
  submitLabel: string;
  isSaving: boolean;
  onSubmit: (values: TaskFormValues) => Promise<boolean>;
  onCancel?: () => void;
}) {
  const titleId = useId();
  const descriptionId = useId();
  const priorityId = useId();
  const dueId = useId();
  const [title, setTitle] = useState(initial?.title ?? '');
  const [description, setDescription] = useState(initial?.description ?? '');
  const [priority, setPriority] = useState<TaskPriority>(
    initial?.priority ?? 'medium',
  );
  const [dueAt, setDueAt] = useState(isoToLocalInput(initial?.due_at ?? null));
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleanedTitle = title.trim();
    if (!cleanedTitle) {
      setFormError('Task title must not be empty.');
      return;
    }
    if (dueAt.trim() && localInputToIso(dueAt) === null) {
      setFormError('Due date must be a valid date and time.');
      return;
    }
    setFormError(null);
    const ok = await onSubmit({
      title: cleanedTitle,
      description: description.trim(),
      priority,
      dueAt,
    });
    if (ok && !initial) {
      setTitle('');
      setDescription('');
      setPriority('medium');
      setDueAt('');
    }
  };

  return (
    <form className="memory-form" onSubmit={(event) => void handleSubmit(event)}>
      <div className="memory-form-grid p6-form-grid">
        <label className="memory-field" htmlFor={titleId}>
          <span>Title</span>
          <input
            id={titleId}
            className="memory-input"
            type="text"
            value={title}
            maxLength={200}
            placeholder="Synthetic example: outline weekly review"
            onChange={(event) => setTitle(event.target.value)}
            disabled={isSaving}
            required
          />
        </label>
        <label className="memory-field" htmlFor={priorityId}>
          <span>Priority</span>
          <select
            id={priorityId}
            className="intel-select"
            value={priority}
            onChange={(event) =>
              setPriority(event.target.value as TaskPriority)
            }
            disabled={isSaving}
          >
            {TASK_PRIORITY_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {TASK_PRIORITY_LABELS[option]}
              </option>
            ))}
          </select>
        </label>
        <label className="memory-field" htmlFor={dueId}>
          <span>Due (optional)</span>
          <input
            id={dueId}
            className="memory-input"
            type="datetime-local"
            value={dueAt}
            onChange={(event) => setDueAt(event.target.value)}
            disabled={isSaving}
          />
        </label>
      </div>
      <label className="memory-field" htmlFor={descriptionId}>
        <span>Description (optional)</span>
        <textarea
          id={descriptionId}
          className="memory-textarea"
          value={description}
          rows={2}
          maxLength={4000}
          placeholder="Synthetic example: review notes and pick two priorities."
          onChange={(event) => setDescription(event.target.value)}
          disabled={isSaving}
        />
      </label>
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

interface ReminderFormValues {
  title: string;
  note: string;
  remindAt: string;
  timezone: string;
  recurrence: ReminderRecurrence;
  taskId: string;
}

function ReminderForm({
  timezone,
  tasks,
  isSaving,
  onSubmit,
}: {
  timezone: string;
  tasks: TaskItem[];
  isSaving: boolean;
  onSubmit: (values: ReminderFormValues) => Promise<boolean>;
}) {
  const titleId = useId();
  const noteId = useId();
  const remindAtId = useId();
  const timezoneId = useId();
  const recurrenceId = useId();
  const taskId = useId();
  const [title, setTitle] = useState('');
  const [note, setNote] = useState('');
  const [remindAt, setRemindAt] = useState('');
  const [tz, setTz] = useState(timezone);
  const [recurrence, setRecurrence] = useState<ReminderRecurrence>('none');
  const [linkedTaskId, setLinkedTaskId] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleanedTitle = title.trim();
    if (!cleanedTitle) {
      setFormError('Reminder title must not be empty.');
      return;
    }
    if (!remindAt.trim() || localInputToIso(remindAt) === null) {
      setFormError('Reminder time must be a valid date and time.');
      return;
    }
    if (!tz.trim()) {
      setFormError('Timezone must not be empty.');
      return;
    }
    setFormError(null);
    const ok = await onSubmit({
      title: cleanedTitle,
      note: note.trim(),
      remindAt,
      timezone: tz.trim(),
      recurrence,
      taskId: linkedTaskId,
    });
    if (ok) {
      setTitle('');
      setNote('');
      setRemindAt('');
      setRecurrence('none');
      setLinkedTaskId('');
    }
  };

  return (
    <form className="memory-form" onSubmit={(event) => void handleSubmit(event)}>
      <div className="memory-form-grid p6-form-grid">
        <label className="memory-field" htmlFor={titleId}>
          <span>Reminder title</span>
          <input
            id={titleId}
            className="memory-input"
            type="text"
            value={title}
            maxLength={200}
            placeholder="Synthetic example: review the weekly plan"
            onChange={(event) => setTitle(event.target.value)}
            disabled={isSaving}
            required
          />
        </label>
        <label className="memory-field" htmlFor={remindAtId}>
          <span>Remind at</span>
          <input
            id={remindAtId}
            className="memory-input"
            type="datetime-local"
            value={remindAt}
            onChange={(event) => setRemindAt(event.target.value)}
            disabled={isSaving}
            required
          />
        </label>
        <label className="memory-field" htmlFor={recurrenceId}>
          <span>Recurrence</span>
          <select
            id={recurrenceId}
            className="intel-select"
            value={recurrence}
            onChange={(event) =>
              setRecurrence(event.target.value as ReminderRecurrence)
            }
            disabled={isSaving}
          >
            {REMINDER_RECURRENCE_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {REMINDER_RECURRENCE_LABELS[option]}
              </option>
            ))}
          </select>
        </label>
        <label className="memory-field" htmlFor={timezoneId}>
          <span>Timezone (IANA)</span>
          <input
            id={timezoneId}
            className="memory-input"
            type="text"
            value={tz}
            maxLength={64}
            onChange={(event) => setTz(event.target.value)}
            disabled={isSaving}
            required
          />
        </label>
        <label className="memory-field" htmlFor={taskId}>
          <span>Linked task (optional)</span>
          <select
            id={taskId}
            className="intel-select"
            value={linkedTaskId}
            onChange={(event) => setLinkedTaskId(event.target.value)}
            disabled={isSaving}
          >
            <option value="">No linked task</option>
            {tasks
              .filter((task) => task.status !== 'archived')
              .map((task) => (
                <option key={task.id} value={task.id}>
                  {task.title}
                </option>
              ))}
          </select>
        </label>
      </div>
      <label className="memory-field" htmlFor={noteId}>
        <span>Note (optional)</span>
        <textarea
          id={noteId}
          className="memory-textarea"
          value={note}
          rows={2}
          maxLength={2000}
          placeholder="Synthetic example: check unfinished items before planning."
          onChange={(event) => setNote(event.target.value)}
          disabled={isSaving}
        />
      </label>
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
          {isSaving ? 'Saving…' : 'Add reminder'}
        </button>
      </div>
    </form>
  );
}

function BriefingCard({
  briefing,
  title,
}: {
  briefing: Briefing;
  title: string;
}) {
  return (
    <article className="p6-card" aria-label={title}>
      <header className="p6-card-head">
        <div>
          <p className="eyebrow">{title}</p>
          <h3>{formatDateTime(briefing.generated_at)}</h3>
        </div>
        <span className="badge">{briefing.timezone}</span>
      </header>
      <p className="p6-summary-copy">{briefing.summary}</p>
      <dl className="p6-stats">
        <div>
          <dt>Active tasks</dt>
          <dd>{briefing.counts.active_tasks}</dd>
        </div>
        <div>
          <dt>Overdue tasks</dt>
          <dd>{briefing.counts.overdue_tasks}</dd>
        </div>
        <div>
          <dt>Due in period</dt>
          <dd>{briefing.counts.due_in_period}</dd>
        </div>
        <div>
          <dt>Completed in period</dt>
          <dd>{briefing.counts.completed_in_period}</dd>
        </div>
        <div>
          <dt>Upcoming reminders</dt>
          <dd>{briefing.counts.upcoming_reminders}</dd>
        </div>
        <div>
          <dt>Overdue reminders</dt>
          <dd>{briefing.counts.overdue_reminders}</dd>
        </div>
      </dl>
      {briefing.overdue_tasks.length > 0 && (
        <div className="p6-mini-list">
          <strong>Overdue tasks</strong>
          <ul>
            {briefing.overdue_tasks.map((task) => (
              <li key={task.id}>
                {task.title} — due {formatDateTime(task.due_at)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {briefing.tasks_due.length > 0 && (
        <div className="p6-mini-list">
          <strong>Tasks due</strong>
          <ul>
            {briefing.tasks_due.map((task) => (
              <li key={task.id}>
                {task.title} — due {formatDateTime(task.due_at)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {briefing.overdue_reminders.length > 0 && (
        <div className="p6-mini-list">
          <strong>Overdue reminders</strong>
          <ul>
            {briefing.overdue_reminders.map((reminder) => (
              <li key={reminder.id}>
                {reminder.title} — {formatDateTime(reminder.remind_at)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </article>
  );
}

export function TasksPage({
  tasks,
  total,
  status,
  error,
  filters,
  actionError,
  isSavingTask,
  taskBusyId,
  reminders,
  reminderTotal,
  reminderStatus,
  reminderError,
  isSavingReminder,
  reminderBusyId,
  dailyBriefing,
  weeklyBriefing,
  briefingStatus,
  briefingError,
  timezone,
  focusNewTaskNonce,
  onFiltersChange,
  onRefreshTasks,
  onRefreshReminders,
  onRefreshBriefings,
  onClearActionError,
  onCreateTask,
  onUpdateTask,
  onCompleteTask,
  onArchiveTask,
  onCreateReminder,
  onCancelReminder,
}: TasksPageProps) {
  const searchId = useId();
  const statusFilterId = useId();
  const priorityFilterId = useId();
  const [searchText, setSearchText] = useState(filters.query);
  const [editingTaskId, setEditingTaskId] = useState<string | null>(null);
  const [confirmArchiveId, setConfirmArchiveId] = useState<string | null>(null);
  const [confirmCancelId, setConfirmCancelId] = useState<string | null>(null);

  useEffect(() => {
    if (!focusNewTaskNonce) {
      return;
    }
    const heading = document.getElementById('task-create-heading');
    const section = heading?.closest('section');
    section?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
    section?.querySelector<HTMLElement>('input, textarea, select')?.focus();
  }, [focusNewTaskNonce]);

  const hasActiveFilters = Boolean(
    filters.query || filters.status || filters.priority,
  );
  const taskById = new Map(tasks.map((item) => [item.id, item]));

  async function handleCreate(values: TaskFormValues): Promise<boolean> {
    const created = await onCreateTask({
      title: values.title,
      description: values.description || undefined,
      priority: values.priority,
      due_at: localInputToIso(values.dueAt),
    });
    return created !== null;
  }

  async function handleUpdate(
    taskId: string,
    values: TaskFormValues,
  ): Promise<boolean> {
    const updated = await onUpdateTask(taskId, {
      title: values.title,
      description: values.description,
      priority: values.priority,
      due_at: localInputToIso(values.dueAt),
    });
    if (updated) {
      setEditingTaskId(null);
      return true;
    }
    return false;
  }

  async function handleCreateReminder(
    values: ReminderFormValues,
  ): Promise<boolean> {
    const iso = localInputToIso(values.remindAt);
    if (!iso) {
      return false;
    }
    const created = await onCreateReminder({
      title: values.title,
      note: values.note || undefined,
      remind_at: iso,
      timezone: values.timezone,
      recurrence: values.recurrence,
      task_id: values.taskId || null,
    });
    return created !== null;
  }

  return (
    <section
      className="intelligence-view content-page p6-page"
      aria-labelledby="tasks-heading"
    >
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Personal productivity</p>
            <h1 id="tasks-heading">Tasks and reminders</h1>
            <p className="intelligence-lede">
              Manage persisted tasks, timezone-aware reminders and briefings. Every
              change is stored in SQLite after validation.
            </p>
          </div>
          <div className="memory-header-actions">
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshTasks}
            >
              <RefreshIcon size={14} />
              Refresh tasks
            </button>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshReminders}
            >
              <RefreshIcon size={14} />
              Refresh reminders
            </button>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshBriefings}
            >
              <RefreshIcon size={14} />
              Refresh briefings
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
              aria-label="Dismiss action error"
            >
              <CloseIcon size={15} />
            </button>
          </div>
        )}

        <section
          className="intel-section"
          aria-labelledby="briefings-heading"
        >
          <header className="intel-section-head">
            <h2 id="briefings-heading">Briefings</h2>
            <p>
              Daily and weekly summaries computed in your timezone ({timezone}).
            </p>
          </header>

          {briefingStatus === 'loading' && !dailyBriefing && !weeklyBriefing && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading briefings"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {briefingStatus === 'error' && !dailyBriefing && !weeklyBriefing && (
            <InlineError
              title="Could not load briefings"
              message={briefingError ?? 'Try again in a moment.'}
              onRetry={onRefreshBriefings}
            />
          )}

          {(dailyBriefing || weeklyBriefing) && (
            <div className="p6-grid p6-grid--two">
              {dailyBriefing && (
                <BriefingCard briefing={dailyBriefing} title="Daily briefing" />
              )}
              {weeklyBriefing && (
                <BriefingCard
                  briefing={weeklyBriefing}
                  title="Weekly briefing"
                />
              )}
            </div>
          )}
        </section>

        <section className="intel-section" aria-labelledby="task-create-heading">
          <header className="intel-section-head">
            <h2 id="task-create-heading">New task</h2>
            <p>
              Add a task with an optional due date. Due dates include an explicit
              timezone offset when saved.
            </p>
          </header>
          <TaskForm
            submitLabel="Add task"
            isSaving={isSavingTask}
            onSubmit={handleCreate}
          />
        </section>

        <section className="intel-section" aria-labelledby="task-list-heading">
          <header className="intel-section-head">
            <h2 id="task-list-heading">Tasks</h2>
            <p>
              {total} {total === 1 ? 'task' : 'tasks'} match the current filters.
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
              <label
                className="memory-field memory-field--search"
                htmlFor={searchId}
              >
                <span>Search tasks</span>
                <input
                  id={searchId}
                  className="memory-input"
                  type="search"
                  value={searchText}
                  maxLength={200}
                  placeholder="Search task titles and descriptions"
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
                    onFiltersChange({ query: '', status: '', priority: '' });
                  }}
                  disabled={!hasActiveFilters && !searchText}
                >
                  Clear filters
                </button>
              </div>
            </div>
            <div className="memory-filter-grid">
              <label className="memory-field" htmlFor={statusFilterId}>
                <span>Status filter</span>
                <select
                  id={statusFilterId}
                  className="intel-select"
                  value={filters.status}
                  onChange={(event) =>
                    onFiltersChange({
                      status: event.target.value as TaskStatus | '',
                    })
                  }
                >
                  <option value="">All statuses</option>
                  {TASK_STATUS_OPTIONS.map((option) => (
                    <option key={option} value={option}>
                      {TASK_STATUS_LABELS[option]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="memory-field" htmlFor={priorityFilterId}>
                <span>Priority filter</span>
                <select
                  id={priorityFilterId}
                  className="intel-select"
                  value={filters.priority}
                  onChange={(event) =>
                    onFiltersChange({
                      priority: event.target.value as TaskPriority | '',
                    })
                  }
                >
                  <option value="">All priorities</option>
                  {TASK_PRIORITY_OPTIONS.map((option) => (
                    <option key={option} value={option}>
                      {TASK_PRIORITY_LABELS[option]}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </form>

          {status === 'loading' && tasks.length === 0 && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading tasks"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {status === 'error' && tasks.length === 0 && (
            <InlineError
              title="Could not load tasks"
              message={error ?? 'Try again in a moment.'}
              onRetry={onRefreshTasks}
            />
          )}

          {status === 'error' && tasks.length > 0 && error && (
            <NoticeBanner
              tone="warning"
              title="Could not refresh tasks"
              message={error}
              actionLabel="Retry"
              onAction={onRefreshTasks}
            />
          )}

          {status === 'ready' && tasks.length === 0 && (
            <InlineEmpty
              icon={<TaskIcon size={20} />}
              title="No tasks found"
              description={
                hasActiveFilters
                  ? 'Try clearing or changing the task filters.'
                  : 'Add a task above to start planning your work.'
              }
            />
          )}

          {tasks.length > 0 && (
            <div className="p6-list">
              {tasks.map((task) => {
                const isEditing = editingTaskId === task.id;
                const isBusy = taskBusyId === task.id;
                const isArchived = task.status === 'archived';
                return (
                  <article
                    key={task.id}
                    className="p6-card"
                    aria-label={`Task: ${task.title}`}
                  >
                    {isEditing ? (
                      <TaskForm
                        initial={task}
                        submitLabel="Save task"
                        isSaving={isSavingTask}
                        onSubmit={(values) => handleUpdate(task.id, values)}
                        onCancel={() => setEditingTaskId(null)}
                      />
                    ) : (
                      <>
                        <div className="p6-card-head">
                          <div>
                            <h3>{task.title}</h3>
                            {task.description && (
                              <p className="p6-card-copy">
                                {task.description}
                              </p>
                            )}
                          </div>
                          <div className="badge-row">
                            <span
                              className={`badge ${
                                task.status === 'done'
                                  ? 'badge--ok'
                                  : task.status === 'archived'
                                    ? 'badge--warning'
                                    : 'badge--accent'
                              }`}
                            >
                              {TASK_STATUS_LABELS[task.status]}
                            </span>
                            <span className="badge">
                              {TASK_PRIORITY_LABELS[task.priority]} priority
                            </span>
                          </div>
                        </div>
                        <div className="p6-card-meta">
                          <span>Due: {formatDateTime(task.due_at)}</span>
                          <span>Source: {task.source}</span>
                          <span>Updated: {formatDateTime(task.updated_at)}</span>
                        </div>
                        {confirmArchiveId === task.id ? (
                          <div className="memory-confirm" role="alert">
                            <AlertIcon size={18} />
                            <div>
                              <h3>Archive this task?</h3>
                              <p>
                                Archived tasks cannot be edited, completed or
                                restored. “{task.title}” will be kept only as an
                                archived record.
                              </p>
                              <div className="memory-form-actions">
                                <button
                                  type="button"
                                  className="button button--small button--danger"
                                  onClick={() => {
                                    setConfirmArchiveId(null);
                                    void onArchiveTask(task.id);
                                  }}
                                  disabled={isBusy}
                                >
                                  {isBusy ? 'Archiving…' : 'Confirm archive'}
                                </button>
                                <button
                                  type="button"
                                  className="button button--small button--quiet"
                                  onClick={() => setConfirmArchiveId(null)}
                                  disabled={isBusy}
                                >
                                  Cancel
                                </button>
                              </div>
                            </div>
                          </div>
                        ) : (
                          <div className="p6-card-actions">
                            {!isArchived && task.status !== 'done' && (
                              <button
                                type="button"
                                className="button button--small button--primary"
                                onClick={() => void onCompleteTask(task.id)}
                                disabled={isBusy}
                              >
                                <CheckIcon size={14} />
                                {isBusy ? 'Working…' : 'Complete'}
                              </button>
                            )}
                            {task.status === 'open' && (
                              <button
                                type="button"
                                className="button button--small"
                                onClick={() =>
                                  void onUpdateTask(task.id, {
                                    status: 'in_progress',
                                  })
                                }
                                disabled={isBusy || isSavingTask}
                              >
                                Start
                              </button>
                            )}
                            {task.status === 'in_progress' && (
                              <button
                                type="button"
                                className="button button--small"
                                onClick={() =>
                                  void onUpdateTask(task.id, { status: 'open' })
                                }
                                disabled={isBusy || isSavingTask}
                              >
                                Reopen
                              </button>
                            )}
                            {!isArchived && (
                              <button
                                type="button"
                                className="button button--small"
                                onClick={() => setEditingTaskId(task.id)}
                                disabled={isBusy || isSavingTask}
                              >
                                Edit
                              </button>
                            )}
                            {!isArchived && (
                              <button
                                type="button"
                                className="button button--small button--danger"
                                onClick={() => setConfirmArchiveId(task.id)}
                                disabled={isBusy}
                              >
                                Archive
                              </button>
                            )}
                          </div>
                        )}
                      </>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>

        <section
          className="intel-section"
          aria-labelledby="reminder-create-heading"
        >
          <header className="intel-section-head">
            <h2 id="reminder-create-heading">New reminder</h2>
            <p>
              Reminders are stored with an explicit timezone and delivered once
              per scheduled time by the backend scheduler.
            </p>
          </header>
          <ReminderForm
            timezone={timezone}
            tasks={tasks}
            isSaving={isSavingReminder}
            onSubmit={handleCreateReminder}
          />
        </section>

        <section
          className="intel-section"
          aria-labelledby="reminder-list-heading"
        >
          <header className="intel-section-head">
            <h2 id="reminder-list-heading">Reminders</h2>
            <p>
              {reminderTotal}{' '}
              {reminderTotal === 1 ? 'reminder' : 'reminders'} stored. Pending
              reminders can be cancelled before delivery.
            </p>
          </header>

          {reminderStatus === 'loading' && reminders.length === 0 && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading reminders"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {reminderStatus === 'error' && reminders.length === 0 && (
            <InlineError
              title="Could not load reminders"
              message={reminderError ?? 'Try again in a moment.'}
              onRetry={onRefreshReminders}
            />
          )}

          {reminderStatus === 'error' && reminders.length > 0 && reminderError && (
            <NoticeBanner
              tone="warning"
              title="Could not refresh reminders"
              message={reminderError}
              actionLabel="Retry"
              onAction={onRefreshReminders}
            />
          )}

          {reminderStatus === 'ready' && reminders.length === 0 && (
            <InlineEmpty
              icon={<CalendarIcon size={20} />}
              title="No reminders yet"
              description="Add a reminder above to schedule a one-time or recurring notice."
            />
          )}

          {reminders.length > 0 && (
            <div className="p6-list">
              {reminders.map((reminder) => {
                const isBusy = reminderBusyId === reminder.id;
                const linkedTask = reminder.task_id
                  ? taskById.get(reminder.task_id) ?? null
                  : null;
                return (
                  <article
                    key={reminder.id}
                    className="p6-card"
                    aria-label={`Reminder: ${reminder.title}`}
                  >
                    <div className="p6-card-head">
                      <div>
                        <h3>{reminder.title}</h3>
                        {reminder.note && (
                          <p className="p6-card-copy">{reminder.note}</p>
                        )}
                      </div>
                      <div className="badge-row">
                        <span
                          className={`badge ${
                            reminder.status === 'pending'
                              ? 'badge--accent'
                              : reminder.status === 'delivered'
                                ? 'badge--ok'
                                : 'badge--warning'
                          }`}
                        >
                          {reminder.status}
                        </span>
                        <span className="badge">
                          {
                            REMINDER_RECURRENCE_LABELS[
                              reminder.recurrence
                            ]
                          }
                        </span>
                      </div>
                    </div>
                    <div className="p6-card-meta">
                      <span>
                        Remind at: {formatDateTime(reminder.remind_at)}
                      </span>
                      <span>Timezone: {reminder.timezone}</span>
                      {linkedTask && <span>Linked task: {linkedTask.title}</span>}
                      {reminder.task_id && !linkedTask && (
                        <span>Linked task: {reminder.task_id}</span>
                      )}
                      {reminder.delivered_at && (
                        <span>
                          Delivered: {formatDateTime(reminder.delivered_at)}
                        </span>
                      )}
                    </div>
                    {reminder.status === 'pending' &&
                      (confirmCancelId === reminder.id ? (
                        <div className="memory-confirm" role="alert">
                          <AlertIcon size={18} />
                          <div>
                            <h3>Cancel this reminder?</h3>
                            <p>
                              “{reminder.title}” will not be delivered. This cannot
                              be undone.
                            </p>
                            <div className="memory-form-actions">
                              <button
                                type="button"
                                className="button button--small button--danger"
                                onClick={() => {
                                  setConfirmCancelId(null);
                                  void onCancelReminder(reminder.id);
                                }}
                                disabled={isBusy}
                              >
                                {isBusy ? 'Cancelling…' : 'Confirm cancel'}
                              </button>
                              <button
                                type="button"
                                className="button button--small button--quiet"
                                onClick={() => setConfirmCancelId(null)}
                                disabled={isBusy}
                              >
                                Keep reminder
                              </button>
                            </div>
                          </div>
                        </div>
                      ) : (
                        <div className="p6-card-actions">
                          <button
                            type="button"
                            className="button button--small button--danger"
                            onClick={() => setConfirmCancelId(reminder.id)}
                            disabled={isBusy}
                          >
                            Cancel reminder
                          </button>
                        </div>
                      ))}
                    {reminder.status === 'delivered' && (
                      <p className="memory-form-hint">
                        Delivered reminders cannot be cancelled.
                      </p>
                    )}
                    {reminder.status === 'cancelled' && (
                      <p className="memory-form-hint">
                        This reminder was cancelled and will not be delivered.
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
          )}
          {reminderStatus === 'ready' &&
            reminders.length > 0 &&
            reminderTotal > reminders.length && (
              <p className="memory-form-hint">
                Showing {reminders.length} of {reminderTotal} reminders.
              </p>
            )}
        </section>
      </div>
    </section>
  );
}
