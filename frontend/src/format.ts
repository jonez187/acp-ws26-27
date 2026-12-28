const dateFormat = new Intl.DateTimeFormat('de-DE', { dateStyle: 'short' })
const longDateFormat = new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium' })
const dateTimeFormat = new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium', timeStyle: 'short' })
const kilometerFormat = new Intl.NumberFormat('de-DE', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
})

const numberFormat = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 1 })
const weekdayFormat = new Intl.DateTimeFormat('de-DE', { weekday: 'long' })
const timeFormat = new Intl.DateTimeFormat('de-DE', { hour: 'numeric', minute: '2-digit' })
const dayMonthFormat = new Intl.DateTimeFormat('de-DE', { day: '2-digit', month: '2-digit' })

const shortWeekdayFormat = new Intl.DateTimeFormat('de-DE', { weekday: 'short' })
const longDayFormat = new Intl.DateTimeFormat('de-DE', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
})

/** Einzelne Teile statt new Date(day), das wäre UTC und könnte den Tag verschieben. */
function parseDay(day: string): Date {
  const [year, month, date] = day.split('-').map(Number)
  return new Date(year, month - 1, date)
}

/** "2026-12-01" → "Di" */
export function formatShortWeekday(day: string): string {
  return shortWeekdayFormat.format(parseDay(day)).replace('.', '')
}

/** "2026-12-01" → "Dez" */
export function formatMonthShort(day: string): string {
  return parseDay(day).toLocaleDateString('de-DE', { month: 'short' }).slice(0, 3)
}

/** "2026-12-01" → "Di, 01.12." */
export function formatShortDay(day: string): string {
  return `${formatShortWeekday(day)}, ${dayMonthFormat.format(parseDay(day))}`.replace(/\.?$/, '.')
}

/** "2026-12-01" → "1.12.", so wie in den Texten der Regeln */
export function formatDayMonth(day: string): string {
  const [, month, date] = day.split('-').map(Number)
  return `${date}.${month}.`
}

/** "2026-12-01" → "Dienstag, 1. Dezember" */
export function formatLongDay(day: string): string {
  return longDayFormat.format(parseDay(day))
}

/** "2026-12-01" → "Dienstag" */
export function formatWeekdayOnly(day: string): string {
  return weekdayFormat.format(parseDay(day))
}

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

/** 33.25 → "33,3" */
export function formatNumber(value: number): string {
  return numberFormat.format(value)
}

/** 332 → "5:32 /km" */
export function formatPace(secondsPerKm: number): string {
  return `${formatDuration(secondsPerKm)} /km`
}

/** "Samstag, 28.11." */
export function formatWeekday(iso: string): string {
  const date = new Date(iso)
  return `${weekdayFormat.format(date)}, ${dayMonthFormat.format(date)}`.replace(/\.?$/, '.')
}

/** "Samstag, 28.11., 11:17 Uhr" */
export function formatWeekdayTime(iso: string): string {
  return `${formatWeekday(iso)}, ${timeFormat.format(new Date(iso))} Uhr`
}

/** "11:17 Uhr" */
export function formatTime(iso: string): string {
  return `${timeFormat.format(new Date(iso))} Uhr`
}

/** Unter einer Stunde "38:10 min", sonst "1:27 h" */
export function formatDurationShort(seconds: number): string {
  return Math.round(seconds) < 3600 ? `${formatDuration(seconds)} min` : formatHours(seconds)
}

/** 12000 → "3:20 h", auf Minuten gerundet */
export function formatHours(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  return `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')} h`
}

/** "2026-11-30" (Montag) → "30.11. – 06.12." */
export function formatWeekRange(start: string): string {
  const monday = parseDay(start)
  const sunday = new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6)
  return `${dayMonthFormat.format(monday)} – ${dayMonthFormat.format(sunday)}`
}

const preciseKilometerFormat = new Intl.NumberFormat('de-DE', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

/** 8204 → "8,20", ohne Einheit */
export function formatKilometers(meters: number): string {
  return preciseKilometerFormat.format(meters / 1000)
}
