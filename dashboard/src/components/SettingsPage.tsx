import { useEffect, useId, useState } from 'react';
import type { AuthDevice, DefaultView, ModelInfo, PushNotificationStatusResponse, SearchCacheStats, SetupChecklist, SetupChecklistItem, UserPreferences } from '../api/types';
import type { LoadStatus, ProviderTestState } from '../hooks/useAthenaApp';
import type { PushBrowserSupport, PushPermissionState } from '../lib/pushNotifications';
import {
  CHECKLIST_GROUP_LABELS,
  CHECKLIST_GROUP_ORDER,
  checklistActionLabel,
} from '../lib/onboarding';
import { formatRelativeDate, fullTimestamp } from '../lib/time';
import { InlineError, NoticeBanner } from './Feedback';
import {
  CheckIcon,
  GoogleIcon,
  LockIcon,
  RefreshIcon,
  ShieldIcon,
  SparkIcon,
} from './Icons';

interface SettingsPageProps {
  mode: 'live' | 'demo';
  settingsSupported: boolean;
  preferences: UserPreferences;
  status: LoadStatus;
  error: string | null;
  preferencesBusy: boolean;
  preferencesError: string | null;
  styleNotes: string[];
  styleNotesBusy: boolean;
  styleNotesError: string | null;
  checklist: SetupChecklist | null;
  checklistBusy: boolean;
  checklistError: string | null;
  settingsFocusSection: string | null;
  settingsFocusNonce: number;
  searchCache: SearchCacheStats | null;
  isClearingSearchCache: boolean;
  maintenanceError: string | null;
  maintenanceNotice: string | null;
  devices: AuthDevice[];
  devicesStatus: LoadStatus;
  devicesError: string | null;
  devicesActionError: string | null;
  deviceBusyId: string | null;
  isRevokingOtherDevices: boolean;
  models: ModelInfo[];
  providerTestStates: Record<string, ProviderTestState>;
  pushSupported: boolean;
  pushStatus: PushNotificationStatusResponse | null;
  pushLoadStatus: LoadStatus;
  pushError: string | null;
  pushActionError: string | null;
  pushNotice: string | null;
  pushBusy: 'enabling' | 'disabling' | 'testing' | 'removing' | null;
  pushRemovingId: string | null;
  pushPermission: PushPermissionState;
  pushBrowser: PushBrowserSupport;
  pushEnableSupported: boolean;
  onRefreshPush: () => void;
  onEnablePush: () => Promise<boolean>;
  onDisablePush: () => Promise<boolean>;
  onRemovePushSubscription: (subscriptionId: string) => Promise<boolean>;
  onSendPushTest: () => Promise<boolean>;
  onClearPushActionError: () => void;
  onClearPushNotice: () => void;
  googleConnected: boolean;
  onRefresh: () => void;
  onRefreshDevices: () => void;
  onSavePreferences: (preferences: UserPreferences) => Promise<boolean>;
  onSaveStyleNotes: (notes: string[]) => Promise<boolean>;
  onDismissChecklist: () => Promise<boolean>;
  onRestoreChecklist: () => Promise<boolean>;
  onChecklistAction: (item: SetupChecklistItem) => void;
  onClearSettingsFocus: () => void;
  onConnectGoogle: () => void;
  onClearSearchCache: () => Promise<boolean>;
  onRenameDevice: (deviceId: string, name: string) => Promise<boolean>;
  onRevokeDevice: (deviceId: string) => Promise<boolean>;
  onRevokeOtherDevices: () => Promise<boolean>;
  onTestProvider: (modelKey: string) => Promise<void>;
  onOpenGoogle: () => void;
  onOpenPermissions: () => void;
  onOpenIntelligence: () => void;
  onClearMaintenanceNotice: () => void;
}

