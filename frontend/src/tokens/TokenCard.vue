<script setup lang="ts">
import { computed } from 'vue'
import type { Token } from '../api/api'
import { relative, when } from '../lib/format'
import Icon from '../ui/Icon.vue'

const props = defineProps<{ token: Token }>()
const emit = defineEmits<{ revoke: [] }>()
const expired = computed(() => !!props.token.expires && props.token.expires <= Date.now() / 1000)
</script>

<template>
  <article class="card">
    <header>
      <span class="initial" aria-hidden="true">{{ [...token.name][0]?.toUpperCase() }}</span>
      <h3 class="grow" :title="token.name">{{ token.name }}</h3>
      <button class="icon-button error" type="button" aria-haspopup="dialog" :aria-label="`Revoke ${token.name}`" title="Revoke" @click="emit('revoke')"><Icon name="trash" /></button>
    </header>
    <dl>
      <div><dt>Created</dt><dd>{{ when(token.created) }}</dd></div>
      <div><dt>Expires</dt><dd :class="{ error: expired }">{{ expired ? 'Expired' : token.expires ? relative(token.expires) : 'Never' }}</dd></div>
    </dl>
  </article>
</template>

<style scoped>
.card { display: grid; gap: 16px; align-content: space-between; min-width: 0; padding: 16px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); transition: border-color .15s; }
.card:hover { border-color: var(--edge); }
header { display: flex; align-items: center; gap: 12px; min-width: 0; }
.initial { display: grid; place-items: center; width: 40px; height: 40px; flex: none; border-radius: var(--radius); background: var(--hover); font-size: 17px; font-weight: 650; }
h3 { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 15px; }
dl { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 0; }
dt { color: var(--muted); font-size: 12px; }
dd { margin: 0; font-weight: 600; }
</style>
