import type { Api, ReadResult, Settings, Status, Token } from './api'
import { PlaygroundCaller } from './caller'
import { ApiError, HttpClient } from './http'
import type { RequestOptions } from './http'

const LEAVE_MS = 3000

/** The admin API, and the public API for the playground. The password lives only here, in memory. */
export function rangerApi(onSessionEnd: () => void): Api {
  let password = ''
  let session = new AbortController()
  const admin = (): Record<string, string> => password ? { 'X-Admin-Password': password } : {}
  // Relative to the page, so it works below a proxy path.
  const http = new HttpClient({
    base: 'admin/api/',
    headers: admin,
    onSessionEnd() {
      if (!password) return
      end()
      onSessionEnd()
    },
  })
  // A refused access token says nothing about the admin session.
  const open = new HttpClient({ base: 'api/', headers: () => ({}), onSessionEnd() {} })

  function end() {
    void caller.drop()
    password = ''
    session.abort()
    session = new AbortController()
  }
  /** Signing out also stops what still runs. */
  const during = (options: RequestOptions): RequestOptions =>
    ({ ...options, signal: options.signal ? AbortSignal.any([options.signal, session.signal]) : session.signal })
  const send = <T = void>(path: string, options: RequestOptions = {}) => http.request<T>(path, during(options))
  const listTokens = async () => (await send<{ tokens: Token[] }>('tokens')).tokens
  const createToken: Api['createToken'] = (fields) => send('tokens', { method: 'POST', body: fields })
  const tokenPath = (id: string) => `tokens/${encodeURIComponent(id)}`

  const caller = new PlaygroundCaller({
    list: listTokens,
    create: createToken,
    revoke: (id) => fetch(`admin/api/${tokenPath(id)}`, { method: 'DELETE', headers: admin(), keepalive: true, signal: AbortSignal.timeout(LEAVE_MS) }),
  })
  window.addEventListener('pagehide', () => void caller.drop())

  async function signIn(candidate: string) {
    // A header cannot carry anything else, and no saved password has it.
    if (!/^[\x20-\x7e]+$/.test(candidate)) throw new ApiError('Wrong password.', 401)
    password = candidate
    try {
      await send('settings', { signIn: true })
    } catch (error) {
      password = ''
      throw error
    }
  }

  return {
    signedIn: async () => password !== '',
    needsSetup: async () => (await send<{ needs_setup: boolean }>('state')).needs_setup,
    async setUp(code, candidate) {
      await send('setup', { method: 'POST', body: { code, password: candidate }, signIn: true })
      await signIn(candidate)
    },
    signIn,
    async signOut() {
      await caller.drop() // needs the password
      end()
    },
    async changePassword(candidate) {
      await send('password', { method: 'POST', body: { password: candidate } })
      password = candidate
    },
    getStatus: () => send<Status>('status'),
    getSettings: () => send<Settings>('settings'),
    saveSettings: (change) => send<Settings>('settings', { method: 'PUT', body: change }),
    listTokens,
    createToken,
    revokeToken: (id) => send(tokenPath(id), { method: 'DELETE' }),
    read(fields, signal, typed) {
      const call = (token: string) => open.request<ReadResult>('read', during({ method: 'POST', body: fields, slow: true, signal, headers: { Authorization: `Bearer ${token}` } }))
      return typed ? call(typed) : caller.run(call)
    },
  }
}
