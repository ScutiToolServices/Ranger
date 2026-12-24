import type { Token, TokenFields } from './api'
import { ApiError } from './http'

export const PLAYGROUND_TOKEN = 'playground (temporary)'

interface Tokens {
  list(): Promise<Token[]>
  create(fields: TokenFields): Promise<{ id: string; token: string }>
  /** Has to work while the page closes. */
  revoke(id: string): Promise<unknown>
}

/** The caller token of the playground. It is made on the first use, stays in memory and goes away with the session. */
export class PlaygroundCaller {
  private made?: Promise<{ id: string; token: string }>

  constructor(private readonly tokens: Tokens) {}

  /** Runs `call` with a token, and once more with a new one when somebody revoked it. */
  async run<T>(call: (token: string) => Promise<T>): Promise<T> {
    const { made, token } = await this.token()
    try {
      return await call(token)
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error
      if (this.made === made) this.made = undefined
      return call((await this.token()).token)
    }
  }

  async drop() {
    const { made } = this
    this.made = undefined
    await made?.then(({ id }) => this.tokens.revoke(id)).catch(() => {})
  }

  private async token() {
    const made = this.made ??= this.make()
    try {
      return { made, token: (await made).token }
    } catch (error) {
      if (this.made === made) this.made = undefined
      throw error
    }
  }

  private async make() {
    // Left by a tab that closed without a goodbye.
    for (const { id, name } of await this.tokens.list()) if (name === PLAYGROUND_TOKEN) await this.tokens.revoke(id)
    return this.tokens.create({ name: PLAYGROUND_TOKEN, expires_days: 1 })
  }
}
