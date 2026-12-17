import { describe, expect, it } from 'vitest';
import {
  DEFAULT_API_BASE_URL,
  normalizeApiBaseUrl,
  readDashboardConfig,
} from './config';

describe('dashboard configuration', () => {
  it('defaults to the loopback backend and live mode', () => {
    expect(readDashboardConfig({})).toEqual({
      apiBaseUrl: DEFAULT_API_BASE_URL,
      demoMode: false,
    });
  });

  it('normalizes trailing slashes and simple base paths', () => {
    expect(normalizeApiBaseUrl('http://127.0.0.1:8000/')).toBe(
      'http://127.0.0.1:8000',
    );
    expect(normalizeApiBaseUrl('http://127.0.0.1:8000/api///')).toBe(
      'http://127.0.0.1:8000/api',
    );
    expect(normalizeApiBaseUrl('http://localhost:8000')).toBe(
      'http://localhost:8000',
    );
    expect(normalizeApiBaseUrl('http://[::1]:8000')).toBe(
      'http://[::1]:8000',
    );
  });

  it('rejects non-loopback hosts, credentials, query strings, fragments and non-http URLs', () => {
    expect(() => normalizeApiBaseUrl('https://example.test/api')).toThrow(
      /loopback host/,
    );
    expect(() => normalizeApiBaseUrl('http://user:pass@127.0.0.1:8000')).toThrow(
      /credentials/,
    );
    expect(() => normalizeApiBaseUrl('http://127.0.0.1:8000/?x=1')).toThrow(
      /query string or fragment/,
    );
    expect(() => normalizeApiBaseUrl('http://127.0.0.1:8000/#hash')).toThrow(
      /query string or fragment/,
    );
    expect(() => normalizeApiBaseUrl('file:///tmp/athena')).toThrow(/http/);
    expect(() => normalizeApiBaseUrl('not a url')).toThrow(/valid http/);
  });

  it('enables demo mode only for the explicit true value', () => {
    expect(
      readDashboardConfig({ VITE_ATHENA_DEMO_MODE: 'true' }).demoMode,
    ).toBe(true);
    expect(readDashboardConfig({ VITE_ATHENA_DEMO_MODE: '1' }).demoMode).toBe(
      false,
    );
    expect(
      readDashboardConfig({ VITE_ATHENA_DEMO_MODE: 'false' }).demoMode,
    ).toBe(false);
  });
});
