<script setup lang="ts">
import { ref, watch } from 'vue'
import AlertBox from './AlertBox.vue'
import StackList from './StackList.vue'
import { closeToast, toasts } from './toast'

/** `expireAfter` is in seconds, 0 means never. An error stays until it is closed. */
withDefaults(defineProps<{ expireAfter?: number }>(), { expireAfter: 5 })

const host = ref<HTMLElement>()
watch(() => toasts.at(-1)?.id, (id) => {
  const element = host.value
  if (!id || !element) return
  if (element.matches(':popover-open')) {
    // Shown again only to get above an open dialog: it cuts the running animations.
    if (!document.querySelector('dialog[open]')) return
    element.hidePopover()
  }
  element.showPopover()
})
</script>

<template>
  <div ref="host" class="toasts" popover="manual" aria-live="polite">
    <StackList v-slot="{ item }" :items="toasts" label="Messages" side="bottom" :expire-after="expireAfter" @expire="closeToast">
      <AlertBox :tone="item.tone" closable @close="closeToast(item.id)">{{ item.text }}</AlertBox>
    </StackList>
  </div>
</template>
