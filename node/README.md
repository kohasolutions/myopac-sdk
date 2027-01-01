# MyOPAC SDK for Node.js

The official Node.js SDK for the [Koha Cloud](https://myopac.com) REST API. Node.js 20.3 or later, with
TypeScript types, `import` and `require`, and no dependencies.

```bash
npm install @kohasolutions/myopac-sdk
```

## Start

A library administrator makes a key under **Administration → API clients**. Put it in the environment:

```bash
export MYOPAC_BASE_URL=https://library.example.org
export MYOPAC_CLIENT_ID=...
export MYOPAC_CLIENT_SECRET=...
```

```js
import { Client } from '@kohasolutions/myopac-sdk'

const library = new Client()

const patron = await library.patrons.find({ cardnumber: 'LIB-0042' })
if (patron) {
  console.log(patron.firstname, patron.surname, patron.expiry_date)
  console.log('Owes', (await library.patrons.account(patron.patron_id)).balance)
}
```

Make one client and keep it: it gets the access token and renews it. Use it on a server only. In a browser every
visitor could read the secret, so the client refuses to start there.

## Lists

`list` fetches page after page while you loop.

```js
for await (const loan of library.checkouts.list({ patron_id: 42, checked_in: false }, { orderBy: 'due_date' })) {
  console.log(loan.item_id, loan.due_date)
}

const books = library.biblios.list({ title: 'history' }, { match: 'contains', perPage: 20 })
await books.count()
await books.page(1)
await books.toArray({ limit: 50 })
```

`find` returns the one record that matches, or `null`. If more than one matches it throws `MultipleResultsError`;
it never picks one for you.

To keep a copy up to date, ask only for what changed: `library.patrons.list({ updated_since: lastRun })`. It works
for patrons, bibliographic records and items. Deleted records are not in the list.

Dates arrive as text: `2026-12-27` for a day, `2026-12-27T10:00:00.000Z` for a moment.

## Signing patrons in

```js
import { SignInRefusedError } from '@kohasolutions/myopac-sdk'

try {
  const person = await library.patrons.checkPassword('LIB-0042', password)
  console.log(person ? 'Welcome' : 'Wrong card number or password')
} catch (err) {
  if (!(err instanceof SignInRefusedError)) throw err
  console.log('Not now:', err.code) // account_locked, password_expired or sign_in_refused
}
```

If `person.second_factor_enabled` is true, the patron protects their account with a second step that this check
does not ask for. Decide whether a password alone is enough for your program.

## Webhooks

```js
import { verifyWebhook } from '@kohasolutions/myopac-sdk'

const event = verifyWebhook({ body: rawBody, signature: req.headers['x-myopac-signature'], secret })
```

It throws `WebhookVerificationError` for a message you must not trust; answer that with 400. Give it the body as it
arrived, before any JSON parser. Keep the `event.id` values you handled: a delivery can come twice.
`signWebhook` makes a signature for your
own tests.

## Errors

Every error is a `KohaError`. An answer from the server is an `ApiError` with `status`, `code` and `requestId`;
quote the `requestId` when you ask for help.

| Error | When |
|---|---|
| `BadRequestError` | A filter or value the server does not take |
| `AuthenticationError` | The key is wrong, expired or revoked |
| `PermissionDeniedError` | The key was not given this permission |
| `NotFoundError` | No such record in this library |
| `RateLimitError` | Too many calls, after the retries; see `retryAfterSeconds` |
| `ServerError` | The server failed, after the retries |
| `TimeoutError`, `ConnectionError` | No answer |

Reads are tried again twice after a lost connection, a 429 or a 5xx, and the server's `Retry-After` is kept to.

## Settings

```js
new Client({
  baseUrl, clientId, clientSecret,
  timeoutMs: 30_000,
  maxRetries: 2,
  maxRetryWaitMs: 60_000,
  onRequest: (event) => log.info(event), // never given a secret, a filter or a record
})
```

Every call takes an `AbortSignal` as `signal`.

MIT licence. [Koha](https://koha-community.org) is a free library system made by its community; this package is for
Koha Cloud and is not a project of the Koha community.
