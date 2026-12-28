import { BadRequestError } from './errors.js'
import type { ListOptions, Pager } from './pager.js'
import {
  AuthorisedValueResource, BiblioResourceBase, CheckoutResource, CirculationRuleResource, HoldResource, ItemResource, ItemTypeResource,
  LibraryResource, PatronCategoryResource, PatronResourceBase, type Account, type BiblioItemsFilters, type Item, type PasswordValidation,
} from './resources.js'
import { Transport, type ClientOptions } from './transport.js'

export class PatronResource extends PatronResourceBase {
  /** What a patron owes, with the open charges and credits. Needs `accounts:read`. */
  account(patronId: number, { signal }: { signal?: AbortSignal } = {}): Promise<Account> {
    return this.read<Account>(`patrons/${encodeURIComponent(patronId)}/account`, signal)
  }

  /**
   * Sign a patron in to your program with their library password. `identifier` is a card number, a username or an e-mail
   * address. `null` means the pair is wrong. A right password on an account that may not sign in throws SignInRefusedError.
   * Needs `patrons:check_password`.
   */
  async checkPassword(identifier: string, password: string, { signal }: { signal?: AbortSignal } = {}): Promise<PasswordValidation | null> {
    if (!identifier.trim() || !password) return null
    try {
      const { body } = await this.transport.post('auth/password/validation', { identifier, password }, signal)
      return body as PasswordValidation
    } catch (err) {
      if (err instanceof BadRequestError && err.code === 'validation_failed') return null
      throw err
    }
  }
}

export class BiblioResource extends BiblioResourceBase {
  /** The copies of one bibliographic record. */
  items(biblioId: number, filters: BiblioItemsFilters = {}, options: ListOptions = {}): Pager<Item> {
    return this.pager<Item>(`biblios/${encodeURIComponent(biblioId)}/items`, filters, options)
  }
}

/** One library's records. Make one client and keep it: it holds the token and renews it. */
export class Client {
  readonly patrons: PatronResource
  readonly biblios: BiblioResource
  readonly items: ItemResource
  readonly checkouts: CheckoutResource
  readonly holds: HoldResource
  /** The branches. Koha calls a branch a library. */
  readonly libraries: LibraryResource
  readonly itemTypes: ItemTypeResource
  readonly patronCategories: PatronCategoryResource
  readonly authorisedValues: AuthorisedValueResource
  readonly circulationRules: CirculationRuleResource

  constructor(options: ClientOptions = {}) {
    const transport = new Transport(options)
    this.patrons = new PatronResource(transport)
    this.biblios = new BiblioResource(transport)
    this.items = new ItemResource(transport)
    this.checkouts = new CheckoutResource(transport)
    this.holds = new HoldResource(transport)
    this.libraries = new LibraryResource(transport)
    this.itemTypes = new ItemTypeResource(transport)
    this.patronCategories = new PatronCategoryResource(transport)
    this.authorisedValues = new AuthorisedValueResource(transport)
    this.circulationRules = new CirculationRuleResource(transport)
  }
}
