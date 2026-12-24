import type { EngineName, Settings, Status } from '../api/api'

/** In the order Ranger tries them. */
export const ENGINES: { name: EngineName; label: string; about: string }[] = [
  { name: 'firecrawl', label: 'Firecrawl', about: 'Tried first. Runs the JavaScript of a page.' },
  { name: 'scrapy', label: 'Scrapy', about: 'Tried second. Fast, without JavaScript.' },
  { name: 'scrapling', label: 'Scrapling stealth', about: 'Tried last. A headless browser for pages that block the others.' },
]
export const labelOf = (engine: string) => ENGINES.find(({ name }) => name === engine)?.label ?? engine

const isOn: Record<EngineName, (settings: Settings) => boolean> = {
  firecrawl: ({ firecrawl_mode }) => firecrawl_mode !== 'off',
  scrapy: ({ scrapy_enabled }) => scrapy_enabled,
  scrapling: ({ stealth_enabled }) => stealth_enabled,
}

export interface State { tone: '' | 'positive' | 'error'; text: string }
const stateOf = (works: boolean, on: boolean): State =>
  works ? { tone: 'positive', text: 'Online' } : on ? { tone: 'error', text: 'Offline' } : { tone: '', text: 'Off' }

/** The status alone cannot tell a broken engine from one that is turned off. */
export const engineState = (name: EngineName, status: Status, settings: Settings) => stateOf(status.engines[name], isOn[name](settings))
export const searchState = (status: Status, settings: Settings) => stateOf(status.search, settings.search_mode !== 'off')

/** The server's rule for an address; the search address is a bare base address. */
export function addressError(text: string, bare = false): string {
  if (!text) return 'Enter an address.'
  let url: URL
  try {
    url = new URL(text)
  } catch {
    return 'Enter an address that starts with http:// or https://.'
  }
  if (!/^https?:$/.test(url.protocol)) return 'Enter an address that starts with http:// or https://.'
  return bare && (url.username || url.password || /[?#]/.test(text)) ? 'Leave out the user name, password, ? and #.' : ''
}
