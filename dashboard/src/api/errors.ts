export interface ApiErrorField {
  loc: string[];
  type: string;
}

export interface ApiErrorInit {
  status: number;
  code: string;
  message: string;
  requestId?: string;
  fields?: ApiErrorField[];
  retryAfter?: number;
}

/**
 * Normalized error for every backend/network failure the UI can encounter.
 * `status === 0` represents a network or unreachable-backend failure.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;
  readonly fields?: ApiErrorField[];
  readonly retryAfter?: number;

  constructor(init: ApiErrorInit) {
    super(init.message);
    this.name = 'ApiError';
    this.status = init.status;
    this.code = init.code;
    this.requestId = init.requestId;
    this.fields = init.fields;
    this.retryAfter = init.retryAfter;
  }
}

export function isAbortError(error: unknown): boolean {
  if (error instanceof DOMException) {
    return error.name === 'AbortError';
  }
  return error instanceof Error && error.name === 'AbortError';
}

export function createAbortError(): Error {
  const error = new Error('The operation was aborted.');
  error.name = 'AbortError';
  return error;
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }
  if (isAbortError(error)) {
    throw error;
  }
  return new ApiError({
    status: 0,
    code: 'network_error',
    message: 'Could not reach the ATHENA backend. Check that it is running and try again.',
  });
}

export function isPermissionDenied(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 403 ||
      error.code === 'origin_not_allowed' ||
      error.code === 'forbidden')
  );
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 0) {
      return 'Could not reach the ATHENA backend. Check that it is running and that this dashboard origin is allowed.';
    }
    return error.message;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return 'Something went wrong. Please try again.';
}

export function permissionDeniedMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return `The backend refused this request (${error.code}). Check that this dashboard origin is listed in ATHENA_ALLOWED_ORIGINS and that the request Host is allowed.`;
  }
  return 'The backend refused this request. Check the backend origin and host settings.';
}
