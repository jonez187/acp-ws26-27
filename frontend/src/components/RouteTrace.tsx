import { useId } from 'react'
import type { Sample } from '../api/activities'
import { nearestIndex, type Metric } from '../metrics'
import { isRouteFaded, routeColor, routePoints } from '../route'

type Props = {
  samples: Sample[]
  size: [number, number]
  metric: Metric | undefined
  cursor: number | null
  highlight: [number, number] | null
}

// Auch eine fast gerade Strecke bekommt etwas Fläche.
const MIN_SIDE = 30
const PADDING = 8

/**
 * Die Strecke groß, aus den eigenen GPS-Punkten und ohne Kartendienst (US-07). Sie ist
 * gefärbt wie der gewählte Verlauf, z. B. wärmer, wo der Puls hoch war.
 */
function RouteTrace({ samples, size, metric, cursor, highlight }: Props) {
  const maskId = useId()
  const points = routePoints(samples)
  if (points.length < 2) return null

  const [width, height] = size
  const boxWidth = Math.max(width, MIN_SIDE)
  const boxHeight = Math.max(height, MIN_SIDE)
  const offsetX = (boxWidth - width) / 2
  const offsetY = (boxHeight - height) / 2
  const at = (sample: Sample) => [sample.x! + offsetX, sample.y! + offsetY] as const

  const colorOf = routeColor(points, metric)
  const current = cursor === null ? null : points[nearestIndex(points, cursor)]
  const [startX, startY] = at(points[0])
  const [endX, endY] = at(points.at(-1)!)

  return (
    <svg
      className="route-trace"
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
              className={
                isRouteFaded(sample, cursor, highlight) ? 'route-part is-faded' : 'route-part'
              }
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
  )
}

export default RouteTrace
