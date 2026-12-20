import { useId, useState } from 'react';
import type {
  GoogleAuditAction,
  GoogleCheckResult,
  GoogleServiceId,
  GoogleServiceState,
  GoogleServiceStatus,
  GoogleStatusResponse,
} from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { fullTimestamp } from '../lib/time';
import { InlineEmpty, InlineError, NoticeBanner } from './Feedback';
import {
  AlertIcon,
  CheckIcon,
  CloseIcon,
  ExternalLinkIcon,
  GoogleIcon,
  RefreshIcon,
  ShieldIcon,
} from './Icons';

interface GooglePageProps {
  statusInfo: GoogleStatusResponse | null;
  status: LoadStatus;
  error: string | null;
  actionError: string | null;
  notice: string | null;
  audit: GoogleAuditAction[];
  auditTotal: number;
  auditStatus: LoadStatus;
  auditError: string | null;
  isStartingOAuth: boolean;
  isDisconnecting: boolean;
  consentBusyService: GoogleServiceId | null;
  checkBusyService: GoogleServiceId | null;
  checkResults: Partial<Record<GoogleServiceId, GoogleCheckResult>>;
  onRefresh: () => void;
  onConnect: () => Promise<boolean>;
  onDisconnect: () => Promise<boolean>;
  onToggleConsent: (service: GoogleServiceId, granted: boolean) => Promise<boolean>;
  onCheckService: (service: GoogleServiceId) => Promise<GoogleCheckResult | null>;
  onClearActionError: () => void;
  onDismissNotice: () => void;
}

const SERVICE_STATE_LABELS: Record<GoogleServiceState, string> = {
  not_configured: 'Not configured',
  disabled: 'Disabled',
  not_connected: 'Not connected',
  needs_consent: 'Needs consent',
  needs_scope: 'Needs scope',
  ready: 'Ready',
};

const SERVICE_STATE_TONES: Record<GoogleServiceState, string> = {
  not_configured: 'badge--warning',
  disabled: '',
  not_connected: 'badge--warning',
  needs_consent: 'badge--warning',
  needs_scope: 'badge--warning',
  ready: 'badge--ok',
};

function scopeDescription(
  scope: string,
  descriptions: Record<string, string>,
): string {
  return descriptions[scope] ?? 'Granted by the connected account or required by a feature.';
}

function metadataEntries(metadata: Record<string, unknown>): Array<[string, string]> {
  return Object.entries(metadata)
    .filter(([, value]) => value !== null && value !== undefined && value !== '')
    .map(([key, value]) => [
      key,
      typeof value === 'string' ? value : JSON.stringify(value),
    ]);
}

