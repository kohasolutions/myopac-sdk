/** Everything this package throws on purpose is a KohaError. */
export class KohaError extends Error {
  constructor(message: string, options?: { cause?: unknown }) {
    super(message, options)
    this.name = new.target.name
  }
}

/** The client was set up wrongly: no key, an address that is not https, or use inside a browser. */
export class ConfigurationError extends KohaError {}

/** No answer came: the network failed, or the time ran out. */
export class ConnectionError extends KohaError {}
export class TimeoutError extends ConnectionError {}

/** `find` met more than one record. Narrow the filters, or use `list`. */
export class MultipleResultsError extends KohaError {}

/** A webhook that must not be trusted. Answer it with 400. */
export class WebhookVerificationError extends KohaError {
  constructor(readonly reason: 'missing' | 'malformed' | 'stale' | 'mismatch') {
    super(`Webhook refused: ${reason}.`)
  }
}

export interface ApiErrorDetails {
  status: number
  code: string
  requestId: string | null
  retryAfterSeconds?: number | null
}

/** The server answered, and the answer was no. */
export class ApiError extends KohaError {
  readonly status: number
  /** The server's own word for it, such as `invalid_parameter`. */
  readonly code: string
  /** Quote this when you ask the library's support about the call. */
  readonly requestId: string | null

  constructor(message: string, details: ApiErrorDetails) {
    super(`${message} (${details.status} ${details.code}${details.requestId ? `, request ${details.requestId}` : ''})`)
    this.status = details.status
    this.code = details.code
    this.requestId = details.requestId
  }
}

/** 400: a filter, an order or a value the server does not take. */
export class BadRequestError extends ApiError {}
/** 401: the key is wrong, expired or revoked. */
export class AuthenticationError extends ApiError {}
/** 403: the key was not given this permission. */
export class PermissionDeniedError extends ApiError {}
/** 404: no such record in this library. */
export class NotFoundError extends ApiError {}
/** 429, after the retries: wait `retryAfterSeconds`. */
export class RateLimitError extends ApiError {
  readonly retryAfterSeconds: number | null
  constructor(message: string, details: ApiErrorDetails) {
    super(message, details)
    this.retryAfterSeconds = details.retryAfterSeconds ?? null
  }
}
/** 5xx, after the retries. */
export class ServerError extends ApiError {}
/** The password check: this account may not sign in now. `code` says why: `account_locked`, `password_expired`, `sign_in_refused`. */
export class SignInRefusedError extends ApiError {}

const SIGN_IN_REFUSALS = new Set(['account_locked', 'password_expired', 'sign_in_refused'])

/** @internal */
export function apiError(message: string, details: ApiErrorDetails): ApiError {
  const { status, code } = details
  if (SIGN_IN_REFUSALS.has(code)) return new SignInRefusedError(message, details)
  if (status === 400) return new BadRequestError(message, details)
  if (status === 401) return new AuthenticationError(message, details)
  if (status === 403) return new PermissionDeniedError(message, details)
  if (status === 404) return new NotFoundError(message, details)
  if (status === 429) return new RateLimitError(message, details)
  if (status >= 500) return new ServerError(message, details)
  return new ApiError(message, details)
}
