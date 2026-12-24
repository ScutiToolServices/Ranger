import { flushPromises, mount } from '@vue/test-utils'
import { expect, test, vi } from 'vitest'
import { apiKey } from '../api/api'
import type { Settings, Status } from '../api/api'
import { curlOf, serviceRoot } from '../playground/curl'
import { addressError, engineState } from './engines'
import EnginesForm from './EnginesForm.vue'

const settings: Settings = {
  firecrawl_mode: 'remote', firecrawl_url: 'http://fc.lan', firecrawl_token_set: true, scrapy_enabled: true, stealth_enabled: false,
  stealth_concurrency: 2, allow_private: false, search_mode: 'builtin', search_url: '',
}

async function submit(act: (form: ReturnType<typeof mount>) => Promise<unknown>) {
  const saveSettings = vi.fn(async () => settings)
  const api = { saveSettings, getStatus: async () => ({}) }
  const form = mount(EnginesForm, { props: { settings }, global: { provide: { [apiKey as symbol]: api } } })
  await act(form)
  await form.trigger('submit')
  await flushPromises()
  return { sent: (saveSettings.mock.lastCall as unknown[] | undefined)?.[0] as Record<string, unknown> | undefined, form }
}

test('the saved token stays, is replaced or is removed', async () => {
  const { sent } = await submit((form) => form.findAll('[role=switch]')[1].setValue(false))
  expect(sent).toMatchObject({ scrapy_enabled: false, firecrawl_url: 'http://fc.lan', stealth_concurrency: 2 })
  expect(sent).not.toHaveProperty('firecrawl_token')
  expect((await submit((form) => form.get('.password-field input').setValue('new'))).sent).toMatchObject({ firecrawl_token: 'new' })
  expect((await submit((form) => form.findAll('[role=switch]')[0].setValue(true))).sent).toMatchObject({ firecrawl_token: '' })
})

test('nothing is sent without a change or with a bad address', async () => {
  expect((await submit(async () => {})).sent).toBeUndefined()
  const { sent, form } = await submit((form) => form.get('input[type=url]').setValue('fc.lan'))
  expect(sent).toBeUndefined()
  expect(form.text()).toContain('starts with http://')
})

test('an engine that is off is not shown as broken', () => {
  const status: Status = { engines: { firecrawl: false, scrapy: true, scrapling: false }, search: false, jobs: { running: 0, queued: 0 } }
  expect(engineState('firecrawl', status, settings).text).toBe('Offline')
  expect(engineState('scrapy', status, settings).text).toBe('Online')
  expect(engineState('scrapling', status, settings).text).toBe('Off')
})

test('addresses follow the rules of the server', () => {
  for (const good of ['http://a.lan:8080', 'https://a.com/x']) expect(addressError(good, true), good).toBe('')
  for (const bad of ['', 'a.com', 'ftp://a', 'javascript:alert(1)']) expect(addressError(bad), bad).not.toBe('')
  for (const bad of ['http://u:p@a.lan', 'http://a.lan?x=1', 'http://a.lan#x']) expect(addressError(bad, true), bad).not.toBe('')
})

test('the curl command keeps a proxy path, quotes the address and never holds a token', () => {
  expect(serviceRoot('http://hub:26500/s/ranger/#/playground')).toBe('http://hub:26500/s/ranger')
  const command = curlOf('http://a:1', { url: "http://x/it's", timeout: 5 })
  expect(command).toContain(`it'\\''s`)
  expect(command).toContain('Bearer <TOKEN>')
})
