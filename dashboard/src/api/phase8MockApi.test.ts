import { describe, expect, it, vi } from 'vitest';
import { MockAthenaApi } from './mockApi';

const fixedNow = () => new Date('2026-12-20T10:00:00.000Z');

describe('MockAthenaApi Phase 8 system monitoring', () => {
  it('returns clearly synthetic status with deferred wake word and disabled restart', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, now: fixedNow });
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('Demo mode must not contact the network'));

    const status = await api.getSystemStatus();
    expect(status.generated_at).toBe('2026-12-20T10:00:00.000Z');
    expect(status.platform.system).toBe('demo');
    expect(status.disks.map((disk) => disk.mount_path)).toEqual([
      '/',
      '/mnt/seafile',
    ]);
    expect(status.wake_word).toMatchObject({
      implemented: false,
      listening: false,
      status: 'deferred',
    });
    expect(status.restart).toMatchObject({
      allowed: false,
      reason: 'restart_disabled',
      manual_command: 'sudo systemctl restart athena.service',
    });
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
