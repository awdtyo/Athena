/** In-memory outbox for messages sent while the Pi is unreachable. */

export type OutboxStatus = 'queued' | 'sending' | 'failed';

export interface OutboxEntry {
  id: string;
  conversationId: string | null;
  content: string;
  idempotencyKey: string;
  taskCategory?: string;
  temporaryModelKey?: string | null;
  toolsEnabled?: boolean;
  status: OutboxStatus;
  attempts: number;
  createdAt: number;
  error?: string;
}

export interface OutboxInput {
  conversationId: string | null;
  content: string;
  taskCategory?: string;
  temporaryModelKey?: string | null;
  toolsEnabled?: boolean;
  idempotencyKey?: string;
}

export function createIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export class InMemoryOutbox {
  private entries: OutboxEntry[] = [];

  list(): OutboxEntry[] {
    return this.entries.map((entry) => ({ ...entry }));
  }

  size(): number {
    return this.entries.length;
  }

  enqueue(input: OutboxInput, now: number = Date.now()): OutboxEntry {
    const entry: OutboxEntry = {
      id: createIdempotencyKey(),
      conversationId: input.conversationId,
      content: input.content,
      idempotencyKey: input.idempotencyKey ?? createIdempotencyKey(),
      taskCategory: input.taskCategory,
      temporaryModelKey: input.temporaryModelKey,
      toolsEnabled: input.toolsEnabled,
      status: 'queued',
      attempts: 0,
      createdAt: now,
    };
    this.entries.push(entry);
    return { ...entry };
  }

  markSending(id: string): OutboxEntry | null {
    const entry = this.entries.find((item) => item.id === id);
    if (!entry) {
      return null;
    }
    entry.status = 'sending';
    entry.attempts += 1;
    entry.error = undefined;
    return { ...entry };
  }

  markFailed(id: string, error: string): OutboxEntry | null {
    const entry = this.entries.find((item) => item.id === id);
    if (!entry) {
      return null;
    }
    entry.status = 'failed';
    entry.error = error;
    return { ...entry };
  }

  markQueued(id: string): OutboxEntry | null {
    const entry = this.entries.find((item) => item.id === id);
    if (!entry) {
      return null;
    }
    entry.status = 'queued';
    return { ...entry };
  }

  remove(id: string): void {
    this.entries = this.entries.filter((item) => item.id !== id);
  }

  clear(): void {
    this.entries = [];
  }
}
