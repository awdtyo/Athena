import { useEffect, useId, useState } from 'react';
import type { ReactNode } from 'react';
import type {
  DashboardMode,
  SystemBackupsInfo,
  SystemDatabaseInfo,
  SystemDiskInfo,
  SystemStatusResponse,
} from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { fullTimestamp } from '../lib/time';
import { InlineError, NoticeBanner } from './Feedback';
import { AlertIcon, CheckIcon, RefreshIcon, ShieldIcon } from './Icons';

interface SystemPageProps {
  mode: DashboardMode;
  statusInfo: SystemStatusResponse | null;
  status: LoadStatus;
  error: string | null;
  onRefresh: () => void;
}

function formatBytes(value: number | null): string {
  if (value === null || !Number.isFinite(value) || value < 0) {
    return 'Unavailable';
  }
  if (value < 1024) {
    return `${value} B`;
  }
  const units = ['KiB', 'MiB', 'GiB', 'TiB'];
  let amount = value / 1024;
  let index = 0;
  while (amount >= 1024 && index < units.length - 1) {
    amount /= 1024;
    index += 1;
  }
  return `${amount.toFixed(1)} ${units[index]}`;
}

function formatPercent(value: number | null): string {
  if (value === null || !Number.isFinite(value)) {
    return 'Unavailable';
  }
  return `${value.toFixed(1)}%`;
}

function formatDuration(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) {
    return 'Unavailable';
  }
  const total = Math.floor(seconds);
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  if (days > 0) {
    return `${days}d ${hours}h`;
  }
  if (hours > 0) {
    return `${hours}h ${minutes}m`;
  }
  if (minutes > 0) {
    return `${minutes}m`;
  }
  return `${total}s`;
}

function yesNo(value: boolean): string {
  return value ? 'Yes' : 'No';
}

function diskTone(disk: SystemDiskInfo): string {
  if (disk.status === 'ok') {
    return 'badge--ok';
  }
  if (disk.status === 'warning') {
    return 'badge--warning';
  }
  if (disk.status === 'critical') {
    return 'badge--danger';
  }
  return '';
}

function diskStatusLabel(disk: SystemDiskInfo): string {
  switch (disk.status) {
    case 'ok':
      return 'OK';
    case 'warning':
      return 'Warning';
    case 'critical':
      return 'Critical';
    default:
      return 'Unavailable';
  }
}

function backupTone(backups: SystemBackupsInfo): string {
  if (backups.status === 'ok') {
    return 'badge--ok';
  }
  if (backups.status === 'stale' || backups.status === 'missing') {
    return 'badge--warning';
  }
  return '';
}

function backupLabel(backups: SystemBackupsInfo): string {
  switch (backups.status) {
    case 'ok':
      return 'OK';
    case 'stale':
      return 'Stale';
    case 'missing':
      return 'Missing';
    default:
      return 'Unavailable';
  }
}

function databaseTone(database: SystemDatabaseInfo): string {
  if (!database.available) {
    return '';
  }
  if (database.schema_version === database.expected_schema_version) {
    return 'badge--ok';
  }
  return 'badge--warning';
}

