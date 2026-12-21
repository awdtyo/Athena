import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { Markdown } from './Markdown';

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
    expect(container.querySelector('pre code')?.textContent).toBe('const x = 1;');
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
      <Markdown content={'<script>alert(1)</script>ok\n\n[click](https://example.com)'} />,
    );
    expect(container.querySelector('script')).toBeNull();
    expect(screen.getByText('ok')).toBeInTheDocument();
    const link = container.querySelector('a');
    expect(link).toHaveAttribute('href', 'https://example.com');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noreferrer noopener');
  });
});
