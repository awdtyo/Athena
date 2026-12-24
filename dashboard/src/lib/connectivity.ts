/** Backoff and human-readable reachability helpers for the Pi backend. */

export const PING_BACKOFF_MS = [5_000, 10_000, 20_000, 30_000, 60_000] as const;

export function nextPingDelay(consecutiveFailures: number): number {
  if (consecutiveFailures <= 0) {
    return PING_BACKOFF_MS[0];
  }
  const index = Math.min(consecutiveFailures - 1, PING_BACKOFF_MS.length - 1);
  return PING_BACKOFF_MS[index];
}

export function formatReachability(
  online: boolean,
  lastSeenAt: number | null,
  now: number = Date.now(),
): string {
  if (online) {
    return 'Connected to your Pi.';
  }
  if (lastSeenAt === null) {
    return 'Pi unreachable. Waiting to reconnect.';
  }
  const elapsedMs = Math.max(0, now - lastSeenAt);
  if (elapsedMs < 60_000) {
    return 'Pi unreachable, last seen just now.';
  }
  const minutes = Math.floor(elapsedMs / 60_000);
  if (minutes < 60) {
    return `Pi unreachable, last seen ${minutes} minute${minutes === 1 ? '' : 's'} ago.`;
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    return `Pi unreachable, last seen ${hours} hour${hours === 1 ? '' : 's'} ago.`;
  }
  const days = Math.floor(hours / 24);
  return `Pi unreachable, last seen ${days} day${days === 1 ? '' : 's'} ago.`;
}

export class ConnectivityMonitor {
  private consecutiveFailures = 0;
  private lastSeenAt: number | null = null;
  private online = false;

  recordSuccess(now: number = Date.now()): void {
    this.online = true;
    this.consecutiveFailures = 0;
    this.lastSeenAt = now;
  }

  recordFailure(): void {
    this.online = false;
    this.consecutiveFailures += 1;
  }

  get isOnline(): boolean {
    return this.online;
  }

  get failures(): number {
    return this.consecutiveFailures;
  }

  get lastSeen(): number | null {
    return this.lastSeenAt;
  }

  delayMs(): number {
    return nextPingDelay(this.consecutiveFailures);
  }

  message(now: number = Date.now()): string {
    return formatReachability(this.online, this.lastSeenAt, now);
  }
}
