import { reactive } from 'vue'

export type ToastTone = 'info' | 'positive' | 'error'
export interface Toast { id: number; text: string; tone: ToastTone; expireAfter?: number }

export const toasts = reactive<Toast[]>([])
let last = 0

export function closeToast(id: number) {
  const index = toasts.findIndex((item) => item.id === id)
  if (index >= 0) toasts.splice(index, 1)
}

/** `expireAfter` in seconds, 0 means never. Without it ToastHost decides, and an error stays. */
export function toast(text: string, tone: ToastTone = 'info', expireAfter = tone === 'error' ? 0 : undefined) {
  toasts.push({ id: ++last, text, tone, expireAfter })
}
