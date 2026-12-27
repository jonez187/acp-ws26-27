import type { Sample } from './api/activities'
import { colorAt, metricRange, METRICS, type Metric } from './metrics'

const CHALK = '#f4f1e8'
const NO_VALUE = '#6f9c8f'

/** Punkte der Strecke, also alle mit GPS. */
export function routePoints(samples: Sample[]): Sample[] {
  return samples.filter((sample) => sample.x !== null && sample.y !== null)
}

/** Farbe jedes Punkts wie im gewählten Verlauf. Ohne Werte bleibt die Strecke kreideweiß. */
export function routeColor(
  points: Sample[],
  metric: Metric | undefined,
): (sample: Sample) => string {
  const range = metric ? metricRange(points, metric) : null
  if (!metric || !range) return () => CHALK
  return (sample) => {
    const value = METRICS[metric].value(sample)
    return value === null ? NO_VALUE : colorAt(metric, value, range)
  }
}

/** Ob ein Punkt blass ist: neben dem hervorgehobenen Abschnitt oder noch nicht erreicht. */
export function isRouteFaded(
  sample: Sample,
  cursor: number | null,
  highlight: [number, number] | null,
): boolean {
  return highlight
    ? sample.distance_m < highlight[0] || sample.distance_m > highlight[1]
    : cursor !== null && sample.distance_m > cursor
}
