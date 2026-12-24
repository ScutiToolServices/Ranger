<script setup lang="ts">
import PasswordForm from '../settings/PasswordForm.vue'
import SelectMenu from '../ui/SelectMenu.vue'
import { theme } from '../ui/theme'
import type { Theme } from '../ui/theme'

const THEMES = [{ value: 'system', label: 'System' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]
</script>

<template>
  <div class="page">
    <h2 class="sr-only">Settings</h2>
    <div class="grid wide">
      <PasswordForm />
      <section class="panel">
        <h3>Appearance</h3>
        <div class="field">
          <span class="label">Theme</span>
          <SelectMenu :value="theme" label="Theme" :options="THEMES" @update:value="theme = $event as Theme" />
          <p class="hint">Changes at once, only in this browser. System follows your device.</p>
        </div>
      </section>
    </div>
  </div>
</template>
