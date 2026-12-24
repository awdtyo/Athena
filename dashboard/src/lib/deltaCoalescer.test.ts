import { describe, expect, it } from 'vitest';
import { DeltaCoalescer, type DeltaFlushScheduler } from './deltaCoalescer';

function manualScheduler() {
  let pendingCallback: (() => void) | null = null;
  const scheduler: DeltaFlushScheduler = (callback) => {
    pendingCallback = callback;
    return () => {
      pendingCallback = null;
    };
  };
  return {
    scheduler,
    fire() {
      const callback = pendingCallback;
      pendingCallback = null;
      callback?.();
    },
  };
}

describe('DeltaCoalescer', () => {
  it('coalesces consecutive deltas into one scheduled flush', () => {
    const flushed: string[] = [];
    const manual = manualScheduler();
    const coalescer = new DeltaCoalescer((delta) => flushed.push(delta), manual.scheduler);

    coalescer.push('Hel');
    coalescer.push('lo ');
    coalescer.push('world');
    expect(flushed).toEqual([]);
    expect(coalescer.hasPending).toBe(true);

    manual.fire();
    expect(flushed).toEqual(['Hello world']);
    expect(coalescer.hasPending).toBe(false);
  });

  it('flushes immediately on demand and cancels the scheduled callback', () => {
    const flushed: string[] = [];
    const manual = manualScheduler();
    const coalescer = new DeltaCoalescer((delta) => flushed.push(delta), manual.scheduler);

    coalescer.push('before tool');
    coalescer.flush();
    expect(flushed).toEqual(['before tool']);

    manual.fire();
    expect(flushed).toEqual(['before tool']);
    coalescer.flush();
    expect(flushed).toEqual(['before tool']);
  });

  it('preserves ordering across flushes and ignores empty deltas', () => {
    const flushed: string[] = [];
    const manual = manualScheduler();
    const coalescer = new DeltaCoalescer((delta) => flushed.push(delta), manual.scheduler);

    coalescer.push('');
    coalescer.push('a');
    coalescer.flush();
    coalescer.push('b');
    coalescer.push('c');
    manual.fire();
    expect(flushed).toEqual(['a', 'bc']);
  });
});
