import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from './App';
import { createRuntimeApi } from './api';
import { MockAthenaApi } from './api/mockApi';

function demoApi() {
  return new MockAthenaApi({
    latencyMs: 0,
    chunkDelayMs: 0,
    now: () => new Date('2026-12-17T10:00:00.000Z'),
  });
}

describe('command palette', () => {
  it('opens with Ctrl+K, navigates by keyboard and switches theme', async () => {
    const user = userEvent.setup();
    render(<App api={demoApi()} />);
    await screen.findByRole('heading', { name: /Good (morning|afternoon|evening), sir\./ });

    fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
    const dialog = await screen.findByRole('dialog', { name: 'Command palette' });
    const input = within(dialog).getByRole('combobox');
    await waitFor(() => expect(input).toHaveFocus());

    await user.type(input, 'theme');
    const options = within(dialog).getAllByRole('option');
    expect(options.length).toBe(3);
    expect(options[0]).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{ArrowDown}');
    expect(options[1]).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{Enter}');

    expect(screen.queryByRole('dialog', { name: 'Command palette' })).toBeNull();
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(localStorage.getItem('athena.theme')).toBe('light');
  });

  it('traps Tab, closes on Escape and searches loaded conversations', async () => {
    const user = userEvent.setup();
    render(<App api={demoApi()} />);
    await screen.findByRole('button', { name: /Demo: Framing a decision/ });

    fireEvent.keyDown(window, { key: 'k', metaKey: true });
    const dialog = await screen.findByRole('dialog', { name: 'Command palette' });
    const input = within(dialog).getByRole('combobox');
    await waitFor(() => expect(input).toHaveFocus());

    await user.tab();
    expect(within(dialog).getByRole('button', { name: 'Close command palette' })).toHaveFocus();
    await user.tab();
    expect(input).toHaveFocus();

    await user.type(input, 'Framing');
    const option = within(dialog).getByRole('option', { name: /Framing a decision/ });
    expect(option).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{ArrowDown}');
    expect(option).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{ArrowUp}');
    expect(option).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{Enter}');
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Command palette' })).toBeNull(),
    );
    expect(await screen.findByRole('heading', { name: 'Demo: Framing a decision' })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
    const secondDialog = await screen.findByRole('dialog', { name: 'Command palette' });
    expect(secondDialog).toBeInTheDocument();
    fireEvent.keyDown(secondDialog, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: 'Command palette' })).toBeNull();
  });
});

describe('theme switching', () => {
  it('toggles between dark and light and persists the choice', async () => {
    const user = userEvent.setup();
    const darkMeta = document.createElement('meta');
    darkMeta.name = 'theme-color';
    darkMeta.media = '(prefers-color-scheme: dark)';
    darkMeta.content = '#0c1211';
    const lightMeta = document.createElement('meta');
    lightMeta.name = 'theme-color';
    lightMeta.media = '(prefers-color-scheme: light)';
    lightMeta.content = '#f4f3ee';
    document.head.append(darkMeta, lightMeta);
    try {
      render(<App api={demoApi()} />);
      await screen.findByRole('heading', { name: /Good (morning|afternoon|evening), sir\./ });

      expect(document.documentElement.dataset.theme).toBe('dark');
      expect(document.head.querySelectorAll('meta[name="theme-color"]').length).toBe(1);
      expect(
        document.head.querySelector('meta[name="theme-color"]'),
      ).toHaveAttribute('content', '#0c1211');
      await user.click(screen.getByRole('button', { name: 'Switch to light theme' }));
      expect(document.documentElement.dataset.theme).toBe('light');
      expect(localStorage.getItem('athena.theme')).toBe('light');
      expect(
        document.head.querySelector('meta[name="theme-color"]'),
      ).toHaveAttribute('content', '#f4f3ee');
      await user.click(screen.getByRole('button', { name: 'Switch to dark theme' }));
      expect(document.documentElement.dataset.theme).toBe('dark');
      expect(localStorage.getItem('athena.theme')).toBe('dark');
      expect(
        document.head.querySelector('meta[name="theme-color"]'),
      ).toHaveAttribute('content', '#0c1211');
    } finally {
      document
        .querySelectorAll('meta[name="theme-color"]')
        .forEach((meta) => meta.remove());
    }
  });
});

describe('mobile navigation', () => {
  it('switches main pages from the tab bar and the rest from the More sheet', async () => {
    const user = userEvent.setup();
    render(<App api={demoApi()} />);
    await screen.findByRole('heading', { name: /Good (morning|afternoon|evening), sir\./ });

    const tabbar = screen.getByRole('navigation', { name: 'Primary' });
    await user.click(within(tabbar).getByRole('button', { name: 'Tasks' }));
    expect(await screen.findByRole('heading', { name: 'Tasks and reminders' })).toBeInTheDocument();

    await user.click(within(tabbar).getByRole('button', { name: 'More' }));
    const sheet = await screen.findByRole('dialog', { name: 'More pages' });
    await user.click(within(sheet).getByRole('button', { name: /System/ }));
    expect(await screen.findByRole('heading', { name: 'System monitor' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'More pages' })).toBeNull();
  });
});

describe('runtime API selection', () => {
  it('dynamically loads the mock API only in demo mode', async () => {
    const previous = import.meta.env.VITE_ATHENA_DEMO_MODE;
    import.meta.env.VITE_ATHENA_DEMO_MODE = 'true';
    try {
      const api = await createRuntimeApi();
      expect(api.mode).toBe('demo');
      expect(api).toBeInstanceOf(MockAthenaApi);
    } finally {
      import.meta.env.VITE_ATHENA_DEMO_MODE = previous;
    }
  });
});
