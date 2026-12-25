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
  if (/^https?:$/i.test(parsed.hostname) || parsed.pathname.startsWith('//')) {
    throw new Error(
      'VITE_ATHENA_API_BASE_URL must contain a single http(s) scheme, for example https://athena-laptop.tailnet-example.ts.net.',
    );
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

/**
 * Warn when the dashboard page and the API sit on different schemes or hosts.
 * Port differences are fine for SameSite cookies, but a browser page on one
 * hostname/ scheme cannot send a SameSite=Strict session cookie to another.
 */
export function getApiOriginWarning(
  apiBaseUrl: string,
  dashboardOrigin: string,
): string | null {
  let api: URL;
  let page: URL;
  try {
    page = new URL(dashboardOrigin);
    api = new URL(apiBaseUrl, dashboardOrigin);
  } catch {
    return null;
  }
  if (page.protocol === api.protocol && page.hostname === api.hostname) {
    return null;
  }
  return (
    `This dashboard is open at ${page.origin} but it calls the API at ${api.origin}. ` +
    'Sign-in cookies are SameSite=Strict, so they will not be sent between these origins and ' +
    'sign-in may appear to succeed and then immediately end. Use the same scheme and hostname ' +
    'for both (for example open the dashboard through Tailscale Serve on the API host), or set ' +
    'VITE_ATHENA_API_BASE_URL to the local backend (for example http://127.0.0.1:8000) and ' +
    'restart the Vite dev server.'
  );
}
