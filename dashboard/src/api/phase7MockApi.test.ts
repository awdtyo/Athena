import { describe, expect, it, vi } from 'vitest';
import { MockAthenaApi } from './mockApi';
import type { GoogleServiceId } from './types';

const fixedNow = () => new Date('2026-12-20T10:00:00.000Z');

describe('MockAthenaApi Phase 7 Google integration', () => {
  it('serves synthetic read-only Google state and mutates only demo state without network calls', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('Demo mode must not contact the network'));

    const initial = await api.getGoogleStatus();
    expect(initial.enabled).toBe(true);
    expect(initial.connected).toBe(true);
    expect(initial.account?.email).toBe('demo.student@example.invalid');
    expect(initial.write_features.every((feature) => !feature.enabled)).toBe(
      true,
    );
    const calendar = initial.services.find((service) => service.id === 'calendar');
    expect(calendar?.state).toBe('ready');
    expect(calendar?.read_available).toBe(true);
    const gmail = initial.services.find((service) => service.id === 'gmail');
    expect(gmail?.read_enabled).toBe(false);
    expect(gmail?.read_available).toBe(false);

    const seededAudit = await api.getGoogleAudit();
    expect(seededAudit.total).toBeGreaterThanOrEqual(2);
    expect(seededAudit.actions.some((action) => action.action === 'oauth_callback')).toBe(
      true,
    );

    const calendarCheck = await api.checkGoogleService('calendar');
    expect(calendarCheck.ok).toBe(true);
    expect(calendarCheck.status).toBe('available');

    const gmailCheck = await api.checkGoogleService('gmail');
    expect(gmailCheck.ok).toBe(false);
    expect(gmailCheck.status).toBe('unavailable');

    const withdrawn = await api.updateGoogleConsent('calendar', false);
    expect(withdrawn.consent_granted).toBe(false);
    const afterWithdraw = await api.getGoogleStatus();
    const withdrawnCalendar = afterWithdraw.services.find(
      (service) => service.id === 'calendar',
    );
    expect(withdrawnCalendar?.consent_granted).toBe(false);
    expect(withdrawnCalendar?.state).toBe('needs_consent');
    expect(withdrawnCalendar?.read_available).toBe(false);

    const granted = await api.updateGoogleConsent('calendar', true);
    expect(granted.consent_granted).toBe(true);

    const started = await api.startGoogleOAuth();
    expect(started.authorization_url).toContain(
      'https://demo.athena.invalid/google/oauth/authorize',
    );
    expect(started.scopes).toEqual((await api.getGoogleStatus()).required_scopes);

    const disconnected = await api.disconnectGoogle();
    expect(disconnected.connected).toBe(false);
    expect(disconnected.revoked).toBe(true);
    const afterDisconnect = await api.getGoogleStatus();
    expect(afterDisconnect.connected).toBe(false);
    expect(afterDisconnect.account).toBeNull();
    expect(afterDisconnect.granted_scopes).toEqual([]);
    expect(afterDisconnect.can_disconnect).toBe(false);

    const audit = await api.getGoogleAudit({ service: 'calendar', limit: 2 });
    expect(audit.actions.every((action) => action.service === 'calendar')).toBe(
      true,
    );
    expect(audit.actions.length).toBeLessThanOrEqual(2);
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('validates service names and audit paging', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });

    await expect(
      api.checkGoogleService('unknown' as GoogleServiceId),
    ).rejects.toMatchObject({ status: 422, code: 'google_validation_error' });
    await expect(
      api.updateGoogleConsent('unknown' as GoogleServiceId, true),
    ).rejects.toMatchObject({ status: 422, code: 'google_validation_error' });
    await expect(
      api.getGoogleAudit({ limit: 0 }),
    ).rejects.toMatchObject({ status: 422, code: 'google_validation_error' });
    await expect(
      api.getGoogleAudit({ offset: -1 }),
    ).rejects.toMatchObject({ status: 422, code: 'google_validation_error' });
    await expect(
      api.getGoogleAudit({ service: 'unknown' as GoogleServiceId }),
    ).rejects.toMatchObject({ status: 422, code: 'google_validation_error' });
  });
});
