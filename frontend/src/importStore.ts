import { useSyncExternalStore } from 'react'
import { importFile, type ImportResult } from './api/activities'
import {
  fetchGarminRun,
  finishGarminFetch,
  GarminFetchError,
  planGarminFetch,
  type GarminFetchProblem,
  type GarminStatus,
} from './api/garmin'

export type ImportItem = {
  id: number
  /** Dateiname, beim Abruf aus Garmin „Garmin Connect“. */
  name: string
  /** null beim Abruf aus Garmin. */
  file: File | null
  /** Bei Läufen aus Garmin: Nummer und Startzeit, schon bevor sie geholt sind. */
  garmin?: { activityId: number; startTime: string }
  /** searching: Garmin wird nach neuen Läufen gefragt. */
  state: 'searching' | 'waiting' | 'uploading' | 'done'
  /** Bei Archiven ein Ergebnis pro enthaltener Datei. */
  results: ImportResult[]
}

/** Ausgang des letzten Abrufs aus Garmin. */
export type GarminOutcome =
  | { ok: true; status: GarminStatus }
  | { ok: false; problem: GarminFetchProblem; fetched: number }

export type ImportState = {
  running: boolean
  items: ImportItem[]
  finishedAt: Date | null
  /** Nur gesetzt, wenn das Ergebnis aus Garmin stammt. */
  garmin: GarminOutcome | null
  /** Steigt, sobald ein Import oder Abruf neue Läufe gebracht hat. Seiten laden dann neu. */
  version: number
}

// Der Import liegt außerhalb der Seite. So läuft er weiter und das Ergebnis
// bleibt sichtbar, auch wenn man zwischendurch die Seite wechselt.
let state: ImportState = {
  running: false,
  items: [],
  finishedAt: null,
  garmin: null,
  version: 0,
}
let nextId = 1
// Dateien, die während eines Abrufs aus Garmin dazukommen. Sie folgen danach.
let afterGarmin: File[] = []
const listeners = new Set<() => void>()

function update(change: Partial<ImportState>): void {
  state = { ...state, ...change }
  for (const listener of listeners) listener()
}

/** Zahl der neu importierten Läufe in diesen Einträgen. */
export function countImported(items: ImportItem[]): number {
  return items
    .flatMap((item) => item.results)
    .filter((result) => result.status === 'imported' || result.status === 'imported_with_note')
    .length
}

/** Nach dem Ende: Gab es Neues, laden die Seiten neu. */
function finish(change: Partial<ImportState>): void {
  const next = { ...state, ...change }
  const version = countImported(next.items) > 0 ? state.version + 1 : state.version
  update({ ...change, running: false, finishedAt: new Date(), version })
}

function updateItem(id: number, change: Partial<ImportItem>): void {
  update({ items: state.items.map((item) => (item.id === id ? { ...item, ...change } : item)) })
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useImport(): ImportState {
  return useSyncExternalStore(subscribe, () => state)
}

/** Blendet das Ergebnis aus. Ein laufender Import bleibt davon unberührt. */
export function dismissResults(): void {
  if (!state.running) update({ items: [], finishedAt: null, garmin: null })
}

/**
 * Stellt Dateien in die Warteschlange. Läuft bereits ein Import, werden sie
 * hinten angehängt, sonst beginnt ein neuer und ersetzt das letzte Ergebnis.
 */
function fileItem(file: File): ImportItem {
  return { id: nextId++, name: file.name, file, state: 'waiting', results: [] }
}

export function addFiles(files: File[]): void {
  if (files.length === 0) return
  if (state.running && state.items.some((item) => item.file === null)) {
    afterGarmin = [...afterGarmin, ...files]
    return
  }
  const added = files.map(fileItem)
  if (state.running) {
    update({ items: [...state.items, ...added] })
  } else {
    update({ running: true, items: added, finishedAt: null, garmin: null })
    void processQueue()
  }
}

/** Lädt die Dateien nacheinander hoch, jede mit eigenem Ergebnis. */
async function processQueue(): Promise<void> {
  let item = state.items.find((entry) => entry.state === 'waiting')
  while (item) {
    const { id, file } = item
    if (!file) break
    updateItem(id, { state: 'uploading' })
    updateItem(id, { state: 'done', results: await importFile(file) })
    item = state.items.find((entry) => entry.state === 'waiting')
  }
  finish({})
}

/** Holt neue Läufe aus Garmin Connect, einen nach dem anderen, jeder mit eigener Zeile. */
export async function fetchGarminRuns(): Promise<void> {
  if (state.running) return
  const searchId = nextId++
  update({
    running: true,
    items: [{ id: searchId, name: 'Garmin Connect', file: null, state: 'searching', results: [] }],
    finishedAt: null,
    garmin: null,
  })
  let garmin: GarminOutcome
  let fetched = 0
  try {
    const planned = await planGarminFetch()
    update({
      items: planned.map(
        (run): ImportItem => ({
          id: nextId++,
          name: 'Garmin Connect',
          file: null,
          garmin: { activityId: run.activity_id, startTime: run.start_time },
          state: 'waiting',
          results: [],
        }),
      ),
    })
    for (const item of state.items.filter((entry) => entry.garmin)) {
      updateItem(item.id, { state: 'uploading' })
      const results = await fetchGarminRun(item.garmin!.activityId)
      updateItem(item.id, { state: 'done', results })
      fetched++
    }
    garmin = { ok: true, status: await finishGarminFetch() }
  } catch (error) {
    const problem = error instanceof GarminFetchError ? error.problem : 'failed'
    garmin = { ok: false, problem, fetched }
  }
  // Was nicht geholt wurde, verschwindet. Es kommt beim nächsten Abruf.
  const done = state.items.filter((item) => item.state === 'done')
  const files = afterGarmin.map(fileItem)
  afterGarmin = []
  if (files.length > 0) {
    update({ items: [...done, ...files], garmin })
    void processQueue()
  } else {
    finish({ items: done, garmin })
  }
}
