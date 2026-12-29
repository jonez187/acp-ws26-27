import { request, requestJson } from './client'
import type { Zones } from './profile'
import type { BestDistance } from './progress'
import type { Intervals, RunKind } from './today'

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
  /** Höhenmeter bergauf, null ohne Höhe. */
  elevation_gain_m: number | null
  /** Streckenform in einem Quadrat von 100 x 100. Leer oder null: keine. */
  route: [number, number][] | null
  /**
   * Gehört die Aufzeichnung zu einer Einheit aus mehreren, etwa mit getrenntem Ein- und
   * Auslaufen: die id der wichtigsten. Sonst null.
   */
  session_id?: number | null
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
    return failed(file, 'Upload fehlgeschlagen. Die Datei darf höchstens 200 MB groß sein. Sonst versuch es gleich noch einmal.')
  }
}

/** Alle gespeicherten Läufe, die neuesten zuerst. */
export function fetchActivities(signal: AbortSignal): Promise<Activity[]> {
  return requestJson<Activity[]>('/api/activities', { signal })
}

/** Löscht einen Lauf samt Messpunkten (US-12). */
export function deleteActivity(id: number): Promise<void> {
  return request(`/api/activities/${id}`, { method: 'DELETE' })
}

/** Ändert den Namen. Ein leerer Name stellt den aus der Datei wieder her. */
export function renameActivity(id: number, title: string): Promise<Activity> {
  return requestJson<Activity>(`/api/activities/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
}

/** Ein Punkt der Verläufe. Was die Datei nicht enthält, ist null. */
export type Sample = {
  distance_m: number
  /** Zeit seit dem Start ohne Pausen. */
  moving_time_s: number
  hr: number | null
  /** null beim Gehen oder Stehen. */
  pace_s_per_km: number | null
  altitude_m: number | null
  /** Schritte pro Minute. */
  cadence_spm: number | null
  /** Lage in der Strecke, siehe ActivityDetail.route_size. */
  x: number | null
  y: number | null
  /** Nur für die echte Karte (US-19). */
  lat: number | null
  lon: number | null
}

export type SegmentKind = 'warmup' | 'work' | 'rest' | 'cooldown' | 'lap'

/** Ein Kilometer oder ein Abschnitt nach den Runden der Uhr. */
export type Segment = {
  distance_m: number
  moving_time_s: number
  pace_s_per_km: number
  avg_hr: number | null
  /** Höhe am Ende minus Höhe am Anfang. */
  elevation_m: number | null
  avg_cadence_spm: number | null
  kind: SegmentKind | null
}

export type Pause = { distance_m: number; duration_s: number }

/** Schnellster Abschnitt eines Laufs über eine Distanz (US-23). */
export type RunBest = {
  distance: BestDistance
  seconds: number
  /** Wo der Abschnitt im Lauf beginnt und wie lang er ist. */
  start_m: number
  distance_m: number
  /** 1 bis 3, wenn die Zeit zu den drei besten gehört. */
  rank: number | null
  /** Bei einer Bestzeit: wie viel schneller als die davor, null bei der ersten. */
  improvement_s: number | null
}

export type ActivityDetail = {
  activity: Activity
  kind: RunKind
  intervals: Intervals | null
  /** Alle Aufzeichnungen der Einheit, die älteste zuerst. Leer, wenn der Lauf allein steht. */
  session_parts: Activity[]
  samples: Sample[]
  /** Breite und Höhe der Strecke, die längere Seite ist 100. null ohne GPS. */
  route_size: [number, number] | null
  splits: Segment[]
  /** null, wenn die Runden der Uhr nichts anderes zeigen als die Splits. */
  segments: Segment[] | null
  pauses: Pause[]
  max_hr: number | null
  /** Schritte pro Minute. */
  avg_cadence_spm: number | null
  /** Von der Uhr, wenn sie es gemessen hat, sonst aus der Höhe der Messpunkte. */
  elevation_gain_m: number | null
  elevation_loss_m: number | null
  /** Die geltenden Pulszonen (US-22), null ohne maximalen Puls und eigene Zonen. */
  zones: Zones | null
  /** Sekunden pro Zone, Zone 1 zuerst. null ohne Zonen oder ohne Puls. */
  zone_seconds: number[] | null
  /** Die schnellsten Abschnitte dieses Laufs, die kürzeste Distanz zuerst. */
  best_times: RunBest[]
}

/** Ein Lauf im Detail (US-07). Wirft auch, wenn es ihn nicht gibt. */
export function fetchActivity(id: number, signal: AbortSignal): Promise<ActivityDetail> {
  return requestJson<ActivityDetail>(`/api/activities/${id}`, { signal })
}
