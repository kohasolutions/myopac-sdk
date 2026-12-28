// Receives webhooks from the library's system. Run: KOHASOLUTIONS_WEBHOOK_SECRET=… node webhook-server.mjs
import { createServer } from 'node:http'
import { verifyWebhook, WebhookVerificationError } from 'kohasolutions'

const secret = process.env.KOHASOLUTIONS_WEBHOOK_SECRET
if (!secret) throw new Error('Set KOHASOLUTIONS_WEBHOOK_SECRET.')

createServer(async (req, res) => {
  const chunks = []
  for await (const chunk of req) chunks.push(chunk)
  try {
    const event = verifyWebhook({ body: Buffer.concat(chunks), signature: req.headers['x-myopac-signature'], secret })
    console.log(event.type, event.id, event.data)
    res.writeHead(204).end()
  } catch (err) {
    if (!(err instanceof WebhookVerificationError)) throw err
    res.writeHead(400).end()
  }
}).listen(3000)
