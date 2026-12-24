import { describe, expect, it, vi } from 'vitest';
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

const notification = {
  id: 'notification-1',
  kind: 'reminder',
  title: 'Synthetic reminder',
  body: 'Synthetic body',
  priority: 'normal',
  action_label: 'Open tasks',
  action_target: 'tasks',
  status: 'unread',
  channel_state: 'delivered',
  deliver_at: '2026-12-24T10:00:00.000Z',
  created_at: '2026-12-24T10:00:00.000Z',
  updated_at: '2026-12-24T10:00:00.000Z',
  delivered_at: '2026-12-24T10:00:05.000Z',
  read_at: null,
};

describe('LiveAthenaApi Phase 5 notifications', () => {
  it('lists notifications with filters and manages read state', async () => {
    const { fetchImpl, calls } = createFetch((url, init) => {
      const method = init.method ?? 'GET';
      if (url.includes('/notifications?') && method === 'GET') {
        return jsonResponse({
          notifications: [notification],
          total: 1,
          unread_count: 1,
          limit: 10,
          offset: 5,
        });
      }
      if (url.endsWith('/notifications/notification-1/read') && method === 'POST') {
        return jsonResponse({
          notification: { ...notification, status: 'read', read_at: '2026-12-24T10:05:00.000Z' },
        });
      }
      if (url.endsWith('/notifications/notification-1/dismiss') && method === 'POST') {
        return jsonResponse({
          notification: { ...notification, status: 'dismissed' },
        });
      }
      if (url.endsWith('/notifications/read-all') && method === 'POST') {
        return jsonResponse({ updated: 2 });
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    const listed = await api.listNotifications({ status: 'unread', limit: 10, offset: 5 });
    expect(listed.total).toBe(1);
    expect(listed.unread_count).toBe(1);
    expect(listed.notifications[0].title).toBe('Synthetic reminder');
    expect(calls[0].url).toContain('/notifications?');
    expect(calls[0].url).toContain('status=unread');
    expect(calls[0].url).toContain('limit=10');
    expect(calls[0].url).toContain('offset=5');

    const read = await api.markNotificationRead('notification-1');
    expect(read.status).toBe('read');
    expect(calls[1].url).toBe('http://127.0.0.1:8000/notifications/notification-1/read');
    expect(calls[1].init.method).toBe('POST');

    const dismissed = await api.dismissNotification('notification-1');
    expect(dismissed.status).toBe('dismissed');

    const all = await api.markAllNotificationsRead();
    expect(all.updated).toBe(2);
  });

  it('rejects invalid notification payloads', async () => {
    const { fetchImpl } = createFetch(() =>
      jsonResponse({ notifications: [{ id: 'broken' }], total: 1, unread_count: 0, limit: 50, offset: 0 }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });
    await expect(api.listNotifications()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });
});

describe('MockAthenaApi Phase 5 notifications offline', () => {
  it('lists, reads, dismisses and marks all read without storage', async () => {
    const setItemSpy = vi.spyOn(Storage.prototype, 'setItem');
    try {
      const api = new MockAthenaApi({
        latencyMs: 0,
        now: () => new Date('2026-12-24T10:00:00.000Z'),
      });
      const initial = await api.listNotifications();
      expect(initial.notifications.map((item) => item.id)).toEqual([
        'notification-1',
        'notification-2',
        'notification-3',
      ]);
      expect(initial.unread_count).toBe(2);

      const read = await api.markNotificationRead('notification-1');
      expect(read.status).toBe('read');
      expect((await api.listNotifications()).unread_count).toBe(1);

      const dismissed = await api.dismissNotification('notification-2');
      expect(dismissed.status).toBe('dismissed');
      const active = await api.listNotifications();
      expect(active.total).toBe(2);
      expect(active.notifications.map((item) => item.id)).not.toContain('notification-2');
      expect(active.unread_count).toBe(0);

      const dismissedOnly = await api.listNotifications({ status: 'dismissed' });
      expect(dismissedOnly.notifications.map((item) => item.id)).toEqual([
        'notification-2',
      ]);

      const fresh = new MockAthenaApi({ latencyMs: 0 });
      expect((await fresh.markAllNotificationsRead()).updated).toBe(2);
      expect((await fresh.listNotifications()).unread_count).toBe(0);

      await expect(api.markNotificationRead('missing')).rejects.toMatchObject({
        code: 'notification_not_found',
      });
      expect(setItemSpy).not.toHaveBeenCalled();
    } finally {
      setItemSpy.mockRestore();
    }
  });
});
