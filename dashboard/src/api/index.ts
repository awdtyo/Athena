import { readDashboardConfig } from '../config';
import { LiveAthenaApi } from './liveApi';
import type { AthenaApi } from './types';

export type { AthenaApi } from './types';
export { ApiError } from './errors';
export { LiveAthenaApi } from './liveApi';

/**
 * Select the live or explicit demo adapter from build-time Vite env.
 * Demo mode is loaded with a dynamic import so the synthetic mock data is
 * never part of the production entry bundle.
 */
export async function createRuntimeApi(): Promise<AthenaApi> {
  const config = readDashboardConfig();
  if (config.demoMode) {
    const { MockAthenaApi } = await import('./mockApi');
    return new MockAthenaApi();
  }
  return new LiveAthenaApi({ baseUrl: config.apiBaseUrl });
}
