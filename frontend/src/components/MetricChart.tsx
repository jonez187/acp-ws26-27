import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react'
import type { Pause, Sample } from '../api/activities'
import type { Zones } from '../api/profile'
import { formatDuration, formatNumber } from '../format'
import {
  chartRange,
  colorAt,
  metricRange,
  METRICS,
  nearestIndex,
  smoothed,
  ticks,
  type Metric,
} from '../metrics'
import { zoneColor, zoneOf } from '../zones'

type Props = {
  samples: Sample[]
  pauses: Pause[]
  metric: Metric
  /** Durchschnitt des Laufs, null wenn er nichts sagt, wie bei der Höhe. */
  average: number | null
  /** Nur bei der Höhe: Höhenmeter bergauf, sie stehen statt eines Durchschnitts da. */
  climb?: number | null
  /** Distanz, an der Diagramm und Strecke gerade stehen. */
  cursor: number | null
  /** Hervorgehobener Abschnitt, z. B. ein Kilometer aus den Splits. */
  highlight: [number, number] | null
  onCursor: (distance: number | null) => void
  /** Nur beim Puls: Kurve in den Farben der Pulszonen statt im Verlauf (US-22). */
  zones?: Zones | null
}

const HEIGHT = 230
const MARGIN = { top: 8, right: 18, bottom: 34, left: 46 }
/** So viele Pixel glättet die Kurve. Auf dem Handy ist das mehr Strecke, also ruhiger. */
const SMOOTH_PX = 3
/** Darunter ist über der Kurve kein Platz für Distanz und Zeit. */
const NARROW = 290
/** So hoch sind die Striche für Pausen auf der Grundlinie. */
const PAUSE_HEIGHT = 7
const KILOMETER_STEPS = [0.5, 1, 2, 5, 10, 20, 50]

function clamp(value: number, low: number, high: number): number {
  return Math.min(Math.max(value, low), high)
}

/**
 * Geglätteter Verlauf eines Werts über die Distanz, ohne Diagramm-Bibliothek (US-07). Mit
 * Maus, Finger oder Pfeiltasten lässt sich der Lauf abfahren: Der Wert steht über der Kurve,
 * wo ihn kein Finger verdeckt, und die Strecke zeigt dieselbe Stelle.
 */
