/** Die echte Karte unter der Strecke (US-19). Sie ist freiwillig und zuerst aus. */

/**
 * Kacheln von OpenStreetMap, siehe https://operations.osmfoundation.org/policies/tiles/. Es
 * werden nur die sichtbaren geladen, und die Quelle steht immer auf der Karte.
 */
export const TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
export const TILE_SOURCE =
  '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">' +
  '© OpenStreetMap</a>'
export const TILE_MAX_ZOOM = 19

/** Steht im Profil und vor dem ersten Laden. */
export const MAP_NOTE =
  'OpenStreetMap sieht dabei deine IP-Adresse und die Gegend deines Laufs.'

const ALLOWED_KEY = 'map-allowed'
// Falls der Browser nichts speichert, gilt die Wahl bis zum Neuladen.
let isAllowed = false

/** Ob Kacheln geladen werden dürfen. Gilt für diesen Browser, denn er lädt sie. */
export function isMapAllowed(): boolean {
  try {
    return localStorage.getItem(ALLOWED_KEY) === 'yes'
  } catch {
    return isAllowed
  }
}

export function setMapAllowed(allowed: boolean) {
  isAllowed = allowed
  try {
    if (allowed) localStorage.setItem(ALLOWED_KEY, 'yes')
    else localStorage.removeItem(ALLOWED_KEY)
  } catch {
    // Siehe isAllowed.
  }
}
