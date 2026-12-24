<script setup lang="ts">
import { computed, reactive, ref, useId, watch } from 'vue'
import { useApi } from '../api/api'
import type { Mode, Settings, SettingsChange } from '../api/api'
import { change, refresh } from '../lib/data'
import { errorText } from '../lib/format'
import PasswordField from '../ui/PasswordField.vue'
import SelectMenu from '../ui/SelectMenu.vue'
import { press } from '../ui/usePress'
import { addressError } from './engines'
import ModeCards from './ModeCards.vue'

const BROWSERS = ['1', '2', '3', '4'].map((value) => ({ value, label: value }))

const props = defineProps<{ settings: Settings }>()
const api = useApi()
const id = useId()
const form = reactive({
  firecrawl: 'builtin' as Mode, url: '', token: '', forget: false,
  scrapy: true, stealth: true, browsers: '1',
  search: 'builtin' as Mode, searchUrl: '', allowPrivate: false,
})
const errors = reactive({ url: '', searchUrl: '', server: '' })
const saving = ref(false)
const button = ref<HTMLButtonElement>()
const typed = computed(() => JSON.stringify(form))
const loaded = ref('')
const changed = computed(() => typed.value !== loaded.value)

function fill(saved: Settings) {
  Object.assign(form, {
    firecrawl: saved.firecrawl_mode, url: saved.firecrawl_url, token: '', forget: false,
    scrapy: saved.scrapy_enabled, stealth: saved.stealth_enabled, browsers: String(saved.stealth_concurrency),
    search: saved.search_mode, searchUrl: saved.search_url, allowPrivate: saved.allow_private,
  })
  loaded.value = typed.value
}
// New data never replaces what the user is typing.
watch(() => props.settings, (saved) => { if (!loaded.value || !changed.value) fill(saved) }, { immediate: true })

function fields(): SettingsChange {
  const remote = form.firecrawl === 'remote'
  return {
    firecrawl_mode: form.firecrawl,
    ...(remote && { firecrawl_url: form.url.trim() }),
    ...(form.forget ? { firecrawl_token: '' } : remote && form.token && { firecrawl_token: form.token }),
    scrapy_enabled: form.scrapy,
    stealth_enabled: form.stealth,
    stealth_concurrency: Number(form.browsers),
    search_mode: form.search,
    ...(form.search === 'remote' && { search_url: form.searchUrl.trim() }),
    allow_private: form.allowPrivate,
  }
}
async function save() {
  if (saving.value || !changed.value) return
  errors.server = ''
  errors.url = form.firecrawl === 'remote' ? addressError(form.url.trim()) : ''
  errors.searchUrl = form.search === 'remote' ? addressError(form.searchUrl.trim(), true) : ''
  if (errors.url || errors.searchUrl) return document.getElementById(`${id}-${errors.url ? 'url' : 'search-url'}`)?.focus()
  saving.value = true
  const result = await press(button.value!, async () => {
    const saved = await api.saveSettings(fields())
    fill(saved)
    await change(api, 'settings', () => saved)
    refresh(api, 'status').catch(() => {}) // the overview shows its own load error
  }, { lazy: true, loading: 'Saving', done: 'Saved' })
  if (result && !result.ok) errors.server = errorText(result.error)
  saving.value = false
}
</script>

<template>
  <form class="form" novalidate @submit.prevent="save">
    <div class="grid wide" :inert="saving || undefined">
      <section class="panel">
        <div><h3>Firecrawl</h3><p class="small muted">Tried first. Runs the JavaScript of a page.</p></div>
        <ModeCards v-model="form.firecrawl" label="Runs on" :hints="{ builtin: 'Inside this service.', remote: 'Your own Firecrawl server.', off: 'Scrapy goes first.' }" />
        <div class="field">
          <label :for="`${id}-url`">Server address</label>
          <input :id="`${id}-url`" v-model="form.url" type="url" autocomplete="off" spellcheck="false" placeholder="http://host.docker.internal:3002" :disabled="form.firecrawl !== 'remote'" :aria-invalid="!!errors.url" :aria-describedby="`${id}-url-error`">
          <p :id="`${id}-url-error`" class="field-error" role="alert">{{ errors.url }}</p>
        </div>
        <div class="field">
          <label :for="`${id}-token`">Server token (optional)</label>
          <PasswordField :id="`${id}-token`" v-model="form.token" secret="token" autocomplete="off" maxlength="500" :disabled="form.firecrawl !== 'remote' || form.forget" :placeholder="settings.firecrawl_token_set ? 'Saved. Type to replace it.' : 'Paste the token'" />
        </div>
        <label v-if="settings.firecrawl_token_set" class="switch"><span>Remove the saved token</span><input v-model="form.forget" type="checkbox" role="switch"></label>
      </section>
      <section class="panel">
        <div><h3>Web search</h3><p class="small muted">SearXNG finds the pages. Reading works without it.</p></div>
        <ModeCards v-model="form.search" label="Runs on" :hints="{ builtin: 'The container that Compose starts.', remote: 'Your own SearXNG.', off: 'Searches are refused.' }" />
        <div class="field">
          <label :for="`${id}-search-url`">SearXNG address</label>
          <input :id="`${id}-search-url`" v-model="form.searchUrl" type="url" autocomplete="off" spellcheck="false" placeholder="http://host.docker.internal:8080" :disabled="form.search !== 'remote'" :aria-invalid="!!errors.searchUrl" :aria-describedby="`${id}-search-url-error`">
          <p :id="`${id}-search-url-error`" class="field-error" role="alert">{{ errors.searchUrl }}</p>
        </div>
      </section>
      <div class="side">
        <section class="panel">
          <h3>Other engines</h3>
          <label class="switch"><span>Scrapy<span class="hint">Tried second. Fast, without JavaScript.</span></span><input v-model="form.scrapy" type="checkbox" role="switch"></label>
          <label class="switch"><span>Scrapling stealth<span class="hint">Tried last. A headless browser for pages that block the others.</span></span><input v-model="form.stealth" type="checkbox" role="switch"></label>
          <div class="field">
            <span class="label">Stealth pages at once</span>
            <SelectMenu v-model:value="form.browsers" label="Stealth pages at once" :options="BROWSERS" :disabled="!form.stealth" />
            <p class="hint">More pages use more memory.</p>
          </div>
        </section>
        <section class="panel">
          <h3>Safety</h3>
          <label class="switch"><span>Allow private and LAN addresses<span class="hint">A web page with hidden instructions can then steer an agent to internal addresses.</span></span><input v-model="form.allowPrivate" type="checkbox" role="switch"></label>
        </section>
      </div>
    </div>
    <div class="row">
      <p class="field-error grow" role="alert">{{ errors.server }}</p>
      <button ref="button" class="primary" type="submit" :disabled="!changed && !saving" :data-widest="'Saving...\nFailed'">Save</button>
    </div>
  </form>
</template>

<style scoped>
.form, .side { display: grid; gap: 16px; min-width: 0; }
</style>
