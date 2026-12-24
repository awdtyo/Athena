import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from './App';
import { ApiError } from './api/errors';
import {
  cloneGoogleStatus,
  FakeAthenaApi,
  fakeGoogleStatus,
} from './test/fakes';

describe('Phase 7 Google integrations page', () => {
  it('shows connection state, scopes, services, consent checks and confirmed disconnect', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Google' }));

    expect(
      await screen.findByRole('heading', {
        name: 'Google integrations',
        level: 1,
      }),
    ).toBeInTheDocument();
    expect(await screen.findByText('synthetic.student@example.test')).toBeInTheDocument();
    expect(screen.getByText('OAuth client configured')).toBeInTheDocument();
    expect(
      screen.getByText('https://athena.example.test/google/oauth/callback'),
    ).toBeInTheDocument();
    expect(api.getGoogleStatus).toHaveBeenCalled();
    expect(api.getGoogleAudit).toHaveBeenCalledWith(
      expect.objectContaining({ limit: 20 }),
    );
    expect(await screen.findByText('calendar_check')).toBeInTheDocument();

    const calendarCard = await screen.findByRole('article', {
      name: 'Google service: Calendar',
    });
    expect(within(calendarCard).getByText('Ready')).toBeInTheDocument();
    expect(within(calendarCard).getByText('Read enabled')).toBeInTheDocument();
    expect(
      within(calendarCard).getByText('Create, update or delete Calendar events after exact approval.'),
    ).toBeInTheDocument();

    const gmailCard = screen.getByRole('article', {
      name: 'Google service: Gmail',
    });
    expect(within(gmailCard).getByText('Read disabled')).toBeInTheDocument();
    expect(
      within(gmailCard).getByRole('button', { name: 'Check Gmail' }),
    ).toBeDisabled();
    expect(
      within(gmailCard).queryByText(/No write feature exists for this service/),
    ).not.toBeInTheDocument();
    expect(
      within(gmailCard).getByText(/disabled by default/i),
    ).toBeInTheDocument();

    await user.click(
      within(calendarCard).getByRole('button', { name: 'Check Calendar' }),
    );
    await waitFor(() =>
      expect(api.checkGoogleService).toHaveBeenCalledWith('calendar'),
    );
    expect(
      await within(calendarCard).findByText(
        /Check passed: Google responded successfully for this service\./,
      ),
    ).toBeInTheDocument();

    await user.click(
      within(calendarCard).getByRole('button', {
        name: 'Withdraw Calendar consent',
      }),
    );
    await waitFor(() =>
      expect(api.updateGoogleConsent).toHaveBeenCalledWith('calendar', false),
    );
    expect(
      await screen.findAllByText(
        'Data-sharing consent withdrawn for calendar.',
      ),
    ).toHaveLength(2);

    expect(api.disconnectGoogle).not.toHaveBeenCalled();
    await user.click(
      screen.getByRole('button', { name: 'Disconnect Google account' }),
    );
    expect(api.disconnectGoogle).not.toHaveBeenCalled();
    expect(
      screen.getByText('Disconnect and revoke this Google connection?'),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole('button', { name: 'Confirm disconnect' }),
    );
    await waitFor(() => expect(api.disconnectGoogle).toHaveBeenCalled());
    expect(
      await screen.findAllByText(
        'Disconnected. Google confirmed the grant was revoked.',
      ),
    ).toHaveLength(2);
  });

  it('refuses a non-HTTPS authorization URL and reports a reauthorization need', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.startGoogleOAuth.mockResolvedValueOnce({
      authorization_url:
        'http://google.example.invalid/o/oauth2/v2/auth?state=synthetic-state',
      scopes: [...fakeGoogleStatus.required_scopes],
      expires_in: 600,
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await waitFor(() => expect(api.getGoogleStatus).toHaveBeenCalledTimes(1));
    api.getGoogleStatus.mockResolvedValueOnce(
      cloneGoogleStatus({
        ...fakeGoogleStatus,
        needs_reauth: true,
        connected: true,
      }),
    );
    await user.click(within(nav).getByRole('button', { name: 'Google' }));

    expect(
      await screen.findByText('Reauthorization needed'),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole('button', { name: 'Reauthorize Google account' }),
    );
    await waitFor(() => expect(api.startGoogleOAuth).toHaveBeenCalled());
    expect(
      await screen.findByText(
        'The Google authorization URL must use HTTPS. Connection was not started.',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Check passed/)).not.toBeInTheDocument();
  });

  it('shows status loading errors with a retry action', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await waitFor(() => expect(api.getGoogleStatus).toHaveBeenCalledTimes(1));
    api.getGoogleStatus.mockRejectedValueOnce(
      new ApiError({
        status: 503,
        code: 'google_unavailable',
        message: 'Google integration is unavailable.',
      }),
    );
    api.getGoogleAudit.mockRejectedValueOnce(
      new ApiError({
        status: 503,
        code: 'google_unavailable',
        message: 'Google integration is unavailable.',
      }),
    );
    await user.click(within(nav).getByRole('button', { name: 'Google' }));

    expect(
      await screen.findByText('Could not refresh Google status'),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText('Google integration is unavailable.').length,
    ).toBeGreaterThan(0);
    await user.click(screen.getAllByRole('button', { name: 'Retry' })[0]);
    expect(
      await screen.findByText('synthetic.student@example.test'),
    ).toBeInTheDocument();
  });
});
