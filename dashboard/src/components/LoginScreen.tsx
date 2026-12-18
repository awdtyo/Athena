import { useState } from 'react';
import type { FormEvent } from 'react';
import type { DashboardMode, ReadyResponse } from '../api/types';
import type { ConnectionStatus } from '../hooks/useAthenaApp';
import { Brand } from './Brand';
import { NoticeBanner } from './Feedback';
import {
  AlertIcon,
  EyeIcon,
  EyeOffIcon,
  LockIcon,
  ShieldIcon,
  SparkIcon,
} from './Icons';
import { ProviderBadge, StatusPill } from './Status';

interface LoginScreenProps {
  mode: DashboardMode;
  connectionStatus: ConnectionStatus;
  readiness: ReadyResponse | null;
  statusError: string | null;
  sessionNotice: string | null;
  loginError: string | null;
  isLoggingIn: boolean;
  onLogin: (password: string) => Promise<void>;
  onClearLoginError: () => void;
  onRetryStatus: () => void;
}

export function LoginScreen({
  mode,
  connectionStatus,
  readiness,
  statusError,
  sessionNotice,
  loginError,
  isLoggingIn,
  onLogin,
  onClearLoginError,
  onRetryStatus,
}: LoginScreenProps) {
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const authMissing =
    connectionStatus === 'online' && readiness !== null && !readiness.checks.auth.configured;
  const error = localError ?? loginError;
  const disabled = isLoggingIn || authMissing || connectionStatus === 'offline';

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!password.trim()) {
      setLocalError('Enter your password to continue.');
      return;
    }
    setLocalError(null);
    void onLogin(password);
  };

  return (
    <main className="login-screen" id="main-content">
      <div className="login-layout">
        <section className="login-intro" aria-labelledby="login-heading">
          <Brand size="large" />
          <div className="login-intro-copy">
            <p className="eyebrow">Local-first assistant</p>
            <h1 id="login-heading">A quiet space for your thoughts.</h1>
            <p className="login-lede">
              Think out loud, shape ideas, and keep the thread. ATHENA runs on your local
              backend, with conversations stored on your machine and replies streamed from
              your configured provider.
            </p>
          </div>
          <ul className="login-points" aria-label="Workspace highlights">
            <li>
              <ShieldIcon size={17} />
              <span>Single-user, password-protected workspace</span>
            </li>
            <li>
              <LockIcon size={17} />
              <span>Session cookie stays in this browser</span>
            </li>
            <li>
              <SparkIcon size={17} />
              <span>Streaming replies with a Stop control</span>
            </li>
          </ul>
        </section>

        <section className="login-card" aria-labelledby="login-card-title">
          <div className="login-card-head">
            <div>
              <p className="eyebrow">Welcome back</p>
              <h2 id="login-card-title">Unlock ATHENA</h2>
            </div>
            <StatusPill status={connectionStatus} mode={mode} />
          </div>

          <div className="login-provider">
            <ProviderBadge
              mode={mode}
              status={connectionStatus}
              readiness={readiness}
            />
          </div>

          {sessionNotice && (
            <NoticeBanner
              tone="info"
              title="Session ended"
              message={sessionNotice}
              icon={<LockIcon size={18} />}
            />
          )}

          {authMissing && (
            <NoticeBanner
              tone="warning"
              title="Authentication is not configured"
              message="Set ATHENA_AUTH_PASSWORD_HASH in the backend environment and restart it before signing in."
            />
          )}

          {connectionStatus === 'offline' && (
            <NoticeBanner
              tone="danger"
              title="Can't reach the backend"
              message={
                statusError ??
                'Start the backend, check VITE_ATHENA_API_BASE_URL, and add this dashboard origin to ATHENA_ALLOWED_ORIGINS.'
              }
              actionLabel="Retry"
              onAction={onRetryStatus}
            />
          )}

          <form className="login-form" onSubmit={handleSubmit} noValidate>
            <label htmlFor="athena-password">Password</label>
            <div className="password-field">
              <input
                id="athena-password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                value={password}
                autoComplete="current-password"
                autoFocus
                placeholder="Enter your local password"
                disabled={isLoggingIn || authMissing}
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? 'login-error' : undefined}
                onChange={(event) => {
                  setPassword(event.target.value);
                  if (localError) {
                    setLocalError(null);
                  }
                  if (loginError) {
                    onClearLoginError();
                  }
                }}
              />
              <button
                type="button"
                className="password-toggle"
                onClick={() => setShowPassword((visible) => !visible)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                title={showPassword ? 'Hide password' : 'Show password'}
                disabled={isLoggingIn || authMissing}
              >
                {showPassword ? <EyeOffIcon size={18} /> : <EyeIcon size={18} />}
              </button>
            </div>

            {error && (
              <div className="form-error" id="login-error" role="alert">
                <AlertIcon size={16} />
                <span>{error}</span>
              </div>
            )}

            <button
              type="submit"
              className="button button--primary button--large button--full"
              disabled={disabled || password.trim().length === 0}
            >
              {isLoggingIn ? (
                <>
                  <span className="spinner spinner--small" aria-hidden="true" />
                  Signing in…
                </>
              ) : (
                <>
                  <LockIcon size={17} />
                  Sign in
                </>
              )}
            </button>
          </form>

          <p className="login-footnote">
            If sign-in cannot reach the backend, confirm it is running, that the configured API
            URL is correct, and that this dashboard origin is listed in{' '}
            <code>ATHENA_ALLOWED_ORIGINS</code>.
          </p>
        </section>
      </div>
    </main>
  );
}