function ServiceCard({
  service,
  statusInfo,
  consentBusy,
  checkBusy,
  checkResult,
  onToggleConsent,
  onCheck,
}: {
  service: GoogleServiceStatus;
  statusInfo: GoogleStatusResponse;
  consentBusy: boolean;
  checkBusy: boolean;
  checkResult: GoogleCheckResult | null;
  onToggleConsent: (service: GoogleServiceId, granted: boolean) => void;
  onCheck: (service: GoogleServiceId) => void;
}) {
  const featuresById = new Map(
    statusInfo.write_features.map((feature) => [feature.id, feature]),
  );
  const anyWriteEnabled = service.write_features.some((feature) => feature.enabled);
  const consentRelevant = service.read_enabled || anyWriteEnabled;

  return (
    <article
      className="google-service-card"
      aria-label={`Google service: ${service.name}`}
    >
      <header className="google-service-head">
        <div>
          <div className="google-service-title-row">
            <h3>{service.name}</h3>
            <span className={`badge ${SERVICE_STATE_TONES[service.state]}`}>
              {SERVICE_STATE_LABELS[service.state]}
            </span>
            <span className="badge">
              {service.read_enabled ? 'Read enabled' : 'Read disabled'}
            </span>
            {service.consent_required && (
              <span
                className={`badge ${service.consent_granted ? 'badge--ok' : 'badge--warning'}`}
              >
                {service.consent_granted ? 'Consent granted' : 'Consent required'}
              </span>
            )}
          </div>
          <p className="google-service-limitation">{service.limitation}</p>
        </div>
        <button
          type="button"
          className="button button--small"
          onClick={() => onCheck(service.id)}
          disabled={!service.read_available || checkBusy}
          title={
            service.read_available
              ? `Run a minimal read-only ${service.name} check`
              : 'Enable read access, consent and scopes before checking this service.'
          }
        >
          {checkBusy ? 'Checking…' : `Check ${service.name}`}
        </button>
      </header>

      <div className="google-service-block">
        <h4>Read scopes</h4>
        {service.read_enabled ? (
          <ul className="google-scope-list google-scope-list--compact">
            {service.read_scopes.map((scope, index) => {
              const missing = service.missing_read_scopes.includes(scope);
              return (
                <li key={scope} className="google-scope-item">
                  <div className="google-scope-copy">
                    <span>{service.read_scope_descriptions[index] ?? scope}</span>
                    <code>{scope}</code>
                  </div>
                  <span className={`badge ${missing ? 'badge--warning' : 'badge--ok'}`}>
                    {missing ? 'Missing' : 'Granted'}
                  </span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="google-muted">
            Read access for {service.name} is not enabled in backend configuration.
            It requires the read scope{service.read_scopes.length === 1 ? '' : 's'}{' '}
            below and an explicit config opt-in.
          </p>
        )}
      </div>

      <div className="google-service-block">
        <h4>Write features (disabled by default)</h4>
        {service.write_features.length === 0 ? (
          <p className="google-muted">
            No write feature exists for this service. ATHENA keeps Classroom
            read-only and never submits coursework or alters grades or records.
          </p>
        ) : (
          <ul className="google-write-list">
            {service.write_features.map((summary) => {
              const feature = featuresById.get(summary.id);
              return (
                <li key={summary.id} className="google-write-item">
                  <div className="google-write-head">
                    <div>
                      <strong>
                        {feature?.description ?? summary.id}
                      </strong>
                      <span className="google-muted"> ({summary.id})</span>
                    </div>
                    <div className="badge-row">
                      <span
                        className={`badge ${summary.enabled ? 'badge--accent' : ''}`}
                      >
                        {summary.enabled ? 'Enabled in config' : 'Disabled'}
                      </span>
                      {summary.requires_approval && (
                        <span className="badge badge--warning">
                          Exact approval required
                        </span>
                      )}
                      <span
                        className={`badge ${feature?.available ? 'badge--ok' : ''}`}
                      >
                        {feature?.available ? 'Available' : 'Not available'}
                      </span>
                    </div>
                  </div>
                  <ul className="google-write-scopes">
                    {summary.scopes.map((scope, index) => (
                      <li key={scope}>
                        <span>
                          {summary.scope_descriptions[index] ??
                            scopeDescription(scope, statusInfo.scope_descriptions)}
                        </span>
                        <code>{scope}</code>
                        <span
                          className={`badge ${
                            summary.missing_scopes.includes(scope)
                              ? ''
                              : 'badge--ok'
                          }`}
                        >
                          {summary.missing_scopes.includes(scope)
                            ? 'Not granted'
                            : 'Granted'}
                        </span>
                      </li>
                    ))}
                  </ul>
                  {summary.id === 'drive_organize' && (
                    <p className="google-muted">
                      Drive file deletion is{' '}
                      <strong>
                        {statusInfo.drive_delete_enabled ? 'enabled' : 'disabled'}
                      </strong>
                      . Even when enabled, deletion stays behind{' '}
                      <code>drive_organize</code>, the delete gate and exact
                      confirmation.
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {statusInfo.consent_required && (
        <div className="google-consent-row">
          <div>
            <strong>Data-sharing consent for {service.name}</strong>
            <p className="google-muted">
              {service.consent_granted
                ? 'Granted. ATHENA may read this service when enabled, connected and scoped. Only relevant data is sent to the configured model provider.'
                : 'Not granted. Tools for this service stay hidden and denied until you explicitly grant consent.'}
              {!consentRelevant && ' Consent applies only if this service is later enabled.'}
            </p>
          </div>
          <button
            type="button"
            className={`button button--small ${
              service.consent_granted ? 'button--quiet' : ''
            }`}
            onClick={() =>
              onToggleConsent(service.id, !service.consent_granted)
            }
            disabled={consentBusy}
          >
            {consentBusy
              ? 'Saving…'
              : service.consent_granted
                ? `Withdraw ${service.name} consent`
                : `Grant ${service.name} consent`}
          </button>
        </div>
      )}

      {checkResult && (
        <p
          className={`google-check-result ${
            checkResult.ok ? 'google-check-result--ok' : 'google-check-result--failed'
          }`}
          role="status"
        >
          {checkResult.ok ? <CheckIcon size={15} /> : <AlertIcon size={15} />}
          <span>
            {checkResult.ok ? 'Check passed' : 'Check failed'}: {checkResult.message}
            {checkResult.error_code ? ` (${checkResult.error_code})` : ''} ·{' '}
            {fullTimestamp(checkResult.checked_at) || 'unknown time'}
          </span>
        </p>
      )}
    </article>
  );
}

export function GooglePage({
  statusInfo,
  status,
  error,
  actionError,
  notice,
  audit,
  auditTotal,
  auditStatus,
  auditError,
  isStartingOAuth,
  isDisconnecting,
  consentBusyService,
  checkBusyService,
  checkResults,
  onRefresh,
  onConnect,
  onDisconnect,
  onToggleConsent,
  onCheckService,
  onClearActionError,
  onDismissNotice,
}: GooglePageProps) {
  const headingId = useId();
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);

  const isInitialLoading = status === 'loading' && statusInfo === null;
  const readServices = statusInfo?.read_services ?? [];
  const enabledWriteFeatures =
    statusInfo?.write_features.filter((feature) => feature.enabled) ?? [];
  const reconnectRequired = Boolean(
    statusInfo?.connected &&
      (statusInfo.needs_reauth || statusInfo.missing_scopes.length > 0),
  );

  return (
    <section
      className="intelligence-view google-view"
      aria-labelledby={headingId}
    >
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Connected services</p>
            <h1 id={headingId}>Google integrations</h1>
            <p className="intelligence-lede">
              Connect a Google account with official OAuth 2.0 and least-privilege
              scopes. Read access is opt-in per service, write actions are disabled
              by default and require exact approval, and tokens stay in a protected
              backend file. This page never receives or displays the client secret
              or OAuth tokens.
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

        {actionError && (
          <div className="intel-action-error" role="alert">
            <AlertIcon size={17} />
            <p>{actionError}</p>
            <button
              type="button"
              className="icon-button icon-button--small"
              onClick={onClearActionError}
              aria-label="Dismiss Google action error"
            >
              <CloseIcon size={15} />
            </button>
          </div>
        )}

        {notice && (
          <div className="google-notice" role="status">
            <CheckIcon size={16} />
            <p>{notice}</p>
            <button
              type="button"
              className="icon-button icon-button--small"
              onClick={onDismissNotice}
              aria-label="Dismiss Google notice"
            >
              <CloseIcon size={15} />
            </button>
          </div>
        )}

        {isInitialLoading && (
          <div
            className="intelligence-loading"
            role="status"
            aria-label="Loading Google integration status"
          >
            <span className="skeleton intelligence-skeleton" />
            <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
          </div>
        )}

        {status === 'error' && statusInfo === null && (
          <InlineError
            title="Could not load Google integration status"
            message={error ?? 'Try again in a moment.'}
            onRetry={onRefresh}
          />
        )}

        {status === 'error' && statusInfo !== null && error && (
          <NoticeBanner
            tone="warning"
            title="Could not refresh Google status"
            message={error}
            actionLabel="Retry"
            onAction={onRefresh}
          />
        )}

        {statusInfo && (
          <>
            {statusInfo.notice && (
              <NoticeBanner
                tone="info"
                title="Google setup notice"
                message={statusInfo.notice}
              />
            )}

            <section
              className="intel-section"
              aria-labelledby="google-connection-heading"
            >
              <header className="intel-section-head">
                <h2 id="google-connection-heading">Connection and authorization</h2>
                <p>
                  Connection status comes from the authenticated backend route.
                  Disconnecting revokes the grant where Google is reachable and
                  deletes local tokens; Google&apos;s revocation result is reported
                  honestly.
                </p>
              </header>

              <div className="google-overview-card">
                <div className="google-overview-grid">
                  <div>
                    <span className="google-fact-label">Integration</span>
                    <div className="badge-row">
                      <span
                        className={`badge ${statusInfo.enabled ? 'badge--ok' : 'badge--warning'}`}
                      >
                        {statusInfo.enabled ? 'Enabled' : 'Disabled'}
                      </span>
                      <span
                        className={`badge ${statusInfo.configured ? 'badge--ok' : 'badge--warning'}`}
                      >
                        {statusInfo.configured ? 'OAuth client configured' : 'OAuth client incomplete'}
                      </span>
                    </div>
                  </div>
                  <div>
                    <span className="google-fact-label">Google account</span>
                    {statusInfo.connected && statusInfo.account ? (
                      <div className="google-account">
                        <strong>{statusInfo.account.email ?? 'Connected account'}</strong>
                        <span className="google-muted">
                          {statusInfo.updated_at
                            ? `Tokens updated ${fullTimestamp(statusInfo.updated_at) || statusInfo.updated_at}`
                            : 'Connected'}
                        </span>
                        {statusInfo.expires_at && (
                          <span className="google-muted">
                            Access token expires{' '}
                            {fullTimestamp(statusInfo.expires_at) || statusInfo.expires_at}
                          </span>
                        )}
                      </div>
                    ) : (
                      <strong>Not connected</strong>
                    )}
                    <div className="badge-row google-account-badges">
                      <span
                        className={`badge ${statusInfo.connected ? 'badge--ok' : 'badge--warning'}`}
                      >
                        {statusInfo.connected ? 'Connected' : 'Not connected'}
                      </span>
                      {statusInfo.token_expired && (
                        <span className="badge badge--warning">Token expired</span>
                      )}
                      {statusInfo.needs_reauth && (
                        <span className="badge badge--warning">Reauthorization needed</span>
                      )}
                      {statusInfo.token_store_error && (
                        <span className="badge badge--warning">Token file unreadable</span>
                      )}
                    </div>
                  </div>
                  <div>
                    <span className="google-fact-label">Configuration</span>
                    <div className="google-config-line">
                      <span>Read services:</span>{' '}
                      <strong>
                        {readServices.length > 0 ? readServices.join(', ') : 'none'}
                      </strong>
                    </div>
                    <div className="google-config-line">
                      <span>Write features:</span>{' '}
                      <strong>
                        {enabledWriteFeatures.length > 0
                          ? enabledWriteFeatures.map((feature) => feature.id).join(', ')
                          : 'none (all disabled)'}
                      </strong>
                    </div>
                    <div className="google-config-line">
                      <span>Per-service consent:</span>{' '}
                      <strong>
                        {statusInfo.consent_required ? 'required' : 'not required'}
                      </strong>
                    </div>
                    <div className="google-config-line">
                      <span>Drive file deletion:</span>{' '}
                      <strong>
                        {statusInfo.drive_delete_enabled ? 'enabled with gates' : 'blocked'}
                      </strong>
                    </div>
                  </div>
                  <div>
                    <span className="google-fact-label">OAuth redirect</span>
                    <div className="google-redirect">
                      <code>{statusInfo.redirect_uri}</code>
                      <span className="google-muted">
                        Callback path: <code>{statusInfo.redirect_path}</code>. Add
                        this exact HTTPS URI to the Google Cloud <strong>Web
                        application</strong> OAuth client.
                      </span>
                    </div>
                  </div>
                </div>

                <div className="google-connection-actions">
                  {(!statusInfo.connected || reconnectRequired) && (
                    <button
                      type="button"
                      className="button button--small button--primary"
                      onClick={() => {
                        void onConnect();
                      }}
                      disabled={!statusInfo.can_connect || isStartingOAuth}
                      title={
                        statusInfo.can_connect
                          ? 'Start OAuth 2.0 authorization with PKCE and state validation'
                          : 'Configure the Google OAuth web client in the backend first.'
                      }
                    >
                      <ExternalLinkIcon size={14} />
                      {isStartingOAuth
                        ? 'Starting OAuth…'
                        : statusInfo.connected
                          ? 'Reauthorize Google account'
                          : 'Connect Google account'}
                    </button>
                  )}

                  {statusInfo.can_disconnect &&
                    !confirmDisconnect && (
                      <button
                        type="button"
                        className="button button--small button--danger"
                        onClick={() => setConfirmDisconnect(true)}
                        disabled={isDisconnecting}
                      >
                        {isDisconnecting
                          ? 'Disconnecting…'
                          : 'Disconnect Google account'}
                      </button>
                    )}

                  {confirmDisconnect && (
                    <div className="google-confirm" role="alert">
                      <AlertIcon size={17} />
                      <div>
                        <strong>Disconnect and revoke this Google connection?</strong>
                        <p>
                          ATHENA will ask Google to revoke the grant and delete the
                          local token file. If Google cannot be reached, the result
                          will say revocation was not confirmed. Connected tools
                          stop working immediately.
                        </p>
                        <div className="google-confirm-actions">
                          <button
                            type="button"
                            className="button button--small button--danger"
                            onClick={() => {
                              setConfirmDisconnect(false);
                              void onDisconnect();
                            }}
                            disabled={isDisconnecting}
                          >
                            {isDisconnecting ? 'Disconnecting…' : 'Confirm disconnect'}
                          </button>
                          <button
                            type="button"
                            className="button button--small button--quiet"
                            onClick={() => setConfirmDisconnect(false)}
                            disabled={isDisconnecting}
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </section>

            <section
              className="intel-section"
              aria-labelledby="google-scopes-heading"
            >
              <header className="intel-section-head">
                <h2 id="google-scopes-heading">Requested and granted scopes</h2>
                <p>
                  Only scopes needed for currently enabled read services and write
                  features are requested. Enabling another feature requires a
                  config change and reauthorization so Google can show the new
                  scope.
                </p>
              </header>

              <div className="google-scope-card">
                <h3>Required for current configuration</h3>
                <ul className="google-scope-list">
                  {statusInfo.required_scopes.map((scope) => {
                    const granted = statusInfo.granted_scopes.includes(scope);
                    return (
                      <li key={scope} className="google-scope-item">
                        <div className="google-scope-copy">
                          <span>
                            {scopeDescription(scope, statusInfo.scope_descriptions)}
                          </span>
                          <code>{scope}</code>
                        </div>
                        <span
                          className={`badge ${granted ? 'badge--ok' : 'badge--warning'}`}
                        >
                          {granted ? 'Granted' : 'Missing'}
                        </span>
                      </li>
                    );
                  })}
                </ul>

                {statusInfo.missing_scopes.length > 0 && (
                  <p className="google-warning-text">
                    {statusInfo.missing_scopes.length} required scope
                    {statusInfo.missing_scopes.length === 1 ? ' is' : 's are'} missing.
                    Reauthorize the account to grant them before using the affected
                    services.
                  </p>
                )}

                <h3>Granted by the connected account</h3>
                {statusInfo.granted_scopes.length === 0 ? (
                  <p className="google-muted">
                    No Google scopes are currently granted because no account is
                    connected.
                  </p>
                ) : (
                  <ul className="google-scope-list google-scope-list--compact">
                    {statusInfo.granted_scopes.map((scope) => (
                      <li key={scope} className="google-scope-item">
                        <div className="google-scope-copy">
                          <span>
                            {statusInfo.scope_descriptions[scope] ??
                              'Granted by the connected account; not currently required by configuration.'}
                          </span>
                          <code>{scope}</code>
                        </div>
                        <span className="badge badge--ok">Granted</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>

            <section
              className="intel-section"
              aria-labelledby="google-services-heading"
            >
              <header className="intel-section-head">
                <h2 id="google-services-heading">Services and write features</h2>
                <p>
                  Gmail, Calendar, Classroom, Drive/Docs and Google Tasks each use
                  a separate backend adapter behind central scope, consent and
                  approval checks. Service checks are minimal read calls and report
                  Google&apos;s response honestly.
                </p>
              </header>

              <div className="google-service-list">
                {statusInfo.services.map((service) => (
                  <ServiceCard
                    key={service.id}
                    service={service}
                    statusInfo={statusInfo}
                    consentBusy={consentBusyService === service.id}
                    checkBusy={checkBusyService === service.id}
                    checkResult={checkResults[service.id] ?? null}
                    onToggleConsent={(id, granted) => {
                      void onToggleConsent(id, granted);
                    }}
                    onCheck={(id) => {
                      void onCheckService(id);
                    }}
                  />
                ))}
              </div>
            </section>

            <section
              className="intel-section"
              aria-labelledby="google-limits-heading"
            >
              <header className="intel-section-head">
                <h2 id="google-limits-heading">Limits and safety boundaries</h2>
                <p>
                  These boundaries are enforced in backend code, not only in the
                  prompt or interface.
                </p>
              </header>

              <div className="google-limits-card">
                <div className="memory-distinction-icon" aria-hidden="true">
                  <ShieldIcon size={20} />
                </div>
                <div>
                  <ul className="google-limits-list">
                    <li>
                      <strong>Read-only first:</strong> only configured read
                      services can be queried. All write features are disabled by
                      default and require both config opt-in and exact per-action
                      confirmation.
                    </li>
                    <li>
                      <strong>Gmail:</strong> drafting is not sending. Sending
                      requires confirmation of the exact recipient, subject and
                      body, and success is reported only after Google confirms it.
                    </li>
                    <li>
                      <strong>Calendar:</strong> create, edit and delete require
                      confirmation of the exact change.
                    </li>
                    <li>
                      <strong>Drive and Docs:</strong> create, edit, move and
                      delete each require exact approval. Drive deletion is{' '}
                      {statusInfo.drive_delete_enabled ? 'enabled' : 'blocked'} and
                      remains behind the separate delete gate and approval.
                    </li>
                    <li>
                      <strong>Classroom:</strong> read-only. ATHENA cannot submit
                      coursework, alter grades or modify Classroom records.
                      Availability depends on account type, role, institution or
                      admin settings, granted scopes and API exposure.
                    </li>
                    <li>
                      <strong>Google Tasks:</strong> separate from ATHENA-native
                      tasks. Nothing syncs automatically in either direction.
                    </li>
                    <li>
                      <strong>Tokens and privacy:</strong> the client secret and
                      refresh/access tokens stay in a protected backend file, never
                      in browser storage, SQLite, logs or model prompts. Only
                      relevant external data is sent to the configured model
                      provider, and only after data-sharing consent.
                    </li>
                    <li>
                      <strong>Google verification:</strong> restricted and
                      sensitive scopes may require OAuth verification and a
                      security assessment for external production apps. Testing
                      mode has user/scope limits and is not a general bypass.
                    </li>
                  </ul>
                  <details className="google-limitations-details">
                    <summary>Per-service limitations reported by the backend</summary>
                    <ul className="google-limits-list">
                      {Object.entries(statusInfo.limitations).map(
                        ([service, limitation]) => (
                          <li key={service}>
                            <strong>{service}:</strong> {limitation}
                          </li>
                        ),
                      )}
                    </ul>
                  </details>
                </div>
              </div>
            </section>

            <section
              className="intel-section"
              aria-labelledby="google-audit-heading"
            >
              <header className="intel-section-head google-audit-head">
                <div>
                  <h2 id="google-audit-heading">Recent Google actions</h2>
                  <p>
                    Safe audit metadata for OAuth, consent, checks and tool
                    actions. Token values, message content and full personal
                    records are not logged here.
                  </p>
                </div>
                <button
                  type="button"
                  className="button button--small"
                  onClick={onRefresh}
                  disabled={status === 'loading' || auditStatus === 'loading'}
                >
                  <RefreshIcon size={14} />
                  {auditStatus === 'loading' ? 'Refreshing…' : 'Refresh actions'}
                </button>
              </header>

              {auditStatus === 'loading' && audit.length === 0 && (
                <div
                  className="intelligence-loading"
                  role="status"
                  aria-label="Loading Google audit actions"
                >
                  <span className="skeleton intelligence-skeleton" />
                </div>
              )}

              {auditStatus === 'error' && audit.length === 0 && (
                <InlineError
                  title="Could not load Google audit actions"
                  message={auditError ?? 'Try again in a moment.'}
                  onRetry={onRefresh}
                />
              )}

              {auditStatus === 'error' && audit.length > 0 && auditError && (
                <NoticeBanner
                  tone="warning"
                  title="Could not refresh Google audit actions"
                  message={auditError}
                  actionLabel="Retry"
                  onAction={onRefresh}
                />
              )}

              {auditStatus === 'ready' && audit.length === 0 && (
                <InlineEmpty
                  icon={<GoogleIcon size={20} />}
                  title="No Google actions recorded"
                  description="OAuth, consent, service checks and tool actions will appear here after they run."
                />
              )}

              {audit.length > 0 && (
                <>
                  <ol className="google-audit-list">
                    {audit.map((action) => (
                      <li key={action.id} className="google-audit-item">
                        <div className="google-audit-main">
                          <span
                            className={`badge ${
                              action.status === 'success'
                                ? 'badge--ok'
                                : action.status === 'denied'
                                  ? 'badge--warning'
                                  : 'badge--warning'
                            }`}
                          >
                            {action.status}
                          </span>
                          <strong>{action.action}</strong>
                          <span className="google-muted">· {action.service}</span>
                        </div>
                        <time
                          className="google-audit-time"
                          dateTime={action.created_at}
                          title={fullTimestamp(action.created_at)}
                        >
                          {fullTimestamp(action.created_at) || action.created_at}
                        </time>
                        {(action.error_code ||
                          metadataEntries(action.metadata).length > 0) && (
                          <div className="google-audit-meta">
                            {action.error_code && (
                              <span>
                                Error: <code>{action.error_code}</code>
                              </span>
                            )}
                            {metadataEntries(action.metadata).map(([key, value]) => (
                              <span key={key}>
                                {key}: <code>{value}</code>
                              </span>
                            ))}
                          </div>
                        )}
                      </li>
                    ))}
                  </ol>
                  <p className="google-muted">
                    Showing {audit.length} of {auditTotal} recorded action
                    {auditTotal === 1 ? '' : 's'}.
                  </p>
                </>
              )}
            </section>

            <section
              className="intel-section"
              aria-labelledby="google-setup-heading"
            >
              <header className="intel-section-head">
                <h2 id="google-setup-heading">Google Cloud setup notes</h2>
                <p>
                  Nothing on this page contacts Google until you connect an
                  account or run a service check.
                </p>
              </header>
              <div className="google-setup-card">
                <ul className="google-limits-list">
                  <li>
                    In the Google Cloud Console, enable the APIs for the services
                    you plan to use (Gmail, Google Calendar, Google Classroom,
                    Google Drive, Google Docs and Google Tasks API).
                  </li>
                  <li>
                    Create an OAuth client of type <strong>Web application</strong>{' '}
                    and add the exact redirect URI shown above. The backend must be
                    reachable at that public HTTPS URL; a headless server does not
                    need a local browser.
                  </li>
                  <li>
                    Configure the OAuth consent screen. If the app is in Testing,
                    only added test users can authorize it and refresh tokens may
                    expire; check current Google limits before relying on it.
                  </li>
                  <li>
                    Set <code>ATHENA_GOOGLE_ENABLED</code>,{' '}
                    <code>ATHENA_GOOGLE_CLIENT_ID</code>,{' '}
                    <code>ATHENA_GOOGLE_CLIENT_SECRET</code> and the public base URL
                    in the backend environment, then restart ATHENA. Keep secrets in
                    the protected backend environment only.
                  </li>
                  <li>
                    Start with <code>google_read_services=calendar</code> (the
                    default) and leave <code>google_write_features</code> empty.
                    Opt in to additional read services or write features only when
                    you need them, then reauthorize.
                  </li>
                </ul>
              </div>
            </section>
          </>
        )}
      </div>
    </section>
  );
}
