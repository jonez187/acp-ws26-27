import { useSyncExternalStore } from 'react'

/** Hauptseiten in der Reihenfolge der Navigation. */
export const NAV_ITEMS = [
  { route: 'heute', label: 'Heute' },
  { route: 'aktivitaeten', label: 'Aktivitäten' },
  { route: 'fortschritt', label: 'Fortschritt' },
] as const

export type Route = (typeof NAV_ITEMS)[number]['route'] | 'import' | 'profil'

const ROUTES: Route[] = [...NAV_ITEMS.map((item) => item.route), 'import', 'profil']

export const START_ROUTE: Route = 'heute'

/** Mit section führt der Link zu einem Abschnitt der Seite, z. B. #/profil/ki. */
export function hrefFor(route: Route, section?: string): string {
  return section ? `#/${route}/${section}` : `#/${route}`
}

/**
 * Ein Lauf im Detail, z. B. #/aktivitaeten/12 (US-07). Mit from führt "Zurück" dorthin statt
 * zu allen Aktivitäten, z. B. #/aktivitaeten/12/fortschritt.
 */
export function activityHref(id: number, from?: 'fortschritt' | 'heute'): string {
  return hrefFor('aktivitaeten', from ? `${id}/${from}` : String(id))
}

/** Die nächsten 7 Tage planen (US-33). Mit day ist der Tag schon ausgewählt. */
export function planHref(day?: string): string {
  return hrefFor('heute', day ? `planen/${day}` : 'planen')
}

/** Der Tag aus planHref. */
export function plannedDay(): string | undefined {
  return hashParts()[2] || undefined
}

let wasPlanning = false

export function rememberPlanning(): void {
  wasPlanning = true
}

/** Ob man gerade von der Planung kommt. Gilt einmal. */
export function takePlanning(): boolean {
  const result = wasPlanning
  wasPlanning = false
  return result
}

/** Von wo ein Lauf geöffnet wurde, siehe activityHref. */
export function openedFrom(): string | undefined {
  return hashParts()[2] || undefined
}

export function navigateTo(route: Route): void {
  window.location.hash = hrefFor(route)
}

function hashParts(): string[] {
  return window.location.hash.replace(/^#\/?/, '').split('/')
}

export function currentRoute(): Route {
  const [name] = hashParts()
  return ROUTES.find((route) => route === name) ?? START_ROUTE
}

/** Abschnitt aus der URL, z. B. "ki" bei #/profil/ki. */
export function currentSection(): string | undefined {
  return hashParts()[1] || undefined
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

/** Aktuelle Seite anhand der URL (z. B. /#/profil), ohne Router-Bibliothek. */
export function useRoute(): Route {
  return useSyncExternalStore(subscribe, currentRoute)
}

/** Abschnitt aus der URL, neu bei jedem Wechsel, auch innerhalb einer Seite. */
export function useSection(): string | undefined {
  return useSyncExternalStore(subscribe, currentSection)
}
