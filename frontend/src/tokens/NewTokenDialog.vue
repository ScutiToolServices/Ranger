<script setup lang="ts">
import { reactive, ref, useId, watch } from 'vue'
import { useApi } from '../api/api'
import { refresh } from '../lib/data'
import { errorText } from '../lib/format'
import AppDialog from '../ui/AppDialog.vue'
import InputGroup from '../ui/InputGroup.vue'
import { press } from '../ui/usePress'

/** Makes a token, then shows it once. */
const open = defineModel<boolean>('open', { required: true })
const api = useApi()
const id = useId()
const form = reactive({ name: '', days: '' })
const errors = reactive({ name: '', days: '', server: '' })
const busy = ref(false)
const secret = ref('')
const submit = ref<HTMLButtonElement>()
const done = ref<HTMLButtonElement>()
watch(open, (now) => {
  secret.value = ''
  if (!now) return
  Object.assign(form, { name: '', days: '' })
  Object.assign(errors, { name: '', days: '', server: '' })
})
// autofocus only acts when the dialog opens.
watch(secret, () => done.value?.focus(), { flush: 'post' })

/** Empty means never. */
function daysError(text: string) {
  const value = Number(text)
  return !text.trim() || (Number.isInteger(value) && value >= 1 && value <= 3650) ? '' : 'Enter a whole number from 1 to 3650.'
}
async function create() {
  if (busy.value) return
  errors.name = form.name.trim() ? '' : 'Enter a name.'
  errors.days = daysError(form.days)
  errors.server = ''
  if (errors.name || errors.days) return
  busy.value = true
  const result = await press(submit.value!, async () => {
    secret.value = (await api.createToken({ name: form.name.trim(), ...(form.days.trim() && { expires_days: Number(form.days) }) })).token
    refresh(api, 'tokens').catch(() => {}) // it is made; the page shows its own load error
  }, { lazy: true, loading: 'Creating', done: 'Created' })
  if (result && !result.ok) errors.server = errorText(result.error)
  busy.value = false
}
</script>

<template>
  <!-- A press outside must not lose the token: nobody can show it again. -->
  <AppDialog v-model:open="open" :labelledby="`${id}-title`" :dismissible="!secret && !busy">
    <template v-if="secret">
      <h2 :id="`${id}-title`">Copy the new token</h2>
      <p>It shows only now. Keep it in a safe place.</p>
      <InputGroup v-model="secret" class="mono secret" action="copy" readonly aria-label="New token" />
      <div class="dialog-actions"><button ref="done" class="primary" type="button" @click="open = false">Done</button></div>
    </template>
    <form v-else novalidate @submit.prevent="create">
      <h2 :id="`${id}-title`">New token</h2>
      <div class="field">
        <label :for="`${id}-name`">Name</label>
        <input :id="`${id}-name`" v-model="form.name" autofocus autocomplete="off" maxlength="64" placeholder="crawl-bot" :aria-invalid="!!errors.name" :aria-describedby="`${id}-name-error`">
        <p :id="`${id}-name-error`" class="field-error">{{ errors.name }}</p>
      </div>
      <div class="field">
        <label :for="`${id}-days`">Expires after days (optional)</label>
        <input :id="`${id}-days`" v-model="form.days" inputmode="numeric" autocomplete="off" placeholder="Never" :aria-invalid="!!errors.days" :aria-describedby="`${id}-days-error`">
        <p :id="`${id}-days-error`" class="field-error">{{ errors.days }}</p>
      </div>
      <p class="field-error" role="alert">{{ errors.server }}</p>
      <div class="dialog-actions">
        <button class="secondary" type="button" data-close :disabled="busy" @click="open = false">Cancel</button>
        <button ref="submit" class="primary" type="submit" :data-widest="'Creating...\nFailed'">Create token</button>
      </div>
    </form>
  </AppDialog>
</template>

<style scoped>
.secret { margin-block-start: 12px; }
</style>
