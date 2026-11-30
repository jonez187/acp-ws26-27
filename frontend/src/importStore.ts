import { useSyncExternalStore } from 'react'
import { importFile, type ImportResult } from './api/activities'

export type ImportItem = {
  id: number
  file: File
  state: 'waiting' | 'uploading' | 'done'
  /** Bei Archiven ein Ergebnis pro enthaltener Datei. */
  results: ImportResult[]
}

export type ImportState = {
  running: boolean
  items: ImportItem[]
  finishedAt: Date | null
}

// Der Import liegt außerhalb der Seite. So läuft er weiter und das Ergebnis
// bleibt sichtbar, auch wenn man zwischendurch die Seite wechselt.
let state: ImportState = { running: false, items: [], finishedAt: null }
let nextId = 1
const listeners = new Set<() => void>()

function update(change: Partial<ImportState>): void {
  state = { ...state, ...change }
  for (const listener of listeners) listener()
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
  if (!state.running) update({ items: [], finishedAt: null })
}

/**
 * Stellt Dateien in die Warteschlange. Läuft bereits ein Import, werden sie
 * hinten angehängt, sonst beginnt ein neuer und ersetzt das letzte Ergebnis.
 */
export function addFiles(files: File[]): void {
  if (files.length === 0) return
  const added = files.map((file): ImportItem => ({
    id: nextId++,
    file,
    state: 'waiting',
    results: [],
  }))
  if (state.running) {
    update({ items: [...state.items, ...added] })
  } else {
    update({ running: true, items: added, finishedAt: null })
    void processQueue()
  }
}

/** Lädt die Dateien nacheinander hoch, jede mit eigenem Ergebnis. */
async function processQueue(): Promise<void> {
  let item = state.items.find((entry) => entry.state === 'waiting')
  while (item) {
    const { id, file } = item
    updateItem(id, { state: 'uploading' })
    updateItem(id, { state: 'done', results: await importFile(file) })
    item = state.items.find((entry) => entry.state === 'waiting')
  }
  update({ running: false, finishedAt: new Date() })
}
