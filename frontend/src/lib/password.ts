export const PASSWORD_RULE = '12 to 200 characters'

/** The server's rule: the password travels in a request header. Empty when it is fine. */
export function passwordError(value: string): string {
  if (value.length < 12 || value.length > 200) return `Use ${PASSWORD_RULE}.`
  if (!/^[\x20-\x7e]+$/.test(value)) return 'Use only plain letters, digits and symbols.'
  return value === value.trim() ? '' : 'Remove the space at the start or end.'
}
