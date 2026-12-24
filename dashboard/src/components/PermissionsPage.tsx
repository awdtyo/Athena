import { useState } from 'react';
import type { PermissionSummary, ToolPolicy } from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { InlineError } from './Feedback';
import { GoogleIcon, LockIcon, RefreshIcon, ShieldIcon } from './Icons';

interface PermissionsPageProps {
  permissions: PermissionSummary | null;
  status: LoadStatus;
  error: string | null;
  toolPolicy: ToolPolicy | null;
  toolPolicyStatus: LoadStatus;
  toolPolicyError: string | null;
  trustBusyTool: string | null;
  trustActionError: string | null;
  isDisconnectingGoogle: boolean;
  googleActionError: string | null;
  onRefresh: () => void;
  onRefreshToolPolicy: () => void;
  onGrantTrust: (toolName: string) => void | Promise<void>;
  onRevokeTrust: (toolName: string) => void | Promise<void>;
  onDisconnectGoogle: () => Promise<boolean>;
  onOpenGoogle: () => void;
}

function statusBadge(ok: boolean, okLabel = 'Configured', missingLabel = 'Not configured') {
  return (
    <span className={`badge ${ok ? 'badge--ok' : 'badge--warning'}`}>
      {ok ? okLabel : missingLabel}
    </span>
  );
}

