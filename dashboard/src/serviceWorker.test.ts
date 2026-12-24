import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import vm from 'node:vm';
import { describe, expect, it, vi } from 'vitest';

const workerSource = readFileSync(resolve(process.cwd(), 'public/sw.js'), 'utf8');

function loadWorker() {
  const listeners = new Map<string, (event: unknown) => void>();
  const context: Record<string, unknown> = {
    URL,
    console,
    addEventListener: vi.fn((type: string, handler: (event: unknown) => void) => {
      listeners.set(type, handler);
    }),
    skipWaiting: vi.fn(),
    registration: { showNotification: vi.fn(async () => undefined) },
    clients: {
      claim: vi.fn(async () => undefined),
      matchAll: vi.fn(async () => []),
      openWindow: vi.fn(async () => null),
    },
    location: { origin: 'https://athena.test' },
  };
  context.self = context;
  vm.runInNewContext(workerSource, context);
  return { context, listeners };
}

function pushEvent(payload: unknown) {
  const pending: Promise<unknown>[] = [];
  return {
    event: {
      data: payload,
      waitUntil: (promise: Promise<unknown>) => pending.push(promise),
    },
    wait: () => Promise.all(pending),
  };
}

describe('ATHENA service worker Web Push handling', () => {
  it('registers no no-op fetch handler so navigation has no extra overhead', () => {
    const { listeners } = loadWorker();
    expect(listeners.has('fetch')).toBe(false);
  });

  it('shows notifications with the server payload and safe navigation data', async () => {
    const { context, listeners } = loadWorker();
    const push = pushEvent({
      json: () => ({
        title: 'Visible title',
        body: 'Visible body',
        tag: 'athena-n1',
        notification_id: 'n1',
        target: 'tasks',
      }),
    });
    listeners.get('push')?.(push.event);
    await push.wait();
    expect(context.registration).toMatchObject({
      showNotification: expect.any(Function),
    });
    const showNotification = (
      context.registration as { showNotification: ReturnType<typeof vi.fn> }
    ).showNotification;
    expect(showNotification).toHaveBeenCalledWith('Visible title', {
      body: 'Visible body',
      tag: 'athena-n1',
      data: {
        target: 'tasks',
        notification_id: 'n1',
        url: '/?view=tasks',
      },
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
    });
  });

  it('falls back to generic text and today for malformed or unsafe payloads', async () => {
    const { context, listeners } = loadWorker();
    const push = pushEvent({
      json: () => {
        throw new Error('not json');
      },
    });
    listeners.get('push')?.(push.event);
    await push.wait();
    const showNotification = (
      context.registration as { showNotification: ReturnType<typeof vi.fn> }
    ).showNotification;
    expect(showNotification).toHaveBeenCalledWith(
      'ATHENA',
      expect.objectContaining({
        body: 'You have a new ATHENA notification.',
        data: expect.objectContaining({
          target: 'today',
          url: '/?view=today',
        }),
      }),
    );

    const unsafe = pushEvent({
      json: () => ({ body: 'Alert', target: 'javascript:alert(1)' }),
    });
    listeners.get('push')?.(unsafe.event);
    await unsafe.wait();
    expect(showNotification).toHaveBeenLastCalledWith(
      'ATHENA',
      expect.objectContaining({
        body: 'Alert',
        data: expect.objectContaining({
          target: 'today',
          url: '/?view=today',
        }),
      }),
    );
  });

  it('focuses an open window and posts the notification target on click', async () => {
    const { context, listeners } = loadWorker();
    const client = {
      url: 'https://athena.test/',
      postMessage: vi.fn(),
      focus: vi.fn(async () => undefined),
    };
    const matchAll = (
      context.clients as { matchAll: ReturnType<typeof vi.fn> }
    ).matchAll;
    matchAll.mockResolvedValueOnce([client]);
    const pending: Promise<unknown>[] = [];
    const close = vi.fn();
    listeners.get('notificationclick')?.({
      notification: { close, data: { target: 'tasks' } },
      waitUntil: (promise: Promise<unknown>) => pending.push(promise),
    });
    await Promise.all(pending);
    expect(close).toHaveBeenCalledTimes(1);
    expect(client.postMessage).toHaveBeenCalledWith({
      type: 'athena:notification-click',
      target: 'tasks',
    });
    expect(client.focus).toHaveBeenCalledTimes(1);
    expect(
      (context.clients as { openWindow: ReturnType<typeof vi.fn> }).openWindow,
    ).not.toHaveBeenCalled();
  });

  it('opens the relevant app page when no window is open', async () => {
    const { context, listeners } = loadWorker();
    const pending: Promise<unknown>[] = [];
    listeners.get('notificationclick')?.({
      notification: { close: vi.fn(), data: { target: 'files' } },
      waitUntil: (promise: Promise<unknown>) => pending.push(promise),
    });
    await Promise.all(pending);
    expect(
      (context.clients as { openWindow: ReturnType<typeof vi.fn> }).openWindow,
    ).toHaveBeenCalledWith('https://athena.test/?view=files');

    const unsafe: Promise<unknown>[] = [];
    listeners.get('notificationclick')?.({
      notification: {
        close: vi.fn(),
        data: { target: 'https://evil.example' },
      },
      waitUntil: (promise: Promise<unknown>) => unsafe.push(promise),
    });
    await Promise.all(unsafe);
    expect(
      (context.clients as { openWindow: ReturnType<typeof vi.fn> }).openWindow,
    ).toHaveBeenLastCalledWith('https://athena.test/?view=today');
  });
});
