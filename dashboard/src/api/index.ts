import { readDashboardConfig } from '../config';
import { LiveAthenaApi } from './liveApi';
import { MockAthenaApi } from './mockApi';
import type { AthenaApi } from './types';

export type { AthenaApi } from './types';
export { ApiError } from './errors';
export { LiveAthenaApi } from './liveApi';
export { MockAthenaApi } from './mockApi';

/** Select the live or explicit demo adapter from build-time Vite env. */
export function createRuntimeApi(): AthenaApi {
  const config = readDashboardConfig();
  if (config.demoMode) {
    return new MockAthenaApi();
  }
  return new LiveAthenaApi({ baseUrl: config.apiBaseUrl });
}