export function SettingsPage({
  mode,
  settingsSupported,
  preferences,
  status,
  error,
  preferencesBusy,
  preferencesError,
  styleNotes,
  styleNotesBusy,
  styleNotesError,
  checklist,
  checklistBusy,
  checklistError,
  settingsFocusSection,
  settingsFocusNonce,
  searchCache,
  isClearingSearchCache,
  maintenanceError,
  maintenanceNotice,
  devices,
  devicesStatus,
  devicesError,
  devicesActionError,
  deviceBusyId,
  isRevokingOtherDevices,
  models,
  providerTestStates,
  pushSupported,
  pushStatus,
  pushLoadStatus,
  pushError,
  pushActionError,
  pushNotice,
  pushBusy,
  pushRemovingId,
  pushPermission,
  pushBrowser,
  pushEnableSupported,
  onRefreshPush,
  onEnablePush,
  onDisablePush,
  onRemovePushSubscription,
  onSendPushTest,
  onClearPushActionError,
  onClearPushNotice,
  googleConnected,
  onRefresh,
  onRefreshDevices,
  onSavePreferences,
  onSaveStyleNotes,
  onDismissChecklist,
  onRestoreChecklist,
  onChecklistAction,
  onClearSettingsFocus,
  onConnectGoogle,
  onClearSearchCache,
  onRenameDevice,
  onRevokeDevice,
  onRevokeOtherDevices,
  onTestProvider,
  onOpenGoogle,
  onOpenPermissions,
  onOpenIntelligence,
  onClearMaintenanceNotice,
}: SettingsPageProps) {
  const pushPermissionLabel =
    pushPermission === 'granted'
      ? 'Allowed'
      : pushPermission === 'denied'
        ? 'Blocked in browser settings'
        : pushPermission === 'default'
          ? 'Not asked yet'
          : 'Unsupported in this browser';
  const defaultViewId = useId();
  const compactId = useId();
  const styleNotesId = useId();
  const [defaultView, setDefaultView] = useState<DefaultView>(preferences.default_view);
  const [compactMode, setCompactMode] = useState(preferences.compact_mode);
  const [notesText, setNotesText] = useState(styleNotes.join('\n'));
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [confirmDeviceId, setConfirmDeviceId] = useState<string | null>(null);
  const [confirmRevokeOthers, setConfirmRevokeOthers] = useState(false);
  const [clockNow, setClockNow] = useState<number | null>(null);

  const otherDeviceCount = devices.filter((device) => !device.current).length;
  const loading = status === 'loading' && checklist === null;
  const hasRetryAt = Object.values(providerTestStates).some(
    (state) => typeof state.retryAt === 'number',
  );
  const telegramItem = checklist?.items.find((item) => item.id === 'telegram');

  useEffect(() => {
    if (!hasRetryAt) {
      return;
    }
    const syncTimer = window.setTimeout(() => {
      setClockNow(Date.now());
    }, 0);
    const timer = window.setInterval(() => {
      setClockNow(Date.now());
    }, 1000);
    return () => {
      window.clearTimeout(syncTimer);
      window.clearInterval(timer);
    };
  }, [hasRetryAt, providerTestStates]);

  useEffect(() => {
    if (!settingsFocusSection) {
      return;
    }
    const targetId =
      settingsFocusSection === 'style-notes'
        ? 'settings-style-notes'
        : `settings-${settingsFocusSection}`;
    const target = document.getElementById(targetId);
    if (!target) {
      return;
    }
    target.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
    target.focus?.({ preventScroll: true });
    onClearSettingsFocus();
  }, [settingsFocusSection, settingsFocusNonce, onClearSettingsFocus]);

  return (
    <section className="page settings-page" aria-label="Settings">
      <header className="page-header">
        <div>
          <p className="eyebrow">Preferences and maintenance</p>
          <h1>Settings</h1>
          <p className="page-description">
            Server-side preferences, session devices, provider checks and safe
            maintenance. Secrets stay in the backend .env and are never shown or
            edited here.
          </p>
        </div>
        <button
          type="button"
          className="button button--small"
          onClick={onRefresh}
          disabled={status === 'loading' || !settingsSupported}
        >
          <RefreshIcon size={15} />
          Refresh
        </button>
      </header>

      {!settingsSupported ? (
        <NoticeBanner
          tone="info"
          title="Settings unavailable"
          message="The connected API does not expose server-side settings."
        />
      ) : loading ? (
        <p className="settings-state" role="status">
          Loading settings…
        </p>
      ) : error && status === 'error' ? (
        <InlineError
          title="Could not load settings"
          message={error}
          onRetry={onRefresh}
        />
      ) : (
        <>
          <section className="settings-section" aria-labelledby="settings-look-heading">
            <div className="settings-section-head">
              <div>
                <h2 id="settings-look-heading">Look and start view</h2>
                <p>
                  Stored on the server for this ATHENA install. The dashboard keeps
                  only the theme choice in this browser.
                </p>
              </div>
            </div>
            <form
              className="settings-card settings-form"
              onSubmit={(event) => {
                event.preventDefault();
                void onSavePreferences({
                  default_view: defaultView,
                  compact_mode: compactMode,
                });
              }}
            >
              <div className="settings-form-grid">
                <label className="settings-field" htmlFor={defaultViewId}>
                  <span>Default view after sign-in</span>
                  <select
                    id={defaultViewId}
                    value={defaultView}
                    onChange={(event) =>
                      setDefaultView(event.target.value as DefaultView)
                    }
                    disabled={preferencesBusy}
                  >
                    <option value="today">Today</option>
                    <option value="chat">Chat</option>
                  </select>
                </label>
                <label className="settings-checkbox" htmlFor={compactId}>
                  <input
                    id={compactId}
                    type="checkbox"
                    checked={compactMode}
                    onChange={(event) => setCompactMode(event.target.checked)}
                    disabled={preferencesBusy}
                  />
                  <span>
                    <strong>Compact layout</strong>
                    <small>Reduce spacing in navigation, cards and lists.</small>
                  </span>
                </label>
              </div>
              {preferencesError && (
                <p className="settings-error" role="alert">
                  {preferencesError}
                </p>
              )}
              <div className="settings-form-actions">
                <button
                  type="submit"
                  className="button button--small button--primary"
                  disabled={preferencesBusy}
                >
                  {preferencesBusy ? 'Saving…' : 'Save preferences'}
                </button>
              </div>
            </form>
          </section>

          <section
            className="settings-section"
            id="settings-style-notes"
            tabIndex={-1}
            aria-labelledby="settings-style-heading"
          >
            <div className="settings-section-head">
              <div>
                <h2 id="settings-style-heading">Answer style notes</h2>
                <p>
                  Shape tone, length and formatting. Style notes cannot change
                  truthfulness, safety rules or approval requirements.
                </p>
              </div>
            </div>
            <form
              className="settings-card settings-form"
              onSubmit={(event) => {
                event.preventDefault();
                const notes = notesText
                  .split('\n')
                  .map((line) => line.trim())
                  .filter(Boolean);
                void onSaveStyleNotes(notes);
              }}
            >
              <label className="settings-field" htmlFor={styleNotesId}>
                <span>Style notes (one per line)</span>
                <textarea
                  id={styleNotesId}
                  rows={4}
                  value={notesText}
                  maxLength={4400}
                  onChange={(event) => setNotesText(event.target.value)}
                  placeholder="Keep answers concise. Use short sections for study plans."
                  disabled={styleNotesBusy}
                />
                <small>Up to 20 notes, 200 characters each. Empty lines are ignored.</small>
              </label>
              {styleNotesError && (
                <p className="settings-error" role="alert">
                  {styleNotesError}
                </p>
              )}
              <div className="settings-form-actions">
                <button
                  type="submit"
                  className="button button--small button--primary"
                  disabled={styleNotesBusy}
                >
                  {styleNotesBusy ? 'Saving…' : 'Save style notes'}
                </button>
                <span className="settings-count">
                  {styleNotes.length} saved {styleNotes.length === 1 ? 'note' : 'notes'}
                </span>
              </div>
            </form>
          </section>

          <section
            className="settings-section"
            id="settings-checklist"
            aria-labelledby="settings-checklist-heading"
          >
            <div className="settings-section-head">
              <div>
                <h2 id="settings-checklist-heading">First-run checklist</h2>
                <p>
                  Derived from real backend configuration. Required steps get
                  Athena ready; recommended and optional steps can be skipped.
                </p>
              </div>
              {checklist && (
                <button
                  type="button"
                  className="button button--small"
                  disabled={checklistBusy}
                  onClick={() => {
                    if (checklist.dismissed) {
                      void onRestoreChecklist();
                    } else {
                      void onDismissChecklist();
                    }
                  }}
                >
                  {checklistBusy
                    ? 'Updating…'
                    : checklist.dismissed
                      ? 'Show on Today'
                      : 'Hide from Today'}
                </button>
              )}
            </div>
            <div className="settings-card">
              {checklist ? (
                <>
                  {checklist.dismissed && (
                    <p className="settings-note">
                      Hidden from Today. Setup steps stay available here in
                      Settings.
                    </p>
                  )}
                  {CHECKLIST_GROUP_ORDER.map((group) => {
                    const items = checklist.items
                      .filter((item) => item.group === group)
                      .sort((a, b) => a.step - b.step);
                    if (items.length === 0) {
                      return null;
                    }
                    const groupLabel = CHECKLIST_GROUP_LABELS[group];
                    return (
                      <div className="settings-checklist-group" key={group}>
                        <h3 className="settings-checklist-group-title">
                          {groupLabel}
                        </h3>
                        <ul
                          className="settings-checklist"
                          aria-label={`${groupLabel} setup steps`}
                        >
                          {items.map((item) => (
                            <li
                              key={item.id}
                              className={item.complete ? 'is-complete' : ''}
                            >
                              <span className="settings-check" aria-hidden="true">
                                {item.complete ? <CheckIcon size={14} /> : null}
                              </span>
                              <div className="settings-checklist-copy">
                                <div className="settings-checklist-top">
                                  <span className="settings-checklist-label">
                                    {item.label}
                                  </span>
                                  <span className="settings-checklist-meta">
                                    {groupLabel} ·{' '}
                                    {item.complete ? 'Done' : 'To do'}
                                  </span>
                                </div>
                                <p className="settings-checklist-description">
                                  {item.description}
                                </p>
                                <p className="settings-checklist-detail">
                                  {item.detail}
                                </p>
                              </div>
                              {!item.complete && (
                                <button
                                  type="button"
                                  className="button button--small"
                                  onClick={() => onChecklistAction(item)}
                                >
                                  {checklistActionLabel(item)}
                                </button>
                              )}
                            </li>
                          ))}
                        </ul>
                      </div>
                    );
                  })}
                </>
              ) : (
                <p className="settings-note">Checklist unavailable.</p>
              )}
              {checklistError && (
                <p className="settings-error" role="alert">
                  {checklistError}
                </p>
              )}
              <div className="settings-card-actions">
                <button
                  type="button"
                  className="button button--small button--quiet"
                  onClick={onOpenPermissions}
                >
                  <ShieldIcon size={14} />
                  Open permissions
                </button>
                <button
                  type="button"
                  className="button button--small button--quiet"
                  onClick={onOpenIntelligence}
                >
                  <SparkIcon size={14} />
                  Open intelligence
                </button>
                <button
                  type="button"
                  className="button button--small button--quiet"
                  onClick={onOpenGoogle}
                >
                  <GoogleIcon size={14} />
                  {googleConnected ? 'Review Google connection' : 'Connect Google'}
                </button>
              </div>
            </div>
          </section>

          <section className="settings-section" aria-labelledby="settings-devices-heading">
            <div className="settings-section-head">
              <div>
                <h2 id="settings-devices-heading">Devices and sessions</h2>
                <p>
                  Signed-in browsers for this install. Revoking a device signs it
                  out on its next request.
                </p>
              </div>
              <div className="settings-section-actions">
                <button
                  type="button"
                  className="button button--small button--quiet"
                  onClick={onRefreshDevices}
                  disabled={devicesStatus === 'loading'}
                >
                  <RefreshIcon size={14} />
                  Refresh devices
                </button>
                <button
                  type="button"
                  className="button button--small button--danger"
                  disabled={
                    otherDeviceCount === 0 ||
                    isRevokingOtherDevices ||
                    devicesStatus === 'loading'
                  }
                  onClick={() => setConfirmRevokeOthers(true)}
                >
                  {isRevokingOtherDevices ? 'Signing out…' : 'Revoke other devices'}
                </button>
              </div>
            </div>
            <div className="settings-card">
              {devicesStatus === 'loading' && devices.length === 0 && (
                <p className="settings-note" role="status">
                  Loading devices…
                </p>
              )}
              {devicesError && devicesStatus === 'error' && (
                <InlineError
                  title="Could not load devices"
                  message={devicesError}
                  onRetry={onRefreshDevices}
                />
              )}
              {devicesStatus === 'ready' && devices.length === 0 && (
                <p className="settings-note">No active devices are recorded yet.</p>
              )}
              {devices.length > 0 && (
                <ul className="settings-device-list" aria-label="Signed-in devices">
                  {devices.map((device) => {
                    const busy = deviceBusyId === device.id;
                    const renaming = renamingId === device.id;
                    const confirming = confirmDeviceId === device.id;
                    return (
                      <li key={device.id} className="settings-device">
                        <div className="settings-device-copy">
                          <div className="settings-device-title">
                            <strong>{device.name}</strong>
                            {device.current && (
                              <span className="badge badge--ok">This device</span>
                            )}
                          </div>
                          <p>
                            Last seen{' '}
                            <time
                              dateTime={device.last_seen_at}
                              title={fullTimestamp(device.last_seen_at)}
                            >
                              {formatRelativeDate(device.last_seen_at)}
                            </time>
                            {' · '}
                            {device.user_agent_summary}
                            {device.ip_prefix ? ` · ${device.ip_prefix}` : ''}
                          </p>
                          <p className="settings-device-expiry">
                            Signed in {fullTimestamp(device.created_at)} · expires{' '}
                            {fullTimestamp(device.expires_at)}
                          </p>
                        </div>
                        {renaming ? (
                          <form
                            className="settings-device-rename"
                            onSubmit={(event) => {
                              event.preventDefault();
                              void onRenameDevice(device.id, renameValue).then(
                                (ok) => {
                                  if (ok) {
                                    setRenamingId(null);
                                  }
                                },
                              );
                            }}
                          >
                            <label className="sr-only" htmlFor={`rename-${device.id}`}>
                              New name for {device.name}
                            </label>
                            <input
                              id={`rename-${device.id}`}
                              type="text"
                              value={renameValue}
                              maxLength={80}
                              onChange={(event) => setRenameValue(event.target.value)}
                              disabled={busy}
                              autoFocus
                            />
                            <button
                              type="submit"
                              className="button button--small button--primary"
                              disabled={busy || !renameValue.trim()}
                            >
                              {busy ? 'Saving…' : 'Save name'}
                            </button>
                            <button
                              type="button"
                              className="button button--small button--quiet"
                              onClick={() => setRenamingId(null)}
                              disabled={busy}
                            >
                              Cancel
                            </button>
                          </form>
                        ) : confirming ? (
                          <div className="settings-confirm" role="alertdialog" aria-label={`Confirm revoke ${device.name}`}>
                            <p>
                              Revoke {device.current ? 'this device' : device.name}?
                              {device.current
                                ? ' You will be signed out of this browser.'
                                : ' It will need to sign in again.'}
                            </p>
                            <div className="settings-card-actions">
                              <button
                                type="button"
                                className="button button--small button--danger"
                                disabled={busy}
                                onClick={() => {
                                  void onRevokeDevice(device.id).then(() => {
                                    setConfirmDeviceId(null);
                                  });
                                }}
                              >
                                {busy ? 'Revoking…' : 'Confirm revoke'}
                              </button>
                              <button
                                type="button"
                                className="button button--small button--quiet"
                                onClick={() => setConfirmDeviceId(null)}
                                disabled={busy}
                              >
                                Cancel
                              </button>
                            </div>
                          </div>
                        ) : (
                          <div className="settings-card-actions">
                            <button
                              type="button"
                              className="button button--small"
                              disabled={busy}
                              onClick={() => {
                                setRenameValue(device.name);
                                setRenamingId(device.id);
                              }}
                            >
                              Rename
                            </button>
                            <button
                              type="button"
                              className="button button--small button--danger"
                              disabled={busy}
                              aria-label={`Revoke ${device.name}`}
                              onClick={() => setConfirmDeviceId(device.id)}
                            >
                              Revoke
                            </button>
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
              {confirmRevokeOthers && (
                <div className="settings-confirm" role="alertdialog" aria-label="Confirm revoke other devices">
                  <p>
                    Sign out {otherDeviceCount} other{' '}
                    {otherDeviceCount === 1 ? 'device' : 'devices'}? They will need
                    to sign in again.
                  </p>
                  <div className="settings-card-actions">
                    <button
                      type="button"
                      className="button button--small button--danger"
                      disabled={isRevokingOtherDevices}
                      onClick={() => {
                        void onRevokeOtherDevices().then((ok) => {
                          if (ok) {
                            setConfirmRevokeOthers(false);
                          }
                        });
                      }}
                    >
                      {isRevokingOtherDevices
                        ? 'Signing out…'
                        : 'Confirm revoke others'}
                    </button>
                    <button
                      type="button"
                      className="button button--small button--quiet"
                      onClick={() => setConfirmRevokeOthers(false)}
                      disabled={isRevokingOtherDevices}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
              {devicesActionError && (
                <p className="settings-error" role="alert">
                  {devicesActionError}
                </p>
              )}
            </div>
          </section>

          <section
            className="settings-section"
            id="settings-provider"
            tabIndex={-1}
            aria-labelledby="settings-provider-heading"
          >
            <div className="settings-section-head">
              <div>
                <h2 id="settings-provider-heading">Provider tests</h2>
                <p>
                  Server-side connectivity check with a one-per-minute limit for each
                  model. Results never include generated text.
                </p>
              </div>
            </div>
            <div className="settings-card">
              {models.length === 0 ? (
                <p className="settings-note">
                  No models are loaded. Check Intelligence or the backend model
                  registry.
                </p>
              ) : (
                <ul className="settings-provider-list" aria-label="Provider models">
                  {models.map((model) => {
                    const testState = providerTestStates[model.key];
                    const retryRemaining =
                      typeof testState?.retryAt === 'number' &&
                      clockNow !== null &&
                      testState.retryAt > clockNow
                        ? Math.ceil((testState.retryAt - clockNow) / 1000)
                        : 0;
                    const canTest =
                      model.configured &&
                      model.available &&
                      testState?.status !== 'testing' &&
                      retryRemaining === 0;
                    return (
                      <li key={model.key} className="settings-provider">
                        <div className="settings-provider-copy">
                          <strong>{model.label}</strong>
                          <span>
                            {model.key} · {model.provider}
                          </span>
                        </div>
                        <button
                          type="button"
                          className="button button--small"
                          disabled={!canTest}
                          onClick={() => {
                            void onTestProvider(model.key);
                          }}
                        >
                          {testState?.status === 'testing' ? 'Testing…' : 'Test provider'}
                        </button>
                        {testState && testState.status !== 'testing' && (
                          <div
                            className={`settings-provider-result ${
                              testState.status === 'success' &&
                              testState.result?.ok
                                ? 'is-success'
                                : 'is-error'
                            }`}
                            role="status"
                          >
                            {testState.result ? (
                              <>
                                <strong>
                                  {testState.result.ok ? 'Test passed' : 'Test failed'}
                                  {testState.result.code
                                    ? ` (${testState.result.code})`
                                    : ''}
                                </strong>
                                <span>{testState.result.message}</span>
                                <span>
                                  {testState.result.latency_ms} ms · quota{' '}
                                  {testState.result.quota}
                                </span>
                              </>
                            ) : (
                              <>
                                <strong>
                                  {testState.error ?? 'Test failed.'}
                                </strong>
                                {retryRemaining > 0 && (
                                  <span>Retry in {retryRemaining}s.</span>
                                )}
                              </>
                            )}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </section>

          <section
            className="settings-section"
            id="settings-notifications"
            tabIndex={-1}
            aria-labelledby="settings-notifications-heading"
          >
            <div className="settings-section-head">
              <div>
                <h2 id="settings-notifications-heading">Notifications</h2>
                <p>
                  Phone notifications are sent by the backend directly through Web
                  Push. Telegram reminders and briefings stay configured in the
                  backend environment so secrets never reach the browser.
                </p>
              </div>
            </div>
            <div className="settings-card">
              <div className="settings-maintenance-row">
                <div>
                  <strong>Phone notifications</strong>
                  <p>
                    Send ATHENA alerts to this device. Tapping a notification
                    opens the relevant page.
                  </p>
                </div>
                {pushSupported && pushStatus?.configured && (
                  <div className="settings-card-actions">
                    <button
                      type="button"
                      className="button button--small button--primary"
                      disabled={
                        pushBusy !== null ||
                        !pushEnableSupported ||
                        !pushBrowser.supported
                      }
                      onClick={() => {
                        onClearPushActionError();
                        onClearPushNotice();
                        void onEnablePush();
                      }}
                    >
                      {pushBusy === 'enabling'
                        ? 'Enabling…'
                        : 'Enable on this device'}
                    </button>
                    {pushStatus.subscriptions.length > 0 && (
                      <button
                        type="button"
                        className="button button--small button--quiet"
                        disabled={pushBusy !== null || !pushEnableSupported}
                        onClick={() => {
                          onClearPushActionError();
                          onClearPushNotice();
                          void onDisablePush();
                        }}
                      >
                        {pushBusy === 'disabling' ? 'Disabling…' : 'Disable'}
                      </button>
                    )}
                  </div>
                )}
              </div>
              {!pushSupported && (
                <p className="settings-note">
                  Phone notifications are not available in this mode.
                </p>
              )}
              {pushSupported &&
                pushLoadStatus === 'loading' &&
                pushStatus === null && (
                  <p className="settings-note" role="status">
                    Checking phone notification status…
                  </p>
                )}
              {pushSupported && pushError && pushLoadStatus === 'error' && (
                <InlineError
                  title="Could not load phone notifications"
                  message={pushError}
                  onRetry={onRefreshPush}
                />
              )}
              {pushSupported && pushStatus && (
                <>
                  {!pushStatus.configured ? (
                    <p className="settings-note">
                      Phone notifications are not configured on the server yet.
                      Add VAPID keys to the backend .env and restart the backend.
                    </p>
                  ) : (
                    <>
                      <p className="settings-note">
                        Browser permission: {pushPermissionLabel}.{' '}
                        {pushStatus.subscriptions.length} of{' '}
                        {pushStatus.max_subscriptions} subscriptions on this
                        device.
                      </p>
                      {!pushBrowser.supported && pushBrowser.reason && (
                        <p className="settings-note">{pushBrowser.reason}</p>
                      )}
                      {pushPermission === 'denied' && (
                        <p className="settings-note">
                          Allow notifications for ATHENA in your browser or
                          system settings, then try again.
                        </p>
                      )}
                      <div className="settings-card-actions">
                        <button
                          type="button"
                          className="button button--small"
                          disabled={
                            pushBusy !== null ||
                            !pushEnableSupported ||
                            pushStatus.subscriptions.length === 0
                          }
                          onClick={() => {
                            onClearPushActionError();
                            onClearPushNotice();
                            void onSendPushTest();
                          }}
                        >
                          {pushBusy === 'testing' ? 'Sending…' : 'Send test'}
                        </button>
                        <button
                          type="button"
                          className="button button--small button--quiet"
                          disabled={pushLoadStatus === 'loading'}
                          onClick={onRefreshPush}
                        >
                          <RefreshIcon size={14} />
                          Refresh status
                        </button>
                      </div>
                      {pushStatus.subscriptions.length === 0 ? (
                        <p className="settings-note">
                          No phone subscriptions on this device yet.
                        </p>
                      ) : (
                        <ul
                          className="settings-device-list"
                          aria-label="Phone notification subscriptions"
                        >
                          {pushStatus.subscriptions.map((subscription) => (
                            <li
                              key={subscription.id}
                              className="settings-device"
                            >
                              <div className="settings-device-copy">
                                <div className="settings-device-title">
                                  <strong>{subscription.label}</strong>
                                </div>
                                <p>
                                  Added{' '}
                                  <time
                                    dateTime={subscription.created_at}
                                    title={fullTimestamp(subscription.created_at)}
                                  >
                                    {formatRelativeDate(subscription.created_at)}
                                  </time>{' '}
                                  · last success{' '}
                                  {subscription.last_success_at ? (
                                    <time
                                      dateTime={subscription.last_success_at}
                                      title={fullTimestamp(
                                        subscription.last_success_at,
                                      )}
                                    >
                                      {formatRelativeDate(
                                        subscription.last_success_at,
                                      )}
                                    </time>
                                  ) : (
                                    'not yet'
                                  )}
                                  {subscription.failure_count > 0
                                    ? ` · ${subscription.failure_count} failed attempt${
                                        subscription.failure_count === 1
                                          ? ''
                                          : 's'
                                      }`
                                    : ''}
                                </p>
                              </div>
                              <div className="settings-card-actions">
                                <button
                                  type="button"
                                  className="button button--small button--quiet"
                                  disabled={pushBusy !== null}
                                  aria-label={`Remove ${subscription.label}`}
                                  onClick={() => {
                                    onClearPushActionError();
                                    onClearPushNotice();
                                    void onRemovePushSubscription(
                                      subscription.id,
                                    );
                                  }}
                                >
                                  {pushRemovingId === subscription.id
                                    ? 'Removing…'
                                    : 'Remove'}
                                </button>
                              </div>
                            </li>
                          ))}
                        </ul>
                      )}
                      <p className="settings-note">
                        Lock-screen text is generic by default. Set
                        ATHENA_NOTIFY_INCLUDE_DETAILS=true in the backend .env
                        only if you want titles and summaries shown. Message
                        bodies, email content and file contents are never
                        included.
                      </p>
                    </>
                  )}
                </>
              )}
              {pushActionError && (
                <p className="settings-error" role="alert">
                  {pushActionError}
                </p>
              )}
              {pushNotice && (
                <p className="settings-notice" role="status">
                  {pushNotice}
                </p>
              )}
            </div>
            <div className="settings-card">
              <p className="settings-note">
                {telegramItem?.detail ??
                  'Telegram bot token and chat ID are configured in the backend .env.'}
              </p>
              <p className="settings-note">
                Set ATHENA_TELEGRAM_BOT_TOKEN and ATHENA_TELEGRAM_CHAT_ID in the
                backend .env to enable Telegram delivery.
              </p>
            </div>
          </section>

          <section
            className="settings-section"
            id="settings-integrations"
            tabIndex={-1}
            aria-labelledby="settings-maintenance-heading"
          >
            <div className="settings-section-head">
              <div>
                <h2 id="settings-maintenance-heading">Safe maintenance</h2>
                <p>
                  Non-destructive actions only. Backend restarts and .env changes are
                  done on the host, not from this page.
                </p>
              </div>
            </div>
            <div className="settings-card settings-maintenance">
              <div className="settings-maintenance-row">
                <div>
                  <strong>Google connection</strong>
                  <p>
                    {googleConnected
                      ? 'Google is connected. Review consent and reconnect from the Google page.'
                      : 'Connect Google from the Google page when you are ready.'}
                  </p>
                </div>
                <button
                  type="button"
                  className="button button--small"
                  onClick={onConnectGoogle}
                >
                  <GoogleIcon size={14} />
                  {googleConnected ? 'Reconnect Google' : 'Connect Google'}
                </button>
              </div>
              <div className="settings-maintenance-row">
                <div>
                  <strong>Search result cache</strong>
                  <p>
                    {searchCache
                      ? `${searchCache.entries} ${
                          searchCache.entries === 1 ? 'entry' : 'entries'
                        } · ${searchCache.size_chars} characters · ${searchCache.hits} ${
                          searchCache.hits === 1 ? 'hit' : 'hits'
                        }`
                      : 'Cache statistics unavailable.'}
                  </p>
                </div>
                <button
                  type="button"
                  className="button button--small"
                  disabled={isClearingSearchCache || !searchCache}
                  onClick={() => {
                    void onClearSearchCache();
                  }}
                >
                  {isClearingSearchCache ? 'Clearing…' : 'Clear search cache'}
                </button>
              </div>
              <div className="settings-maintenance-row">
                <div>
                  <strong>Secrets and backend access</strong>
                  <p>
                    Passwords, provider keys, bot tokens and Google credentials stay in
                    the backend .env. They cannot be viewed or edited in the dashboard.
                  </p>
                </div>
                <span className="settings-secret-note">
                  <LockIcon size={14} />
                  Environment only
                </span>
              </div>
              {maintenanceError && (
                <p className="settings-error" role="alert">
                  {maintenanceError}
                </p>
              )}
              {maintenanceNotice && (
                <p className="settings-notice" role="status">
                  {maintenanceNotice}
                  <button
                    type="button"
                    className="button button--small button--quiet"
                    onClick={onClearMaintenanceNotice}
                  >
                    Dismiss
                  </button>
                </p>
              )}
            </div>
          </section>
          {mode === 'demo' && (
            <p className="settings-note">
              Demo mode keeps these settings in memory only; they reset when the page
              reloads.
            </p>
          )}
        </>
      )}
    </section>
  );
}