export function PermissionsPage({
  permissions,
  status,
  error,
  toolPolicy,
  toolPolicyStatus,
  toolPolicyError,
  trustBusyTool,
  trustActionError,
  isDisconnectingGoogle,
  googleActionError,
  onRefresh,
  onRefreshToolPolicy,
  onGrantTrust,
  onRevokeTrust,
  onDisconnectGoogle,
  onOpenGoogle,
}: PermissionsPageProps) {
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);

  const loading = status === 'loading' && !permissions;
  const trustedTools = toolPolicy?.trusted_tools ?? [];
  const trustOffers = toolPolicy?.trust_offers ?? [];
  const trustThreshold = toolPolicy?.trust_threshold ?? 10;
  const searchProviders = permissions
    ? Object.entries(permissions.search.providers)
    : [];

  return (
    <section className="page permissions-page" aria-label="Permissions and connections">
      <header className="page-header">
        <div>
          <p className="eyebrow">Trust and control</p>
          <h1>Permissions</h1>
          <p className="page-description">
            What ATHENA can connect to, which tools run automatically, and what
            still needs your approval.
          </p>
        </div>
        <button
          type="button"
          className="button button--small"
          onClick={onRefresh}
          disabled={status === 'loading'}
        >
          <RefreshIcon size={15} />
          Refresh
        </button>
      </header>

      {loading ? (
        <p className="permissions-state" role="status">
          Loading permissions…
        </p>
      ) : error && !permissions ? (
        <InlineError
          title="Could not load permissions"
          message={error}
          onRetry={onRefresh}
        />
      ) : permissions ? (
        <>
          <section className="permissions-section" aria-labelledby="connections-heading">
            <h2 id="connections-heading">Connections and services</h2>
            <div className="permissions-grid">
              <article className="permissions-card">
                <div className="permissions-card-head">
                  <LockIcon size={17} />
                  <h3>Sign-in</h3>
                  {statusBadge(permissions.auth_configured)}
                </div>
                <p>Session-based access protects the dashboard and API.</p>
              </article>

              <article className="permissions-card">
                <div className="permissions-card-head">
                  <ShieldIcon size={17} />
                  <h3>LLM provider</h3>
                  {statusBadge(permissions.provider.configured)}
                </div>
                <p>
                  Active provider: <strong>{permissions.provider.name}</strong>
                </p>
              </article>

              <article className="permissions-card">
                <div className="permissions-card-head">
                  <ShieldIcon size={17} />
                  <h3>Web search</h3>
                  {statusBadge(permissions.search.configured)}
                </div>
                <p>
                  Active provider: <strong>{permissions.search.provider}</strong>
                </p>
                {searchProviders.length > 0 && (
                  <ul className="permissions-list">
                    {searchProviders.map(([name, configured]) => (
                      <li key={name}>
                        <span>{name}</span>
                        <span className={`badge ${configured ? 'badge--ok' : ''}`}>
                          {configured ? 'Key set' : 'No key'}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
                {permissions.search.order.length > 0 && (
                  <p className="permissions-note">
                    Preferred order: {permissions.search.order.join(' → ')}
                  </p>
                )}
              </article>

              <article className="permissions-card">
                <div className="permissions-card-head">
                  <GoogleIcon size={17} />
                  <h3>Google</h3>
                  {statusBadge(
                    permissions.google.connected,
                    'Connected',
                    permissions.google.enabled ? 'Not connected' : 'Disabled',
                  )}
                </div>
                <p>
                  {permissions.google.needs_reauth
                    ? 'Google access needs to be reconnected.'
                    : permissions.google.connected
                      ? 'Google is connected for approved read and write actions.'
                      : 'Connect Google from the Google page to enable Gmail, Calendar, Drive, Classroom and Tasks.'}
                </p>
                {permissions.google.read_services.length > 0 && (
                  <ul className="permissions-list" aria-label="Google read services">
                    {permissions.google.read_services.map((service) => (
                      <li key={service.id}>
                        <span>{service.id}</span>
                        <span
                          className={`badge ${
                            service.available ? 'badge--ok' : 'badge--warning'
                          }`}
                        >
                          {service.available
                            ? 'Available'
                            : service.enabled
                              ? 'Unavailable'
                              : 'Off'}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
                {permissions.google.write_features.length > 0 && (
                  <ul className="permissions-list" aria-label="Google write features">
                    {permissions.google.write_features.map((feature) => (
                      <li key={feature.id}>
                        <span>{feature.id}</span>
                        <span
                          className={`badge ${
                            feature.available ? 'badge--ok' : 'badge--warning'
                          }`}
                        >
                          {feature.available
                            ? 'Available'
                            : feature.enabled
                              ? 'Unavailable'
                              : 'Off'}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
                {googleActionError && (
                  <p className="permissions-error" role="alert">
                    {googleActionError}
                  </p>
                )}
                <div className="permissions-card-actions">
                  <button
                    type="button"
                    className="button button--small"
                    onClick={onOpenGoogle}
                  >
                    Open Google
                  </button>
                  {permissions.google.connected && !confirmDisconnect && (
                    <button
                      type="button"
                      className="button button--small button--danger"
                      onClick={() => setConfirmDisconnect(true)}
                      disabled={isDisconnectingGoogle}
                    >
                      Disconnect Google
                    </button>
                  )}
                </div>
                {confirmDisconnect && (
                  <div className="permissions-confirm" role="alertdialog" aria-label="Confirm Google disconnect">
                    <p>
                      Disconnect Google? ATHENA will lose access until you connect
                      again.
                    </p>
                    <div className="permissions-card-actions">
                      <button
                        type="button"
                        className="button button--small button--danger"
                        disabled={isDisconnectingGoogle}
                        onClick={() => {
                          void onDisconnectGoogle().then(() => {
                            setConfirmDisconnect(false);
                            onRefresh();
                          });
                        }}
                      >
                        {isDisconnectingGoogle ? 'Disconnecting…' : 'Confirm disconnect'}
                      </button>
                      <button
                        type="button"
                        className="button button--small button--quiet"
                        onClick={() => setConfirmDisconnect(false)}
                        disabled={isDisconnectingGoogle}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}
              </article>

              <article className="permissions-card">
                <div className="permissions-card-head">
                  <ShieldIcon size={17} />
                  <h3>Telegram and notifications</h3>
                  {statusBadge(
                    permissions.telegram.configured,
                    'Configured',
                    'Not configured',
                  )}
                </div>
                <p>
                  In-app notifications are always on. Telegram delivery and
                  notification details come from the backend environment.
                </p>
              </article>

              <article className="permissions-card">
                <div className="permissions-card-head">
                  <ShieldIcon size={17} />
                  <h3>Voice</h3>
                  {statusBadge(
                    permissions.voice.enabled,
                    'Enabled',
                    'Disabled',
                  )}
                </div>
                <dl className="permissions-kv">
                  <div>
                    <dt>Speech to text</dt>
                    <dd>{permissions.voice.stt_configured ? 'Configured' : 'Not configured'}</dd>
                  </div>
                  <div>
                    <dt>Text to speech</dt>
                    <dd>{permissions.voice.tts_configured ? 'Configured' : 'Not configured'}</dd>
                  </div>
                </dl>
              </article>

              <article className="permissions-card">
                <div className="permissions-card-head">
                  <ShieldIcon size={17} />
                  <h3>Capture and Drive delete</h3>
                </div>
                <dl className="permissions-kv">
                  <div>
                    <dt>Gmail capture</dt>
                    <dd>{permissions.capture.gmail_enabled ? 'Enabled' : 'Disabled'}</dd>
                  </div>
                  <div>
                    <dt>Drive capture</dt>
                    <dd>{permissions.capture.drive_enabled ? 'Enabled' : 'Disabled'}</dd>
                  </div>
                  <div>
                    <dt>Drive delete tool</dt>
                    <dd>{permissions.drive_delete_enabled ? 'Enabled' : 'Disabled'}</dd>
                  </div>
                </dl>
              </article>
            </div>
          </section>

          <section className="permissions-section" aria-labelledby="trust-heading">
            <div className="permissions-section-head">
              <div>
                <h2 id="trust-heading">Tool trust</h2>
                <p>
                  Approve an eligible tool {trustThreshold} times in a row to
                  unlock automatic execution. Sending, deleting, cancelling and
                  Google write tools always ask first.
                </p>
              </div>
              <button
                type="button"
                className="button button--small"
                onClick={onRefreshToolPolicy}
                disabled={toolPolicyStatus === 'loading'}
              >
                <RefreshIcon size={15} />
                Refresh policy
              </button>
            </div>

            {toolPolicyError && !toolPolicy && (
              <InlineError
                title="Could not load tool policy"
                message={toolPolicyError}
                onRetry={onRefreshToolPolicy}
              />
            )}
            {toolPolicyStatus === 'loading' && !toolPolicy && (
              <p className="permissions-state" role="status">
                Loading tool policy…
              </p>
            )}
            {trustActionError && (
              <p className="permissions-error" role="alert">
                {trustActionError}
              </p>
            )}
            {toolPolicy && (
              <>
                <h3 className="permissions-subheading">Trust offers</h3>
                {trustOffers.length === 0 ? (
                  <p className="permissions-note">
                    No new tools are ready to trust yet. Keep approving a tool
                    you use often, or keep everything manual.
                  </p>
                ) : (
                  <ul className="permissions-trust-list">
                    {trustOffers.map((offer) => (
                      <li key={offer.tool_name}>
                        <div>
                          <strong>{offer.tool_name}</strong>
                          <span>
                            {offer.approvals_count} approvals in a row (threshold{' '}
                            {offer.threshold})
                          </span>
                        </div>
                        <button
                          type="button"
                          className="button button--small button--primary"
                          disabled={trustBusyTool === offer.tool_name}
                          onClick={() => void onGrantTrust(offer.tool_name)}
                        >
                          {trustBusyTool === offer.tool_name
                            ? 'Enabling…'
                            : 'Enable auto-run'}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}

                <h3 className="permissions-subheading">Trusted tools</h3>
                {trustedTools.length === 0 ? (
                  <p className="permissions-note">
                    No tools auto-run from trust. Every approval-tier tool asks
                    for exact-argument approval.
                  </p>
                ) : (
                  <ul className="permissions-trust-list">
                    {trustedTools.map((toolName) => (
                      <li key={toolName}>
                        <div>
                          <strong>{toolName}</strong>
                          <span>Runs automatically without asking</span>
                        </div>
                        <button
                          type="button"
                          className="button button--small"
                          disabled={trustBusyTool === toolName}
                          onClick={() => void onRevokeTrust(toolName)}
                        >
                          {trustBusyTool === toolName ? 'Removing…' : 'Require approval'}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}

                <h3 className="permissions-subheading">Always approved first</h3>
                {toolPolicy.auto_approve.length > 0 && (
                  <p className="permissions-note">
                    Policy auto-approved read tools:{' '}
                    {toolPolicy.auto_approve.join(', ')}.
                  </p>
                )}
                <p className="permissions-note">
                  Google Calendar and Google Tasks creation require approval every
                  time. Sending email, Drive changes and deletes cannot be undone
                  from activity and are never auto-approved.
                </p>
              </>
            )}
          </section>
        </>
      ) : null}
    </section>
  );
}
