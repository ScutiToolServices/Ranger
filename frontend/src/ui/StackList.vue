<script setup lang="ts" generic="T extends { id: number; expireAfter?: number }">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'

/** Messages on top of each other, newest (last) in front. Hover, a tap or keyboard focus spreads them out.
 * It shows the newest `max`, 3 to 10. Older ones wait and come back when a newer one closes.
 * After `expireAfter` seconds in view a message sends `expire`, and the owner removes it. 0 means never. A message can have its own.
 * The time stops while the messages are spread out, and then starts again. */
const props = withDefaults(defineProps<{ items: T[]; label: string; side?: 'top' | 'bottom'; max?: number; expireAfter?: number }>(), { side: 'top', max: 5, expireAfter: 0 })
const emit = defineEmits<{ expire: [id: number] }>()

const GAP = 8
const PEEKING = 2
const shown = computed(() => props.items.slice(-Math.min(10, Math.max(3, Math.round(props.max)))))

const root = ref<HTMLElement>()
const scroller = ref<HTMLElement>()
const by = reactive({ pointer: false, focus: false, tap: false })
const many = computed(() => shown.value.length > 1)
const open = computed(() => many.value && (by.pointer || by.focus || by.tap))

const timers = new Map<number, ReturnType<typeof setTimeout>>()
function stopTimers(keep: T[] = []) {
  for (const [id, timer] of timers) {
    if (keep.some((item) => item.id === id)) continue
    clearTimeout(timer)
    timers.delete(id)
  }
}
function startTimers() {
  stopTimers(shown.value)
  if (by.pointer || by.focus || by.tap) return
  for (const { id, expireAfter = props.expireAfter } of shown.value) {
    if (expireAfter > 0 && !timers.has(id)) timers.set(id, setTimeout(() => emit('expire', id), expireAfter * 1000))
  }
}
watch(shown, startTimers, { immediate: true })
watch(() => [by.pointer || by.focus || by.tap, props.expireAfter], () => { stopTimers(); startTimers() })

const heights = reactive(new Map<number, number>())
const elements = new Map<Element, number>()
const measure = (element: HTMLElement) => heights.set(elements.get(element)!, element.offsetHeight)
const watcher = new ResizeObserver((entries) => entries.forEach(({ target }) => { if (elements.has(target)) measure(target as HTMLElement) }))
const vMeasure = {
  mounted(element: HTMLElement, { value }: { value: number }) {
    elements.set(element, value)
    measure(element)
    watcher.observe(element)
  },
  unmounted(element: HTMLElement) {
    watcher.unobserve(element)
    heights.delete(elements.get(element)!)
    elements.delete(element)
  },
}

const heightOf = (item?: T) => item ? heights.get(item.id) ?? 0 : 0
const front = computed(() => heightOf(shown.value.at(-1)))
const closed = computed(() => front.value + Math.min(PEEKING, Math.max(0, shown.value.length - 1)) * GAP)
const total = computed(() => shown.value.reduce((sum, item) => sum + heightOf(item) + GAP, -GAP))
const long = computed(() => open.value && total.value > innerHeight * .8)

const places = computed(() => {
  const away = props.side === 'top' ? 1 : -1
  let offset = 0
  return shown.value.map((item, index) => ({ item, rank: shown.value.length - 1 - index })).reverse().map(({ item, rank }) => {
    const shift = open.value ? offset : Math.min(rank, PEEKING) * GAP
    offset += heightOf(item) + GAP
    return {
      item,
      behind: rank > 0 && !open.value,
      hidden: rank > PEEKING && !open.value,
      style: { height: `${open.value ? heightOf(item) : front.value}px`, translate: `0 ${away * shift}px`, scale: open.value ? '1' : String(1 - Math.min(rank, PEEKING) * .05) },
    }
  }).reverse()
})

watch(long, async (value) => {
  await nextTick()
  if (value && props.side === 'bottom') scroller.value!.scrollTop = scroller.value!.scrollHeight
})
watch(() => props.items.length, async (length, before) => {
  if (!length) Object.assign(by, { pointer: false, focus: false, tap: false })
  // The pressed button left with its message: the keyboard goes on with the next one.
  if (length >= before || !by.focus) return
  await nextTick()
  if (root.value?.querySelector('.item:not(.stack-leave-active) :focus')) return
  const next = [...root.value?.querySelectorAll<HTMLElement>('.item:not(.stack-leave-active) button') ?? []].at(-1)
  if (next) next.focus()
  else by.focus = false
})

function onFocus(event: FocusEvent) { if ((event.target as HTMLElement).matches(':focus-visible')) by.focus = true }
function onBlur(event: FocusEvent) { if (!root.value?.contains(event.relatedTarget as Node | null)) by.focus = false }
function onEnter(event: PointerEvent) { if (event.pointerType !== 'touch') by.pointer = true }
function onTap(event: MouseEvent) {
  if ((event as PointerEvent).pointerType === 'touch' && !(event.target as Element).closest('button, a')) by.tap = !by.tap
}
function onOutside(event: PointerEvent) { if (!root.value?.contains(event.target as Node)) by.tap = false }
onMounted(() => document.addEventListener('pointerdown', onOutside))
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onOutside)
  watcher.disconnect()
  stopTimers()
})
</script>

<template>
  <div ref="root" class="stack" :class="[side, { open }]" role="group" :aria-label="many ? `${label}: ${shown.length}` : label" :tabindex="many ? 0 : undefined" :style="{ height: `${closed}px` }"
    @pointerenter="onEnter" @pointerleave="by.pointer = false" @focusin="onFocus" @focusout="onBlur" @click="onTap">
    <div ref="scroller" class="scroller" :class="{ long }">
      <TransitionGroup tag="div" name="stack" type="animation" class="items" :style="{ height: `${Math.max(0, open ? total : closed)}px` }">
        <div v-for="{ item, behind, hidden, style } in places" :key="item.id" class="item" :class="{ behind, hidden }" :style="style" :inert="behind || undefined">
          <div v-measure="item.id"><slot :item="item" /></div>
        </div>
      </TransitionGroup>
    </div>
  </div>
</template>

<style scoped>
.stack { position: relative; min-width: 0; border-radius: var(--radius); }
.stack.open { z-index: 2; }
.scroller { position: absolute; inset-inline: 0; }
.top .scroller { top: 0; }
.bottom .scroller { bottom: 0; }
/* The scrollbar goes beside the messages, so they keep their width. */
.scroller.long { inset-inline-end: calc(-1 * var(--sb)); max-height: 80vh; overflow-y: scroll; overscroll-behavior: contain; }
.items { position: relative; }
.item { position: absolute; inset-inline: 0; display: flex; transition: translate .25s cubic-bezier(.2, .8, .2, 1), scale .25s cubic-bezier(.2, .8, .2, 1), opacity .2s; }
.item > div { flex: 1; min-width: 0; align-self: flex-start; }
.top .item { top: 0; transform-origin: bottom; }
.bottom .item { bottom: 0; transform-origin: top; }
/* What peeks out is the far edge of an older message. */
.top .item.behind > div { align-self: flex-end; }
.item.behind { overflow: clip; border-radius: var(--radius); cursor: pointer; }
.item.hidden { opacity: 0; }
.stack-enter-active { animation: stack-in .25s cubic-bezier(.2, .8, .2, 1); }
.stack-leave-active { animation: stack-out .18s ease-in forwards; pointer-events: none; }
@keyframes stack-in { from { opacity: 0; transform: translateY(16px); } }
@keyframes stack-out { to { opacity: 0; transform: translateX(24px); } }
</style>
