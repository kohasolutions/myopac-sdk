import { ApiError, apiError, AuthenticationError, ConfigurationError, ConnectionError, KohaError, TimeoutError } from './errors.js'
import { VERSION } from './version.js'

export interface RequestEvent {
  method: string
  /** The path only. Filters can hold card numbers, so they are left out. */
  path: string
  attempt: number
  status: number | null
  durationMs: number
  requestId: string | null
}

export interface ClientOptions {
  /** The address of the library's system, such as `https://library.example.org`. Or set KOHASOLUTIONS_BASE_URL. */
  baseUrl?: string
  /** Or set KOHASOLUTIONS_CLIENT_ID. */
  clientId?: string
  /** Or set KOHASOLUTIONS_CLIENT_SECRET. */
  clientSecret?: string
  /** Milliseconds to wait for one answer. Default 30 000. */
  timeoutMs?: number
  /** Extra tries of a read after a lost connection, 429 or 5xx. Default 2. */
  maxRetries?: number
  /** The longest wait the server may ask for with Retry-After before the call fails instead. Default 60 000. */
  maxRetryWaitMs?: number
  /** Your own `fetch`, for a proxy or a test. */
  fetch?: typeof globalThis.fetch
  /** Called after each attempt, for your log. It is never given a secret, a filter or a record. */
  onRequest?: (event: RequestEvent) => void
}

export type QueryValue = string | number | boolean | Date | undefined | null
export interface Answer {
  body: unknown
  headers: Headers
}
interface Call {
  method: 'GET' | 'POST'
  path: string
  query?: object | undefined
  json?: unknown
  signal?: AbortSignal | undefined
}

const RETRY_STATUS = new Set([429, 500, 502, 503, 504])
const TOKEN_EARLY_MS = 60_000
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])

function env(name: string): string | undefined {
  return typeof process === 'undefined' ? undefined : process.env[name]
}

function readBaseUrl(raw: string | undefined): string {
  if (!raw) throw new ConfigurationError('Give baseUrl, or set KOHASOLUTIONS_BASE_URL.')
  let url: URL
  try {
    url = new URL(raw)
  } catch {
    throw new ConfigurationError('baseUrl is not an address. Example: https://library.example.org')
  }
  const local = LOCAL_HOSTS.has(url.hostname) || url.hostname.endsWith('.localhost')
  if (url.protocol !== 'https:' && !(url.protocol === 'http:' && local)) {
    throw new ConfigurationError('baseUrl must start with https:// so that the key and the records are not sent in the open.')
  }
  if (url.username || url.password) throw new ConfigurationError('baseUrl must not hold a user name or a password.')
  return url.origin + url.pathname.replace(/\/+$/, '').replace(/\/api\/v1$/, '')
}

export class Transport {
  readonly baseUrl: string
  readonly #clientId: string
  readonly #clientSecret: string
  readonly #timeoutMs: number
  readonly #maxRetries: number
  readonly #maxRetryWaitMs: number
  readonly #fetch: typeof globalThis.fetch
  readonly #onRequest: ((event: RequestEvent) => void) | undefined
  #token: { value: string; renewAt: number } | null = null
  #tokenRequest: Promise<string> | null = null

  constructor(options: ClientOptions) {
    if ('window' in globalThis && 'document' in globalThis) {
      throw new ConfigurationError('This package is for a server. In a browser every visitor could read the secret, and with it the library\'s records.')
    }
    this.baseUrl = readBaseUrl(options.baseUrl ?? env('KOHASOLUTIONS_BASE_URL'))
    const id = options.clientId ?? env('KOHASOLUTIONS_CLIENT_ID')
    const secret = options.clientSecret ?? env('KOHASOLUTIONS_CLIENT_SECRET')
    if (!id || !secret) throw new ConfigurationError('Give clientId and clientSecret, or set KOHASOLUTIONS_CLIENT_ID and KOHASOLUTIONS_CLIENT_SECRET.')
    this.#clientId = id
    this.#clientSecret = secret
    this.#timeoutMs = options.timeoutMs ?? 30_000
    this.#maxRetries = options.maxRetries ?? 2
    this.#maxRetryWaitMs = options.maxRetryWaitMs ?? 60_000
    this.#fetch = options.fetch ?? globalThis.fetch
    this.#onRequest = options.onRequest
  }

  /** A read: tried again after a lost connection, 429 or 5xx. */
  get(path: string, query?: object, signal?: AbortSignal): Promise<Answer> {
    return this.#authorised({ method: 'GET', path, query, signal }, this.#maxRetries)
  }

  /** Sent once. Trying a password again by itself could lock the patron out. */
  post(path: string, json: unknown, signal?: AbortSignal): Promise<Answer> {
    return this.#authorised({ method: 'POST', path, json, signal }, 0)
  }

  async #authorised(call: Call, retries: number): Promise<Answer> {
    const token = await this.#accessToken()
    try {
      return await this.#send(call, { authorization: `Bearer ${token}` }, retries)
    } catch (err) {
      if (!(err instanceof AuthenticationError)) throw err
      // The token was ended early (its library or key changed). One new token, one more try. A 401 did nothing on the server.
      if (this.#token?.value === token) this.#token = null
      return this.#send(call, { authorization: `Bearer ${await this.#accessToken()}` }, retries)
    }
  }

