import { describe, expect, it } from 'vitest';
import { ApiError } from './errors';
import { LiveAthenaApi } from './liveApi';
import { cloneSystemStatus, fakeSystemStatus } from '../test/fakes';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createFetch(
  handler: (url: string, init: RequestInit) => Promise<Response>,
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

const baseUrl = 'http://127.0.0.1:8000';

describe('LiveAthenaApi Phase 8 system monitoring', () => {
  it('fetches authenticated system status with credentials', async () => {
    const { fetchImpl, calls } = createFetch(async (url) => {
      if (url.endsWith('/system/status')) {
        return jsonResponse(fakeSystemStatus);
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });

    const status = await api.getSystemStatus();
    expect(status.service.name).toBe('athena.service');
    expect(status.restart.allowed).toBe(false);
    expect(status.wake_word.listening).toBe(false);
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe(`${baseUrl}/system/status`);
    expect(calls[0].init.credentials).toBe('include');
  });

  it('accepts unavailable nullable metrics and rejects malformed payloads', async () => {
    const unavailable = cloneSystemStatus();
    unavailable.cpu = {
      available: false,
      usage_percent: null,
      cores: null,
      load_average: null,
      reason: 'proc_stat_unavailable',
    };
    unavailable.temperature = {
      available: false,
      celsius: null,
      source: null,
      reason: 'temperature_sensor_unavailable',
    };
    unavailable.service.available = false;
    unavailable.service.active_state = null;

    const { fetchImpl } = createFetch(async (url) => {
      if (url.endsWith('/system/status')) {
        return jsonResponse(unavailable);
      }
      return jsonResponse({ error: { code: 'not_found', message: 'no' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const status = await api.getSystemStatus();
    expect(status.cpu.usage_percent).toBeNull();
    expect(status.temperature.celsius).toBeNull();

    const malformed = createFetch(async () =>
      jsonResponse({ ...fakeSystemStatus, disks: 'broken' }),
    );
    const badApi = new LiveAthenaApi({
      baseUrl,
      fetchImpl: malformed.fetchImpl,
    });
    await expect(badApi.getSystemStatus()).rejects.toMatchObject({
      code: 'invalid_response',
    });
  });

  it('surfaces backend authorization errors', async () => {
    const { fetchImpl } = createFetch(async () =>
      jsonResponse(
        {
          error: {
            code: 'forbidden',
            message: 'The backend refused this request.',
          },
        },
        403,
      ),
    );
    const api = new LiveAthenaApi({ baseUrl, fetchImpl });
    const error = await api.getSystemStatus().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 403,
      code: 'forbidden',
      message: 'The backend refused this request.',
    });
  });
});
