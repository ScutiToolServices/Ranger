import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { createMemoryHistory } from 'vue-router'
import page from '../../index.html?raw'
import { NAV } from '../app.config'
import { createAppRouter, sessionEnded } from '../router'
import { PLAYGROUND_TOKEN } from './caller'
import { rangerApi } from './ranger'

let password: string
let tokens: { id: string; name: string; token: string }[]
let made = 0
const requests: { path: string; options: RequestInit }[] = []
const FIELDS = { url: 'https://example.com', timeout: 120 }
const signal = new AbortController().signal

// jsdom has no AbortSignal.any; here one signal is enough.
AbortSignal.any ??= ([first]) => first ?? new AbortController().signal

beforeEach(() => {
  password = 'correct horse battery'
  tokens = []
  requests.length = 0
  vi.stubGlobal('fetch', async (path: string, options: RequestInit) => {
    requests.push({ path, options })
    const headers = options.headers as Record<string, string>
    const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
    if (path === 'admin/api/state') return answer({ needs_setup: false })
    if (path === 'api/read') {
      return tokens.some(({ token }) => headers.Authorization === `Bearer ${token}`) ? answer({ markdown: 'hello' }) : answer({ error: 'Send a valid API token.' }, 401)
    }
    if (headers['X-Admin-Password'] !== password) return answer({ error: 'Wrong password or setup code.' }, 401)
    if (path === 'admin/api/password') password = JSON.parse(String(options.body)).password
    if (path === 'admin/api/tokens' && options.method === 'POST') {
      const token = { id: `t${++made}`, name: JSON.parse(String(options.body)).name, token: `secret-${made}` }
      tokens.push(token)
      return answer(token)
    }
    if (options.method === 'DELETE') tokens = tokens.filter(({ id }) => path !== `admin/api/tokens/${id}`)
    return answer({ tokens })
  })
})
afterEach(() => vi.unstubAllGlobals())

test('a wrong password keeps the user signed out; a changed one keeps the session', async () => {
  const ended = vi.fn()
  const api = rangerApi(ended)
  await expect(api.signIn('wrong')).rejects.toThrow('Wrong password or setup code.')
  await expect(api.signIn('pässword')).rejects.toThrow('Wrong password.')
  expect(await api.signedIn()).toBe(false)
  await api.signIn(password)
  await api.changePassword('another long password')
  expect(await api.listTokens()).toEqual([])
  expect(ended).not.toHaveBeenCalled()
})

test('a password that stopped working leads to login and back to the same page', async () => {
  const api = rangerApi(() => sessionEnded(router))
  const router = createAppRouter(api, createMemoryHistory())
  await api.signIn(password)
  await router.push('/tokens')
  password = 'changed somewhere else'
  await expect(api.listTokens()).rejects.toThrow('Wrong password')
  await vi.waitFor(() => expect(router.currentRoute.value.fullPath).toBe('/login?next=/tokens'))
})

test('the playground makes one token, replaces a revoked one and removes it at sign-out', async () => {
  tokens = [{ id: 'left', name: PLAYGROUND_TOKEN, token: 'left' }, { id: 'bot', name: 'bot', token: 'keep' }]
  const ended = vi.fn()
  const api = rangerApi(ended)
  await api.signIn(password)
  await Promise.all([api.read(FIELDS, signal), api.read(FIELDS, signal)])
  expect(tokens.map(({ name }) => name)).toEqual(['bot', PLAYGROUND_TOKEN])
  const first = tokens[1].id
  await api.revokeToken(first)
  expect((await api.read(FIELDS, signal)).markdown).toBe('hello')
  expect(tokens[1].id).not.toBe(first)
  expect(requests[requests.length - 1].options.headers).not.toHaveProperty('X-Admin-Password')
  await api.signOut()
  expect(tokens.map(({ id }) => id)).toEqual(['bot'])
  expect(ended).not.toHaveBeenCalled()
})

test('a typed token is used as it is, and a refused one does not end the session', async () => {
  tokens = [{ id: 'bot', name: 'bot', token: 'keep' }]
  const ended = vi.fn()
  const api = rangerApi(ended)
  await api.signIn(password)
  expect((await api.read(FIELDS, signal, 'keep')).markdown).toBe('hello')
  await expect(api.read(FIELDS, signal, 'nope')).rejects.toThrow('Send a valid API token.')
  expect(tokens).toHaveLength(1)
  expect(ended).not.toHaveBeenCalled()
})

test('every navigation item has a page, every icon a drawing', () => {
  const router = createAppRouter(rangerApi(() => {}), createMemoryHistory())
  for (const { to } of NAV) expect(router.resolve(to).name, to).not.toBe('not-found')
  const sources = Object.values(import.meta.glob<string>('../**/*.vue', { query: '?raw', import: 'default', eager: true })).join('\n')
  const icons = [...NAV.map(({ icon }) => icon), ...[...sources.matchAll(/<Icon [^>]*(?<!:)\bname="([a-z-]+)"/g)].map(([, name]) => name)]
  for (const icon of icons) expect(page.includes(`id="i-${icon}"`), icon).toBe(true)
})