function Fact({
  label,
  value,
}: {
  label: string;
  value: ReactNode;
}) {
  return (
    <div className="system-fact">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

export function SystemPage({
  mode,
  statusInfo,
  status,
  error,
  onRefresh,
}: SystemPageProps) {
  const headingId = useId();
  const [nowMs, setNowMs] = useState<number | null>(null);
  const isInitialLoading = status === 'loading' && statusInfo === null;

  useEffect(() => {
    const update = () => setNowMs(Date.now());
    update();
    const timer = window.setInterval(update, 5_000);
    return () => window.clearInterval(timer);
  }, []);

  let isStale = false;
  let ageSeconds: number | null = null;
  if (statusInfo) {
    const generatedMs = Date.parse(statusInfo.generated_at);
    if (Number.isNaN(generatedMs)) {
      isStale = true;
    } else if (nowMs !== null) {
      ageSeconds = Math.max(0, Math.floor((nowMs - generatedMs) / 1000));
      isStale = ageSeconds > statusInfo.stale_after_seconds;
    }
  }

  return (
    <section
      className="intelligence-view p6-page system-view"
      aria-labelledby={headingId}
    >
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Monitoring and reliability</p>
            <h1 id={headingId}>System monitor</h1>
            <p className="intelligence-lede">
              Read-only status for this ATHENA backend and its host. Metrics come
              from local system files and narrow service probes. Missing sensors,
              mounts or commands are shown as unavailable instead of being
              estimated. This page never runs shell commands.
            </p>
          </div>
          <div className="memory-header-actions">
            <button
              type="button"
              className="button button--small"
              onClick={onRefresh}
              disabled={status === 'loading'}
            >
              <RefreshIcon size={14} />
              {status === 'loading' ? 'Refreshing…' : 'Refresh'}
            </button>
          </div>
        </header>

        {mode === 'demo' && (
          <NoticeBanner
            tone="info"
            title="Synthetic demo metrics"
            message="Demo mode shows synthetic host and service readings only. No local system or backend service was contacted."
          />
        )}

        {isInitialLoading && (
          <div
            className="intelligence-loading"
            role="status"
            aria-label="Loading system status"
          >
            <span className="skeleton intelligence-skeleton" />
            <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
          </div>
        )}

        {status === 'error' && statusInfo === null && (
          <InlineError
            title="Could not load system status"
            message={error ?? 'Try again in a moment.'}
            onRetry={onRefresh}
          />
        )}

        {status === 'error' && statusInfo !== null && error && (
          <NoticeBanner
            tone="warning"
            title="Could not refresh system status"
            message={error}
            actionLabel="Retry"
            onAction={onRefresh}
          />
        )}

        {statusInfo && (
          <>
            {isStale && (
              <NoticeBanner
                tone="warning"
                title="System status is stale"
                message="The latest monitoring snapshot is older than its freshness limit. Values below may not reflect the current host state."
                actionLabel="Refresh"
                onAction={onRefresh}
              />
            )}

            <p className="system-freshness" role="status">
              Last updated:{' '}
              {fullTimestamp(statusInfo.generated_at) || statusInfo.generated_at}
              {ageSeconds !== null ? ` (${formatDuration(ageSeconds)} ago)` : ''}
              {isStale ? ' · Stale' : ' · Fresh'}
            </p>

            <section
              className="intel-section"
              aria-labelledby="system-overview-heading"
            >
              <header className="intel-section-head">
                <h2 id="system-overview-heading">Service and backend health</h2>
                <p>
                  Backend readiness, systemd service state, database schema and
                  backup freshness are reported separately so one failing area
                  does not hide another.
                </p>
              </header>

              <div className="system-card-grid">
                <article className="p6-card" aria-label="Backend health">
                  <div className="p6-card-head">
                    <h3>Backend</h3>
                    <span
                      className={`badge ${
                        statusInfo.backend.status === 'ok'
                          ? 'badge--ok'
                          : 'badge--warning'
                      }`}
                    >
                      {statusInfo.backend.status === 'ok' ? 'OK' : 'Degraded'}
                    </span>
                  </div>
                  <dl className="system-facts">
                    <Fact label="Version" value={statusInfo.backend.version} />
                    <Fact
                      label="Uptime"
                      value={formatDuration(statusInfo.backend.uptime_seconds)}
                    />
                    <Fact
                      label="Bind address"
                      value={`${statusInfo.backend.bind_host}:${statusInfo.backend.bind_port}`}
                    />
                    <Fact
                      label="Database check"
                      value={yesNo(statusInfo.backend.database_ok)}
                    />
                    <Fact
                      label="Auth configured"
                      value={yesNo(statusInfo.backend.auth_configured)}
                    />
                    <Fact
                      label="Provider configured"
                      value={yesNo(statusInfo.backend.provider_configured)}
                    />
                    <Fact
                      label="Scheduler enabled"
                      value={yesNo(statusInfo.backend.scheduler_enabled)}
                    />
                  </dl>
                  {statusInfo.backend.reasons.length > 0 && (
                    <p className="system-reason">
                      Reasons: {statusInfo.backend.reasons.join(', ')}
                    </p>
                  )}
                </article>

                <article className="p6-card" aria-label="Service status">
                  <div className="p6-card-head">
                    <h3>Service</h3>
                    {statusInfo.service.available ? (
                      <span
                        className={`badge ${
                          statusInfo.service.active_state === 'active'
                            ? 'badge--ok'
                            : 'badge--warning'
                        }`}
                      >
                        {statusInfo.service.active_state ?? 'unknown'}
                      </span>
                    ) : (
                      <span className="badge">Unavailable</span>
                    )}
                  </div>
                  <p className="system-service-name">
                    <code>{statusInfo.service.name}</code>
                  </p>
                  {statusInfo.service.available ? (
                    <dl className="system-facts">
                      <Fact
                        label="Load state"
                        value={statusInfo.service.load_state ?? 'Unknown'}
                      />
                      <Fact
                        label="Sub state"
                        value={statusInfo.service.sub_state ?? 'Unknown'}
                      />
                      <Fact
                        label="Unit file"
                        value={statusInfo.service.unit_file_state ?? 'Unknown'}
                      />
                      <Fact
                        label="Main PID"
                        value={
                          statusInfo.service.main_pid === null
                            ? 'Unknown'
                            : String(statusInfo.service.main_pid)
                        }
                      />
                      <Fact
                        label="Restarts"
                        value={
                          statusInfo.service.restarts === null
                            ? 'Unknown'
                            : String(statusInfo.service.restarts)
                        }
                      />
                      <Fact
                        label="Active since"
                        value={
                          statusInfo.service.active_enter_timestamp
                            ? fullTimestamp(
                                statusInfo.service.active_enter_timestamp,
                              ) ||
                              statusInfo.service.active_enter_timestamp
                            : 'Unknown'
                        }
                      />
                    </dl>
                  ) : (
                    <p className="system-reason">
                      Unavailable
                      {statusInfo.service.reason
                        ? `: ${statusInfo.service.reason}`
                        : ''}
                    </p>
                  )}
                </article>

                <article className="p6-card" aria-label="Database status">
                  <div className="p6-card-head">
                    <h3>Database</h3>
                    <span className={`badge ${databaseTone(statusInfo.database)}`}>
                      {statusInfo.database.available ? 'Available' : 'Unavailable'}
                    </span>
                  </div>
                  {statusInfo.database.available ? (
                    <dl className="system-facts">
                      <Fact
                        label="Schema version"
                        value={`${statusInfo.database.schema_version ?? 'Unknown'} / ${statusInfo.database.expected_schema_version}`}
                      />
                      <Fact
                        label="Size"
                        value={formatBytes(statusInfo.database.size_bytes)}
                      />
                    </dl>
                  ) : (
                    <p className="system-reason">
                      Unavailable
                      {statusInfo.database.reason
                        ? `: ${statusInfo.database.reason}`
                        : ''}
                    </p>
                  )}
                </article>

                <article className="p6-card" aria-label="Backup status">
                  <div className="p6-card-head">
                    <h3>Backups</h3>
                    <span
                      className={`badge ${backupTone(statusInfo.backups)}`}
                    >
                      {backupLabel(statusInfo.backups)}
                    </span>
                  </div>
                  <dl className="system-facts">
                    <Fact label="Backups kept" value={String(statusInfo.backups.count)} />
                    <Fact
                      label="Stale after"
                      value={`${statusInfo.backups.stale_after_hours}h`}
                    />
                    {statusInfo.backups.latest ? (
                      <>
                        <Fact
                          label="Latest backup"
                          value={statusInfo.backups.latest.name}
                        />
                        <Fact
                          label="Created"
                          value={
                            fullTimestamp(statusInfo.backups.latest.created_at) ||
                            statusInfo.backups.latest.created_at
                          }
                        />
                        <Fact
                          label="Age"
                          value={formatDuration(statusInfo.backups.latest.age_seconds)}
                        />
                        <Fact
                          label="Size"
                          value={formatBytes(statusInfo.backups.latest.size_bytes)}
                        />
                        <Fact
                          label="Checksum sidecar"
                          value={yesNo(
                            statusInfo.backups.latest.checksum_present,
                          )}
                        />
                      </>
                    ) : (
                      <Fact label="Latest backup" value="None" />
                    )}
                  </dl>
                  {statusInfo.backups.reason && (
                    <p className="system-reason">
                      Reason: {statusInfo.backups.reason}
                    </p>
                  )}
                </article>
              </div>
            </section>

            <section
              className="intel-section"
              aria-labelledby="system-resources-heading"
            >
              <header className="intel-section-head">
                <h2 id="system-resources-heading">CPU, memory and storage</h2>
                <p>
                  Host usage is read from <code>/proc</code> and filesystem
                  statistics. Configured mounts are checked for exact mountpoint
                  presence, read-only flags and writability.
                </p>
              </header>

              <div className="system-card-grid">
                <article className="p6-card" aria-label="CPU usage">
                  <div className="p6-card-head">
                    <h3>CPU</h3>
                    <span
                      className={`badge ${
                        statusInfo.cpu.available ? 'badge--ok' : ''
                      }`}
                    >
                      {statusInfo.cpu.available ? 'Available' : 'Unavailable'}
                    </span>
                  </div>
                  {statusInfo.cpu.available ? (
                    <dl className="system-facts">
                      <Fact
                        label="Usage"
                        value={formatPercent(statusInfo.cpu.usage_percent)}
                      />
                      <Fact
                        label="Cores"
                        value={
                          statusInfo.cpu.cores === null
                            ? 'Unknown'
                            : String(statusInfo.cpu.cores)
                        }
                      />
                      <Fact
                        label="Load average"
                        value={
                          statusInfo.cpu.load_average
                            ? statusInfo.cpu.load_average.join(', ')
                            : 'Unavailable'
                        }
                      />
                    </dl>
                  ) : (
                    <p className="system-reason">
                      Unavailable
                      {statusInfo.cpu.reason
                        ? `: ${statusInfo.cpu.reason}`
                        : ''}
                    </p>
                  )}
                </article>

                <article className="p6-card" aria-label="Memory usage">
                  <div className="p6-card-head">
                    <h3>Memory</h3>
                    <span
                      className={`badge ${
                        statusInfo.memory.available ? 'badge--ok' : ''
                      }`}
                    >
                      {statusInfo.memory.available ? 'Available' : 'Unavailable'}
                    </span>
                  </div>
                  {statusInfo.memory.available ? (
                    <dl className="system-facts">
                      <Fact
                        label="Usage"
                        value={formatPercent(statusInfo.memory.usage_percent)}
                      />
                      <Fact
                        label="Used"
                        value={`${formatBytes(statusInfo.memory.used_bytes)} / ${formatBytes(statusInfo.memory.total_bytes)}`}
                      />
                      <Fact
                        label="Available"
                        value={formatBytes(statusInfo.memory.available_bytes)}
                      />
                      <Fact
                        label="Swap"
                        value={
                          statusInfo.memory.swap_total_bytes
                            ? `${formatPercent(statusInfo.memory.swap_usage_percent)} (${formatBytes(statusInfo.memory.swap_used_bytes)} / ${formatBytes(statusInfo.memory.swap_total_bytes)})`
                            : 'Not configured'
                        }
                      />
                    </dl>
                  ) : (
                    <p className="system-reason">
                      Unavailable
                      {statusInfo.memory.reason
                        ? `: ${statusInfo.memory.reason}`
                        : ''}
                    </p>
                  )}
                </article>

                <article className="p6-card" aria-label="Temperature">
                  <div className="p6-card-head">
                    <h3>Temperature</h3>
                    <span
                      className={`badge ${
                        statusInfo.temperature.available ? 'badge--ok' : ''
                      }`}
                    >
                      {statusInfo.temperature.available ? 'Available' : 'Unavailable'}
                    </span>
                  </div>
                  {statusInfo.temperature.available ? (
                    <dl className="system-facts">
                      <Fact
                        label="Reading"
                        value={`${statusInfo.temperature.celsius?.toFixed(1) ?? 'Unknown'} °C`}
                      />
                      <Fact
                        label="Source"
                        value={statusInfo.temperature.source ?? 'Unknown'}
                      />
                    </dl>
                  ) : (
                    <p className="system-reason">
                      Unavailable
                      {statusInfo.temperature.reason
                        ? `: ${statusInfo.temperature.reason}`
                        : ''}
                    </p>
                  )}
                </article>

                <article className="p6-card" aria-label="Throttling">
                  <div className="p6-card-head">
                    <h3>Throttling</h3>
                    <span
                      className={`badge ${
                        !statusInfo.throttling.available
                          ? ''
                          : statusInfo.throttling.current
                            ? 'badge--danger'
                            : statusInfo.throttling.occurred
                              ? 'badge--warning'
                              : 'badge--ok'
                      }`}
                    >
                      {!statusInfo.throttling.available
                        ? 'Unavailable'
                        : statusInfo.throttling.current
                          ? 'Throttling now'
                          : statusInfo.throttling.occurred
                            ? 'Occurred since boot'
                            : 'No throttling'}
                    </span>
                  </div>
                  {statusInfo.throttling.available ? (
                    <dl className="system-facts">
                      <Fact
                        label="Raw reading"
                        value={statusInfo.throttling.raw ?? 'Unknown'}
                      />
                      <Fact
                        label="Flags"
                        value={
                          statusInfo.throttling.flags.length > 0
                            ? statusInfo.throttling.flags.join(', ')
                            : 'None'
                        }
                      />
                    </dl>
                  ) : (
                    <p className="system-reason">
                      Unavailable
                      {statusInfo.throttling.reason
                        ? `: ${statusInfo.throttling.reason}`
                        : ''}
                    </p>
                  )}
                </article>
              </div>

              <div className="system-disk-list">
                {statusInfo.disks.map((disk) => (
                  <article
                    key={disk.id}
                    className="p6-card"
                    aria-label={`Disk: ${disk.label}`}
                  >
                    <div className="p6-card-head">
                      <div>
                        <h3>{disk.label}</h3>
                        <code>{disk.mount_path || 'Not configured'}</code>
                      </div>
                      <span className={`badge ${diskTone(disk)}`}>
                        {diskStatusLabel(disk)}
                      </span>
                    </div>
                    {disk.available ? (
                      <dl className="system-facts system-facts--wide">
                        <Fact
                          label="Usage"
                          value={formatPercent(disk.usage_percent)}
                        />
                        <Fact
                          label="Used"
                          value={`${formatBytes(disk.used_bytes)} / ${formatBytes(disk.total_bytes)}`}
                        />
                        <Fact label="Free" value={formatBytes(disk.free_bytes)} />
                        <Fact label="Exists" value={yesNo(disk.exists)} />
                        <Fact label="Mounted" value={yesNo(disk.mounted)} />
                        <Fact label="Writable" value={yesNo(disk.writable)} />
                      </dl>
                    ) : (
                      <>
                        <dl className="system-facts system-facts--wide">
                          <Fact label="Exists" value={yesNo(disk.exists)} />
                          <Fact label="Mounted" value={yesNo(disk.mounted)} />
                          <Fact label="Writable" value={yesNo(disk.writable)} />
                        </dl>
                        <p className="system-reason">
                          Unavailable
                          {disk.reason ? `: ${disk.reason}` : ''}
                        </p>
                      </>
                    )}
                  </article>
                ))}
              </div>
            </section>

            <section
              className="intel-section"
              aria-labelledby="system-network-heading"
            >
              <header className="intel-section-head">
                <h2 id="system-network-heading">Network and platform</h2>
                <p>
                  Interface states are read locally from <code>/sys/class/net</code>.
                  ATHENA does not probe external hosts from this page.
                </p>
              </header>

              <div className="p6-card">
                <dl className="system-facts system-facts--wide">
                  <Fact
                    label="Platform"
                    value={`${statusInfo.platform.system} / ${statusInfo.platform.machine}`}
                  />
                  <Fact
                    label="Raspberry Pi"
                    value={
                      statusInfo.platform.is_raspberry_pi
                        ? statusInfo.platform.model ?? 'Yes'
                        : 'No'
                    }
                  />
                  <Fact
                    label="Network interfaces"
                    value={
                      statusInfo.network.available
                        ? statusInfo.network.interfaces.length > 0
                          ? statusInfo.network.interfaces
                              .map((item) => `${item.name}: ${item.state}`)
                              .join(', ')
                          : 'None found'
                        : 'Unavailable'
                    }
                  />
                </dl>
                {!statusInfo.network.available && (
                  <p className="system-reason">
                    Network status unavailable
                    {statusInfo.network.reason
                      ? `: ${statusInfo.network.reason}`
                      : ''}
                  </p>
                )}
              </div>
            </section>

            <section
              className="intel-section"
              aria-labelledby="system-wake-word-heading"
            >
              <header className="intel-section-head">
                <h2 id="system-wake-word-heading">Wake word</h2>
                <p>
                  Wake-word detection is an extension point only in this phase.
                  ATHENA is not capturing microphone audio in the background.
                </p>
              </header>

              <div className="p6-card">
                <div className="p6-card-head">
                  <div>
                    <h3>Wake-word runtime</h3>
                    <p className="system-muted">
                      Candidate: <strong>{statusInfo.wake_word.candidate}</strong>
                    </p>
                  </div>
                  <span className="badge badge--warning">
                    {statusInfo.wake_word.listening ? 'Listening' : 'Deferred'}
                  </span>
                </div>
                <dl className="system-facts system-facts--wide">
                  <Fact
                    label="Implemented"
                    value={yesNo(statusInfo.wake_word.implemented)}
                  />
                  <Fact
                    label="Listening"
                    value={yesNo(statusInfo.wake_word.listening)}
                  />
                  <Fact
                    label="Extension point"
                    value={<code>{statusInfo.wake_word.extension_point}</code>}
                  />
                  <Fact
                    label="Evaluation document"
                    value={
                      <code>{statusInfo.wake_word.evaluation_document}</code>
                    }
                  />
                </dl>
                <p className="system-reason">
                  Status: {statusInfo.wake_word.status} ({statusInfo.wake_word.reason})
                </p>
              </div>
            </section>

            <section
              className="intel-section"
              aria-labelledby="system-restart-heading"
            >
              <header className="intel-section-head">
                <h2 id="system-restart-heading">Service restart</h2>
                <p>
                  Dashboard-triggered restarts are disabled by default. The
                  backend restart endpoint always refuses and never executes a
                  shell command.
                </p>
              </header>

              <div className="p6-card system-restart-card">
                <div className="memory-distinction-icon" aria-hidden="true">
                  <ShieldIcon size={20} />
                </div>
                <div className="system-restart-copy">
                  <div className="p6-card-head">
                    <h3>Manual SSH restart only</h3>
                    <span className="badge badge--warning">
                      Disabled ({statusInfo.restart.reason})
                    </span>
                  </div>
                  <p className="system-muted">
                    Run this command yourself on the ATHENA host when a restart
                    is needed:
                  </p>
                  <pre className="system-command">
                    <code>{statusInfo.restart.manual_command}</code>
                  </pre>
                  <p className="system-reason">
                    <AlertIcon size={14} /> Restart allowed:{' '}
                    {yesNo(statusInfo.restart.allowed)}. No restart button is
                    offered here.
                  </p>
                </div>
              </div>
            </section>

            <p className="system-footnote">
              <CheckIcon size={14} /> Monitoring is read-only. Disk warnings and
              safe shutdown steps are documented in{' '}
              <code>docs/pi-deployment.md</code>.
            </p>
          </>
        )}
      </div>
    </section>
  );
}
