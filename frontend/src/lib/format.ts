export const errorText = (error: unknown) => error instanceof Error ? error.message : 'Something went wrong.'

export const when = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

const relativeFormat = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })
/** "2 minutes ago", "in 29 days". */
export function relative(seconds: number, now = Date.now() / 1000): string {
  const delta = seconds - now
  const [size, unit] = ([[86400, 'day'], [3600, 'hour'], [60, 'minute']] as const).find(([length]) => Math.abs(delta) >= length) ?? [1, 'second']
  return relativeFormat.format(Math.trunc(delta / size), unit)
}

/** "3 h 12 min", in at most two units. */
export function duration(seconds: number): string {
  const days = Math.floor(seconds / 86400), hours = Math.floor(seconds % 86400 / 3600), minutes = Math.floor(seconds % 3600 / 60)
  return days ? `${days} d ${hours} h` : hours ? `${hours} h ${minutes} min` : minutes ? `${minutes} min` : `${Math.floor(seconds)} s`
}
