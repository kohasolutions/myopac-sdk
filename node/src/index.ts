export { Client, PatronResource, BiblioResource } from './client.js'
export { Pager, type ListOptions, type Match, type Page } from './pager.js'
export type { ClientOptions, RequestEvent } from './transport.js'
export { signWebhook, verifyWebhook, type WebhookEvent } from './webhooks.js'
export {
  ApiError, AuthenticationError, BadRequestError, ConfigurationError, ConnectionError, KohaError, MultipleResultsError, NotFoundError,
  PermissionDeniedError, RateLimitError, ServerError, SignInRefusedError, TimeoutError, WebhookVerificationError, type ApiErrorDetails,
} from './errors.js'
export type * from './resources.js'
export { VERSION } from './version.js'
