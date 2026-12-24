import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  getPushBrowserSupport,
  requestPushPermission,
  serializePushSubscription,
  subscribeBrowserToPush,
  unsubscribeBrowserFromPush,
  urlBase64ToUint8Array,
} from './pushNotifications';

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

function fakeSubscription(
  overrides: Partial<{
    endpoint: string;
    expirationTime: number | null;
    applicationServerKey: ArrayBuffer | null;
    unsubscribe: () => Promise<boolean>;
  }> = {},
): PushSubscription {
  return {
    endpoint:
      overrides.endpoint ?? 'https://fcm.googleapis.com/fcm/send/token',
    expirationTime:
      overrides.expirationTime === undefined
        ? null
        : overrides.expirationTime,
    options: {
      userVisibleOnly: true,
      applicationServerKey: overrides.applicationServerKey ?? null,
    },
    getKey: (name: PushEncryptionKeyName) =>
      name === 'p256dh'
        ? new Uint8Array([1, 2, 3]).buffer
        : new Uint8Array([4, 5, 6]).buffer,
    unsubscribe: overrides.unsubscribe ?? vi.fn(async () => true),
    toJSON: () => ({}),
  } as unknown as PushSubscription;
}

afterEach(() => {
  restoreProperty(window, 'isSecureContext', originalIsSecureContext);
  restoreProperty(window, 'PushManager', originalPushManager);
  restoreProperty(window, 'Notification', originalNotification);
  restoreProperty(navigator, 'serviceWorker', originalServiceWorker);
});

describe('push notification browser helper', () => {
  it('decodes URL-safe base64 keys and rejects empty values', () => {
    expect(Array.from(urlBase64ToUint8Array('AQID'))).toEqual([1, 2, 3]);
    expect(Array.from(urlBase64ToUint8Array('-_8'))).toEqual([251, 255]);
    expect(() => urlBase64ToUint8Array('   ')).toThrow(
      'Missing push notification public key.',
    );
  });

  it('serializes browser subscription keys without altering the endpoint', () => {
    const serialized = serializePushSubscription(fakeSubscription());
    expect(serialized).toEqual({
      endpoint: 'https://fcm.googleapis.com/fcm/send/token',
      expiration_time: null,
      keys: { p256dh: 'AQID', auth: 'BAUG' },
    });
  });

  it('reports unsupported browsers without service worker or push support', () => {
    Object.defineProperty(window, 'isSecureContext', {
      configurable: true,
      value: true,
    });
    const support = getPushBrowserSupport();
    expect(support.supported).toBe(false);
    expect(support.reason).toContain('does not support');
  });

  it('subscribes with the VAPID key and unsubscribes an existing browser subscription', async () => {
    Object.defineProperty(window, 'isSecureContext', {
      configurable: true,
      value: true,
    });
    Object.defineProperty(window, 'PushManager', {
      configurable: true,
      value: function PushManager() {},
    });
    const requestPermission = vi.fn(async () => 'granted');
    Object.defineProperty(window, 'Notification', {
      configurable: true,
      value: {
        permission: 'default',
        requestPermission,
      },
    });
    let current: PushSubscription | null = null;
    const unsubscribe = vi.fn(async () => {
      current = null;
      return true;
    });
    const subscription = fakeSubscription({
      unsubscribe,
      expirationTime: 1234567890,
    });
    const subscribe = vi.fn(
      async (_options?: PushSubscriptionOptionsInit) => {
        current = subscription;
        return subscription;
      },
    );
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

    expect(getPushBrowserSupport().supported).toBe(true);
    expect(await requestPushPermission()).toBe('granted');
    expect(requestPermission).toHaveBeenCalledTimes(1);

    const serialized = await subscribeBrowserToPush('AQID');
    expect(serialized.endpoint).toBe(
      'https://fcm.googleapis.com/fcm/send/token',
    );
    expect(serialized.expiration_time).toBe(1234567890);
    expect(serialized.keys).toEqual({ p256dh: 'AQID', auth: 'BAUG' });
    expect(subscribe).toHaveBeenCalledTimes(1);
    const subscribeOptions = subscribe.mock.calls[0][0] as PushSubscriptionOptionsInit;
    expect(subscribeOptions.userVisibleOnly).toBe(true);
    expect(Array.from(subscribeOptions.applicationServerKey as Uint8Array)).toEqual([
      1, 2, 3,
    ]);

    expect(await unsubscribeBrowserFromPush()).toBe(true);
    expect(unsubscribe).toHaveBeenCalledTimes(1);
    expect(await unsubscribeBrowserFromPush()).toBe(false);
  });
});
