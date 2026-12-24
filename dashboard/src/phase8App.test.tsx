import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import { MockAthenaApi } from './api/mockApi';
import { ApiError } from './api/errors';
import { cloneSystemStatus, FakeAthenaApi } from './test/fakes';

afterEach(() => {
  vi.unstubAllGlobals();
});

function freshSystemStatus() {
  return cloneSystemStatus({
    ...cloneSystemStatus(),
    generated_at: new Date().toISOString(),
  });
}

describe('Phase 8 system monitoring page', () => {
  it('shows actual read-only metrics, service/backup state and disabled restart guidance', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getSystemStatus.mockResolvedValue(freshSystemStatus());
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'System' }));

    expect(
      await screen.findByRole('heading', { name: 'System monitor', level: 1 }),
    ).toBeInTheDocument();
    await waitFor(() => expect(api.getSystemStatus).toHaveBeenCalled());

    const backend = await screen.findByRole('article', { name: 'Backend health' });
    expect(within(backend).getByText('OK')).toBeInTheDocument();
    expect(within(backend).getByText('127.0.0.1:8000')).toBeInTheDocument();

    const service = screen.getByRole('article', { name: 'Service status' });
    expect(within(service).getByText('athena.service')).toBeInTheDocument();
    expect(within(service).getByText('active')).toBeInTheDocument();

    const database = screen.getByRole('article', { name: 'Database status' });
    expect(within(database).getByText('5 / 5')).toBeInTheDocument();

    const backups = screen.getByRole('article', { name: 'Backup status' });
    expect(within(backups).getByText('athena-20261217T033000Z.db')).toBeInTheDocument();
    expect(within(backups).getByText('Checksum sidecar')).toBeInTheDocument();

    const cpu = screen.getByRole('article', { name: 'CPU usage' });
    expect(within(cpu).getByText('18.5%')).toBeInTheDocument();
    const memory = screen.getByRole('article', { name: 'Memory usage' });
    expect(within(memory).getByText('30.0%')).toBeInTheDocument();
    const temperature = screen.getByRole('article', { name: 'Temperature' });
    expect(within(temperature).getByText('47.8 °C')).toBeInTheDocument();

    const dataDisk = screen.getByRole('article', { name: 'Disk: Data mount' });
    expect(within(dataDisk).getByText('/mnt/seafile')).toBeInTheDocument();
    expect(within(dataDisk).getByText('25.0%')).toBeInTheDocument();
    expect(within(dataDisk).getAllByText('Yes').length).toBeGreaterThanOrEqual(3);

    expect(screen.getByText(/Status: deferred \(wake_word_runtime_deferred\)/)).toBeInTheDocument();
    expect(
      screen.getByText('backend.app.wake_word.WakeWordDetector'),
    ).toBeInTheDocument();

    expect(screen.getByText('Manual SSH restart only')).toBeInTheDocument();
    expect(
      screen.getByText('sudo systemctl restart athena.service'),
    ).toBeInTheDocument();
    expect(screen.getByText(/Restart allowed:/)).toHaveTextContent(
      'Restart allowed: No',
    );
    expect(
      screen.queryByRole('button', { name: /restart/i }),
    ).not.toBeInTheDocument();
  });

  it('marks stale snapshots and shows unavailable metrics honestly', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    const stale = cloneSystemStatus();
    stale.generated_at = '2026-12-17T10:00:00.000Z';
    stale.cpu = {
      available: false,
      usage_percent: null,
      cores: null,
      load_average: null,
      reason: 'proc_stat_unavailable',
    };
    stale.temperature = {
      available: false,
      celsius: null,
      source: null,
      reason: 'temperature_sensor_unavailable',
    };
    stale.throttling = {
      available: false,
      raw: null,
      flags: [],
      current: null,
      occurred: null,
      reason: 'vcgencmd_unavailable',
    };
    stale.service.available = false;
    stale.service.active_state = null;
    stale.service.reason = 'systemctl_unavailable';
    stale.disks = stale.disks.map((disk) =>
      disk.id === 'data'
        ? {
            ...disk,
            mounted: false,
            writable: false,
            available: false,
            status: 'unavailable',
            total_bytes: null,
            used_bytes: null,
            free_bytes: null,
            usage_percent: null,
            reason: 'mount_not_mounted',
          }
        : disk,
    );
    stale.backups = {
      available: false,
      status: 'unavailable',
      count: 0,
      latest: null,
      stale_after_hours: 48,
      reason: 'backup_directory_missing',
    };
    api.getSystemStatus.mockResolvedValue(stale);
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'System' }));

    expect(
      await screen.findByText('System status is stale'),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Stale/).length).toBeGreaterThanOrEqual(1);

    const cpu = screen.getByRole('article', { name: 'CPU usage' });
    expect(within(cpu).getByText('Unavailable')).toBeInTheDocument();
    expect(
      within(cpu).getByText('Unavailable: proc_stat_unavailable'),
    ).toBeInTheDocument();

    const temperature = screen.getByRole('article', { name: 'Temperature' });
    expect(
      within(temperature).getByText(
        'Unavailable: temperature_sensor_unavailable',
      ),
    ).toBeInTheDocument();

    const throttling = screen.getByRole('article', { name: 'Throttling' });
    expect(
      within(throttling).getByText('Unavailable: vcgencmd_unavailable'),
    ).toBeInTheDocument();

    const service = screen.getByRole('article', { name: 'Service status' });
    expect(
      within(service).getByText('Unavailable: systemctl_unavailable'),
    ).toBeInTheDocument();

    const dataDisk = screen.getByRole('article', { name: 'Disk: Data mount' });
    expect(
      within(dataDisk).getByText('Unavailable: mount_not_mounted'),
    ).toBeInTheDocument();
    expect(within(dataDisk).getAllByText('No').length).toBeGreaterThanOrEqual(2);

    const backups = screen.getByRole('article', { name: 'Backup status' });
    expect(within(backups).getByText('Unavailable')).toBeInTheDocument();
    expect(within(backups).getByText('None')).toBeInTheDocument();
  });

  it('keeps existing metrics when refresh fails and shows an initial load error with retry', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await waitFor(() => expect(api.getSystemStatus).toHaveBeenCalledTimes(1));
    api.getSystemStatus.mockRejectedValueOnce(
      new ApiError({
        status: 503,
        code: 'system_unavailable',
        message: 'System monitoring is unavailable.',
      }),
    );
    await user.click(within(nav).getByRole('button', { name: 'System' }));

    expect(
      await screen.findByText('Could not refresh system status'),
    ).toBeInTheDocument();
    expect(
      screen.getByText('System monitoring is unavailable.'),
    ).toBeInTheDocument();

    api.getSystemStatus.mockResolvedValue(freshSystemStatus());
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() =>
      expect(screen.queryByText('Could not refresh system status')).toBeNull(),
    );
    expect(
      await screen.findByRole('article', { name: 'Backend health' }),
    ).toBeInTheDocument();

    api.getSystemStatus.mockRejectedValueOnce(
      new ApiError({
        status: 503,
        code: 'system_unavailable',
        message: 'Still unavailable.',
      }),
    );
    await user.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(
      await screen.findByText('Could not refresh system status'),
    ).toBeInTheDocument();
    expect(screen.getByText('Still unavailable.')).toBeInTheDocument();
    expect(
      screen.getByRole('article', { name: 'Backend health' }),
    ).toBeInTheDocument();
  });

  it('labels demo metrics as synthetic and never contacts the network', async () => {
    const user = userEvent.setup();
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('Demo mode must not contact the network'));
    const api = new MockAthenaApi({ latencyMs: 0 });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'System' }));

    expect(
      await screen.findByRole('heading', { name: 'System monitor', level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByText('Synthetic demo metrics')).toBeInTheDocument();
    expect(
      screen.getByText(/Demo mode shows synthetic host and service readings only/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('article', { name: 'Backup status' }),
    ).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it('handles forbidden monitoring responses as an access error', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getSystemStatus.mockRejectedValue(
      new ApiError({
        status: 403,
        code: 'forbidden',
        message: 'The backend refused this request.',
      }),
    );
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'System' }));

    expect(
      await screen.findByRole('heading', { name: 'Access blocked by the backend' }),
    ).toBeInTheDocument();
    expect(screen.getByText('forbidden')).toBeInTheDocument();
  });
});
