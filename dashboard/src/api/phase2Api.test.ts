import { describe, expect, it } from 'vitest';
import { LiveAthenaApi } from './liveApi';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createFetch(
  handler: (url: string, init: RequestInit) => Response,
) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl: typeof fetch = async (input, init = {}) => {
    const url =
      typeof input === 'string'
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    calls.push({ url, init });
    return handler(url, init);
  };
  return { fetchImpl, calls };
}

const device = {
  id: 'device-1',
  name: 'Laptop',
  user_agent_summary: 'Chrome on Linux',
  ip_prefix: '192.168.1.0/24',
  created_at: '2026-12-24T10:00:00.000Z',
  last_seen_at: '2026-12-24T10:01:00.000Z',
  expires_at: '2027-01-23T10:01:00.000Z',
  current: true,
};

describe('LiveAthenaApi device management', () => {
  it('sends an optional device name on login and accepts device_id', async () => {
    const { fetchImpl, calls } = createFetch(() =>
      jsonResponse({
        authenticated: true,
        expires_at: '2027-01-23T10:00:00.000Z',
        device_id: 'device-1',
      }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });
    const result = await api.login('secret', {}, '  Work Laptop  ');
    expect(result.device_id).toBe('device-1');
    expect(calls[0].url).toBe('http://127.0.0.1:8000/auth/login');
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      password: 'secret',
      device_name: 'Work Laptop',
    });
    await api.login('secret');
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      password: 'secret',
    });
  });

  it('lists, renames, revokes and revokes-other devices', async () => {
    const { fetchImpl, calls } = createFetch((url) => {
      if (url.endsWith('/auth/devices') && calls.length === 1) {
        return jsonResponse({
          devices: [device],
          current_device_id: 'device-1',
        });
      }
      if (url.endsWith('/auth/devices/device-1') && calls.length === 2) {
        return jsonResponse({ device: { ...device, name: 'New name' } });
      }
      if (url.endsWith('/auth/devices/revoke-others')) {
        return jsonResponse({
          revoked_count: 2,
          current_device_id: 'device-1',
        });
      }
      return jsonResponse({
        revoked: true,
        current: false,
        device_id: 'device-1',
      });
    });
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });
    const listed = await api.listDevices!();
    expect(listed.devices).toHaveLength(1);
    expect(listed.current_device_id).toBe('device-1');

    const renamed = await api.renameDevice!('device-1', 'New name');
    expect(renamed.device.name).toBe('New name');
    expect(calls[1].init.method).toBe('PATCH');
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      device_name: 'New name',
    });

    const others = await api.revokeOtherDevices!();
    expect(others.revoked_count).toBe(2);
    expect(calls[2].init.method).toBe('POST');
    expect(calls[2].url).toBe(
      'http://127.0.0.1:8000/auth/devices/revoke-others',
    );

    const revoked = await api.revokeDevice!('device-1');
    expect(revoked.revoked).toBe(true);
    expect(calls[3].init.method).toBe('DELETE');
    expect(calls[3].url).toBe(
      'http://127.0.0.1:8000/auth/devices/device-1',
    );
  });

  it('rejects malformed device payloads', async () => {
    const { fetchImpl } = createFetch(() =>
      jsonResponse({ devices: [{ id: 1 }], current_device_id: 'x' }),
    );
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });
    await expect(api.listDevices!()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });
});
