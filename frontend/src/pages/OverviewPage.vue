<script setup lang="ts">
import { computed } from 'vue'
import { ENGINES, engineState, searchState } from '../engines/engines'
import { useData } from '../lib/data'
import RetryButton from '../ui/RetryButton.vue'

const POLL_MS = 10_000
const status = useData('status', POLL_MS)
const settings = useData('settings')
const tokens = useData('tokens')
const all = [status, settings, tokens]
const error = computed(() => all.map((one) => one.error.value).find(Boolean))
const restart = async () => (await Promise.all(all.map((one) => one.restart()))).every(Boolean)

const working = computed(() => status.data.value && Object.values(status.data.value.engines).filter(Boolean).length)
const ready = computed(() => {
  if (status.error.value) return { tone: 'error', text: 'No answer', message: 'The state of the service could not be read.' }
  if (working.value === undefined) return undefined
  return working.value ? { tone: 'positive', text: 'Ready', message: 'Programs can read pages now.' } : { tone: 'error', text: 'Not ready', message: 'No engine works. Turn one on, or check its server.' }
})
/** Then the way to the engines matters more than a try. */
const blocked = computed(() => ready.value?.tone === 'error')
const live = computed(() => tokens.data.value?.filter(({ expires }) => !expires || expires > Date.now() / 1000).length)
const figures = computed(() => [
  { label: 'Engines online', value: working.value },
  { label: 'Active tokens', value: live.value },
  { label: 'Crawls running', value: status.data.value?.jobs.running },
  { label: 'Crawls waiting', value: status.data.value?.jobs.queued },
])
const parts = computed(() => {
  const now = status.data.value, saved = settings.data.value
  const known = now && saved
  return [
    ...ENGINES.map(({ name, label, about }) => ({ label, about, state: known && engineState(name, now, saved) })),
    { label: 'Web search', about: 'SearXNG. Finds pages for a query.', state: known && searchState(now, saved) },
  ]
})
</script>

<template>
  <div class="page">
    <h2 class="sr-only">Overview</h2>
    <p v-if="error" class="error" role="alert">{{ status.data.value ? 'Refresh failed, showing older data.' : '' }} {{ error }} <RetryButton :retry="restart" /></p>
    <div class="summary">
      <section class="panel lead" aria-labelledby="lead-title">
        <h3 id="lead-title">Web reading</h3>
        <div role="status">
          <p class="lead-value" :class="ready?.tone"><span v-if="!ready" class="skeleton-value" /><template v-else>{{ ready.text }}</template></p>
          <p class="muted">{{ ready?.message ?? 'Asking for its state.' }}</p>
        </div>
        <div class="row wrap">
          <RouterLink :class="blocked ? 'secondary' : 'primary'" to="/playground">Try it</RouterLink>
          <RouterLink :class="blocked ? 'primary' : 'secondary'" to="/engines">Open engines</RouterLink>
        </div>
      </section>
      <dl class="figures">
        <div v-for="figure in figures" :key="figure.label">
          <dt class="muted">{{ figure.label }}</dt>
          <dd class="number"><span v-if="figure.value === undefined" class="skeleton-value" /><template v-else>{{ figure.value.toLocaleString() }}</template></dd>
        </div>
      </dl>
    </div>
    <div class="grid">
      <section v-for="part in parts" :key="part.label" class="panel part">
        <div class="row spread">
          <h3>{{ part.label }}</h3>
          <span v-if="part.state" class="state" :class="part.state.tone">{{ part.state.text }}</span>
          <span v-else class="skeleton-value" />
        </div>
        <p class="small muted">{{ part.about }}</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.summary { display: grid; grid-template-columns: minmax(0, 1fr) minmax(320px, 420px); gap: 16px; }
.lead { align-content: space-between; gap: 24px; min-height: 232px; padding: 24px; }
.lead-value { margin-block-end: 8px; font-size: 64px; font-weight: 650; letter-spacing: -.03em; line-height: 1.05; }
.lead .primary, .lead .secondary { min-width: 96px; }
/* No boxes: these only support the lead figure. */
.figures { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); margin: 0; }
.figures > div { display: flex; flex-direction: column-reverse; justify-content: center; min-width: 0; padding: 8px 16px; }
.figures > :nth-child(n + 3) { border-block-start: 1px solid var(--line); }
.figures > :nth-child(even) { border-inline-start: 1px solid var(--line); }
.figures dd { margin: 0; font-size: 28px; font-weight: 600; line-height: 1.2; }
.part { gap: 8px; }
@media (max-width: 899px) { .summary { grid-template-columns: minmax(0, 1fr); } .figures > div { min-height: 72px; } }
@media (max-width: 599px) { .lead { padding: 16px; } .lead-value { font-size: 48px; } }
</style>
