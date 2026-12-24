export type DeltaFlushScheduler = (callback: () => void) => () => void;

const defaultScheduler: DeltaFlushScheduler = (callback) => {
  if (typeof requestAnimationFrame === 'function') {
    const id = requestAnimationFrame(callback);
    return () => cancelAnimationFrame(id);
  }
  const id = setTimeout(callback, 32);
  return () => clearTimeout(id);
};

/**
 * Coalesces consecutive streaming text deltas into one flush per animation
 * frame (or ~32ms timer fallback). Callers must call flush() before handling
 * any non-delta event and when the stream ends so text is never reordered or
 * lost.
 */
export class DeltaCoalescer {
  private pending = '';
  private cancelScheduled: (() => void) | null = null;

  constructor(
    private readonly onFlush: (delta: string) => void,
    private readonly scheduler: DeltaFlushScheduler = defaultScheduler,
  ) {}

  push(text: string): void {
    if (!text) {
      return;
    }
    this.pending += text;
    if (this.cancelScheduled !== null) {
      return;
    }
    this.cancelScheduled = this.scheduler(() => {
      this.cancelScheduled = null;
      this.flush();
    });
  }

  flush(): void {
    if (this.cancelScheduled !== null) {
      this.cancelScheduled();
      this.cancelScheduled = null;
    }
    if (!this.pending) {
      return;
    }
    const delta = this.pending;
    this.pending = '';
    this.onFlush(delta);
  }

  get hasPending(): boolean {
    return this.pending.length > 0;
  }
}
