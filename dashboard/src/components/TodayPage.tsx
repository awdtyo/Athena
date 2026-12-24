import type { Briefing, GoogleStatusResponse, Reminder, SearchUsageResponse, SetupChecklist, SetupChecklistItem, SystemStatusResponse, TaskItem } from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { TODAY_COPY, greetingForDate, todayDateLabel } from '../lib/copy';
import {
  CHECKLIST_GROUP_LABELS,
  checklistActionLabel,
  checklistProgressText,
  nextChecklistSteps,
} from '../lib/onboarding';
import {
  clampPercent,
  describeDue,
  formatBytes,
  formatPercent,
  gaugeTone,
} from '../lib/today';
import { InlineEmpty, InlineError } from './Feedback';
import {
  CalendarIcon,
  ClockIcon,
  GoogleIcon,
  PlusIcon,
  ResearchIcon,
  SearchIcon,
  SystemIcon,
  TaskIcon,
} from './Icons';

interface TodayPageProps {
  timezone: string;
  dailyBriefing: Briefing | null;
  briefingStatus: LoadStatus;
  briefingError: string | null;
  tasks: TaskItem[];
  taskStatus: LoadStatus;
  taskError: string | null;
  reminders: Reminder[];
  reminderStatus: LoadStatus;
  reminderError: string | null;
  googleStatus: GoogleStatusResponse | null;
  googleLoadStatus: LoadStatus;
  googleError: string | null;
  systemStatus: SystemStatusResponse | null;
  systemLoadStatus: LoadStatus;
  systemError: string | null;
  searchUsage: SearchUsageResponse | null;
  searchUsageStatus: LoadStatus;
  searchUsageError: string | null;
  onboardingSupported: boolean;
  onboardingStatus: LoadStatus;
  onboardingError: string | null;
  checklist: SetupChecklist | null;
  checklistBusy: boolean;
  checklistError: string | null;
  onRefreshOnboarding: () => void;
  onChecklistAction: (item: SetupChecklistItem) => void;
  onDismissChecklist: () => void;
  onCompleteOnboarding: () => void;
  onOpenSettings: () => void;
  onRefreshBriefings: () => void;
  onRefreshTasks: () => void;
  onRefreshReminders: () => void;
  onRefreshGoogle: () => void;
  onRefreshSystem: () => void;
  onRefreshSearchUsage: () => void;
  onNewConversation: () => void;
  onShowTasks: () => void;
  onShowGoogle: () => void;
  onShowResearch: () => void;
  onShowSystem: () => void;
}

function CardSkeleton({ label }: { label: string }) {
  return (
    <div className="today-skeleton" role="status" aria-label={label}>
      <span className="skeleton today-skeleton-line today-skeleton-line--wide" />
      <span className="skeleton today-skeleton-line" />
      <span className="skeleton today-skeleton-line today-skeleton-line--short" />
    </div>
  );
}

function gaugeClass(percent: number | null | undefined): string {
  return `today-gauge today-gauge--${gaugeTone(percent)}`;
}

