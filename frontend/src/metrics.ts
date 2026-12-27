import type { Sample } from './api/activities'
import { formatDuration, formatNumber } from './format'

/** Verläufe auf der Detailseite (US-07). */
export type Metric = 'hr' | 'pace' | 'altitude' | 'cadence'

type MetricInfo = {
  label: string
  unit: string
  value: (sample: Sample) => number | null
  format: (value: number) => string
  /** Kleiner ist besser und steht oben, wie bei der Pace. */
  inverted: boolean
  /** Schritte, aus denen die Achse ihre Teilung wählt. */
  steps: number[]
  /** Kleinste Spanne der Achse, damit flache Läufe nicht wie Berge aussehen. */
  minSpan: number
  /** Kleinste Spanne im Diagramm. Größer, damit kleine Schwankungen auch klein aussehen. */
  chartSpan: number
  /** Farben von unten nach oben im Diagramm: ruhig bis anstrengend, tief bis hoch. */
  scale: [string, string, string]
  /** Eine einzige Farbe für die Kurve. Die Strecke nutzt weiter scale. */
  color?: string
}

// Puls: je anstrengender, desto wärmer, wie Rasen, Kreidegelb und Tartan.
const EFFORT_SCALE: [string, string, string] = ['#7fc8a9', '#f2c260', '#ff8a70']
// Pace: blau, je schneller, desto heller.
const PACE_SCALE: [string, string, string] = ['#2f6f9f', '#62b2ec', '#d6edff']
// Höhe: Erdtöne, vom Tal ins Helle.
const HEIGHT_SCALE: [string, string, string] = ['#a5865c', '#d0b48a', '#f3e8d4']
// Kadenz: eigene Farbe, denn mehr Schritte heißen nicht unbedingt mehr Anstrengung.
const CADENCE_SCALE: [string, string, string] = ['#8a7fd6', '#c2b3f5', '#f1eaff']

export const METRICS: Record<Metric, MetricInfo> = {
  hr: {
    label: 'Puls',
    unit: 'bpm',
    value: (sample) => sample.hr,
    format: (value) => String(Math.round(value)),
    inverted: false,
    steps: [5, 10, 20, 25, 50],
    minSpan: 20,
    chartSpan: 40,
    scale: EFFORT_SCALE,
  },
  pace: {
    label: 'Pace',
    unit: '/km',
    value: (sample) => sample.pace_s_per_km,
    format: formatDuration,
    inverted: true,
    steps: [10, 15, 20, 30, 60, 120, 300],
    minSpan: 60,
    chartSpan: 120,
    scale: PACE_SCALE,
    color: PACE_SCALE[1],
  },
  altitude: {
    label: 'Höhe',
    unit: 'm',
    value: (sample) => sample.altitude_m,
    format: (value) => formatNumber(Math.round(value)),
    inverted: false,
    steps: [1, 2, 5, 10, 20, 25, 50, 100, 200],
    minSpan: 20,
    chartSpan: 30,
    scale: HEIGHT_SCALE,
  },
  cadence: {
    label: 'Kadenz',
    unit: 'spm',
    value: (sample) => sample.cadence_spm,
    format: (value) => String(Math.round(value)),
    inverted: false,
    steps: [2, 5, 10, 20, 50],
    minSpan: 20,
    chartSpan: 40,
    scale: CADENCE_SCALE,
  },
}

export const METRIC_ORDER: Metric[] = ['hr', 'pace', 'altitude', 'cadence']

/** Verläufe, für die es Werte gibt. */
export function availableMetrics(samples: Sample[]): Metric[] {
  return METRIC_ORDER.filter((metric) =>
    samples.some((sample) => METRICS[metric].value(sample) !== null),
  )
}

/**
 * Wertebereich der Achse. Einzelne Ausreißer, etwa ein kurzes Stehen an der Ampel, sollen
 * den Rest nicht plattdrücken. Deshalb zählen die äußersten 2 % nicht.
 */
