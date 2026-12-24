import type { ReadFields } from '../api/api'

const quote = (value: string) => `'${value.replace(/'/g, "'\\''")}'`

/** Where the service answers: the folder of this page, also below a proxy path. */
export const serviceRoot = (page = location.href) => new URL('./', page).href.replace(/\/$/, '')

/** The same request for a terminal. The token stays a placeholder. */
export const curlOf = (root: string, fields: ReadFields) => [
  `curl -X POST ${quote(`${root}/api/read`)}`,
  `-H ${quote('Authorization: Bearer <TOKEN>')}`,
  `-H ${quote('Content-Type: application/json')}`,
  `--data-raw ${quote(JSON.stringify(fields))}`,
].join(' \\\n  ')
