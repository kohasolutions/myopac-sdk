import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { afterEach, test } from 'node:test'
import * as sdk from '@kohasolutions/myopac-sdk'
import { fakeServer, page, refusal } from './helpers.mjs'

const { Client } = sdk
const cases = JSON.parse(readFileSync(new URL('../../spec/cases.json', import.meta.url), 'utf8'))
const SECRET = 'mcs_very_secret'
let server
async function start(answer, options = {}) {
  server = await fakeServer(answer)
  return new Client({ baseUrl: server.baseUrl, clientId: 'mcl_1', clientSecret: SECRET, ...options })
}
afterEach(() => server?.close().then(() => (server = undefined)))

test('gets one token for calls that start together, and sends it', async () => {
  const lib = await start(() => ({ body: cases.patron }))
  const [a] = await Promise.all([lib.patrons.get(1), lib.patrons.get(2), lib.patrons.get(3)])
  assert.equal(a.surname, 'زینب')
  assert.equal(server.calls.length - server.api().length, 1)
  assert.match(server.api()[0].headers.authorization, /^Bearer mct_/)
  assert.match(server.api()[0].headers['user-agent'], /^myopac-sdk-node\//)
})

test('a refused token is renewed once; a wrong key is an AuthenticationError and does not loop', async () => {
  const lib = await start((_c, calls) => (calls.length < 3 ? refusal(401, 'unauthorized') : { body: cases.patron }))
  assert.equal((await lib.patrons.get(1)).patron_id, cases.patron.patron_id)
  await server.close()
  const bad = await start(Object.assign(() => ({}), { token: () => refusal(401, 'invalid_client') }))
  await assert.rejects(bad.patrons.get(1), (e) => e instanceof sdk.AuthenticationError && e.code === 'invalid_client')
  assert.equal(server.calls.length, 1)
})

test('walks the pages, and stops', async () => {
  const lib = await start((c) => page(Number(c.query._page) < 3 ? [{ n: 1 }, { n: 2 }] : [{ n: 5 }], 5))
  const seen = await lib.biblios.list({ title: 'a&b=ü+' }, { perPage: 2, match: 'contains', orderBy: '-title' }).toArray()
  assert.equal(seen.length, 5)
  assert.deepEqual(server.api().map((c) => c.query._page), ['1', '2', '3'])
  assert.deepEqual(server.api()[0].query, { title: 'a&b=ü+', _page: '1', _per_page: '2', _match: 'contains', _order_by: '-title' })
})

test('toArray stops at its limit without asking for more, and count fetches one record', async () => {
  const lib = await start((c) => page([{}, {}].slice(0, Number(c.query._per_page)), 900))
  assert.equal((await lib.items.list({}, { perPage: 2 }).toArray({ limit: 3 })).length, 3)
  assert.equal(server.api().length, 2)
  assert.equal(await lib.items.list().count(), 900)
  assert.equal(server.api().at(-1).query._per_page, '1')
})

test('find: one, none, and never a guess between two', async () => {
  const lib = await start((c) => page(c.query.surname === 'two' ? [{}, {}] : c.query.surname === 'one' ? [cases.patron] : []))
  assert.equal((await lib.patrons.find({ surname: 'one' })).cardnumber, cases.patron.cardnumber)
  assert.equal(await lib.patrons.find({ surname: 'none' }), null)
  await assert.rejects(lib.patrons.find({ surname: 'two' }), sdk.MultipleResultsError)
})

test('a filter with no value is refused, never dropped: it would mean "any patron"', async () => {
  const lib = await start(() => page([cases.patron]))
  await assert.rejects(lib.patrons.find({ cardnumber: undefined }), /has no value/)
  await assert.rejects(lib.patrons.find({}), /at least one filter/)
  assert.equal(server.api().length, 0)
})

test('sends dates with their zone, and booleans', async () => {
  const lib = await start(() => page([]))
  await lib.biblios.list({ updated_since: new Date('2026-12-27T00:00:00+05:00') }).toArray()
  await lib.checkouts.list({ checked_in: false }).toArray()
  assert.equal(server.api()[0].query.updated_since, '2026-12-26T19:00:00.000Z')
  assert.equal(server.api()[1].query.checked_in, 'false')
})

test('reads are tried again after 503, 429 and a lost connection', async () => {
  const lib = await start((_c, calls) => {
    const n = calls.length - 1
    return n === 1 ? refusal(503, 'internal', { 'retry-after': '0' }) : n === 2 ? refusal(429, 'too_many_requests', { 'retry-after': '0' }) : n === 3 ? 'drop' : { body: cases.patron }
  }, { maxRetries: 3 })
  assert.ok(await lib.patrons.get(1))
  assert.equal(server.api().length, 4)
})

test('gives up when the server asks for a longer wait than allowed', async () => {
  const lib = await start(() => refusal(429, 'too_many_requests', { 'retry-after': '900' }))
  await assert.rejects(lib.patrons.get(1), (e) => e instanceof sdk.RateLimitError && e.retryAfterSeconds === 900)
  assert.equal(server.api().length, 1)
})

for (const [status, code, kind] of cases.errors) {
  test(`${status} ${code} is ${kind}`, async () => {
    const lib = await start(() => refusal(status, code), { maxRetries: 0 })
    await assert.rejects(lib.patrons.get(1), (e) => e.name === kind && e instanceof sdk.ApiError && e.status === status && e.code === code && e.requestId === 'req_test')
  })
}

test('password check: right, wrong, refused; and sent once only', async () => {
  let next
  const lib = await start(() => next)
  next = { status: 201, body: cases.password }
  assert.equal((await lib.patrons.checkPassword('LIB-1', 'pw')).patron_id, cases.password.patron_id)
  assert.deepEqual(JSON.parse(server.api()[0].body), { identifier: 'LIB-1', password: 'pw' })
  next = refusal(400, 'validation_failed')
  assert.equal(await lib.patrons.checkPassword('LIB-1', 'no'), null)
  next = refusal(400, 'account_locked')
  await assert.rejects(lib.patrons.checkPassword('LIB-1', 'pw'), sdk.SignInRefusedError)
  const before = server.api().length
  next = refusal(503, 'internal', { 'retry-after': '0' })
  await assert.rejects(lib.patrons.checkPassword('LIB-1', 'pw'), sdk.ServerError)
  assert.equal(server.api().length, before + 1)
  assert.equal(await lib.patrons.checkPassword('LIB-1', ''), null)
  assert.equal(server.api().length, before + 1)
})

test('time runs out; the caller can stop a call', async () => {
  const lib = await start(() => 'hang', { timeoutMs: 80, maxRetries: 0 })
  await assert.rejects(lib.patrons.get(1), sdk.TimeoutError)
  const stop = new AbortController()
  const call = lib.patrons.get(1, { signal: stop.signal })
  stop.abort(new Error('mine'))
  await assert.rejects(call, /mine/)
})

test('does not follow a redirect, and says when the address is not the API', async () => {
  const lib = await start(() => ({ status: 302, headers: { location: 'https://elsewhere.example' }, body: '' }))
  await assert.rejects(lib.patrons.get(1), (e) => e.code === 'unexpected_answer')
  await server.close()
  const html = await start(() => ({ body: '<html>' }))
  await assert.rejects(html.patrons.get(1), (e) => e.code === 'unexpected_answer')
})

test('an id cannot leave its path', async () => {
  const lib = await start(() => ({ body: {} }))
  await lib.libraries.get('../patrons?x=1')
  assert.equal(server.api()[0].path, '/api/v1/libraries/..%2Fpatrons%3Fx%3D1')
  await assert.rejects(lib.libraries.get('..'), /empty/)
  await assert.rejects(lib.libraries.get(''), /empty/)
})

test('the secret is in no error, no event and no printed client', async () => {
  const events = []
  const lib = await start(() => refusal(500, 'internal'), { maxRetries: 0, onRequest: (e) => events.push(e) })
  const err = await lib.patrons.list({ cardnumber: 'CARD-9' }).toArray().catch((e) => e)
  const { inspect } = await import('node:util')
  const seen = inspect([err, events, lib], { depth: 9, showHidden: true }) + JSON.stringify([err, events, lib])
  assert.ok(events.length >= 2)
  for (const word of [SECRET, 'mct_', 'CARD-9']) assert.ok(!seen.includes(word), word)
})

test('set-up mistakes are said at once', () => {
  const key = { clientId: 'a', clientSecret: 'b' }
  assert.throws(() => new Client({ ...key, baseUrl: 'http://library.example.org' }), /https/)
  assert.throws(() => new Client({ ...key, baseUrl: 'library' }), /not an address/)
  assert.throws(() => new Client({ ...key, baseUrl: 'https://u:p@library.example.org' }), /password/)
  assert.throws(() => new Client({ baseUrl: 'https://library.example.org' }), sdk.ConfigurationError)
  assert.ok(new Client({ ...key, baseUrl: 'https://library.example.org/api/v1/' }))
  globalThis.window = {}; globalThis.document = {}
  try { assert.throws(() => new Client({ ...key, baseUrl: 'https://library.example.org' }), /server/) } finally { delete globalThis.window; delete globalThis.document }
})

test('webhooks: the shared cases, and a second secret during a change', () => {
  for (const c of cases.webhooks) {
    const read = () => sdk.verifyWebhook({ body: c.body, signature: c.signature, secret: c.secret, toleranceSeconds: c.tolerance })
    if (c.refused) assert.throws(read, (e) => e instanceof sdk.WebhookVerificationError && e.reason === c.refused, c.name)
    else assert.equal(read().type, 'loan.checked_out', c.name)
  }
  const body = cases.webhooks[0].body
  const now = sdk.signWebhook(body, 'new')
  const both = `${sdk.signWebhook(body, 'old')},${now.split(',')[1]}`
  for (const secret of ['old', 'new']) assert.ok(sdk.verifyWebhook({ body, signature: both, secret }))
})

test('require() works too', () => {
  assert.equal(typeof createRequire(import.meta.url)('@kohasolutions/myopac-sdk').Client, 'function')
})

test('ordinary Koha: the match is always said, so "12" never finds the patron with card 3123', async () => {
  const lib = await start(() => page([]))
  await lib.patrons.find({ cardnumber: '12' })
  await lib.patrons.list({ cardnumber: '12' }).page()
  assert.deepEqual(server.api().map((c) => c.query._match), ['exact', 'exact'])
})

test('ordinary Koha: a list without a total is walked to its end, and count says so', async () => {
  const all = [1, 2, 3, 4, 5]
  const lib = await start((c) => ({ body: all.slice((c.query._page - 1) * c.query._per_page, c.query._page * c.query._per_page) }))
  assert.equal((await lib.biblios.list({}, { perPage: 2 }).toArray()).length, 5)
  assert.equal(server.api().length, 3)
  assert.equal((await lib.biblios.list().page()).total, null)
  await assert.rejects(lib.biblios.list().count(), /does not say how many/)
  await assert.rejects(lib.biblios.find({ title: 'x' }), sdk.MultipleResultsError)
})

test('ordinary Koha: its own words for a refusal are read', async () => {
  const answers = [{ error: 'Validation failed' }, { error: 'Password expired' }, [{ message: 'Malformed query string', path: '/query/updated_since' }]]
  const lib = await start(() => ({ status: 400, body: answers.shift() }))
  assert.equal(await lib.patrons.checkPassword('a', 'b'), null)
  await assert.rejects(lib.patrons.checkPassword('a', 'b'), (e) => e instanceof sdk.SignInRefusedError && e.code === 'password_expired')
  await assert.rejects(lib.patrons.list().page(), (e) => e.code === 'invalid_parameter' && /updated_since/.test(e.message))
})
