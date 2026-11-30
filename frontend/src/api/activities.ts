import { requestJson } from './client'

export type ImportStatus = 'imported' | 'imported_with_note' | 'skipped' | 'error'

export type ImportResult = {
  filename: string
  status: ImportStatus
  message: string
  start_time: string | null
  distance_m: number | null
  moving_time_s: number | null
  /** Die zugehörigen gespeicherten Läufe, auch wenn sie schon vorhanden waren. */
  activity_ids: number[]
}

export type Activity = {
  id: number
  /** null bei Läufen, die importiert wurden, bevor der Name gespeichert wurde. */
  source_filename: string | null
  /** Selbst vergebener Name, sonst der aus der Datei. */
  title: string | null
  start_time: string
  distance_m: number
  distance_estimated: boolean
  moving_time_s: number
  elapsed_time_s: number
  avg_pace_s_per_km: number
  avg_hr: number | null
  /** Streckenform in einem Quadrat von 100 x 100. Leer oder null: keine. */
  route: [number, number][] | null
}

function failed(file: File, message: string): ImportResult[] {
  return [
    {
      filename: file.name,
      status: 'error',
      message,
      start_time: null,
      distance_m: null,
      moving_time_s: null,
      activity_ids: [],
    },
  ]
}

/**
 * Importiert eine Datei. Auch Netzwerkfehler werden als Ergebnis zurückgegeben,
 * damit eine fehlgeschlagene Datei die übrigen nicht abbricht.
 */
export async function importFile(file: File): Promise<ImportResult[]> {
  let content: ArrayBuffer
  try {
    content = await file.arrayBuffer()
  } catch {
    // Passiert z. B., wenn ein Ordner auf die Fläche gezogen wurde.
    return failed(file, 'Die Datei konnte nicht gelesen werden. Ordner sind nicht möglich.')
  }

  try {
    return await requestJson<ImportResult[]>(
      `/api/activities/import?filename=${encodeURIComponent(file.name)}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: content,
      },
    )
  } catch {
    return failed(file, 'Upload fehlgeschlagen. Läuft das Backend, und ist die Datei unter 200 MB?')
  }
}

/** Alle gespeicherten Läufe, die neuesten zuerst. */
export function fetchActivities(signal: AbortSignal): Promise<Activity[]> {
  return requestJson<Activity[]>('/api/activities', { signal })
}

/** Ändert den Namen. Ein leerer Name stellt den aus der Datei wieder her. */
export function renameActivity(id: number, title: string): Promise<Activity> {
  return requestJson<Activity>(`/api/activities/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
}
