import { describe, expect, it } from 'vitest';
import {
  DEFAULT_API_BASE_URL,
  getApiOriginWarning,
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

  it('allows HTTPS network and Tailscale hosts', () => {
    expect(
      normalizeApiBaseUrl('https://athena-laptop.tailnet-example.ts.net/'),
    ).toBe('https://athena-laptop.tailnet-example.ts.net');
    expect(
      normalizeApiBaseUrl('https://athena-laptop.tailnet-example.ts.net:8443/api///'),
    ).toBe('https://athena-laptop.tailnet-example.ts.net:8443/api');
  });

  it('rejects insecure non-loopback hosts, credentials, query strings, fragments and non-http URLs', () => {
    expect(() => normalizeApiBaseUrl('http://example.test/api')).toThrow(
      /HTTPS for non-loopback/,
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

  it('rejects values with a doubled scheme or missing scheme separators', () => {
    expect(() =>
      normalizeApiBaseUrl('https://https://raspberrypi.tail92afaf.ts.net'),
    ).toThrow(/single http\(s\) scheme/);
    expect(() =>
      normalizeApiBaseUrl('https://http://raspberrypi.tail92afaf.ts.net'),
    ).toThrow(/single http\(s\) scheme/);
    expect(() =>
      normalizeApiBaseUrl('https//raspberrypi.tail92afaf.ts.net'),
    ).toThrow(/valid http/);
  });

  it('accepts local dashboard/API port differences but warns on host or scheme mismatches', () => {
    expect(
      getApiOriginWarning(
        'http://127.0.0.1:8000',
        'http://127.0.0.1:5173',
      ),
    ).toBeNull();
    expect(
      getApiOriginWarning(
        'https://athena-laptop.tailnet-example.ts.net',
        'https://athena-laptop.tailnet-example.ts.net:8443',
      ),
    ).toBeNull();

    const localVsTailscale = getApiOriginWarning(
      'https://aditya-4.tail92afaf.ts.net',
      'http://127.0.0.1:5173',
    );
    expect(localVsTailscale).toContain('http://127.0.0.1:5173');
    expect(localVsTailscale).toContain('https://aditya-4.tail92afaf.ts.net');
    expect(localVsTailscale).toMatch(/SameSite=Strict/);
    expect(localVsTailscale).toMatch(/VITE_ATHENA_API_BASE_URL/);

    expect(
      getApiOriginWarning(
        'http://127.0.0.1:8000',
        'https://athena-laptop.tailnet-example.ts.net:8443',
      ),
    ).toMatch(/different origins|SameSite=Strict/);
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
