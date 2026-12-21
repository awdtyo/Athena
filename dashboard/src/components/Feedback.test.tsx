import { render, screen } from '@testing-library/react';

import type { ChatErrorState } from '../hooks/useAthenaApp';
import { ChatErrorBanner } from './Feedback';

function renderBanner(error: ChatErrorState) {
  return render(
    <ChatErrorBanner
      error={error}
      onRetrySend={() => {}}
      onReload={() => {}}
      onDismiss={() => {}}
    />,
  );
}

describe('ChatErrorBanner', () => {
  it('explains how to recover when the selected model is unavailable', () => {
    renderBanner({
      message: 'Selected model is cooling down after a recent failure.',
      code: 'model_unavailable',
      retryContent: 'search the web',
    });
    expect(
      screen.getByText(/Choose another model under “This conversation”/),
    ).toBeInTheDocument();
  });

  it('does not add model-recovery guidance for other errors', () => {
    const { container } = renderBanner({
      message: 'Something else went wrong.',
      code: 'provider_unavailable',
    });
    expect(container.querySelector('.chat-error-hint')).toBeNull();
  });
});