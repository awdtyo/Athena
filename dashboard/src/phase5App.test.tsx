import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { App } from './App';
import type {
  AthenaNotification,
  NotificationListOptions,
  NotificationListResponse,
  NotificationReadAllResponse,
} from './api/types';
import { FakeAthenaApi } from './test/fakes';

const baseNotifications: AthenaNotification[] = [
  {
    id: 'n-google',
    kind: 'google_expiry',
    title: 'Reconnect Google',
    body: 'Reconnect to keep calendar syncing.',
    priority: 'urgent',
    action_label: 'Reconnect Google',
    action_target: 'google',
    status: 'unread',
    channel_state: 'delivered',
    deliver_at: '2026-12-24T10:00:00.000Z',
    created_at: '2026-12-24T10:00:00.000Z',
    updated_at: '2026-12-24T10:00:00.000Z',
    delivered_at: '2026-12-24T10:00:05.000Z',
    read_at: null,
  },
  {
    id: 'n-reminder',
    kind: 'reminder',
    title: 'Demo reminder',
    body: 'Check the plan.',
    priority: 'normal',
    action_label: 'Open tasks',
    action_target: 'tasks',
    status: 'unread',
    channel_state: 'delivered',
    deliver_at: '2026-12-24T09:00:00.000Z',
    created_at: '2026-12-24T09:00:00.000Z',
    updated_at: '2026-12-24T09:00:00.000Z',
    delivered_at: '2026-12-24T09:00:05.000Z',
    read_at: null,
  },
  {
    id: 'n-briefing',
    kind: 'briefing',
    title: 'Weekly briefing',
    body: 'A read notification.',
    priority: 'low',
    action_label: null,
    action_target: null,
    status: 'read',
    channel_state: 'delivered',
    deliver_at: '2026-12-23T09:00:00.000Z',
    created_at: '2026-12-23T09:00:00.000Z',
    updated_at: '2026-12-23T09:05:00.000Z',
    delivered_at: '2026-12-23T09:00:05.000Z',
    read_at: '2026-12-23T09:05:00.000Z',
  },
];

class NotificationFakeApi extends FakeAthenaApi {
  notifications: AthenaNotification[] = baseNotifications.map((item) => ({ ...item }));

  listNotifications = vi.fn(
    async (options: NotificationListOptions = {}): Promise<NotificationListResponse> => {
      const all = this.notifications;
      const unreadCount = all.filter((item) => item.status === 'unread').length;
      const filtered = (
        options.status
          ? all.filter((item) => item.status === options.status)
          : all.filter((item) => item.status !== 'dismissed')
      )
        .slice()
        .sort((a, b) => b.created_at.localeCompare(a.created_at));
      const offset = options.offset ?? 0;
      const limit = options.limit ?? 50;
      return {
        notifications: filtered
          .slice(offset, offset + limit)
          .map((item) => ({ ...item })),
        total: filtered.length,
        unread_count: unreadCount,
        limit,
        offset,
      };
    },
  );

  markNotificationRead = vi.fn(async (notificationId: string) => {
    const existing = this.notifications.find((item) => item.id === notificationId);
    if (!existing) {
      throw new Error('missing notification');
    }
    if (existing.status !== 'unread') {
      return { ...existing };
    }
    const updated: AthenaNotification = {
      ...existing,
      status: 'read',
      read_at: '2026-12-24T10:10:00.000Z',
      updated_at: '2026-12-24T10:10:00.000Z',
    };
    this.notifications = this.notifications.map((item) =>
      item.id === updated.id ? updated : item,
    );
    return { ...updated };
  });

  dismissNotification = vi.fn(async (notificationId: string) => {
    const existing = this.notifications.find((item) => item.id === notificationId);
    if (!existing) {
      throw new Error('missing notification');
    }
    const updated: AthenaNotification = {
      ...existing,
      status: 'dismissed',
      updated_at: '2026-12-24T10:10:00.000Z',
    };
    this.notifications = this.notifications.map((item) =>
      item.id === updated.id ? updated : item,
    );
    return { ...updated };
  });

  markAllNotificationsRead = vi.fn(async (): Promise<NotificationReadAllResponse> => {
    let updated = 0;
    this.notifications = this.notifications.map((item) => {
      if (item.status !== 'unread') {
        return item;
      }
      updated += 1;
      return {
        ...item,
        status: 'read',
        read_at: '2026-12-24T10:10:00.000Z',
        updated_at: '2026-12-24T10:10:00.000Z',
      };
    });
    return { updated };
  });
}

