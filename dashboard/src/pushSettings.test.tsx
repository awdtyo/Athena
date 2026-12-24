import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { MockAthenaApi } from './api/mockApi';

const originalIsSecureContext = Object.getOwnPropertyDescriptor(
  window,
  'isSecureContext',
);
const originalPushManager = Object.getOwnPropertyDescriptor(window, 'PushManager');
const originalNotification = Object.getOwnPropertyDescriptor(window, 'Notification');
const originalServiceWorker = Object.getOwnPropertyDescriptor(
  navigator,
  'serviceWorker',
);

function restoreProperty(
  target: object,
  key: string,
  descriptor: PropertyDescriptor | undefined,
) {
  if (descriptor) {
    Object.defineProperty(target, key, descriptor);
  } else {
    delete (target as Record<string, unknown>)[key];
  }
}

afterEach(() => {
  vi.restoreAllMocks();
  restoreProperty(window, 'isSecureContext', originalIsSecureContext);
  restoreProperty(window, 'PushManager', originalPushManager);
  restoreProperty(window, 'Notification', originalNotification);
  restoreProperty(navigator, 'serviceWorker', originalServiceWorker);
});

function installBrowserPushMock(initialPermission: 'default' | 'denied' | 'granted') {
  Object.defineProperty(window, 'isSecureContext', {
    configurable: true,
    value: true,
  });
  Object.defineProperty(window, 'PushManager', {
    configurable: true,
    value: function PushManager() {},
  });
  let permission = initialPermission;
  const requestPermission = vi.fn(async () => {
    if (permission === 'default') {
      permission = 'granted';
    }
    return permission;
  });
  Object.defineProperty(window, 'Notification', {
    configurable: true,
    value: {
      get permission() {
        return permission;
      },
      requestPermission,
    },
  });
  let current: PushSubscription | null = null;
  const unsubscribe = vi.fn(async () => {
    current = null;
    return true;
  });
  const subscription = {
    endpoint: 'https://fcm.googleapis.com/fcm/send/synthetic-token',
    expirationTime: null,
    options: { userVisibleOnly: true, applicationServerKey: null },
    getKey: (name: PushEncryptionKeyName) =>
      name === 'p256dh'
        ? new Uint8Array([1, 2, 3]).buffer
        : new Uint8Array([4, 5, 6]).buffer,
    unsubscribe,
    toJSON: () => ({}),
  } as unknown as PushSubscription;
  const subscribe = vi.fn(async () => {
    current = subscription;
    return subscription;
  });
  const pushManager = {
    getSubscription: vi.fn(async () => current),
    subscribe,
  };
  const registration = { pushManager };
  const serviceWorker = {
    getRegistration: vi.fn(async () => registration),
    register: vi.fn(async () => registration),
    ready: Promise.resolve(registration),
  };
  Object.defineProperty(navigator, 'serviceWorker', {
    configurable: true,
    value: serviceWorker,
  });
  return { requestPermission, subscribe, unsubscribe, subscription };
}

async function openSettings(user: ReturnType<typeof userEvent.setup>) {
  const nav = await screen.findByRole('navigation', { name: 'Workspace' });
  await user.click(within(nav).getByRole('button', { name: 'Settings' }));
  expect(
    await screen.findByRole('heading', { name: 'Settings', level: 1 }),
  ).toBeInTheDocument();
  const section = document.getElementById('settings-notifications');
  if (!section) {
    throw new Error('Notifications settings section is missing.');
  }
  return section;
}

