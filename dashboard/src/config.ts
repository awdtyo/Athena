export interface DashboardConfig {
  apiBaseUrl: string;
  demoMode: boolean;
}

interface DashboardEnv {
  VITE_ATHENA_API_BASE_URL?: string;
  VITE_ATHENA_DEMO_MODE?: string;
  [key: string]: unknown;
}

export const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000';

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]', '::1']);

/**
 * Validate the browser-visible API base URL. Loopback HTTP is allowed for local
 * development. Network and Tailscale URLs must use HTTPS so the session cookie,
 * password and voice permissions stay inside a secure browser context.
 * Credentials never belong in VITE_ variables or browser code.
 */
export function normalizeApiBaseUrl(rawValue: string | undefined): string {
  const value = (rawValue ?? '').trim();
  if (!value) {
    return DEFAULT_API_BASE_URL;
  }

  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    throw new Error(
      'VITE_ATHENA_API_BASE_URL must be a valid http(s) URL, for example http://127.0.0.1:8000.',
    );
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('VITE_ATHENA_API_BASE_URL must use http:// or https://.');
  }
  if (!LOOPBACK_HOSTS.has(parsed.hostname) && parsed.protocol !== 'https:') {
    throw new Error(
      'VITE_ATHENA_API_BASE_URL must use HTTPS for non-loopback hosts, such as a Tailscale Serve URL.',
    );
  }
  if (parsed.username || parsed.password) {
    throw new Error('VITE_ATHENA_API_BASE_URL must not contain credentials.');
  }
  if (parsed.search || parsed.hash) {
    throw new Error('VITE_ATHENA_API_BASE_URL must not contain a query string or fragment.');
  }

  const path = parsed.pathname.replace(/\/+$/, '');
  return `${parsed.origin}${path}`;
}

export function readDashboardConfig(env: DashboardEnv = import.meta.env): DashboardConfig {
  return {
    apiBaseUrl: normalizeApiBaseUrl(env.VITE_ATHENA_API_BASE_URL),
    demoMode: env.VITE_ATHENA_DEMO_MODE === 'true',
  };
}
