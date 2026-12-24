<script setup lang="ts">
import EnginesForm from '../engines/EnginesForm.vue'
import { useData } from '../lib/data'
import RetryButton from '../ui/RetryButton.vue'

const { data, error, restart } = useData('settings')
</script>

<template>
  <div class="page">
    <h2 class="sr-only">Engines</h2>
    <p class="muted">Ranger tries the engines in order until one returns the page. Changes apply without a restart.</p>
    <p v-if="error" class="error" role="alert">{{ data ? 'Refresh failed, showing older settings.' : '' }} {{ error }} <RetryButton :retry="restart" /></p>
    <EnginesForm v-if="data" :settings="data" />
    <div v-else-if="!error" class="grid wide"><div v-for="n in 4" :key="n" class="skeleton" /><p class="sr-only" role="status">Loading settings…</p></div>
  </div>
</template>

<style scoped>
.skeleton { height: 300px; }
</style>
