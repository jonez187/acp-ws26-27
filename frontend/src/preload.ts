import { fetchPlan } from './api/plan'
import { fetchToday } from './api/today'

/** Danach wird neu geladen. Inzwischen könnten Läufe dazugekommen sein. */
const MAX_AGE_MS = 5 * 60 * 1000

/** Lädt schon im Hintergrund, was die nächste Seite braucht. Sie erscheint dann sofort. */
function createPreload<T>(load: (signal: AbortSignal) => Promise<T>) {
  type Entry = { controller: AbortController; at: number; loading: Promise<T>; value: T | null }
  let entry: Entry | null = null

  function fresh(): Entry | null {
    return entry && Date.now() - entry.at < MAX_AGE_MS ? entry : null
  }

  function clear() {
    entry?.controller.abort()
    entry = null
  }

  return {
    clear,
    start() {
      clear()
      const controller = new AbortController()
      const started: Entry = {
        controller,
        at: Date.now(),
        loading: load(controller.signal),
        value: null,
      }
      entry = started
      started.loading.then(
        (value) => (started.value = value),
        // Dann lädt die Seite selbst und zeigt den Fehler.
        () => entry === started && clear(),
      )
    },
    /** Was schon da ist. */
    get: () => fresh()?.value ?? null,
    /** Auch, was gerade noch lädt. */
    loading: () => fresh()?.loading ?? null,
  }
}

/** Von "Heute" zur Planung und zurück (US-33). */
export const nextPlan = createPreload(fetchPlan)
export const nextToday = createPreload(fetchToday)
