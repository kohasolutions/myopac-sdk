import { createHmac, timingSafeEqual } from 'node:crypto'
import { WebhookVerificationError } from './errors.js'
import { isRecord } from './transport.js'

export interface WebhookEvent {
  /** The same for every delivery of one event. Keep the ids you handled, and skip a repeat. */
  id: string
  type: 'loan.checked_out' | 'loan.checked_in' | 'hold.waiting' | 'patron.created' | 'patron.updated' | 'webhook.test' | (string & {})
  api_version: string
  created_at: string
  library_id: number
  /** Ids, not records: read the record with the client. */
  data: Record<string, unknown>
}

const sign = (secret: string, timestamp: number, body: Uint8Array) => createHmac('sha256', secret).update(`${timestamp}.`).update(body).digest('hex')
const bytes = (body: string | Uint8Array) => (typeof body === 'string' ? Buffer.from(body, 'utf8') : body)

/**
 * Checks that a webhook came from the library's system, and reads it. Give the body exactly as it arrived, before any
 * JSON parser, and the `X-MyOPAC-Signature` header. Throws WebhookVerificationError.
 */
export function verifyWebhook(args: {
  body: string | Uint8Array
  signature: string | null | undefined
  secret: string
  /** How far the two clocks may differ. Default 300. */
  toleranceSeconds?: number
}): WebhookEvent {
  if (!args.signature) throw new WebhookVerificationError('missing')
  let timestamp: number | null = null
  const given: string[] = []
  for (const part of args.signature.split(',')) {
    const [key = '', value = ''] = part.trim().split('=', 2)
    if (key === 't' && /^\d{1,12}$/.test(value)) timestamp = Number(value)
    else if (key === 'v1') given.push(value)
  }
  if (timestamp === null || given.length === 0) throw new WebhookVerificationError('malformed')
  if (Math.abs(Date.now() / 1000 - timestamp) > (args.toleranceSeconds ?? 300)) throw new WebhookVerificationError('stale')
  const body = bytes(args.body)
  const expected = Buffer.from(sign(args.secret, timestamp, body))
  // While a secret is being replaced, both the old and the new one sign.
  const ok = given.some((g) => {
    const got = Buffer.from(g)
    return got.length === expected.length && timingSafeEqual(got, expected)
  })
  if (!ok) throw new WebhookVerificationError('mismatch')
  let event: unknown
  try {
    event = JSON.parse(Buffer.from(body).toString('utf8'))
  } catch {
    throw new WebhookVerificationError('malformed')
  }
  if (!isRecord(event) || typeof event.id !== 'string' || typeof event.type !== 'string') throw new WebhookVerificationError('malformed')
  return event as unknown as WebhookEvent
}

/** A signature header for your own tests. */
export function signWebhook(body: string | Uint8Array, secret: string, timestamp = Math.floor(Date.now() / 1000)): string {
  return `t=${timestamp},v1=${sign(secret, timestamp, bytes(body))}`
}
