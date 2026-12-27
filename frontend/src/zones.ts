import type { Zones } from './api/profile'

/** Namen der fünf Pulszonen, Zone 1 zuerst (US-22). */
export const ZONE_NAMES = ['Sehr locker', 'Locker', 'Tempo', 'Schwelle', 'Maximal'] as const

/** Farbe einer Zone, von ruhig (Zone 1) bis anstrengend (Zone 5), siehe index.css. */
export function zoneColor(index: number): string {
  return `var(--zone-${index + 1})`
}

/** Von und bis jeder Zone in Schlägen pro Minute. Zone 1 beginnt bei 0. */
export function zoneRanges(
  upper: readonly number[],
  maxHr: number,
): { low: number; high: number }[] {
  const highs = [...upper, maxHr]
  return highs.map((high, index) => ({ low: index === 0 ? 0 : highs[index - 1] + 1, high }))
}

/** "bis 119", "150–161" oder "ab 179", Schläge pro Minute. */
export function zoneRangeText(upper: readonly number[], index: number): string {
  if (index === 0) return `bis ${upper[0]}`
  if (index === upper.length) return `ab ${upper[index - 1] + 1}`
  return `${upper[index - 1] + 1}–${upper[index]}`
}

/** Zone eines Pulswerts, 0 bis 4. Wie im Backend zählt alles unter Zone 1 zu Zone 1. */
export function zoneOf(zones: Zones, hr: number): number {
  const index = zones.upper.findIndex((upper) => hr <= upper)
  return index === -1 ? 4 : index
}

/** Anteil einer Zone an der Zeit, gerundet auf ganze Prozent. */
export function zoneShares(seconds: readonly number[]): number[] {
  const total = seconds.reduce((sum, value) => sum + value, 0)
  return seconds.map((value) => (total > 0 ? Math.round((value / total) * 100) : 0))
}
