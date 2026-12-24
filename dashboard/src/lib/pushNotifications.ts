import type {
  PushSubscriptionInput,
  PushSubscriptionKeys,
} from '../api/types';

export type PushPermissionState = NotificationPermission | 'unsupported';

export interface PushBrowserSupport {
  supported: boolean;
  reason: string | null;
  standalone: boolean;
}

export interface SerializedPushSubscription extends PushSubscriptionInput {
  keys: PushSubscriptionKeys;
}

function inBrowser(): boolean {
  return typeof window !== 'undefined' && typeof navigator !== 'undefined';
}

function isIosDevice(): boolean {
  if (!inBrowser()) {
    return false;
  }
  const userAgent = navigator.userAgent || '';
  const platform = navigator.platform || '';
  const touchMac = platform === 'MacIntel' && navigator.maxTouchPoints > 1;
  return /iPad|iPhone|iPod/.test(userAgent) || touchMac;
}

function isStandaloneDisplay(): boolean {
  if (!inBrowser()) {
    return false;
  }
  const navigatorStandalone = (
    navigator as Navigator & { standalone?: boolean }
  ).standalone;
  return (
    navigatorStandalone === true ||
    window.matchMedia?.('(display-mode: standalone)').matches === true
  );
}

export function getPushBrowserSupport(): PushBrowserSupport {
  if (!inBrowser()) {
    return {
      supported: false,
      reason: 'Phone notifications are unavailable in this environment.',
      standalone: false,
    };
  }
  const standalone = isStandaloneDisplay();
  if (!window.isSecureContext) {
    return {
      supported: false,
      reason: 'Phone notifications require HTTPS.',
      standalone,
    };
  }
  if (
    !('serviceWorker' in navigator) ||
    !('PushManager' in window) ||
    !('Notification' in window)
  ) {
    return {
      supported: false,
      reason: 'This browser does not support phone notifications.',
      standalone,
    };
  }
  if (isIosDevice() && !standalone) {
    return {
      supported: false,
      reason:
        'On iPhone and iPad, add ATHENA to your Home Screen first, then enable phone notifications from the installed app.',
      standalone,
    };
  }
  return { supported: true, reason: null, standalone };
}

export function getPushPermissionState(): PushPermissionState {
  if (!inBrowser() || !('Notification' in window)) {
    return 'unsupported';
  }
  return Notification.permission;
}

export async function requestPushPermission(): Promise<PushPermissionState> {
  if (!inBrowser() || !('Notification' in window)) {
    return 'unsupported';
  }
  if (Notification.permission !== 'default') {
    return Notification.permission;
  }
  try {
    return await Notification.requestPermission();
  } catch {
    return Notification.permission;
  }
}

export function urlBase64ToUint8Array(value: string): Uint8Array {
  const cleaned = value.trim();
  if (!cleaned) {
    throw new Error('Missing push notification public key.');
  }
  const padding = '='.repeat((4 - (cleaned.length % 4)) % 4);
  const base64 = (cleaned + padding).replace(/-/g, '+').replace(/_/g, '/');
  const raw = atob(base64);
  const bytes = new Uint8Array(raw.length);
  for (let index = 0; index < raw.length; index += 1) {
    bytes[index] = raw.charCodeAt(index);
  }
  return bytes;
}

function bufferToBase64Url(buffer: ArrayBuffer | ArrayBufferView): string {
  const bytes =
    buffer instanceof ArrayBuffer
      ? new Uint8Array(buffer)
      : new Uint8Array(buffer.buffer, buffer.byteOffset, buffer.byteLength);
  let binary = '';
  for (let index = 0; index < bytes.length; index += 1) {
    binary += String.fromCharCode(bytes[index]);
  }
  return btoa(binary)
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

function keyMatches(
  existingKey: ArrayBuffer | ArrayBufferView | null,
  expected: Uint8Array,
): boolean {
  if (!existingKey) {
    return true;
  }
  const existing =
    existingKey instanceof ArrayBuffer
      ? new Uint8Array(existingKey)
      : new Uint8Array(
          existingKey.buffer,
          existingKey.byteOffset,
          existingKey.byteLength,
        );
  if (existing.length !== expected.length) {
    return false;
  }
  return existing.every((byte, index) => byte === expected[index]);
}

export function serializePushSubscription(
  subscription: PushSubscription,
): SerializedPushSubscription {
  const p256dh = subscription.getKey('p256dh');
  const auth = subscription.getKey('auth');
  if (!p256dh || !auth) {
    throw new Error('Push subscription is missing encryption keys.');
  }
  return {
    endpoint: subscription.endpoint,
    expiration_time:
      typeof subscription.expirationTime === 'number'
        ? subscription.expirationTime
        : null,
    keys: {
      p256dh: bufferToBase64Url(p256dh),
      auth: bufferToBase64Url(auth),
    },
  };
}

async function getPushRegistration(): Promise<ServiceWorkerRegistration> {
  if (!inBrowser() || !('serviceWorker' in navigator)) {
    throw new Error('This browser does not support service workers.');
  }
  const existing = await navigator.serviceWorker.getRegistration();
  const registration =
    existing ?? (await navigator.serviceWorker.register('/sw.js'));
  if (!registration) {
    throw new Error('Service worker registration is unavailable.');
  }
  if (navigator.serviceWorker.ready) {
    await navigator.serviceWorker.ready;
  }
  return registration;
}

export async function getExistingPushSubscription(): Promise<PushSubscription | null> {
  const registration = await getPushRegistration();
  return registration.pushManager.getSubscription();
}

export async function subscribeBrowserToPush(
  publicKey: string,
): Promise<SerializedPushSubscription> {
  const registration = await getPushRegistration();
  const expectedKey = urlBase64ToUint8Array(publicKey);
  let existing = await registration.pushManager.getSubscription();
  if (existing) {
    const existingKey =
      existing.options?.applicationServerKey as
        | ArrayBuffer
        | ArrayBufferView
        | null
        | undefined;
    if (existingKey && !keyMatches(existingKey, expectedKey)) {
      await existing.unsubscribe().catch(() => false);
      existing = null;
    }
  }
  const subscription =
    existing ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: expectedKey as BufferSource,
    }));
  return serializePushSubscription(subscription);
}

export async function unsubscribeBrowserFromPush(): Promise<boolean> {
  if (!inBrowser() || !('serviceWorker' in navigator)) {
    return false;
  }
  try {
    const registration = await navigator.serviceWorker.getRegistration();
    const subscription = await registration?.pushManager.getSubscription();
    if (!subscription) {
      return false;
    }
    return await subscription.unsubscribe();
  } catch {
    return false;
  }
}

export function defaultPushSubscriptionLabel(): string {
  if (!inBrowser()) {
    return 'This browser';
  }
  const userAgent = navigator.userAgent || '';
  if (/Android|iPhone|iPad|iPod/i.test(userAgent)) {
    return 'Phone';
  }
  return 'This browser';
}
