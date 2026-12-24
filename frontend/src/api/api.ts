import { inject } from 'vue'
import type { InjectionKey } from 'vue'

export type EngineName = 'firecrawl' | 'scrapy' | 'scrapling'
export interface Status {
  /** An engine that is turned off counts as not working. */
  engines: Record<EngineName, boolean>
  search: boolean
  jobs: { running: number; queued: number }
}

/** Where Firecrawl or the web search runs. */
export type Mode = 'builtin' | 'remote' | 'off'
interface Shared {
  firecrawl_mode: Mode
  firecrawl_url: string
  scrapy_enabled: boolean
  stealth_enabled: boolean
  stealth_concurrency: number
  allow_private: boolean
  search_mode: Mode
  search_url: string
}
export interface Settings extends Shared { firecrawl_token_set: boolean }
/** What is left out stays as it is. An empty token removes the saved one. */
export type SettingsChange = Partial<Shared> & { firecrawl_token?: string }

export interface Token {
  id: string
  name: string
  /** Unix seconds, as `expires`. */
  created: number
  expires: number | null
}
export interface TokenFields { name: string; expires_days?: number }

export interface ReadFields { url: string; timeout: number }
export interface ReadResult {
  url: string
  title: string
  status: number | null
  markdown: string
  engine: string
  /** The engines that failed before this one. */
  tried: { engine: string; reason: string }[]
}

export interface Api {
  signedIn(): Promise<boolean>
  /** No password is set yet: the app opens its first-run page. */
  needsSetup(): Promise<boolean>
  setUp(code: string, password: string): Promise<void>
  signIn(password: string): Promise<void>
  signOut(): Promise<void>
  changePassword(password: string): Promise<void>
  getStatus(): Promise<Status>
  getSettings(): Promise<Settings>
  saveSettings(change: SettingsChange): Promise<Settings>
  listTokens(): Promise<Token[]>
  /** `token` comes only now; the server keeps no readable copy. */
  createToken(fields: TokenFields): Promise<{ id: string; token: string }>
  revokeToken(id: string): Promise<void>
  /** The public API, called as any program would. Without `token` it uses one made for this page. */
  read(fields: ReadFields, signal: AbortSignal, token?: string): Promise<ReadResult>
}

export const apiKey: InjectionKey<Api> = Symbol('api')
export const useApi = () => inject(apiKey)!
