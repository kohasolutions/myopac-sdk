import http from 'node:http'

/** A small server that answers from a script, and remembers what it was asked. */
export async function fakeServer(answer) {
  const calls = []
  const server = http.createServer((req, res) => {
    let body = ''
    req.on('data', (d) => (body += d))
    req.on('end', async () => {
      const url = new URL(req.url, 'http://x')
      const call = { method: req.method, path: url.pathname, query: Object.fromEntries(url.searchParams), headers: req.headers, body }
      calls.push(call)
      const out = url.pathname === '/api/v1/oauth/token' && !answer.token
        ? { body: { access_token: `mct_${calls.length}`, token_type: 'Bearer', expires_in: 3600, scope: '' } }
        : await (url.pathname === '/api/v1/oauth/token' ? answer.token(call, calls) : answer(call, calls))
      if (out === 'hang') return
      if (out === 'drop') return req.socket.destroy()
      res.writeHead(out.status ?? 200, { 'content-type': 'application/json', 'x-request-id': 'req_test', ...out.headers })
      res.end(typeof out.body === 'string' ? out.body : JSON.stringify(out.body))
    })
  })
  await new Promise((r) => server.listen(0, '127.0.0.1', r))
  return {
    baseUrl: `http://127.0.0.1:${server.address().port}`,
    calls,
    api: () => calls.filter((c) => c.path !== '/api/v1/oauth/token'),
    close: () => { server.closeAllConnections(); return new Promise((r) => server.close(r)) },
  }
}
export const page = (items, total = items.length) => ({ body: items, headers: { 'x-total-count': String(total) } })
export const refusal = (status, error_code, headers) => ({ status, headers, body: { error: 'No', error_code } })
