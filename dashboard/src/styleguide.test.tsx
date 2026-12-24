import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { App } from './App';
import { MockAthenaApi } from './api/mockApi';

function demoApi() {
  return new MockAthenaApi({
    latencyMs: 0,
    chunkDelayMs: 0,
    now: () => new Date('2026-12-17T10:00:00.000Z'),
  });
}

afterEach(() => {
  window.history.replaceState({}, '', '/');
});

describe('Styleguide', () => {
  it('opens from the ?styleguide query and shows tokens and components', async () => {
    window.history.replaceState({}, '', '/?styleguide');
    render(<App api={demoApi()} />);

    expect(
      await screen.findByRole('heading', { name: 'Styleguide', level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Colour tokens' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Approval cards' })).toBeInTheDocument();
    expect(screen.getByText('Draft an email to friend@example.test.')).toBeInTheDocument();
    expect(
      screen.getAllByRole('link', { name: 'Source S1: Spaced repetition overview' }).length,
    ).toBeGreaterThanOrEqual(1);
  });
});
