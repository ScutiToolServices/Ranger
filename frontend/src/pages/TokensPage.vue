<script setup lang="ts">
import { ref } from 'vue'
import { useApi } from '../api/api'
import type { Token } from '../api/api'
import { change, useData } from '../lib/data'
import NewTokenDialog from '../tokens/NewTokenDialog.vue'
import TokenCard from '../tokens/TokenCard.vue'
import ConfirmDialog from '../ui/ConfirmDialog.vue'
import Icon from '../ui/Icon.vue'
import RetryButton from '../ui/RetryButton.vue'

const api = useApi()
const { data: tokens, error, restart } = useData('tokens')
const adding = ref(false)
const revoking = ref(false)
const target = ref<Token>()
function ask(token: Token) {
  target.value = token
  revoking.value = true
}
async function revoke() {
  const { id } = target.value!
  await api.revokeToken(id)
  await change(api, 'tokens', (all) => all.filter((token) => token.id !== id))
}
</script>

<template>
  <div class="page">
    <h2 class="sr-only">Tokens</h2>
    <p class="muted">Programs send a token as <code>Authorization: Bearer &lt;token&gt;</code> to <code>/api</code> and <code>/mcp</code>.</p>
    <p v-if="error" class="error" role="alert">{{ error }} <RetryButton :retry="restart" /></p>
    <div class="grid cards">
      <button class="new-tile" type="button" aria-haspopup="dialog" @click="adding = true">
        <span class="plus"><Icon name="plus" /></span><strong>New token</strong><span class="small muted">One for each program.</span>
      </button>
      <TokenCard v-for="token in tokens" :key="token.id" :token="token" @revoke="ask(token)" />
      <template v-if="!tokens && !error"><div v-for="n in 3" :key="n" class="skeleton" /><p class="sr-only" role="status">Loading tokens…</p></template>
    </div>
    <NewTokenDialog v-model:open="adding" />
    <ConfirmDialog v-model:open="revoking" title="Revoke this token?" action="Revoke" :work="revoke">Programs that use “{{ target?.name }}” stop working at once. This cannot be undone.</ConfirmDialog>
  </div>
</template>

<style scoped>
.cards { grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); grid-auto-rows: minmax(152px, auto); }
</style>
