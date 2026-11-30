import type { Activity } from './api/activities'

export type ActivityWeek = {
  /** Montag der Woche in Ortszeit. */
  monday: Date
  title: string
  runs: Activity[]
  distance_m: number
  moving_time_s: number
}

const dayFormat = new Intl.DateTimeFormat('de-DE', { day: 'numeric' })
const dayMonthFormat = new Intl.DateTimeFormat('de-DE', { day: 'numeric', month: 'long' })
const fullFormat = new Intl.DateTimeFormat('de-DE', {
  day: 'numeric',
  month: 'long',
  year: 'numeric',
})

function mondayOf(date: Date): Date {
  const daysSinceMonday = (date.getDay() + 6) % 7
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() - daysSinceMonday)
}

function addDays(date: Date, days: number): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days)
}

function weekTitle(monday: Date, now: Date): string {
  const thisMonday = mondayOf(now)
  if (monday.getTime() === thisMonday.getTime()) return 'Diese Woche'
  if (monday.getTime() === addDays(thisMonday, -7).getTime()) return 'Letzte Woche'

  const sunday = addDays(monday, 6)
  // Die Jahreszahl steht nur dort, wo sie nicht selbstverständlich ist.
  const end = sunday.getFullYear() === now.getFullYear() ? dayMonthFormat : fullFormat
  const start =
    monday.getFullYear() !== sunday.getFullYear()
      ? fullFormat
      : monday.getMonth() === sunday.getMonth()
        ? dayFormat
        : dayMonthFormat
  // dayFormat liefert je nach Browser "23" oder "23.", daher der Punkt von Hand.
  const startText = start.format(monday).replace(/^(\d+)$/, '$1.')
  return `${startText} bis ${end.format(sunday)}`
}

/** Fasst Läufe nach Kalenderwochen zusammen. Die Reihenfolge der Läufe bleibt erhalten. */
export function groupByWeek(runs: Activity[], now: Date): ActivityWeek[] {
  const weeks = new Map<number, ActivityWeek>()
  for (const run of runs) {
    const monday = mondayOf(new Date(run.start_time))
    const week = weeks.get(monday.getTime()) ?? {
      monday,
      title: weekTitle(monday, now),
      runs: [],
      distance_m: 0,
      moving_time_s: 0,
    }
    week.runs.push(run)
    week.distance_m += run.distance_m
    week.moving_time_s += run.moving_time_s
    weeks.set(monday.getTime(), week)
  }
  return [...weeks.values()]
}

/** Name für Läufe, die keinen haben. */
export function nameByTimeOfDay(startTime: string): string {
  const hour = new Date(startTime).getHours()
  if (hour >= 5 && hour < 10) return 'Lauf am Morgen'
  if (hour >= 10 && hour < 12) return 'Lauf am Vormittag'
  if (hour >= 12 && hour < 14) return 'Lauf am Mittag'
  if (hour >= 14 && hour < 18) return 'Lauf am Nachmittag'
  if (hour >= 18 && hour < 22) return 'Lauf am Abend'
  return 'Lauf in der Nacht'
}
