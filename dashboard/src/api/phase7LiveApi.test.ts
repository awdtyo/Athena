import { describe, expect, it } from 'vitest';
import { LiveAthenaApi } from './liveApi';
import { ApiError } from './errors';
import { fakeGoogleAuditAction, fakeGoogleStatus } from '../test/fakes';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createFetch(
  handler: (url: string, init: RequestInit) => Promise<Response>,
) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl: typeof fetch = async (input, init = {}) => {
    const url =
      typeof input === 'string'
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    calls.push({ url, init });
    return handler(url, init);
  };
  return { fetchImpl, calls };
}

const baseUrl = 'http://127.0.0.1:8000';

describe('LiveAthenaApi Phase 7 Google endpoints', () => {
  it('maps status, OAuth start, disconnect, consent, audit and check requests', async () => {
    const auditAction = { ...fakeGoogleAuditAction, metadata: { synthetic: true } };
    const { fetchImpl, calls } = createFetch(async (url, init) => {
      const method = init.method ?? 'GET';
      if (url.endsWith('/google/status')) {
        return jsonResponse(fakeGoogleStatus);
      }
      if (url.endsWith('/google/oauth/start') && method === 'POST') {
        return jsonResponse({
          authorization_url:
            'https://accounts.google.com/o/oauth2/v2/auth?state=synthetic-state',
          scopes: [...fakeGoogleStatus.required_scopes],
          expires_in: 600,
        });
      }
      if (url.endsWith('/google/disconnect') && method === 'POST') {
        return jsonResponse({
          connected: false,
          local_tokens_deleted: true,
          revoked: true,
          revoke_status: 'revoked',
          message: 'Disconnected. Google confirmed the grant was revoked.',
        });
      }
      if (url.endsWith('/google/consent') && method === 'PUT') {
        return jsonResponse({
          service: 'calendar',
          consent_granted: false,
          consent_required: true,
        });
      }
      if (url.includes('/google/audit?')) {
        return jsonResponse({
          actions: [auditAction],
          total: 1,
          limit: 5,
          offset: 2,
        });
      }
      if (url.endsWith('/google/check') && method === 'POST') {
        return jsonResponse({
          service: 'calendar',
          ok: true,
          status: 'available',
          message: 'Calendar responded successfully.',
          checked_at: '2026-12-17T10:00:00.000Z',
        });
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    const status = await api.getGoogleStatus();
    expect(status.connected).toBe(true);
    expect(calls[0].url).toBe(`${baseUrl}/google/status`);
    expect(calls[0].init.credentials).toBe('include');

    const started = await api.startGoogleOAuth();
    expect(started.authorization_url).toContain('https://accounts.google.com/');
    expect(calls[1].url).toBe(`${baseUrl}/google/oauth/start`);
    expect(calls[1].init.method).toBe('POST');
    expect(calls[1].init.credentials).toBe('include');

    const disconnected = await api.disconnectGoogle();
    expect(disconnected.revoked).toBe(true);
    expect(calls[2].url).toBe(`${baseUrl}/google/disconnect`);
    expect(calls[2].init.method).toBe('POST');

    const consent = await api.updateGoogleConsent('calendar', false);
    expect(consent.consent_granted).toBe(false);
    expect(calls[3].url).toBe(`${baseUrl}/google/consent`);
    expect(calls[3].init.method).toBe('PUT');
    expect(JSON.parse(String(calls[3].init.body))).toEqual({
      service: 'calendar',
      granted: false,
    });

    const audit = await api.getGoogleAudit({
      limit: 5,
      offset: 2,
      service: 'calendar',
    });
    expect(audit.actions).toHaveLength(1);
    expect(calls[4].url).toBe(
      `${baseUrl}/google/audit?limit=5&offset=2&service=calendar`,
    );

    const checked = await api.checkGoogleService('calendar');
    expect(checked.ok).toBe(true);
    expect(calls[5].url).toBe(`${baseUrl}/google/check`);
    expect(calls[5].init.method).toBe('POST');
    expect(JSON.parse(String(calls[5].init.body))).toEqual({
      service: 'calendar',
    });
  });

  it('surfaces backend Google errors and rejects malformed payloads', async () => {
    const { fetchImpl } = createFetch(async (url) => {
      if (url.endsWith('/google/oauth/start')) {
        return jsonResponse(
          {
            error: {
              code: 'google_not_configured',
              message: 'Google OAuth is not configured.',
            },
          },
          409,
        );
      }
      if (url.endsWith('/google/status')) {
        return jsonResponse({ ...fakeGoogleStatus, services: 'broken' });
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    const error = await api
      .startGoogleOAuth()
      .catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 409,
      code: 'google_not_configured',
      message: 'Google OAuth is not configured.',
    });

    await expect(api.getGoogleStatus()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });
});
