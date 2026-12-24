import { describe, expect, it } from 'vitest';
import { LiveAthenaApi } from './liveApi';
import { MockAthenaApi } from './mockApi';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createFetch(handler: (url: string, init: RequestInit) => Response) {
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

const subscription = {
  id: 'push-1',
  label: 'Phone',
  created_at: '2026-12-24T10:00:00.000Z',
  updated_at: '2026-12-24T10:00:00.000Z',
  last_success_at: null,
  last_failure_at: null,
  failure_count: 0,
};

const baseUrl = 'http://127.0.0.1:8000';

describe('LiveAthenaApi phone notifications', () => {
  it('reads status and registers, removes and tests push subscriptions', async () => {
    const { fetchImpl, calls } = createFetch((url, init) => {
      const method = init.method ?? 'GET';
      if (url.endsWith('/notifications/push') && method === 'GET') {
        return jsonResponse({
          configured: true,
          public_key: 'synthetic-public-key',
          subscriptions: [subscription],
          max_subscriptions: 5,
        });
      }
      if (url.endsWith('/notifications/push/subscriptions') && method === 'POST') {
        return jsonResponse({ subscription }, 201);
      }
      if (
        url.endsWith('/notifications/push/subscriptions/push-1') &&
        method === 'DELETE'
      ) {
        return jsonResponse({ removed: true, subscription_id: 'push-1' });
      }
      if (url.endsWith('/notifications/push/test') && method === 'POST') {
        return jsonResponse({ delivered: 1, failed: 0, removed: 0 });
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    const status = await api.getPushNotificationStatus();
    expect(status.configured).toBe(true);
    expect(status.public_key).toBe('synthetic-public-key');
    expect(status.subscriptions).toHaveLength(1);
    expect(status.max_subscriptions).toBe(5);

    const registered = await api.registerPushSubscription({
      endpoint: 'https://fcm.googleapis.com/fcm/send/synthetic',
      expiration_time: null,
      keys: { p256dh: 'p256dh-value', auth: 'auth-value' },
      label: 'Phone',
    });
    expect(registered.subscription.id).toBe('push-1');
    expect(calls[1].url).toBe(`${baseUrl}/notifications/push/subscriptions`);
    expect(calls[1].init.method).toBe('POST');
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      endpoint: 'https://fcm.googleapis.com/fcm/send/synthetic',
      expiration_time: null,
      keys: { p256dh: 'p256dh-value', auth: 'auth-value' },
      label: 'Phone',
    });

    const removed = await api.removePushSubscription('push-1');
    expect(removed).toEqual({ removed: true, subscription_id: 'push-1' });
    expect(calls[2].url).toBe(
      `${baseUrl}/notifications/push/subscriptions/push-1`,
    );
    expect(calls[2].init.method).toBe('DELETE');

    const tested = await api.sendPushTestNotification();
    expect(tested).toEqual({ delivered: 1, failed: 0, removed: 0 });
    expect(calls[3].url).toBe(`${baseUrl}/notifications/push/test`);
    expect(calls[3].init.method).toBe('POST');
  });

  it('rejects malformed push payloads', async () => {
    const { fetchImpl } = createFetch(() =>
      jsonResponse({
        configured: true,
        public_key: null,
        subscriptions: [{ id: 'broken' }],
        max_subscriptions: 5,
      }),
    );
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    await expect(api.getPushNotificationStatus()).rejects.toMatchObject({
      code: 'invalid_response',
    });

    const malformedRegister = new LiveAthenaApi({
      baseUrl,
      fetchImpl: createFetch(() =>
        jsonResponse({ subscription: { id: 'missing-fields' } }),
      ).fetchImpl,
    });
    await expect(
      malformedRegister.registerPushSubscription({
        endpoint: 'https://fcm.googleapis.com/fcm/send/synthetic',
        expiration_time: null,
        keys: { p256dh: 'value', auth: 'value' },
      }),
    ).rejects.toMatchObject({ code: 'invalid_response' });
  });
});

describe('MockAthenaApi phone notifications', () => {
  it('reports unconfigured push as unavailable', async () => {
    const api = new MockAthenaApi({ latencyMs: 0 });
    const status = await api.getPushNotificationStatus();
    expect(status.configured).toBe(false);
    expect(status.public_key).toBeNull();
    expect(status.subscriptions).toEqual([]);
    await expect(
      api.registerPushSubscription({
        endpoint: 'https://fcm.googleapis.com/fcm/send/synthetic',
        expiration_time: null,
        keys: { p256dh: 'value', auth: 'value' },
      }),
    ).rejects.toMatchObject({ code: 'invalid_push_subscription' });
    await expect(api.sendPushTestNotification()).rejects.toMatchObject({
      code: 'web_push_not_configured',
    });
  });

  it('manages subscriptions and test delivery in configured mock mode', async () => {
    let now = new Date('2026-12-24T10:00:00.000Z');
    const api = new MockAthenaApi({
      latencyMs: 0,
      pushConfigured: true,
      now: () => now,
    });
    const status = await api.getPushNotificationStatus();
    expect(status.configured).toBe(true);
    expect(status.public_key).toBeTruthy();

    await expect(api.sendPushTestNotification()).rejects.toMatchObject({
      code: 'push_not_subscribed',
    });

    const input = {
      endpoint: 'https://fcm.googleapis.com/fcm/send/synthetic-one',
      expiration_time: null,
      keys: { p256dh: 'p256dh-value', auth: 'auth-value' },
      label: '  My   phone ',
    };
    const first = await api.registerPushSubscription(input);
    expect(first.subscription.label).toBe('My phone');
    expect(JSON.stringify(first)).not.toContain('synthetic-one');
    expect(JSON.stringify(first)).not.toContain('p256dh-value');
    expect(JSON.stringify(first)).not.toContain('auth-value');

    now = new Date('2026-12-24T10:05:00.000Z');
    const duplicate = await api.registerPushSubscription({
      ...input,
      label: 'Updated phone',
    });
    expect(duplicate.subscription.id).toBe(first.subscription.id);
    expect(duplicate.subscription.label).toBe('Updated phone');
    expect((await api.getPushNotificationStatus()).subscriptions).toHaveLength(1);

    const tested = await api.sendPushTestNotification();
    expect(tested).toEqual({ delivered: 1, failed: 0, removed: 0 });
    const afterTest = await api.getPushNotificationStatus();
    expect(afterTest.subscriptions[0].last_success_at).toBe(
      '2026-12-24T10:05:00.000Z',
    );

    for (let index = 2; index <= 5; index += 1) {
      await api.registerPushSubscription({
        ...input,
        endpoint: `https://fcm.googleapis.com/fcm/send/synthetic-${index}`,
      });
    }
    await expect(
      api.registerPushSubscription({
        ...input,
        endpoint: 'https://fcm.googleapis.com/fcm/send/synthetic-six',
      }),
    ).rejects.toMatchObject({ code: 'push_subscription_limit' });

    const removed = await api.removePushSubscription(first.subscription.id);
    expect(removed).toEqual({
      removed: true,
      subscription_id: first.subscription.id,
    });
    await expect(
      api.removePushSubscription(first.subscription.id),
    ).rejects.toMatchObject({ code: 'push_subscription_not_found' });
    expect((await api.getPushNotificationStatus()).subscriptions).toHaveLength(4);
  });
});
