import { useId } from 'react'
import type { Sample } from '../api/activities'
import { colorAt, metricRange, METRICS, nearestIndex, type Metric } from '../metrics'

type Props = {
  samples: Sample[]
  /** Breite und Höhe der Strecke, die längere Seite ist 100. */
  size: [number, number]
  /** Färbt die Strecke wie das Diagramm. Ohne Werte bleibt sie kreideweiß. */
  metric: Metric | undefined
  /** Bis hierhin ist die Strecke kräftig, danach blass, dazu ein Punkt. */
  cursor: number | null
  /** Hervorgehobener Abschnitt, der Rest wird blass. */
  highlight: [number, number] | null
}

// Auch eine fast gerade Strecke bekommt etwas Fläche.
const MIN_SIDE = 30
const PADDING = 8
const CHALK = '#f4f1e8'
const NO_VALUE = '#6f9c8f'

/**
 * Die Strecke groß, aus den eigenen GPS-Punkten und ohne Kartendienst (US-07). Sie ist
 * gefärbt wie der gewählte Verlauf, z. B. wärmer, wo der Puls hoch war.
 */
function RouteTrace({ samples, size, metric, cursor, highlight }: Props) {
  const maskId = useId()
  const points = samples.filter((sample) => sample.x !== null && sample.y !== null)
  if (points.length < 2) return null

  const [width, height] = size
  const boxWidth = Math.max(width, MIN_SIDE)
  const boxHeight = Math.max(height, MIN_SIDE)
  const offsetX = (boxWidth - width) / 2
  const offsetY = (boxHeight - height) / 2
  const at = (sample: Sample) => [sample.x! + offsetX, sample.y! + offsetY] as const

  const range = metric ? metricRange(points, metric) : null
  const colorOf = (sample: Sample) => {
    const value = metric ? METRICS[metric].value(sample) : null
    if (!metric || !range) return CHALK
    return value === null ? NO_VALUE : colorAt(metric, value, range)
  }
  const isFaded = (sample: Sample) =>
    highlight
      ? sample.distance_m < highlight[0] || sample.distance_m > highlight[1]
      : cursor !== null && sample.distance_m > cursor

  const current = cursor === null ? null : points[nearestIndex(points, cursor)]
  const [startX, startY] = at(points[0])
  const [endX, endY] = at(points.at(-1)!)
  const [cool, middle, warm] = metric ? METRICS[metric].scale : [CHALK, CHALK, CHALK]

  return (
    <figure className="route-trace">
      <svg
        viewBox={`${-PADDING} ${-PADDING} ${boxWidth + 2 * PADDING} ${boxHeight + 2 * PADDING}`}
        role="img"
        aria-label="Streckenform aus deinen GPS-Punkten, ohne Karte"
      >
        <defs>
          {/* Zeichnet die Strecke beim Öffnen einmal von Start bis Ziel. */}
          <mask id={maskId} maskUnits="userSpaceOnUse">
            <polyline
              className="route-reveal"
              pathLength={1}
              points={points.map((sample) => at(sample).join(',')).join(' ')}
            />
          </mask>
        </defs>
        <g mask={`url(#${maskId})`}>
          {points.slice(1).map((sample, index) => {
            const previous = points[index]
            const [x1, y1] = at(previous)
            const [x2, y2] = at(sample)
            return (
              <line
                key={sample.distance_m}
                className={isFaded(sample) ? 'route-part is-faded' : 'route-part'}
                x1={x1}
                y1={y1}
                x2={x2}
                y2={y2}
                stroke={colorOf(sample)}
              />
            )
          })}
        </g>
        <circle className="route-finish" cx={endX} cy={endY} r="2.6" />
        <circle className="route-start" cx={startX} cy={startY} r="2.6" />
        {current && (
          <circle
            className="route-cursor"
            cx={at(current)[0]}
            cy={at(current)[1]}
            r="3.4"
            fill={colorOf(current)}
          />
        )}
      </svg>
      <figcaption>
        <span>
          <span className="route-key start" aria-hidden="true" /> Start
        </span>
        <span>
          <span className="route-key finish" aria-hidden="true" /> Ziel
        </span>
        {metric && range && (
          <span className="route-scale">
            {METRICS[metric].format(METRICS[metric].inverted ? range[1] : range[0])}
            <span
              className="route-scale-bar"
              aria-hidden="true"
              style={{ background: `linear-gradient(90deg, ${cool}, ${middle}, ${warm})` }}
            />
            {METRICS[metric].format(METRICS[metric].inverted ? range[0] : range[1])}{' '}
            {METRICS[metric].unit}
          </span>
        )}
      </figcaption>
    </figure>
  )
}

export default RouteTrace