export function TodayPage({
  timezone,
  dailyBriefing,
  briefingStatus,
  briefingError,
  tasks,
  taskStatus,
  taskError,
  reminders,
  reminderStatus,
  reminderError,
  googleStatus,
  googleLoadStatus,
  googleError,
  systemStatus,
  systemLoadStatus,
  systemError,
  searchUsage,
  searchUsageStatus,
  searchUsageError,
  onboardingSupported,
  onboardingStatus,
  onboardingError,
  checklist,
  checklistBusy,
  checklistError,
  onRefreshOnboarding,
  onChecklistAction,
  onDismissChecklist,
  onCompleteOnboarding,
  onOpenSettings,
  onRefreshBriefings,
  onRefreshTasks,
  onRefreshReminders,
  onRefreshGoogle,
  onRefreshSystem,
  onRefreshSearchUsage,
  onNewConversation,
  onShowTasks,
  onShowGoogle,
  onShowResearch,
  onShowSystem,
}: TodayPageProps) {
  const now = new Date();
  const activeTasks = tasks
    .filter((task) => task.status === 'open' || task.status === 'in_progress')
    .filter((task) => task.due_at !== null)
    .sort((a, b) => (a.due_at ?? '').localeCompare(b.due_at ?? ''));
  const pendingReminders = reminders
    .filter((reminder) => reminder.status === 'pending')
    .sort((a, b) => a.remind_at.localeCompare(b.remind_at));
  const configuredProviders =
    searchUsage?.providers.filter((provider) => provider.configured) ?? [];
  const readyServices =
    googleStatus?.services.filter((service) => service.read_available && service.consent_granted) ??
    [];
  const rootDisk =
    systemStatus?.disks.find((disk) => disk.id === 'root' && disk.available) ??
    systemStatus?.disks.find((disk) => disk.available) ??
    null;

  const tasksLoading = taskStatus === 'loading' || taskStatus === 'idle';
  const remindersLoading = reminderStatus === 'loading' || reminderStatus === 'idle';
  const briefingLoading = briefingStatus === 'loading' || briefingStatus === 'idle';
  const googleLoading = googleLoadStatus === 'loading' || googleLoadStatus === 'idle';
  const systemLoading = systemLoadStatus === 'loading' || systemLoadStatus === 'idle';
  const usageLoading = searchUsageStatus === 'loading' || searchUsageStatus === 'idle';

  const onboardingLoading =
    onboardingStatus === 'loading' || onboardingStatus === 'idle';
  const onboardingVisible =
    onboardingSupported &&
    (checklist
      ? !checklist.dismissed &&
        !checklist.onboarding_completed &&
        checklist.items.length > 0
      : onboardingLoading || onboardingStatus === 'error');
  const progressPercent = checklist?.total_count
    ? clampPercent((checklist.completed_count / checklist.total_count) * 100)
    : 0;
  const progressText = checklist ? checklistProgressText(checklist) : '';
  const nextSteps = checklist ? nextChecklistSteps(checklist.items, 3) : [];

  return (
    <div className="today-view">
      <div className="today-inner">
        <header className="today-hero">
          <div className="today-hero-copy">
            <p className="eyebrow">{todayDateLabel(now)}</p>
            <h1>{greetingForDate(now)}</h1>
            <p className="today-lede">{TODAY_COPY.greetingSubline}</p>
          </div>
          <div className="today-actions">
            <button
              type="button"
              className="button button--primary"
              onClick={onNewConversation}
            >
              <PlusIcon size={16} />
              New conversation
            </button>
            <button type="button" className="button" onClick={onShowTasks}>
              <TaskIcon size={16} />
              View tasks
            </button>
          </div>
        </header>

        {onboardingVisible && (
          <section
            className="today-card today-onboarding"
            aria-labelledby="today-onboarding-title"
          >
            {!checklist ? (
              <>
                <div className="today-card-head">
                  <div>
                    <p className="eyebrow">First-run setup</p>
                    <h2 id="today-onboarding-title">Finish setting up Athena</h2>
                  </div>
                </div>
                {onboardingStatus === 'error' ? (
                  <InlineError
                    title="Could not load setup checklist"
                    message={onboardingError ?? 'Try again in a moment.'}
                    onRetry={onRefreshOnboarding}
                  />
                ) : (
                  <CardSkeleton label="Loading setup checklist" />
                )}
              </>
            ) : checklist.ready ? (
              <>
                <div className="today-onboarding-head">
                  <div>
                    <p className="eyebrow">First-run setup</p>
                    <h2 id="today-onboarding-title">
                      You’re ready to use Athena
                    </h2>
                  </div>
                  <span className="today-onboarding-progress-text">
                    {progressText}
                  </span>
                </div>
                <div
                  className="today-progress"
                  role="progressbar"
                  aria-label="Setup progress"
                  aria-valuemin={0}
                  aria-valuemax={checklist.total_count}
                  aria-valuenow={checklist.completed_count}
                  aria-valuetext={progressText}
                >
                  <span style={{ width: `${progressPercent}%` }} />
                </div>
                <p className="today-onboarding-lede">
                  Required steps are complete. Finish optional suggestions now, or
                  start using Athena and come back to them anytime.
                </p>
                {nextSteps.length > 0 && (
                  <ul
                    className="today-onboarding-steps"
                    aria-label="Optional setup suggestions"
                  >
                    {nextSteps.map((item) => (
                      <li key={item.id} className="today-onboarding-step">
                        <div className="today-onboarding-step-copy">
                          <span className="today-onboarding-step-label">
                            {item.label}
                            <span className="today-onboarding-group">
                              {CHECKLIST_GROUP_LABELS[item.group]}
                            </span>
                          </span>
                          <span className="today-onboarding-step-detail">
                            {item.description}
                          </span>
                        </div>
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => onChecklistAction(item)}
                        >
                          {checklistActionLabel(item)}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="today-onboarding-foot">
                  <button
                    type="button"
                    className="button button--small button--quiet"
                    onClick={onOpenSettings}
                  >
                    Open settings
                  </button>
                  <button
                    type="button"
                    className="button button--small button--primary"
                    disabled={checklistBusy}
                    onClick={onCompleteOnboarding}
                  >
                    {checklistBusy ? 'Finishing…' : 'Done'}
                  </button>
                </div>
              </>
            ) : (
              <>
                <div className="today-onboarding-head">
                  <div>
                    <p className="eyebrow">First-run setup</p>
                    <h2 id="today-onboarding-title">Finish setting up Athena</h2>
                  </div>
                  <span className="today-onboarding-progress-text">
                    {progressText}
                  </span>
                </div>
                <div
                  className="today-progress"
                  role="progressbar"
                  aria-label="Setup progress"
                  aria-valuemin={0}
                  aria-valuemax={checklist.total_count}
                  aria-valuenow={checklist.completed_count}
                  aria-valuetext={progressText}
                >
                  <span style={{ width: `${progressPercent}%` }} />
                </div>
                <p className="today-onboarding-lede">
                  Complete the required steps to get Athena ready. Recommended and
                  optional steps can be skipped.
                </p>
                {nextSteps.length > 0 && (
                  <ul
                    className="today-onboarding-steps"
                    aria-label="Next setup steps"
                  >
                    {nextSteps.map((item) => (
                      <li key={item.id} className="today-onboarding-step">
                        <div className="today-onboarding-step-copy">
                          <span className="today-onboarding-step-label">
                            {item.label}
                            <span className="today-onboarding-group">
                              {CHECKLIST_GROUP_LABELS[item.group]}
                            </span>
                          </span>
                          <span className="today-onboarding-step-detail">
                            {item.description}
                          </span>
                          <span className="today-onboarding-step-meta">
                            {item.detail}
                          </span>
                        </div>
                        <button
                          type="button"
                          className="button button--small button--primary"
                          onClick={() => onChecklistAction(item)}
                        >
                          {checklistActionLabel(item)}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="today-onboarding-foot">
                  <button
                    type="button"
                    className="button button--small button--quiet"
                    onClick={onOpenSettings}
                  >
                    Open settings
                  </button>
                  <button
                    type="button"
                    className="button button--small"
                    disabled={checklistBusy}
                    onClick={onDismissChecklist}
                  >
                    Dismiss
                  </button>
                </div>
              </>
            )}
            {checklistError && (
              <p className="settings-error" role="alert">
                {checklistError}
              </p>
            )}
          </section>
        )}

        <div className="today-grid">
          <section
            className="today-card today-card--briefing"
            aria-labelledby="today-briefing-title"
          >
            <div className="today-card-head">
              <div>
                <p className="eyebrow">Daily briefing</p>
                <h2 id="today-briefing-title">The day ahead</h2>
              </div>
              <button
                type="button"
                className="button button--small button--quiet"
                onClick={onRefreshBriefings}
              >
                Refresh
              </button>
            </div>
            {briefingLoading ? (
              <CardSkeleton label="Loading daily briefing" />
            ) : briefingStatus === 'error' ? (
              <InlineError
                title="Could not load the briefing"
                message={briefingError ?? 'Try again in a moment.'}
                onRetry={onRefreshBriefings}
              />
            ) : dailyBriefing ? (
              <>
                <p className="today-briefing-summary">{dailyBriefing.summary}</p>
                <dl className="today-briefing-counts">
                  <div>
                    <dt>Overdue</dt>
                    <dd>{dailyBriefing.counts.overdue_tasks}</dd>
                  </div>
                  <div>
                    <dt>Due today</dt>
                    <dd>{dailyBriefing.counts.due_in_period}</dd>
                  </div>
                  <div>
                    <dt>Active tasks</dt>
                    <dd>{dailyBriefing.counts.active_tasks}</dd>
                  </div>
                  <div>
                    <dt>Reminders</dt>
                    <dd>{dailyBriefing.counts.upcoming_reminders}</dd>
                  </div>
                </dl>
                <p className="today-card-footnote">
                  Prepared for{' '}
                  {dailyBriefing.timezone === timezone
                    ? timezone
                    : `${dailyBriefing.timezone} · ${timezone}`}
                </p>
              </>
            ) : (
              <InlineEmpty
                icon={<CalendarIcon size={20} />}
                title="No briefing yet"
                description={TODAY_COPY.briefingEmpty}
                actionLabel="Prepare briefing"
                onAction={onRefreshBriefings}
              />
            )}
          </section>

          <section className="today-card" aria-labelledby="today-tasks-title">
            <div className="today-card-head">
              <div>
                <p className="eyebrow">Tasks due</p>
                <h2 id="today-tasks-title">
                  {activeTasks.length > 0
                    ? `${activeTasks.length} on the docket`
                    : 'The docket'}
                </h2>
              </div>
              <button
                type="button"
                className="button button--small button--quiet"
                onClick={onRefreshTasks}
              >
                Refresh
              </button>
            </div>
            {tasksLoading ? (
              <CardSkeleton label="Loading tasks" />
            ) : taskStatus === 'error' ? (
              <InlineError
                title="Could not load tasks"
                message={taskError ?? 'Try again in a moment.'}
                onRetry={onRefreshTasks}
              />
            ) : activeTasks.length === 0 ? (
              <InlineEmpty
                icon={<TaskIcon size={20} />}
                title="All clear"
                description={TODAY_COPY.tasksEmpty}
                actionLabel="Open tasks"
                onAction={onShowTasks}
              />
            ) : (
              <ul className="today-list">
                {activeTasks.slice(0, 5).map((task) => {
                  const due = describeDue(task.due_at, now);
                  return (
                    <li key={task.id} className="today-list-item">
                      <span
                        className={`today-priority today-priority--${task.priority}`}
                        aria-hidden="true"
                      />
                      <div className="today-list-copy">
                        <span className="today-list-title">{task.title}</span>
                        <span className={`today-list-meta today-list-meta--${due.tone}`}>
                          {due.label}
                        </span>
                      </div>
                      <span className="today-priority-label">{task.priority}</span>
                    </li>
                  );
                })}
              </ul>
            )}
            {!tasksLoading && activeTasks.length > 5 && (
              <button type="button" className="today-card-link" onClick={onShowTasks}>
                View all {activeTasks.length} tasks
              </button>
            )}
          </section>

          <section className="today-card" aria-labelledby="today-reminders-title">
            <div className="today-card-head">
              <div>
                <p className="eyebrow">Reminders</p>
                <h2 id="today-reminders-title">Gentle nudges</h2>
              </div>
              <button
                type="button"
                className="button button--small button--quiet"
                onClick={onRefreshReminders}
              >
                Refresh
              </button>
            </div>
            {remindersLoading ? (
              <CardSkeleton label="Loading reminders" />
            ) : reminderStatus === 'error' ? (
              <InlineError
                title="Could not load reminders"
                message={reminderError ?? 'Try again in a moment.'}
                onRetry={onRefreshReminders}
              />
            ) : pendingReminders.length === 0 ? (
              <InlineEmpty
                icon={<ClockIcon size={20} />}
                title="Nothing scheduled"
                description={TODAY_COPY.remindersEmpty}
              />
            ) : (
              <ul className="today-list">
                {pendingReminders.slice(0, 5).map((reminder) => {
                  const due = describeDue(reminder.remind_at, now, 'reminder');
                  return (
                    <li key={reminder.id} className="today-list-item">
                      <span className="today-list-icon" aria-hidden="true">
                        <ClockIcon size={15} />
                      </span>
                      <div className="today-list-copy">
                        <span className="today-list-title">{reminder.title}</span>
                        <span className={`today-list-meta today-list-meta--${due.tone}`}>
                          {due.label}
                          {reminder.recurrence !== 'none' ? ` · ${reminder.recurrence}` : ''}
                        </span>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section className="today-card" aria-labelledby="today-google-title">
            <div className="today-card-head">
              <div>
                <p className="eyebrow">Google</p>
                <h2 id="today-google-title">Connected services</h2>
              </div>
              <button
                type="button"
                className="button button--small button--quiet"
                onClick={onRefreshGoogle}
              >
                Refresh
              </button>
            </div>
            {googleLoading ? (
              <CardSkeleton label="Loading Google status" />
            ) : googleLoadStatus === 'error' ? (
              <InlineError
                title="Could not load Google status"
                message={googleError ?? 'Try again in a moment.'}
                onRetry={onRefreshGoogle}
              />
            ) : googleStatus && googleStatus.enabled ? (
              <div className="today-google">
                <span
                  className={`today-status-dot ${
                    googleStatus.connected ? 'is-ready' : 'is-idle'
                  }`}
                  aria-hidden="true"
                />
                <div>
                  <strong>
                    {googleStatus.connected
                      ? (googleStatus.account?.email ?? 'Connected')
                      : 'Not connected'}
                  </strong>
                  <p>
                    {googleStatus.connected
                      ? `${readyServices.length} service${
                          readyServices.length === 1 ? '' : 's'
                        } ready for reading.`
                      : TODAY_COPY.googleDisconnected}
                  </p>
                </div>
              </div>
            ) : (
              <InlineEmpty
                icon={<GoogleIcon size={20} />}
                title="Google is off"
                description={TODAY_COPY.googleDisabled}
                actionLabel="Open Google"
                onAction={onShowGoogle}
              />
            )}
            <button type="button" className="today-card-link" onClick={onShowGoogle}>
              Open Google
            </button>
          </section>

          <section className="today-card" aria-labelledby="today-system-title">
            <div className="today-card-head">
              <div>
                <p className="eyebrow">System</p>
                <h2 id="today-system-title">Vitals</h2>
              </div>
              <button
                type="button"
                className="button button--small button--quiet"
                onClick={onRefreshSystem}
              >
                Refresh
              </button>
            </div>
            {systemLoading ? (
              <CardSkeleton label="Loading system vitals" />
            ) : systemLoadStatus === 'error' ? (
              <InlineError
                title="Could not load system vitals"
                message={systemError ?? 'Try again in a moment.'}
                onRetry={onRefreshSystem}
              />
            ) : systemStatus ? (
              <div className="today-gauges">
                <div className={gaugeClass(systemStatus.cpu.usage_percent)}>
                  <div className="today-gauge-head">
                    <span>CPU</span>
                    <strong>{formatPercent(systemStatus.cpu.usage_percent)}</strong>
                  </div>
                  <div className="today-gauge-track" aria-hidden="true">
                    <span
                      style={{ width: `${clampPercent(systemStatus.cpu.usage_percent)}%` }}
                    />
                  </div>
                </div>
                <div className={gaugeClass(systemStatus.memory.usage_percent)}>
                  <div className="today-gauge-head">
                    <span>Memory</span>
                    <strong>
                      {formatPercent(systemStatus.memory.usage_percent)}
                      {systemStatus.memory.total_bytes
                        ? ` · ${formatBytes(systemStatus.memory.used_bytes)} of ${formatBytes(
                            systemStatus.memory.total_bytes,
                          )}`
                        : ''}
                    </strong>
                  </div>
                  <div className="today-gauge-track" aria-hidden="true">
                    <span
                      style={{ width: `${clampPercent(systemStatus.memory.usage_percent)}%` }}
                    />
                  </div>
                </div>
                <div className={gaugeClass(rootDisk?.usage_percent)}>
                  <div className="today-gauge-head">
                    <span>Disk{rootDisk ? ` (${rootDisk.mount_path})` : ''}</span>
                    <strong>
                      {formatPercent(rootDisk?.usage_percent)}
                      {rootDisk?.free_bytes !== null && rootDisk?.free_bytes !== undefined
                        ? ` · ${formatBytes(rootDisk.free_bytes)} free`
                        : ''}
                    </strong>
                  </div>
                  <div className="today-gauge-track" aria-hidden="true">
                    <span
                      style={{ width: `${clampPercent(rootDisk?.usage_percent)}%` }}
                    />
                  </div>
                </div>
                <div className={gaugeClass(systemStatus.temperature.celsius !== null ? (systemStatus.temperature.celsius / 100) * 100 : null)}>
                  <div className="today-gauge-head">
                    <span>Temperature</span>
                    <strong>
                      {systemStatus.temperature.celsius !== null
                        ? `${systemStatus.temperature.celsius.toFixed(1)}°C`
                        : '—'}
                    </strong>
                  </div>
                  <div className="today-gauge-track" aria-hidden="true">
                    <span
                      style={{
                        width: `${clampPercent(
                          systemStatus.temperature.celsius !== null
                            ? (systemStatus.temperature.celsius / 100) * 100
                            : null,
                        )}%`,
                      }}
                    />
                  </div>
                </div>
              </div>
            ) : (
              <InlineEmpty
                icon={<SystemIcon size={20} />}
                title="No vitals yet"
                description="System status is unavailable at the moment, sir."
                actionLabel="Refresh"
                onAction={onRefreshSystem}
              />
            )}
            <button type="button" className="today-card-link" onClick={onShowSystem}>
              Open system monitor
            </button>
          </section>

          <section className="today-card" aria-labelledby="today-search-title">
            <div className="today-card-head">
              <div>
                <p className="eyebrow">Search</p>
                <h2 id="today-search-title">Research allowance</h2>
              </div>
              <button
                type="button"
                className="button button--small button--quiet"
                onClick={onRefreshSearchUsage}
              >
                Refresh
              </button>
            </div>
            {usageLoading ? (
              <CardSkeleton label="Loading search usage" />
            ) : searchUsageStatus === 'error' ? (
              <InlineError
                title="Could not load search usage"
                message={searchUsageError ?? 'Try again in a moment.'}
                onRetry={onRefreshSearchUsage}
              />
            ) : configuredProviders.length === 0 ? (
              <InlineEmpty
                icon={<SearchIcon size={20} />}
                title="No provider"
                description={TODAY_COPY.searchEmpty}
                actionLabel="Open research"
                onAction={onShowResearch}
              />
            ) : (
              <div className="today-usage-list">
                {configuredProviders.map((provider) => {
                  const budget = provider.budget_monthly;
                  const usedPercent =
                    budget && budget > 0
                      ? (provider.used_month / budget) * 100
                      : null;
                  return (
                    <div className="today-usage" key={provider.name}>
                      <div className="today-usage-head">
                        <strong>{provider.name}</strong>
                        <span>
                          {budget === null
                            ? `${provider.used_day} today · ${provider.used_month} this month`
                            : `${provider.used_month} of ${budget} this month`}
                        </span>
                      </div>
                      {usedPercent !== null && (
                        <div
                          className={gaugeClass(usedPercent)}
                          aria-hidden="true"
                        >
                          <div className="today-gauge-track">
                            <span style={{ width: `${clampPercent(usedPercent)}%` }} />
                          </div>
                        </div>
                      )}
                      {provider.remaining_month !== null && (
                        <p className="today-card-footnote">
                          {provider.remaining_month} searches remaining this month
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
            <button type="button" className="today-card-link" onClick={onShowResearch}>
              <ResearchIcon size={14} />
              Open research
            </button>
          </section>
        </div>
      </div>
    </div>
  );
}
