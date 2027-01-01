# MyOPAC SDKs

Official Python and Node.js SDKs for the REST API of [Koha Cloud](https://myopac.com), the hosted library
management product of [Koha Solutions](https://kohasolutions.com).

Read a library's patrons, loans, holds, charges and catalogue from your own program: a student portal, a mobile
app, an attendance system, a report.

| Language | Install | Guide |
|---|---|---|
| Python 3.10 or later | `pip install myopac-sdk` | [python/README.md](python/README.md) |
| Node.js 20.3 or later | `npm install @kohasolutions/myopac-sdk` | [node/README.md](node/README.md) |
| Any other | Use the OpenAPI file | [spec/openapi.json](spec/openapi.json) |

## Getting a key

A library administrator makes one in the staff interface: **Administration → API clients**. The secret is shown
once. Tick only the permissions your program needs:

| Permission | What it opens |
|---|---|
| `patrons:basic` | Name, card number, category, expiry and whether the account is active |
| `patrons:read` | The full patron record, with contact details |
| `patrons:check_password` | Sign a patron in to your program with their library password |
| `accounts:read` | What a patron owes |
| `catalog:read` | Bibliographic records and copies |
| `circulation:read` | Loans and holds |
| `admin:read` | Branches, item types, patron categories, authorised values, circulation rules |

A key belongs to one library and never sees another. The API reads; it does not change records.

## With a Koha you host yourself

Koha Cloud's API follows Koha's own, so much of this package also reads an ordinary Koha. Both SDKs were run against
**Koha 26.11.00**; other releases were not tried. In Koha, turn on the system preference `RESTOAuth2ClientCredentials`
and make an API key on a staff patron (More → Manage API keys): the key may do what that patron may do. The address
is the staff interface's.

| Call | Ordinary Koha 26.11 |
|---|---|
| `patrons`, `libraries`, `checkouts`, `items`: list and get | Yes |
| `biblios`: list, get, copies | Yes; the list gives no total, so `count` says so with an error |
| `holds`, `item_types`, `patron_categories`: list | Yes; Koha has no address for one of them |
| `patrons.account`, password check | Yes |
| `updated_since` | No |
| `authorised_values`, `circulation_rules` | No: Koha's have another shape |

- Koha takes other filters than Koha Cloud on some lists: `items`, for one, only by barcode (`external_id`). A filter
  it does not know is refused with an error, never ignored.
- A field that ordinary Koha does not have, such as `active`, is empty. Do not read an empty `active` as "not active".

## What is in this repository

- `spec/openapi.json`: the description of the API, taken from the server's own code.
- `spec/cases.json`: answers and errors that both test suites read, so the two SDKs behave alike.
- `python/`, `node/`: the SDKs. The record types and the methods per resource are generated from the description.

[Changes](CHANGELOG.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · MIT licence
