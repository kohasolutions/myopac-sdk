import { KohaError } from './errors.js'
import type { Transport } from './transport.js'

export type Match = 'exact' | 'contains' | 'starts_with' | 'ends_with'
export interface ListOptions {
  /** How names, titles and e-mail addresses compare. Codes and numbers are always exact. Default `exact`. */
  match?: Match
  /** A field name, `-` in front for descending, commas between several. */
  orderBy?: string
  /** Records fetched in one call, up to 100. Default 100. */
  perPage?: number
  signal?: AbortSignal
}
export interface Page<T> {
  items: T[]
  page: number
  /** Records in all pages. `null` where the server does not say (the biblios of ordinary Koha). */
  total: number | null
}

/** A list that fetches its pages as you go: `for await (const patron of client.patrons.list())`. */
export class Pager<T> implements AsyncIterable<T> {
  constructor(
    private readonly transport: Transport,
    private readonly path: string,
    private readonly filters: object,
    private readonly options: ListOptions,
  ) {}

  /** One page, counted from 1. */
  async page(number = 1): Promise<Page<T>> {
    const { match = 'exact', orderBy, signal } = this.options
    // The match is always said: ordinary Koha would otherwise read "12" as "contains 12", and find the wrong patron.
    const query = { ...this.filters, _page: number, _per_page: this.perPage, _match: match, ...(orderBy ? { _order_by: orderBy } : {}) }
    const { body, headers } = await this.transport.get(this.path, query, signal)
    const given = headers.get('x-total-count')
    const total = given === null ? null : Number(given)
    if (!Array.isArray(body) || (total !== null && !Number.isInteger(total))) throw new KohaError('The server did not answer with a list.')
    return { items: body, page: number, total }
  }

  /** How many records match, without fetching them. */
  async count(): Promise<number> {
    const { total } = await new Pager<T>(this.transport, this.path, this.filters, { ...this.options, perPage: 1 }).page(1)
    if (total === null) throw new KohaError('This server does not say how many records match. Go through the list.')
    return total
  }

  async *pages(): AsyncGenerator<Page<T>, void, undefined> {
    for (let number = 1; ; number++) {
      const page = await this.page(number)
      if (page.items.length > 0) yield page
      if (page.items.length === 0) return
      if (page.total === null ? page.items.length !== this.perPage : number * this.perPage >= page.total) return
    }
  }

  async *[Symbol.asyncIterator](): AsyncGenerator<T, void, undefined> {
    for await (const page of this.pages()) yield* page.items
  }

  /** Every record in one array. Give a limit when the list may be long. */
  async toArray({ limit = Number.POSITIVE_INFINITY }: { limit?: number } = {}): Promise<T[]> {
    const all: T[] = []
    if (limit <= 0) return all
    for await (const item of this) if (all.push(item) >= limit) break
    return all
  }

  private get perPage(): number {
    return this.options.perPage ?? 100
  }
}
