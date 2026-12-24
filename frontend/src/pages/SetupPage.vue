<script setup lang="ts">
import { nextTick, onMounted, reactive, ref, useId, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useApi } from '../api/api'
import { ApiError } from '../api/http'
import { APP, HOME } from '../app.config'
import { errorText } from '../lib/format'
import { PASSWORD_RULE, passwordError } from '../lib/password'
import AuthFrame from '../ui/AuthFrame.vue'
import PasswordField from '../ui/PasswordField.vue'

const api = useApi()
const router = useRouter()
const id = useId()
const form = reactive({ code: '', password: '', repeat: '' })
const errors = reactive({ code: '', password: '', repeat: '' })
const working = ref(false)
const shown = ref(false)
const codeField = ref<HTMLInputElement>()
const passwordField = ref<InstanceType<typeof PasswordField>>()
onMounted(() => codeField.value?.focus())

// Showing the password from the repeat field removes that field and the focus with it.
watch(shown, async () => {
  await nextTick()
  if (document.activeElement === document.body) passwordField.value?.focus()
})

async function submit() {
  if (working.value) return
  errors.code = form.code.trim() ? '' : 'Enter the setup code.'
  errors.password = passwordError(form.password)
  errors.repeat = shown.value || form.repeat === form.password ? '' : 'The passwords do not match.'
  if (errors.code || errors.password || errors.repeat) return
  working.value = true
  try {
    await api.setUp(form.code.trim(), form.password)
    await router.replace(HOME)
  } catch (caught) {
    // Someone set a password meanwhile.
    if (caught instanceof ApiError && caught.status === 409) return void router.replace('/login')
    // A wrong code is 401 and too many tries 429; anything else is about the password.
    const aboutCode = caught instanceof ApiError && (caught.status === 401 || caught.status === 429)
    errors[aboutCode ? 'code' : 'password'] = errorText(caught)
    working.value = false
    await nextTick()
    const field = aboutCode ? codeField : passwordField
    field.value?.focus()
  }
}
</script>

<template>
  <AuthFrame heading="First run" :working="working" :step="`Setting up ${APP.name}…`">
    <form class="auth-form" novalidate @submit.prevent="submit">
      <div class="auth-field">
        <label :for="`${id}-code`">Setup code</label>
        <input :id="`${id}-code`" ref="codeField" v-model="form.code" autocomplete="one-time-code" spellcheck="false" autocapitalize="off" placeholder="From the service log"
          :aria-invalid="!!errors.code" :aria-describedby="`${id}-code-error`">
        <span :id="`${id}-code-error`" class="field-error" role="alert">{{ errors.code }}</span>
      </div>
      <div class="auth-field">
        <label :for="`${id}-new`">New password</label>
        <PasswordField :id="`${id}-new`" ref="passwordField" v-model="form.password" v-model:shown="shown" autocomplete="new-password" :placeholder="PASSWORD_RULE"
          :aria-invalid="!!errors.password" :aria-describedby="`${id}-new-error`" />
        <span :id="`${id}-new-error`" class="field-error" role="alert">{{ errors.password }}</span>
      </div>
      <!-- A password in view needs no repeat. -->
      <div v-if="!shown" class="auth-field">
        <label :for="`${id}-again`">Repeat password</label>
        <PasswordField :id="`${id}-again`" v-model="form.repeat" v-model:shown="shown" autocomplete="new-password"
          :aria-invalid="!!errors.repeat" :aria-describedby="`${id}-again-error`" />
        <span :id="`${id}-again-error`" class="field-error" role="alert">{{ errors.repeat }}</span>
      </div>
      <button class="primary" type="submit">Set password</button>
    </form>
  </AuthFrame>
</template>
