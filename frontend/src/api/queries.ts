import type { Api } from './api'

/** What `useData` can load. Pages that name the same data share it. */
export const QUERIES = {
  status: (api: Api) => api.getStatus(),
  settings: (api: Api) => api.getSettings(),
  tokens: (api: Api) => api.listTokens(),
}
