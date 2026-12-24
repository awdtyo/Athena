// ATHENA service worker.
// Present for PWA installability, the share-target flow and Web Push alerts.
// It performs no caching and makes no network requests.
const PUSH_DEFAULT_TITLE = 'ATHENA';
const PUSH_DEFAULT_BODY = 'You have a new ATHENA notification.';
const PUSH_TARGET_PATTERN = /^[a-z][a-z0-9_-]{0,39}$/i;

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', () => {
  // Intentionally empty: let the browser handle every request normally.
});

function sanitizePushTarget(value) {
  return typeof value === 'string' && PUSH_TARGET_PATTERN.test(value)
    ? value
    : 'today';
}

function readPushPayload(event) {
  if (!event.data) {
    return {};
  }
  try {
    const payload = event.data.json();
    return payload && typeof payload === 'object' ? payload : {};
  } catch {
    return {};
  }
}

self.addEventListener('push', (event) => {
  const payload = readPushPayload(event);
  const title =
    typeof payload.title === 'string' && payload.title.trim()
      ? payload.title.trim().slice(0, 160)
      : PUSH_DEFAULT_TITLE;
  const body =
    typeof payload.body === 'string' && payload.body.trim()
      ? payload.body.trim().slice(0, 600)
      : PUSH_DEFAULT_BODY;
  const target = sanitizePushTarget(payload.target);
  const tag =
    typeof payload.tag === 'string' && payload.tag.trim()
      ? payload.tag.trim().slice(0, 120)
      : `athena-${Date.now()}`;
  const options = {
    body,
    tag,
    data: {
      target,
      notification_id:
        typeof payload.notification_id === 'string'
          ? payload.notification_id.slice(0, 120)
          : '',
      url: `/?view=${encodeURIComponent(target)}`,
    },
    icon: '/icons/icon-192.png',
    badge: '/icons/icon-192.png',
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const data =
    event.notification.data && typeof event.notification.data === 'object'
      ? event.notification.data
      : {};
  const target = sanitizePushTarget(data.target);
  const url = new URL(`/?view=${encodeURIComponent(target)}`, self.location.origin).href;

  event.waitUntil(
    (async () => {
      const clientList = await self.clients.matchAll({
        type: 'window',
        includeUncontrolled: true,
      });
      for (const client of clientList) {
        try {
          if (new URL(client.url).origin !== self.location.origin) {
            continue;
          }
        } catch {
          continue;
        }
        client.postMessage({
          type: 'athena:notification-click',
          target,
        });
        if ('focus' in client) {
          await client.focus();
        }
        return;
      }
      if (self.clients.openWindow) {
        await self.clients.openWindow(url);
      }
    })(),
  );
});