describe('Phase 5 notification center', () => {
  it('shows the unread badge and supports read and dismiss actions', async () => {
    const user = userEvent.setup();
    const api = new NotificationFakeApi('live');
    render(<App api={api} />);

    const bell = await screen.findByRole('button', { name: 'Notifications' });
    await waitFor(() => expect(bell).toHaveTextContent('2'));

    await user.click(bell);
    const dialog = await screen.findByRole('dialog', { name: 'Notifications' });
    expect(within(dialog).getByText('2 unread')).toBeInTheDocument();
    expect(within(dialog).getByText('Reconnect Google', { selector: 'p' })).toBeInTheDocument();
    expect(within(dialog).getByText('Demo reminder')).toBeInTheDocument();
    expect(within(dialog).getByText('Weekly briefing')).toBeInTheDocument();

    await user.click(
      within(dialog).getByRole('button', { name: 'Mark read: Reconnect Google' }),
    );
    await waitFor(() =>
      expect(api.markNotificationRead).toHaveBeenCalledWith('n-google'),
    );
    await waitFor(() => expect(within(dialog).getByText('1 unread')).toBeInTheDocument());
    expect(
      within(dialog).queryByRole('button', { name: 'Mark read: Reconnect Google' }),
    ).toBeNull();
    expect(bell).toHaveTextContent('1');

    await user.click(
      within(dialog).getByRole('button', { name: 'Dismiss: Demo reminder' }),
    );
    await waitFor(() =>
      expect(api.dismissNotification).toHaveBeenCalledWith('n-reminder'),
    );
    await waitFor(() =>
      expect(within(dialog).queryByText('Demo reminder')).toBeNull(),
    );
    expect(within(dialog).getByText('No unread notifications')).toBeInTheDocument();
    expect(bell).not.toHaveTextContent('1');
  });

  it('navigates from notification actions and marks them read', async () => {
    const user = userEvent.setup();
    const api = new NotificationFakeApi('live');
    render(<App api={api} />);

    const bell = await screen.findByRole('button', { name: 'Notifications' });
    await waitFor(() => expect(bell).toHaveTextContent('2'));
    await user.click(bell);
    const dialog = await screen.findByRole('dialog', { name: 'Notifications' });

    await user.click(within(dialog).getByRole('button', { name: 'Reconnect Google' }));
    expect(
      await screen.findByRole('heading', { name: 'Google integrations' }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Notifications' })).toBeNull();
    await waitFor(() =>
      expect(api.markNotificationRead).toHaveBeenCalledWith('n-google'),
    );

    await user.click(bell);
    const secondDialog = await screen.findByRole('dialog', { name: 'Notifications' });
    await user.click(within(secondDialog).getByRole('button', { name: 'Open tasks' }));
    expect(
      await screen.findByRole('heading', { name: 'Tasks and reminders' }),
    ).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Notifications' })).toBeNull();
    await waitFor(() =>
      expect(api.markNotificationRead).toHaveBeenCalledWith('n-reminder'),
    );
  });

  it('marks all read, closes on Escape and closes when clicking the overlay', async () => {
    const user = userEvent.setup();
    const api = new NotificationFakeApi('live');
    render(<App api={api} />);

    const bell = await screen.findByRole('button', { name: 'Notifications' });
    await waitFor(() => expect(bell).toHaveTextContent('2'));
    await user.click(bell);
    const dialog = await screen.findByRole('dialog', { name: 'Notifications' });

    await user.click(within(dialog).getByRole('button', { name: 'Mark all read' }));
    await waitFor(() => expect(api.markAllNotificationsRead).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(within(dialog).getByText('No unread notifications')).toBeInTheDocument(),
    );
    expect(bell).not.toHaveTextContent('2');
    expect(
      within(dialog).queryByRole('button', { name: /^Mark read:/ }),
    ).toBeNull();

    await user.keyboard('{Escape}');
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Notifications' })).toBeNull(),
    );

    await user.click(bell);
    const reopened = await screen.findByRole('dialog', { name: 'Notifications' });
    const overlay = reopened.parentElement;
    expect(overlay).not.toBeNull();
    await user.click(overlay as HTMLElement);
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Notifications' })).toBeNull(),
    );
  });
});
