import { useSyncExternalStore } from 'react'

/** Seiten der Anwendung in der Reihenfolge der Navigation. */
export const NAV_ITEMS = [
  { route: 'profil', label: 'Profil' },
  { route: 'import', label: 'Import' },
  { route: 'dashboard', label: 'Dashboard' },
  { route: 'coach', label: 'Coach' },
] as const

export type Route = 'start' | (typeof NAV_ITEMS)[number]['route']

export function hrefFor(route: Route): string {
  return route === 'start' ? '#/' : `#/${route}`
}

export function navigateTo(route: Route): void {
  window.location.hash = hrefFor(route)
}

export function currentRoute(): Route {
  const name = window.location.hash.replace(/^#\/?/, '')
  return NAV_ITEMS.find((item) => item.route === name)?.route ?? 'start'
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

/** Aktuelle Seite anhand der URL (z. B. /#/profil), ohne Router-Bibliothek. */
export function useRoute(): Route {
  return useSyncExternalStore(subscribe, currentRoute)
}
