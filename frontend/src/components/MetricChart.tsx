import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { Pause, Sample } from '../api/activities'
import type { Zones } from '../api/profile'
import { formatDuration, formatKilometers, formatNumber } from '../format'
import { colorAt, metricRange, METRICS, nearestIndex, ticks, type Metric } from '../metrics'
import { zoneColor, zoneOf } from '../zones'

type Props = {
  samples: Sample[]
  pauses: Pause[]
  metric: Metric
  /** Distanz, an der Diagramm und Strecke gerade stehen. */
  cursor: number | null
  /** Hervorgehobener Abschnitt, z. B. ein Kilometer aus den Splits. */
  highlight: [number, number] | null
  onCursor: (distance: number | null) => void
  /** Nur beim Puls: Kurve in den Farben der Pulszonen statt im Verlauf (US-22). */
  zones?: Zones | null
}

const HEIGHT = 250
const MARGIN = { top: 28, right: 14, bottom: 30, left: 48 }
const KILOMETER_STEPS = [0.5, 1, 2, 5, 10, 20, 50]

function clamp(value: number, low: number, high: number): number {
  return Math.min(Math.max(value, low), high)
}

/**
 * Verlauf eines Werts über die Distanz, ohne Diagramm-Bibliothek (US-07). Mit Maus, Finger
 * oder Pfeiltasten lässt sich der Lauf abfahren, die Strecke zeigt dieselbe Stelle.
 */
function MetricChart({ samples, pauses, metric, cursor, highlight, onCursor, zones }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(640)
  const summaryId = useId()
  const gradientId = useId()

  useEffect(() => {
    const element = box.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const info = METRICS[metric]
  const total = samples.at(-1)?.distance_m ?? 0
  const values = samples.map(info.value)
  const known = values.filter((value): value is number => value !== null)
  const range = metricRange(samples, metric)
  if (total <= 0 || !range) return null

  const [low, high] = range
  const plotWidth = Math.max(width - MARGIN.left - MARGIN.right, 10)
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
  const xTickCount = Math.min(8, Math.max(2, Math.floor(plotWidth / 90)))
  const xTicks = ticks(0, total / 1000, KILOMETER_STEPS, xTickCount)

  const index = cursor === null ? null : nearestIndex(samples, cursor)
  const current = index === null ? null : samples[index]
  const currentValue = index === null ? null : values[index]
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

  // Farbe an der Stelle des Cursors: Zone oder Verlauf.
  const pointColor = (value: number) =>
    zones ? zoneColor(zoneOf(zones, value)) : colorAt(metric, value, range)
  // Harte Übergänge an den Zonengrenzen, von unten (0) nach oben (1).
  const offsetOf = (value: number) => (bottom - yOf(value)) / plotHeight
  const zoneStops = zones
    ? [0, 1, 2, 3, 4].flatMap((index) => [
        { offset: index === 0 ? 0 : offsetOf(zones.upper[index - 1]), index },
        { offset: index === 4 ? 1 : offsetOf(zones.upper[index]), index },
      ])
    : []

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
            y1={bottom}
            y2={MARGIN.top}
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
                  <stop key={color} offset={index / 2} stopColor={color} />
                ))}
          </linearGradient>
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
        <text className="metric-axis" x={MARGIN.left - 8} y={12} textAnchor="end">
          {info.unit}
        </text>
        {yTicks.map((value) => (
          <g key={value} className="metric-grid">
            <line x1={MARGIN.left} x2={MARGIN.left + plotWidth} y1={yOf(value)} y2={yOf(value)} />
            <text x={MARGIN.left - 8} y={yOf(value)} dy="0.32em" textAnchor="end">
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
        {zones?.upper
          .filter((upper) => upper > low && upper < high)
          .map((upper) => (
            <line
              key={upper}
              className="metric-zone-line"
              x1={MARGIN.left}
              x2={MARGIN.left + plotWidth}
              y1={yOf(upper)}
              y2={yOf(upper)}
            />
          ))}
        {pauses.map((pause) => (
          <line
            key={`${pause.distance_m}-${pause.duration_s}`}
            className="metric-pause"
            x1={xOf(pause.distance_m)}
            x2={xOf(pause.distance_m)}
            y1={MARGIN.top}
            y2={bottom}
          />
        ))}
        <path className="metric-area" d={area} fill={`url(#${gradientId})`} />
        <path className="metric-line" d={line} stroke={`url(#${gradientId})`} />
        {current && (
          <g className="metric-cursor">
            <line x1={cursorX} x2={cursorX} y1={MARGIN.top} y2={bottom} />
            {currentValue !== null && (
              <circle
                cx={cursorX}
                cy={yOf(currentValue)}
                r="6"
                style={{ fill: pointColor(currentValue) }}
              />
            )}
          </g>
        )}
      </svg>
      {current && (
        <div
          className="metric-tooltip"
          style={{
            left: clamp(cursorX, 70, width - 70),
          }}
        >
          <span className="metric-tooltip-value">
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
          <span className="metric-tooltip-where">
            {formatKilometers(current.distance_m)} km · {formatDuration(current.moving_time_s)}
          </span>
        </div>
      )}
      {pauses.length > 0 && (
        <p className="metric-note">
          <svg width="14" height="14" aria-hidden="true">
            <line x1="7" x2="7" y1="0" y2="14" />
          </svg>
          {pauses.length === 1 ? 'Pause' : 'Pausen'}
        </p>
      )}
    </div>
  )
}

export default MetricChart