  /** One token for all calls; calls that start together wait for the same one. */
  #accessToken(): Promise<string> {
    if (this.#token && Date.now() < this.#token.renewAt) return Promise.resolve(this.#token.value)
    this.#tokenRequest ??= this.#newToken().finally(() => {
      this.#tokenRequest = null
    })
    return this.#tokenRequest
  }

  async #newToken(): Promise<string> {
    const form = new URLSearchParams({ grant_type: 'client_credentials', client_id: this.#clientId, client_secret: this.#clientSecret })
    const { body } = await this.#send({ method: 'POST', path: 'oauth/token' }, { 'content-type': 'application/x-www-form-urlencoded' }, this.#maxRetries, form.toString())
    if (!isRecord(body) || typeof body.access_token !== 'string') throw new KohaError('The server gave no access token. Is baseUrl the address of the library\'s system?')
    const lifeMs = typeof body.expires_in === 'number' ? body.expires_in * 1000 : 0
    this.#token = { value: body.access_token, renewAt: Date.now() + Math.max(lifeMs - TOKEN_EARLY_MS, lifeMs / 2) }
    return body.access_token
  }

  async #send(call: Call, headers: Record<string, string>, retries: number, form?: string): Promise<Answer> {
    const url = `${this.baseUrl}/api/v1/${call.path}${queryString(call.query)}`
    const all: Record<string, string> = { accept: 'application/json', 'user-agent': `kohasolutions-node/${VERSION}`, ...headers }
    if (call.json !== undefined) all['content-type'] = 'application/json'
    const body = form ?? (call.json === undefined ? null : JSON.stringify(call.json))
    for (let attempt = 0; ; attempt++) {
      let failure: ApiError | ConnectionError
      try {
        return await this.#once(call, url, { method: call.method, headers: all, body }, attempt)
      } catch (err) {
        if (!(err instanceof ConnectionError) && !(err instanceof ApiError && RETRY_STATUS.has(err.status))) throw err
        failure = err
      }
      const asked = 'retryAfterSeconds' in failure && typeof failure.retryAfterSeconds === 'number' ? failure.retryAfterSeconds * 1000 : null
      if (attempt >= retries || (asked !== null && asked > this.#maxRetryWaitMs)) throw failure
      await sleep(asked ?? Math.min(8_000, 500 * 2 ** attempt) * (0.75 + Math.random() / 4), call.signal)
    }
  }

  async #once(call: Call, url: string, init: RequestInit, attempt: number): Promise<Answer> {
    const started = Date.now()
    const timeout = AbortSignal.timeout(this.#timeoutMs)
    let res: Response | null = null
    try {
      // A redirect is not followed: it would carry the token to an address nobody chose.
      res = await this.#fetch(url, { ...init, redirect: 'manual', signal: call.signal ? AbortSignal.any([call.signal, timeout]) : timeout })
      const text = await res.text()
      return readAnswer(res, text)
    } catch (err) {
      if (err instanceof KohaError) throw err
      if (call.signal?.aborted) throw call.signal.reason
      if (timeout.aborted) throw new TimeoutError(`No answer within ${this.#timeoutMs} ms from ${this.baseUrl}.`, { cause: err })
      throw new ConnectionError(`Could not reach ${this.baseUrl}.`, { cause: err })
    } finally {
      this.#onRequest?.({
        method: call.method, path: `/api/v1/${call.path}`, attempt, status: res?.status ?? null, durationMs: Date.now() - started,
        requestId: res?.headers.get('x-request-id') ?? null,
      })
    }
  }
}

function readAnswer(res: Response, text: string): Answer {
  const requestId = res.headers.get('x-request-id')
  let body: unknown
  try {
    body = JSON.parse(text)
  } catch {
    body = undefined
  }
  if (res.ok && body !== undefined) return { body, headers: res.headers }
  if (res.ok || (res.status >= 300 && res.status < 400)) {
    throw apiError('The answer did not come from the API. Is baseUrl the address of the library\'s system?', { status: res.status, code: 'unexpected_answer', requestId })
  }
  const wait = Number(res.headers.get('retry-after') ?? '')
  const { message, code } = reason(body)
  throw apiError(message, {
    status: res.status,
    code,
    requestId,
    retryAfterSeconds: res.headers.has('retry-after') && Number.isFinite(wait) ? Math.max(0, wait) : null,
  })
}

/** Ordinary Koha answers its password check in words only (Koha/REST/V1/Auth/Password.pm). */
const KOHA_CODES = new Map([['Validation failed', 'validation_failed'], ['Password expired', 'password_expired']])

/** The server's message and its code. */
function reason(body: unknown): { message: string; code: string } {
  if (isRecord(body)) {
    const message = typeof body.error === 'string' && body.error ? body.error : 'The server gave no reason'
    return { message, code: typeof body.error_code === 'string' ? body.error_code : KOHA_CODES.get(message) ?? 'unknown' }
  }
  // Ordinary Koha: [{"message": "Malformed query string", "path": "/query/updated_since"}]
  const parts = Array.isArray(body) ? body.filter(isRecord).map((e) => `${String(e.message)}: ${String(e.path)}`) : []
  return parts.length > 0 ? { message: parts.join('; '), code: 'invalid_parameter' } : { message: 'The server gave no reason', code: 'unknown' }
}

function queryString(query: object | undefined): string {
  const params = new URLSearchParams()
  for (const [name, value] of Object.entries(query ?? {})) {
    // `find({ cardnumber: undefined })` would otherwise read as "any patron".
    if (value === undefined || value === null) throw new KohaError(`The filter "${name}" has no value. Leave it out if you do not want to filter by it.`)
    params.append(name, value instanceof Date ? value.toISOString() : String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const stop = () => {
      clearTimeout(timer)
      reject(signal?.reason)
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', stop)
      resolve()
    }, ms)
    if (signal?.aborted) stop()
    else signal?.addEventListener('abort', stop, { once: true })
  })
}
