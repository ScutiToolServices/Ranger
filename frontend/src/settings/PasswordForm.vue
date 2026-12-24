<script setup lang="ts">
import { ref, useId } from 'vue'
import { useApi } from '../api/api'
import { errorText } from '../lib/format'
import { PASSWORD_RULE, passwordError } from '../lib/password'
import PasswordField from '../ui/PasswordField.vue'
import { press } from '../ui/usePress'

const api = useApi()
const id = useId()
const password = ref('')
const error = ref('')
const saving = ref(false)
const field = ref<InstanceType<typeof PasswordField>>()
const button = ref<HTMLButtonElement>()

async function save() {
  if (saving.value) return
  error.value = passwordError(password.value)
  if (error.value) return field.value?.focus()
  saving.value = true
  const result = await press(button.value!, () => api.changePassword(password.value), { lazy: true, loading: 'Changing', done: 'Changed' })
  if (result?.ok) password.value = ''
  else if (result) error.value = errorText(result.error)
  saving.value = false
}
</script>

<template>
  <form class="panel" novalidate :aria-labelledby="`${id}-title`" @submit.prevent="save">
    <h3 :id="`${id}-title`">Admin password</h3>
    <div class="field" :inert="saving || undefined">
      <label :for="`${id}-new`">New password</label>
      <PasswordField :id="`${id}-new`" ref="field" v-model="password" autocomplete="new-password" :aria-invalid="!!error" :aria-describedby="`${id}-hint ${id}-error`" />
      <p :id="`${id}-hint`" class="hint">{{ PASSWORD_RULE }}</p>
      <p :id="`${id}-error`" class="field-error" role="alert">{{ error }}</p>
    </div>
    <div class="row end">
      <button ref="button" class="primary" type="submit" :data-widest="'Changing...\nChanged\nFailed'">Change password</button>
    </div>
  </form>
</template>

<style scoped>
.end { justify-content: flex-end; }
</style>
