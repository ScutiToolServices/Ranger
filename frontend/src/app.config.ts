/** Everything that names the app. `key` prefixes what it saves in the browser. */
export const APP = { name: 'Ranger', key: 'ranger' }

export const HOME = '/overview'

/** Sidebar on wide screens, bottom bar on phones. Icons are the `i-<name>` symbols in index.html. */
export const NAV = [
  { to: '/overview', label: 'Overview', icon: 'dashboard' },
  { to: '/playground', label: 'Playground', icon: 'flask' },
  { to: '/engines', label: 'Engines', icon: 'blocks' },
  { to: '/tokens', label: 'Tokens', icon: 'keys' },
  { to: '/settings', label: 'Settings', icon: 'gear' },
]
