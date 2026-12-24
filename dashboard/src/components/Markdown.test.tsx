import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Markdown } from './Markdown';

afterEach(() => {
  vi.restoreAllMocks();
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
});

describe('Markdown', () => {
  it('renders common markdown syntax', () => {
    const { container } = render(
      <Markdown
        content={'**bold** and *italic*\n\n- one\n- two\n\n```ts\nconst x = 1;\n```\n\n| A | B |\n|---|---|\n| 1 | 2 |'}
      />,
    );
    expect(container.querySelector('strong')?.textContent).toBe('bold');
    expect(container.querySelector('em')?.textContent).toBe('italic');
    expect(container.querySelectorAll('li')).toHaveLength(2);
    expect(container.querySelector('pre code')?.textContent).toBe(
      'const x = 1;\n',
    );
    expect(container.querySelector('table')).not.toBeNull();
    expect(screen.getByText('A')).toBeInTheDocument();
  });

  it('renders task list checkboxes', () => {
    const { container } = render(
      <Markdown content={'- [ ] todo\n- [x] done'} />,
    );
    expect(container.querySelectorAll('input[type="checkbox"]')).toHaveLength(2);
  });

  it('sanitizes dangerous html and links safely', () => {
    const { container } = render(
      <Markdown content={'<script>alert(1)</script>\n\nok\n\n[click](https://example.com)'} />,
    );
    expect(container.querySelector('script')).toBeNull();
    expect(container.textContent).not.toContain('alert(1)');
    expect(screen.getByText('ok')).toBeInTheDocument();
    const link = container.querySelector('a');
    expect(link).toHaveAttribute('href', 'https://example.com');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });
});

describe('Markdown safety upgrades', () => {
  it('only links http, https and mailto targets, with safe external attributes', () => {
    const { container } = render(
      <Markdown
        content={[
          '[web](https://example.com/a)',
          '[mail](mailto:hello@example.com)',
          '[script](javascript:alert(1))',
          '[data](data:text/html,<b>x</b>)',
          '[local](/dashboard/settings)',
        ].join(' ')}
      />,
    );
    const links = Array.from(container.querySelectorAll('a'));
    expect(links).toHaveLength(2);
    expect(links[0]).toHaveAttribute('href', 'https://example.com/a');
    expect(links[0]).toHaveAttribute('target', '_blank');
    expect(links[0]).toHaveAttribute('rel', 'noopener noreferrer');
    expect(links[1]).toHaveAttribute('href', 'mailto:hello@example.com');
    expect(links[1]).toHaveAttribute('target', '_blank');
    expect(links[1]).toHaveAttribute('rel', 'noopener noreferrer');
    expect(container.querySelector('a[href^="javascript"]')).toBeNull();
    expect(container.querySelector('a[href^="data"]')).toBeNull();
    expect(container.querySelector('a[href^="/"]')).toBeNull();
    expect(screen.getByText('script')).toBeInTheDocument();
    expect(screen.getByText('local')).toBeInTheDocument();
  });

  it('renders images as plain links and never as remote img elements', () => {
    const { container } = render(
      <Markdown
        content={'![Architecture diagram](https://example.com/diagram.png)\n\n![Bad](javascript:alert(1))'}
      />,
    );
    expect(container.querySelector('img')).toBeNull();
    const link = container.querySelector('a.markdown-image-link');
    expect(link).toHaveAttribute('href', 'https://example.com/diagram.png');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    expect(link).toHaveTextContent('Architecture diagram');
    expect(container.querySelector('.markdown-image-fallback')).toHaveTextContent('Bad');
  });

  it('labels fenced code, copies it and highlights lazily', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    });
    const { container } = render(
      <Markdown content={'```ts\nconst answer: number = 42;\n```'} />,
    );
    expect(screen.getByText('ts')).toBeInTheDocument();
    const code = container.querySelector('pre code');
    expect(code?.textContent).toBe('const answer: number = 42;\n');

    fireEvent.click(screen.getByRole('button', { name: 'Copy code' }));
    await waitFor(() =>
      expect(writeText).toHaveBeenCalledWith('const answer: number = 42;'),
    );
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Code copied' })).toBeInTheDocument(),
    );

    await waitFor(
      () => expect(container.querySelector('.hljs-keyword')).not.toBeNull(),
      { timeout: 4000 },
    );
    expect(container.querySelector('.hljs-keyword')?.textContent).toBe('const');
    expect(container.querySelector('.hljs-number')?.textContent).toBe('42');
  });

  it('keeps unknown languages as plain copyable code', () => {
    const { container } = render(
      <Markdown content={'```brainfuck\n+++\n```'} />,
    );
    expect(screen.getByText('brainfuck')).toBeInTheDocument();
    expect(container.querySelector('pre code')?.textContent).toBe('+++\n');
    expect(container.querySelector('.hljs-keyword, .hljs-string')).toBeNull();
    expect(screen.getByRole('button', { name: 'Copy code' })).toBeInTheDocument();
  });
});
