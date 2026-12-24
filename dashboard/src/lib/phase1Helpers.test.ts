import { describe, expect, it } from 'vitest';
import {
  ConnectivityMonitor,
  formatReachability,
  nextPingDelay,
} from './connectivity';
import { InMemoryOutbox } from './outbox';

describe('connectivity helpers', () => {
  it('backs off and caps the ping delay', () => {
    expect(nextPingDelay(0)).toBe(5000);
    expect(nextPingDelay(1)).toBe(5000);
    expect(nextPingDelay(2)).toBe(10000);
    expect(nextPingDelay(5)).toBe(60000);
    expect(nextPingDelay(50)).toBe(60000);
  });

  it('formats last-seen reachability text', () => {
    expect(formatReachability(true, null)).toBe('Connected to your Pi.');
    expect(formatReachability(false, null)).toContain('Pi unreachable');
    expect(formatReachability(false, 1000, 1000 + 30_000)).toContain(
      'just now',
    );
    expect(formatReachability(false, 1000, 1000 + 5 * 60_000)).toBe(
      'Pi unreachable, last seen 5 minutes ago.',
    );
  });

  it('tracks successes and failures', () => {
    const monitor = new ConnectivityMonitor();
    monitor.recordSuccess(1000);
    expect(monitor.isOnline).toBe(true);
    expect(monitor.message(2000)).toBe('Connected to your Pi.');
    monitor.recordFailure();
    monitor.recordFailure();
    expect(monitor.failures).toBe(2);
    expect(monitor.delayMs()).toBe(10000);
    expect(monitor.message(1000 + 3 * 60_000)).toContain('3 minutes ago');
  });
});

describe('in-memory outbox', () => {
  it('queues, retries with stable idempotency key and removes entries', () => {
    const outbox = new InMemoryOutbox();
    const queued = outbox.enqueue(
      {
        conversationId: 'c1',
        content: 'hello',
        taskCategory: 'everyday_conversation',
      },
      123,
    );
    expect(queued.status).toBe('queued');
    expect(outbox.size()).toBe(1);
    const sending = outbox.markSending(queued.id);
    expect(sending?.status).toBe('sending');
    expect(sending?.attempts).toBe(1);
    const failed = outbox.markFailed(queued.id, 'offline');
    expect(failed?.status).toBe('failed');
    expect(failed?.error).toBe('offline');
    const retried = outbox.markSending(queued.id);
    expect(retried?.attempts).toBe(2);
    expect(retried?.idempotencyKey).toBe(queued.idempotencyKey);
    outbox.remove(queued.id);
    expect(outbox.size()).toBe(0);
  });
});
