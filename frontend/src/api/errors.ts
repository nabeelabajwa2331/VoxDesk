export type ApiErrorCode =
  | 'SLOT_UNAVAILABLE'
  | 'CONFLICT'
  | 'VALIDATION'
  | 'UNAUTHENTICATED'
  | 'FORBIDDEN'
  | 'NOT_FOUND'
  | 'PLAN_REQUIRED'
  | 'EMAIL_NOT_VERIFIED'
  | 'INVALID_LINK'
  | 'RATE_LIMITED'
  | 'NETWORK'
  | 'SERVER';

export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode;
  readonly fields?: Record<string, string>;

  constructor(status: number, code: ApiErrorCode, message: string, fields?: Record<string, string>) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

export function isApiError(e: unknown, code?: ApiErrorCode): e is ApiError {
  return e instanceof ApiError && (code === undefined || e.code === code);
}

/**
 * True when a write may have been saved even though it failed here: the connection dropped or
 * the server broke before answering. Retry with the same idempotency key to find out.
 */
export function isUncertain(e: unknown): boolean {
  return isApiError(e, 'NETWORK') || (isApiError(e, 'SERVER') && e.status >= 500);
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  return 'Something went wrong. Please try again.';
}
