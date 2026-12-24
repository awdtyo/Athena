import { useState } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { Composer } from './Composer';
import type { SmartInputTarget } from '../lib/smartInput';

function Harness({
  initial = '',
  onNavigate,
  onSubmit = () => {},
}: {
  initial?: string;
  onNavigate?: (target: SmartInputTarget) => void;
  onSubmit?: (content: string) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <Composer
      value={value}
      onChange={setValue}
      onSubmit={onSubmit}
      onStop={() => {}}
      isStreaming={false}
      isStarting={false}
      disabled={false}
      unavailableReason={null}
      variant="thread"
      models={[]}
      selectedModelKey={null}
      onSelectModel={() => {}}
      onNavigate={onNavigate}
    />
  );
}

function setCaret(textarea: HTMLTextAreaElement, caret: number) {
  textarea.setSelectionRange(caret, caret);
  fireEvent.select(textarea);
}

describe('Composer smart input', () => {
  it('shows slash commands and inserts a template on click', () => {
    render(<Harness />);
    const textarea = screen.getByLabelText('Message ATHENA') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '/' } });
    setCaret(textarea, 1);
    expect(screen.getByRole('listbox', { name: 'Slash commands' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('option', { name: /\/task/ }));
    expect(textarea.value).toBe('Add a task: ');
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('navigates to an existing service for navigation commands', () => {
    const onNavigate = vi.fn();
    render(<Harness onNavigate={onNavigate} />);
    const textarea = screen.getByLabelText('Message ATHENA') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '/memory' } });
    setCaret(textarea, 7);
    fireEvent.click(screen.getByRole('option', { name: /\/memory/ }));
    expect(onNavigate).toHaveBeenCalledWith('memory');
    expect(textarea.value).toBe('');
  });

  it('selects via keyboard without submitting the form', () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    const textarea = screen.getByLabelText('Message ATHENA') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '@gm' } });
    setCaret(textarea, 3);
    fireEvent.keyDown(textarea, { key: 'Enter' });
    expect(onSubmit).not.toHaveBeenCalled();
    expect(textarea.value).toBe('@gmail ');
  });

  it('dismisses the popover with Escape until the query changes', () => {
    render(<Harness />);
    const textarea = screen.getByLabelText('Message ATHENA') as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: '/' } });
    setCaret(textarea, 1);
    fireEvent.keyDown(textarea, { key: 'Escape' });
    expect(screen.queryByRole('listbox')).toBeNull();
  });
});