describe('Phone notifications settings', () => {
  it('enables this device, sends a test and removes the subscription', async () => {
    const browser = installBrowserPushMock('default');
    const user = userEvent.setup();
    const api = new MockAthenaApi({ latencyMs: 0, pushConfigured: true });
    const registerSpy = vi.spyOn(api, 'registerPushSubscription');
    const testSpy = vi.spyOn(api, 'sendPushTestNotification');
    render(<App api={api} />);
    const section = await openSettings(user);

    await waitFor(() =>
      expect(
        within(section).getByText(/0 of 5 subscriptions on this device/),
      ).toBeInTheDocument(),
    );
    expect(within(section).getByText(/Browser permission: Not asked yet/)).toBeInTheDocument();
    await user.click(
      within(section).getByRole('button', { name: 'Enable on this device' }),
    );
    await waitFor(() =>
      expect(
        within(section).getByText('Phone notifications enabled on this device.'),
      ).toBeInTheDocument(),
    );
    expect(within(section).getByText(/1 of 5 subscriptions on this device/)).toBeInTheDocument();
    expect(within(section).getByText('This browser')).toBeInTheDocument();
    expect(within(section).getByText(/Browser permission: Allowed/)).toBeInTheDocument();
    expect(browser.requestPermission).toHaveBeenCalledTimes(1);
    expect(browser.subscribe).toHaveBeenCalledTimes(1);
    expect(registerSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        endpoint: 'https://fcm.googleapis.com/fcm/send/synthetic-token',
        expiration_time: null,
        keys: { p256dh: 'AQID', auth: 'BAUG' },
        label: 'This browser',
      }),
    );

    await user.click(within(section).getByRole('button', { name: 'Send test' }));
    await waitFor(() =>
      expect(
        within(section).getByText('Test notification sent to 1 subscription.'),
      ).toBeInTheDocument(),
    );
    expect(testSpy).toHaveBeenCalledTimes(1);

    await user.click(
      within(section).getByRole('button', { name: 'Remove This browser' }),
    );
    await waitFor(() =>
      expect(
        within(section).getByText('Push subscription removed.'),
      ).toBeInTheDocument(),
    );
    expect(browser.unsubscribe).toHaveBeenCalledTimes(1);
    expect(
      within(section).getByText('No phone subscriptions on this device yet.'),
    ).toBeInTheDocument();
    expect(within(section).getByRole('button', { name: 'Send test' })).toBeDisabled();
  });

  it('explains when browser notification permission is blocked', async () => {
    installBrowserPushMock('denied');
    const user = userEvent.setup();
    const api = new MockAthenaApi({ latencyMs: 0, pushConfigured: true });
    const registerSpy = vi.spyOn(api, 'registerPushSubscription');
    render(<App api={api} />);
    const section = await openSettings(user);

    await waitFor(() =>
      expect(
        within(section).getByText(/Browser permission: Blocked in browser settings/),
      ).toBeInTheDocument(),
    );
    await user.click(
      within(section).getByRole('button', { name: 'Enable on this device' }),
    );
    await waitFor(() =>
      expect(
        within(section).getByRole('alert'),
      ).toHaveTextContent('Notifications are blocked for ATHENA'),
    );
    expect(registerSpy).not.toHaveBeenCalled();
  });

  it('explains when the server has no VAPID configuration', async () => {
    const user = userEvent.setup();
    const api = new MockAthenaApi({ latencyMs: 0 });
    render(<App api={api} />);
    const section = await openSettings(user);
    expect(
      await within(section).findByText(
        /Phone notifications are not configured on the server yet/,
      ),
    ).toBeInTheDocument();
    expect(
      within(section).queryByRole('button', { name: 'Enable on this device' }),
    ).toBeNull();
  });

  it('navigates to the notification target page from a service worker click message', async () => {
    const api = new MockAthenaApi({ latencyMs: 0 });
    render(<App api={api} />);
    await screen.findByRole('button', { name: 'Notifications' });
    window.dispatchEvent(
      new MessageEvent('message', {
        origin: window.location.origin,
        data: { type: 'athena:notification-click', target: 'tasks' },
      }),
    );
    expect(
      await screen.findByRole('heading', { name: 'Tasks and reminders' }),
    ).toBeInTheDocument();
  });
});
