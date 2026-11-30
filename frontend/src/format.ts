const dateFormat = new Intl.DateTimeFormat('de-DE', { dateStyle: 'short' })
const longDateFormat = new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium' })
const dateTimeFormat = new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium', timeStyle: 'short' })
const kilometerFormat = new Intl.NumberFormat('de-DE', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
})

/** Kurz für Tabellen: "28.11.26" */
export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso))
}

/** "28.11.2026" */
export function formatLongDate(iso: string): string {
  return longDateFormat.format(new Date(iso))
}

export function formatDateTime(date: Date): string {
  return dateTimeFormat.format(date)
}

export function formatDistance(meters: number): string {
  return `${kilometerFormat.format(meters / 1000)} km`
}

/** 2290 → "38:10", 6158 → "1:42:38" */
export function formatDuration(seconds: number): string {
  const total = Math.round(seconds)
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const rest = String(total % 60).padStart(2, '0')
  return hours > 0 ? `${hours}:${String(minutes).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`
}
