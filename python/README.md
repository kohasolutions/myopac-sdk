# Koha Cloud SDK for Python

The official Python SDK for the [Koha Cloud](https://myopac.com) REST API. Python 3.10 or later, fully typed, with
a plain client and an async one.

```bash
pip install kohasolutions
```

## Start

A library administrator makes a key under **Administration → API clients**. Put it in the environment:

```bash
export KOHASOLUTIONS_BASE_URL=https://library.example.org
export KOHASOLUTIONS_CLIENT_ID=...
export KOHASOLUTIONS_CLIENT_SECRET=...
```

```python
from kohasolutions import Client

library = Client()

patron = library.patrons.find(cardnumber="LIB-0042")
if patron:
    print(patron.firstname, patron.surname, patron.expiry_date)
    print("Owes", library.patrons.account(patron.patron_id).balance)
```

Make one client and keep it. It gets the access token, renews it, and may be shared between threads.

## Lists

`list` fetches page after page while you loop.

```python
for loan in library.checkouts.list(patron_id=42, checked_in=False, order_by="due_date"):
    print(loan.item_id, loan.due_date)

library.biblios.list(title="history", match="contains").count()
library.biblios.list(title="history", match="contains", per_page=20).page(1).items
```

`find` returns the one record that matches, or `None`. If more than one matches it raises
`MultipleResultsError`; it never picks one for you.

To keep a copy up to date, ask only for what changed: `library.patrons.list(updated_since=last_run)`. It works for
patrons, bibliographic records and items. Deleted records are not in the list.

## Signing patrons in

```python
from kohasolutions import SignInRefusedError

try:
    person = library.patrons.check_password("LIB-0042", password)
except SignInRefusedError as err:
    print("Not now:", err.code)  # account_locked, password_expired or sign_in_refused
else:
    print("Welcome" if person else "Wrong card number or password")
```

If `person.second_factor_enabled` is true, the patron protects their account with a second step that this check
does not ask for. Decide whether a password alone is enough for your program.

## Async

```python
from kohasolutions import AsyncClient

async with AsyncClient() as library:
    async for hold in library.holds.list(status="waiting"):
        print(hold.hold_id)
```

## Webhooks

```python
from kohasolutions import WebhookVerificationError, verify_webhook

try:
    event = verify_webhook(request_body_bytes, headers.get("X-MyOPAC-Signature"), secret)
except WebhookVerificationError:
    ...  # answer 400
```

Give it the body as it arrived, before any JSON parser. Keep the `event.id` values you handled: a delivery can come
twice. `sign_webhook` makes a signature for your own tests.

## Errors

Every error is a `KohaError`. An answer from the server is an `ApiError` with `status`, `code` and `request_id`;
quote the `request_id` when you ask for help.

| Error | When |
|---|---|
| `BadRequestError` | A filter or value the server does not take |
| `AuthenticationError` | The key is wrong, expired or revoked |
| `PermissionDeniedError` | The key was not given this permission |
| `NotFoundError` | No such record in this library |
| `RateLimitError` | Too many calls, after the retries; see `retry_after` |
| `ServerError` | The server failed, after the retries |
| `RequestTimeoutError`, `ConnectionFailedError` | No answer |

Reads are tried again twice after a lost connection, a 429 or a 5xx, and the server's `Retry-After` is kept to.

## Settings

```python
Client(base_url, client_id, client_secret,
       timeout=30, max_retries=2, max_retry_wait=60,
       http_client=httpx.Client(proxy="http://proxy:8080"),
       on_request=lambda event: log.info("%s %s %s", event.method, event.path, event.status))
```

`on_request` is never given a secret, a filter or a record. A field newer than this package is in `record.raw`.

MIT licence. [Koha](https://koha-community.org) is a free library system made by its community; this package is for
Koha Cloud and is not a project of the Koha community.
