import { afterEach, describe, expect, it, vi } from 'vitest';
import { prefersReducedMotion, withViewTransition } from './motion';

const originalDescriptor = Object.getOwnPropertyDescriptor(
  document,
  'startViewTransition',
);

afterEach(() => {
  vi.unstubAllGlobals();
  if (originalDescriptor) {
    Object.defineProperty(document, 'startViewTransition', originalDescriptor);
  } else {
    Reflect.deleteProperty(document, 'startViewTransition');
  }
});

describe('motion helpers', () => {
  it('runs the update synchronously when view transitions are unavailable', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false }));
    Reflect.deleteProperty(document, 'startViewTransition');
    const update = vi.fn();
    withViewTransition(update);
    expect(update).toHaveBeenCalledTimes(1);
  });

  it('uses startViewTransition when supported and motion is allowed', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false }));
    const update = vi.fn();
    const start = vi.fn((callback: () => void) => {
      callback();
      return {};
    });
    Object.defineProperty(document, 'startViewTransition', {
      configurable: true,
      value: start,
    });
    withViewTransition(update);
    expect(start).toHaveBeenCalledTimes(1);
    expect(update).toHaveBeenCalledTimes(1);
  });

  it('skips view transitions when the user prefers reduced motion', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    const start = vi.fn();
    const update = vi.fn();
    Object.defineProperty(document, 'startViewTransition', {
      configurable: true,
      value: start,
    });
    expect(prefersReducedMotion()).toBe(true);
    withViewTransition(update);
    expect(start).not.toHaveBeenCalled();
    expect(update).toHaveBeenCalledTimes(1);
  });
});
