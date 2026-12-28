import { KohaError, MultipleResultsError } from './errors.js'
import { Pager, type ListOptions } from './pager.js'
import { isRecord, type Transport } from './transport.js'

export class Resource<T> {
  /** @internal */
  constructor(protected readonly transport: Transport) {}

  protected pager<R = T>(path: string, filters: object, options: ListOptions): Pager<R> {
    return new Pager<R>(this.transport, path, filters, options)
  }

  protected async single(path: string, filters: object, options: ListOptions): Promise<T | null> {
    if (Object.keys(filters).length === 0) throw new KohaError('find needs at least one filter.')
    const { items, total } = await this.pager(path, filters, { ...options, perPage: 2 }).page(1)
    if (items.length > 1) throw new MultipleResultsError(`${total ?? 'Several'} records match. Narrow the filters, or use list().`)
    return items[0] ?? null
  }

  protected async one<R>(path: string, id: string | number, { signal }: { signal?: AbortSignal } = {}): Promise<R> {
    if (id === '' || id === null || id === undefined || id === '.' || id === '..') throw new KohaError('The id is empty.')
    return this.read<R>(`${path}/${encodeURIComponent(id)}`, signal)
  }

  protected async read<R>(path: string, signal?: AbortSignal): Promise<R> {
    const { body } = await this.transport.get(path, undefined, signal)
    if (!isRecord(body)) throw new KohaError('The server did not answer with a record.')
    return body as R
  }
}