function MetricChart({
  samples,
  pauses,
  metric,
  average,
  climb = null,
  cursor,
  highlight,
  onCursor,
  zones,
}: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(640)
  const summaryId = useId()
  const gradientId = useId()
  const fadeId = useId()

  useEffect(() => {
    const element = box.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const info = METRICS[metric]
  const total = samples.at(-1)?.distance_m ?? 0
  const plotWidth = Math.max(width - MARGIN.left - MARGIN.right, 10)
  const values = useMemo(
    () => smoothed(samples, samples.map(info.value), Math.max((total / plotWidth) * SMOOTH_PX, 1)),
    [samples, info, total, plotWidth],
  )
  const known = values.filter((value): value is number => value !== null)
  // Die Farben gelten für denselben Bereich wie auf der Strecke, das Diagramm zeigt etwas mehr.
  const colors = metricRange(samples, metric)
  if (total <= 0 || !colors) return null

  const [low, high] = chartRange(known, info.chartSpan)
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom
  const bottom = MARGIN.top + plotHeight
  const xOf = (distance: number) => MARGIN.left + (distance / total) * plotWidth
  const yOf = (value: number) => {
    const share = (clamp(value, low, high) - low) / (high - low)
    return MARGIN.top + (info.inverted ? share : 1 - share) * plotHeight
  }

  // Lücken, wo es keinen Wert gibt, z. B. beim Gehen keine Pace.
  let line = ''
  let area = ''
  let part: [number, number][] = []
  const closePart = () => {
    if (part.length > 1) {
      line += `M${part.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join('L')}`
      area += `M${part[0][0].toFixed(1)},${bottom}L${part
        .map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`)
        .join('L')}L${part.at(-1)![0].toFixed(1)},${bottom}Z`
    }
    part = []
  }
  samples.forEach((sample, index) => {
    const value = values[index]
    if (value === null) closePart()
    else part.push([xOf(sample.distance_m), yOf(value)])
  })
  closePart()

  const yTicks = ticks(low, high, info.steps)
  const xTickCount = Math.min(8, Math.floor(plotWidth / 45))
  const xTicks = ticks(0, total / 1000, KILOMETER_STEPS, xTickCount)

  const index = cursor === null ? null : nearestIndex(samples, cursor)
  const current = index === null ? null : samples[index]
  // Der Punkt liegt auf der Kurve, daneben steht der gemessene Wert.
  const currentValue = current && info.value(current)
  const currentY = index === null ? null : values[index]
  const cursorX = current ? xOf(current.distance_m) : 0

  function distanceAt(event: PointerEvent<SVGSVGElement>): number {
    const left = event.currentTarget.getBoundingClientRect().left
    return clamp((event.clientX - left - MARGIN.left) / plotWidth, 0, 1) * total
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const step = (event.shiftKey ? 0.1 : 0.01) * total
    const from = cursor ?? 0
    const next: Record<string, number | null> = {
      ArrowRight: clamp(from + step, 0, total),
      ArrowLeft: clamp(from - step, 0, total),
      Home: 0,
      End: total,
      Escape: null,
    }
    if (!(event.key in next)) return
    event.preventDefault()
    onCursor(next[event.key])
  }

  // Farbe an der Stelle des Cursors: Zone, feste Farbe oder Verlauf.
  const pointColor = (value: number) =>
    zones ? zoneColor(zoneOf(zones, value)) : (info.color ?? colorAt(metric, value, colors))
  // Harte Übergänge an den Zonengrenzen, von unten (0) nach oben (1).
  const offsetOf = (value: number) => (bottom - yOf(value)) / plotHeight
  const zoneStops = zones
    ? [0, 1, 2, 3, 4].flatMap((index) => [
        { offset: index === 0 ? 0 : offsetOf(zones.upper[index - 1]), index },
        { offset: index === 4 ? 1 : offsetOf(zones.upper[index]), index },
      ])
    : []

  const zoneBands = zones
    ? [low, ...zones.upper, high].flatMap((from, index, bounds) => {
        const to = Math.min(bounds[index + 1] ?? low, high)
        return index < 5 && to > Math.max(from, low)
          ? [{ index, from: Math.max(from, low), to }]
          : []
      })
    : []
  const averageY = average !== null && average > low && average < high ? yOf(average) : null

  const lowest = Math.min(...known)
  const highest = Math.max(...known)
  const [best, worst] = info.inverted ? [lowest, highest] : [highest, lowest]

  return (
    <div
      ref={box}
      className="metric-chart"
      tabIndex={0}
      role="group"
      aria-label={`${info.label} über die Strecke. Mit den Pfeiltasten durchgehen.`}
      aria-describedby={summaryId}
      onKeyDown={onKeyDown}
      onBlur={() => onCursor(null)}
    >
      <p id={summaryId} className="visually-hidden">
        {info.label} zwischen {info.format(worst)} und {info.format(best)} {info.unit}.
        {climb !== null && ` ${formatNumber(climb)} Höhenmeter bergauf.`}
      </p>
      <p className="metric-readout">
        {current ? (
          <>
            <span>
              {currentValue === null ? (
                'kein Wert'
              ) : (
                <>
                  <span
                    className="metric-swatch"
                    style={{ background: pointColor(currentValue) }}
                  />
                  <strong>{info.format(currentValue)}</strong> {info.unit}
                  {zones && `, Zone ${zoneOf(zones, currentValue) + 1}`}
                </>
              )}
            </span>
            <span className="metric-where">
              {formatNumber(current.distance_m / 1000)} km
              {width >= NARROW && ` · ${formatDuration(current.moving_time_s)}`}
            </span>
          </>
        ) : climb !== null ? (
          <span>
            <strong>{formatNumber(climb)}</strong> Höhenmeter
          </span>
        ) : (
          <span>
            {average === null ? (
              <strong>
                {info.format(worst)}–{info.format(best)}
              </strong>
            ) : (
              <>
                Ø <strong>{info.format(average)}</strong>
              </>
            )}{' '}
            {info.unit}
          </span>
        )}
      </p>
      <svg
        width={width}
        height={HEIGHT}
        aria-hidden="true"
        onPointerMove={(event) => onCursor(distanceAt(event))}
        onPointerDown={(event) => onCursor(distanceAt(event))}
        onPointerLeave={(event) => {
          if (event.pointerType === 'mouse') onCursor(null)
        }}
      >
        <defs>
          {/* Unten ruhig, oben anstrengend: Die Farbe sagt dasselbe wie die Höhe. */}
          <linearGradient
            id={gradientId}
            gradientUnits="userSpaceOnUse"
            x1="0"
            x2="0"
            y1={zones ? bottom : yOf(info.inverted ? colors[1] : colors[0])}
            y2={zones ? MARGIN.top : yOf(info.inverted ? colors[0] : colors[1])}
          >
            {zones
              ? zoneStops.map((stop, index) => (
                  <stop
                    key={index}
                    offset={stop.offset}
                    style={{ stopColor: zoneColor(stop.index) }}
                  />
                ))
              : info.scale.map((color, index) => (
                  <stop key={color} offset={index / 2} stopColor={info.color ?? color} />
                ))}
          </linearGradient>
          {/* Die Fläche läuft nach unten aus, damit die Kurve vorne steht. */}
          <linearGradient id={`${fadeId}-fill`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity="0.32" />
            <stop offset="1" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
          <mask id={fadeId} maskUnits="userSpaceOnUse" x="0" y="0" width={width} height={HEIGHT}>
            <rect
              x={MARGIN.left}
              y={MARGIN.top}
              width={plotWidth}
              height={plotHeight}
              fill={`url(#${fadeId}-fill)`}
            />
          </mask>
        </defs>
        {highlight && (
          <rect
            className="metric-range"
            x={xOf(highlight[0])}
            y={MARGIN.top}
            width={Math.max(xOf(highlight[1]) - xOf(highlight[0]), 2)}
            height={plotHeight}
          />
        )}
        {yTicks.map((value) => (
          <g key={value} className="metric-grid">
            <line x1={MARGIN.left} x2={MARGIN.left + plotWidth} y1={yOf(value)} y2={yOf(value)} />
            <text x={MARGIN.left - 12} y={yOf(value)} dy="0.32em" textAnchor="end">
              {info.format(value)}
            </text>
          </g>
        ))}
        {xTicks.map((kilometers) => (
          <text
            key={kilometers}
            className="metric-axis"
            x={xOf(kilometers * 1000)}
            y={HEIGHT - 8}
            textAnchor={kilometers === 0 ? 'start' : 'middle'}
          >
            {kilometers === 0 ? '0 km' : formatNumber(kilometers)}
          </text>
        ))}
        {/* Welche Höhe zu welcher Zone gehört, als schmale Leiste an der Achse. */}
        {zoneBands.map((band) => (
          <rect
            key={band.index}
            x={MARGIN.left - 6}
            y={yOf(band.to)}
            width="4"
            height={Math.max(yOf(band.from) - yOf(band.to) - 1, 0)}
            rx="1.5"
            style={{ fill: zoneColor(band.index) }}
          />
        ))}
        <line
          className="metric-base"
          x1={MARGIN.left}
          x2={MARGIN.left + plotWidth}
          y1={bottom}
          y2={bottom}
        />
        {averageY !== null && (
          <g className="metric-average">
            <line x1={MARGIN.left} x2={MARGIN.left + plotWidth} y1={averageY} y2={averageY} />
            <text x={MARGIN.left + plotWidth + 5} y={averageY} dy="0.35em">
              Ø
            </text>
          </g>
        )}
        {pauses.map((pause) => (
          <line
            key={`${pause.distance_m}-${pause.duration_s}`}
            className="metric-pause"
            x1={xOf(pause.distance_m)}
            x2={xOf(pause.distance_m)}
            y1={bottom - PAUSE_HEIGHT / 2}
            y2={bottom + PAUSE_HEIGHT / 2}
          />
        ))}
        <path
          className="metric-area"
          d={area}
          fill={`url(#${gradientId})`}
          mask={`url(#${fadeId})`}
        />
        <path className="metric-line" d={line} stroke={`url(#${gradientId})`} />
        {current && (
          <g className="metric-cursor">
            <line x1={cursorX} x2={cursorX} y1={MARGIN.top} y2={bottom} />
            {currentValue !== null && currentY !== null && (
              <circle
                cx={cursorX}
                cy={yOf(currentY)}
                r="6"
                style={{ fill: pointColor(currentValue) }}
              />
            )}
          </g>
        )}
      </svg>
      {pauses.length > 0 && (
        <p className="metric-note">
          <svg width="2" height={PAUSE_HEIGHT} aria-hidden="true">
            <line x1="1" x2="1" y1="0" y2={PAUSE_HEIGHT} />
          </svg>
          {pauses.length === 1 ? 'Pause' : `${pauses.length} Pausen`}
        </p>
      )}
    </div>
  )
}

export default MetricChart
