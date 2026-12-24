<script setup lang="ts">
import { useId } from 'vue'
import type { Mode } from '../api/api'

const MODES: { value: Mode; label: string }[] = [{ value: 'builtin', label: 'Built in' }, { value: 'remote', label: 'Own server' }, { value: 'off', label: 'Off' }]

defineProps<{ label: string; hints: Record<Mode, string> }>()
const mode = defineModel<Mode>({ required: true })
const name = useId()
</script>

<template>
  <fieldset class="choice-cards">
    <legend>{{ label }}</legend>
    <label v-for="one in MODES" :key="one.value" class="choice-card">
      <input v-model="mode" type="radio" :name="name" :value="one.value">
      <strong>{{ one.label }}</strong>
      <span class="hint">{{ hints[one.value] }}</span>
    </label>
  </fieldset>
</template>

<style scoped>
/* All three in one row, or below each other. */
.choice-cards { grid-template-columns: repeat(3, minmax(0, 1fr)); }
@media (max-width: 599px) { .choice-cards { grid-template-columns: minmax(0, 1fr); } }
</style>
