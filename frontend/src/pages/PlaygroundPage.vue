<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, shallowRef, useId } from 'vue'
import { useApi } from '../api/api'
import type { ReadResult } from '../api/api'
import { addressError } from '../engines/engines'
import { errorText } from '../lib/format'
import { curlOf, serviceRoot } from '../playground/curl'
import ReadAnswer from '../playground/ReadAnswer.vue'
import CodeBlock from '../ui/CodeBlock.vue'
import InputGroup from '../ui/InputGroup.vue'
import PasswordField from '../ui/PasswordField.vue'

const MAX_SECONDS = 300
const api = useApi()
const id = useId()
const form = reactive({ url: 'https://example.com', timeout: '120', token: '' })
const errors = reactive({ url: '', timeout: '', token: '' })
const running = ref(false)
const failure = ref('')
const answer = shallowRef<{ result: ReadResult; ms: number }>()
let request: AbortController | undefined

const fields = computed(() => ({ url: form.url.trim(), timeout: Number(form.timeout) }))
const curl = computed(() => curlOf(serviceRoot(), fields.value))

async function send() {
  if (running.value) return
  const { url, timeout } = fields.value
  errors.url = addressError(url)
  errors.timeout = timeout > 0 && timeout <= MAX_SECONDS ? '' : `Enter a number up to ${MAX_SECONDS}.`
  errors.token = /^[\x21-\x7e]*$/.test(form.token.trim()) ? '' : 'Use only plain letters, digits and symbols.'
  if (errors.url || errors.timeout || errors.token) return
  running.value = true
  failure.value = ''
  answer.value = undefined
  const { signal } = request = new AbortController()
  const started = performance.now()
  try {
    const result = await api.read({ url, timeout }, signal, form.token.trim())
    answer.value = { result, ms: performance.now() - started }
  } catch (error) {
    failure.value = signal.aborted ? 'Stopped.' : errorText(error)
  }
  running.value = false
}
const stop = () => request?.abort()
onBeforeUnmount(stop)
</script>

<template>
  <div class="page">
    <h2 class="sr-only">Playground</h2>
    <div class="grid wide">
      <form class="panel" novalidate @submit.prevent="send">
        <div class="head"><h3>Read a page</h3><p class="small muted">Sent as any program would.</p></div>
        <div class="field">
          <label :for="`${id}-url`">Address</label>
          <input :id="`${id}-url`" v-model="form.url" type="url" autocomplete="off" spellcheck="false" maxlength="2048" placeholder="https://example.com" :aria-invalid="!!errors.url" :aria-describedby="`${id}-url-error`">
          <p :id="`${id}-url-error`" class="field-error" role="alert">{{ errors.url }}</p>
        </div>
        <div class="field-row">
          <div class="field">
            <label :for="`${id}-timeout`">Time limit</label>
            <InputGroup :id="`${id}-timeout`" v-model="form.timeout" after="seconds" inputmode="numeric" autocomplete="off" placeholder="120" :aria-invalid="!!errors.timeout" :aria-describedby="`${id}-timeout-error`" />
            <p :id="`${id}-timeout-error`" class="field-error" role="alert">{{ errors.timeout }}</p>
          </div>
          <div class="field">
            <label :for="`${id}-token`">Access token (optional)</label>
            <PasswordField :id="`${id}-token`" v-model="form.token" secret="token" autocomplete="off" placeholder="Made for you" :aria-invalid="!!errors.token" :aria-describedby="`${id}-token-error`" />
            <p :id="`${id}-token-error`" class="field-error" role="alert">{{ errors.token }}</p>
          </div>
        </div>
        <div class="row actions">
          <button class="secondary" type="button" :disabled="!running" @click="stop">Stop</button>
          <button class="primary send" type="submit" :aria-disabled="running || undefined" :aria-busy="running"><span :class="{ unseen: running }">Read</span><span v-if="running" class="spinner" /></button>
        </div>
      </form>
      <section class="panel" :aria-busy="running">
        <h3>Response</h3>
        <ReadAnswer v-if="answer" v-bind="answer" />
        <template v-else-if="running"><div class="skeleton" /><p class="sr-only" role="status">Reading the page…</p></template>
        <p v-else-if="failure" class="empty" :class="failure === 'Stopped.' ? 'muted' : 'error'" role="alert">{{ failure }}</p>
        <p v-else class="muted empty">Read a page to see its Markdown.</p>
        <details class="collapse"><summary>Same request with curl</summary><CodeBlock :text="curl" label="Copy the command" /></details>
      </section>
    </div>
  </div>
</template>

<style scoped>
.actions { justify-content: flex-end; }
.send { display: grid; place-items: center; min-width: 96px; }
.send > * { grid-area: 1 / 1; }
.unseen { visibility: hidden; }
.empty { display: grid; place-items: center; min-height: 160px; }
.skeleton { height: 160px; background: var(--hover); }
@media (max-width: 767px) { .actions > button { flex: 1; min-height: 44px; } }
</style>
