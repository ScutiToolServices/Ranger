<script setup lang="ts">
import CopyButton from './CopyButton.vue'

/** Code with its copy button. Attributes go to the `pre`, which is what scrolls. */
defineOptions({ inheritAttrs: false })
defineProps<{ text: string; label?: string }>()
</script>

<template>
  <div class="code"><pre v-bind="$attrs">{{ text }}</pre><CopyButton :label="label || 'Copy the code'" :get-text="() => text" /></div>
</template>
