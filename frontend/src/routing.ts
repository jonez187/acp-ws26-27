import { useSyncExternalStore } from 'react'

/** Hauptseiten in der Reihenfolge der Navigation. */
export const NAV_ITEMS = [
  { route: 'heute', label: 'Heute' },
  { route: 'aktivitaeten', label: 'Aktivitäten' },
  { route: 'fortschritt', label: 'Fortschritt' },
] as const

export type Route = (typeof NAV_ITEMS)[number]['route'] | 'import' | 'profil'

const ROUTES: Route[] = [...NAV_ITEMS.map((item) => item.route), 'import', 'profil']

/** Sobald es den Coach gibt (US-09), startet die App mit "heute". */
export const START_ROUTE: Route = 'aktivitaeten'

export function hrefFor(route: Route): string {
  return `#/${route}`
}

export function navigateTo(route: Route): void {
  window.location.hash = hrefFor(route)
}

export function currentRoute(): Route {
  const name = window.location.hash.replace(/^#\/?/, '')
  return ROUTES.find((route) => route === name) ?? START_ROUTE
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

/** Aktuelle Seite anhand der URL (z. B. /#/profil), ohne Router-Bibliothek. */
export function useRoute(): Route {
  return useSyncExternalStore(subscribe, currentRoute)
}