export function axisRange(values: number[], minSpan: number): [number, number] {
  const sorted = [...values].sort((a, b) => a - b)
  const low = sorted[Math.floor((sorted.length - 1) * 0.02)]
  const high = sorted[Math.ceil((sorted.length - 1) * 0.98)]
  const missing = Math.max(0, minSpan - (high - low))
  return [low - missing / 2, high + missing / 2]
}

/** Wertebereich eines Verlaufs, gemeinsam für Diagramm und Strecke. null ohne Werte. */
export function metricRange(samples: Sample[], metric: Metric): [number, number] | null {
  const known = samples
    .map(METRICS[metric].value)
    .filter((value): value is number => value !== null)
  return known.length < 2 ? null : axisRange(known, METRICS[metric].minSpan)
}

/**
 * Geglättete Werte für die Kurve: jeder Punkt im Mittel mit seinen Nachbarn, nahe zählen mehr.
 * width_m ist die Breite der Glockenkurve. Lücken bleiben Lücken.
 */
export function smoothed(
  samples: Sample[],
  values: (number | null)[],
  width_m: number,
): (number | null)[] {
  let from = 0
  return values.map((value, index) => {
    if (value === null) return null
    const here = samples[index].distance_m
    while (here - samples[from].distance_m > 3 * width_m) from++
    let sum = 0
    let weights = 0
    for (let near = from; near < samples.length; near++) {
      const away = samples[near].distance_m - here
      if (away > 3 * width_m) break
      const other = values[near]
      if (other === null) continue
      const weight = Math.exp(-0.5 * (away / width_m) ** 2)
      sum += weight * other
      weights += weight
    }
    return sum / weights
  })
}

/**
 * Wertebereich des Diagramms für die geglättete Kurve. Sie hat oben und unten Luft, nur sehr
 * weite Ausreißer, etwa Gehen in einer Pause, laufen aus dem Bild.
 */
export function chartRange(values: number[], minSpan: number): [number, number] {
  const [low, high] = axisRange(values, 0)
  const room = (high - low) * 0.25
  const bottom = Math.max(Math.min(...values), low - room)
  const top = Math.min(Math.max(...values), high + room)
  const missing = Math.max((top - bottom) * 0.12, minSpan - (top - bottom))
  return [bottom - missing / 2, top + missing / 2]
}

/** Gut lesbare Teilstriche innerhalb des Bereichs, etwa count viele. */
export function ticks(low: number, high: number, steps: number[], count = 4): number[] {
  const step = steps.find((candidate) => (high - low) / candidate <= count) ?? steps.at(-1)!
  const first = Math.ceil(low / step) * step
  const found = []
  for (let value = first; value <= high + 1e-9; value += step) found.push(value)
  return found
}

/** Index des Punkts, der einer Distanz am nächsten liegt. */
export function nearestIndex(samples: Sample[], distance: number): number {
  let low = 0
  let high = samples.length - 1
  while (low < high) {
    const middle = Math.floor((low + high) / 2)
    if (samples[middle].distance_m < distance) low = middle + 1
    else high = middle
  }
  if (low > 0 && distance - samples[low - 1].distance_m < samples[low].distance_m - distance) {
    return low - 1
  }
  return low
}

/** Lage eines Werts in der Farbskala: 0 unten im Diagramm, 1 oben. */
export function scaleShare(metric: Metric, value: number, [low, high]: [number, number]): number {
  const share = Math.min(Math.max((value - low) / (high - low), 0), 1)
  return METRICS[metric].inverted ? 1 - share : share
}

function mix(from: string, to: string, share: number): string {
  const channel = (hex: string, index: number) =>
    parseInt(hex.slice(1 + 2 * index, 3 + 2 * index), 16)
  const parts = [0, 1, 2].map((index) =>
    Math.round(channel(from, index) + (channel(to, index) - channel(from, index)) * share),
  )
  return `rgb(${parts.join(' ')})`
}

/** Farbe eines Werts, dieselbe wie an dieser Höhe im Diagramm. */
export function colorAt(metric: Metric, value: number, range: [number, number]): string {
  const [cool, middle, warm] = METRICS[metric].scale
  const share = scaleShare(metric, value, range)
  return share < 0.5 ? mix(cool, middle, share * 2) : mix(middle, warm, share * 2 - 1)
}
