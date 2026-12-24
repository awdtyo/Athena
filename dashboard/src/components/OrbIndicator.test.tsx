import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { OrbIndicator } from './OrbIndicator';

describe('OrbIndicator', () => {
  it('renders a decorative orb when no label is given', () => {
    const { container } = render(<OrbIndicator activity="thinking" />);
    const orb = container.querySelector('.orb-indicator');
    expect(orb).not.toBeNull();
    expect(orb).toHaveAttribute('aria-hidden', 'true');
    expect(orb).toHaveAttribute('width', '20');
    expect(orb).toHaveAttribute('height', '20');
  });

  it('exposes an accessible name and custom size when requested', () => {
    render(<OrbIndicator activity="searching" size={16} label="Searching the web" />);
    const orb = screen.getByRole('img', { name: 'Searching the web' });
    expect(orb).toHaveAttribute('width', '16');
  });

  it('accepts extra classes without dropping the base class', () => {
    const { container } = render(
      <OrbIndicator activity="waiting" className="thinking-mark" />,
    );
    const orb = container.querySelector('.orb-indicator');
    expect(orb).toHaveClass('thinking-mark');
  });
});
