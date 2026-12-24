<script setup lang="ts">
import type { ReadResult } from '../api/api'
import { labelOf } from '../engines/engines'
import CodeBlock from '../ui/CodeBlock.vue'

defineProps<{ result: ReadResult; ms: number }>()
</script>

<!-- The page is untrusted: everything here is plain text. -->
<template>
  <dl class="facts">
    <dt>Title</dt><dd>{{ result.title || '–' }}</dd>
    <dt>Address</dt><dd>{{ result.url }}</dd>
    <dt>Status</dt><dd>{{ result.status ?? '–' }}</dd>
    <dt>Read by</dt><dd>{{ labelOf(result.engine) }} in {{ (ms / 1000).toFixed(1) }} s</dd>
    <template v-if="result.tried.length"><dt>Failed before</dt><dd>{{ result.tried.map(({ engine, reason }) => `${labelOf(engine)} (${reason})`).join(', ') }}</dd></template>
  </dl>
  <CodeBlock class="markdown" :text="result.markdown" label="Copy the Markdown" tabindex="0" role="region" aria-label="Markdown of the page" />
</template>

<style scoped>
/* The class lands inside CodeBlock. */
.code :deep(.markdown) { max-height: 520px; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
