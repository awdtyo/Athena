import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { CitationPill, CitationText } from './CitationPill';
import { SourceList } from './SourceList';
import { citationLetter } from '../lib/citations';

describe('CitationPill', () => {
  it('links to safe external sources with a tooltip and accessible name', () => {
    render(
      <CitationPill
        marker="[S1]"
        url="https://example.org/article"
        title="Spaced repetition"
        domain="example.org"
      />,
    );
    const link = screen.getByRole('link', { name: 'Source S1: Spaced repetition' });
    expect(link).toHaveAttribute('href', 'https://example.org/article');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    expect(link).toHaveAttribute('data-citation-tooltip', 'Spaced repetition · example.org');
    expect(link).toHaveTextContent('S1');
  });

  it('degrades to plain text for non-http urls', () => {
    render(<CitationPill marker="[S2]" url="javascript:alert(1)" title="Bad" />);
    expect(screen.queryByRole('link')).toBeNull();
    expect(screen.getByText('S2')).toBeInTheDocument();
  });
});

describe('CitationText', () => {
  const citations = [
    { marker: '[S1]', url: 'https://example.org/a', title: 'First source', domain: 'example.org' },
  ];

  it('replaces resolved markers with pills and leaves unknown markers as text', () => {
    const { container } = render(
      <CitationText
        text="Point one [S1] and unsupported [S9]."
        citations={citations}
      />,
    );
    expect(container.textContent).toBe('Point one S1 and unsupported [S9].');
    const link = screen.getByRole('link', { name: 'Source S1: First source' });
    expect(link).toHaveAttribute('href', 'https://example.org/a');
  });
});

describe('SourceList', () => {
  it('shows a letter badge per domain and safe external links', () => {
    render(
      <SourceList
        label="Sources"
        sources={[
          { id: '1', url: 'https://www.example.org/a', title: 'Example article' },
          { id: '2', url: 'javascript:alert(1)', title: 'Unsafe entry' },
        ]}
      />,
    );
    expect(screen.getByText('Sources')).toBeInTheDocument();
    expect(screen.getByText('Example article').closest('a')).toHaveAttribute(
      'href',
      'https://www.example.org/a',
    );
    expect(screen.getByText('Unsafe entry').closest('a')).toBeNull();
    const badges = screen.getAllByText('E', { selector: '.source-badge' });
    expect(badges.length).toBeGreaterThan(0);
  });

  it('derives deterministic letters from domains', () => {
    expect(citationLetter('www.example.org')).toBe('W');
    expect(citationLetter('notes.example.com')).toBe('N');
    expect(citationLetter('')).toBe('S');
  });
});
