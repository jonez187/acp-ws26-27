import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react'
import type { BestEntry, DistanceBests } from '../api/progress'
import { CHART_TOP, DISTANCE_NAMES, METALS, rememberBest } from '../bestTimes'
import { formatDate, formatDuration, formatPace } from '../format'
import { ticks } from '../metrics'
import { activityHref } from '../routing'

type Props = {
  item: DistanceBests
  /** Die gezeigten Läufe, der älteste zuerst. */
  runs: BestEntry[]
  today: string
}

const HEIGHT = 220
const MARGIN = { top: 20, right: 16, bottom: 30 }
const STEPS = [2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600]

const time = (entry: BestEntry) => Date.parse(entry.start_time)

/** Monatsanfänge zwischen zwei Zeitpunkten, höchstens `count`. Im Januar steht das Jahr. */
function monthTicks(from: number, to: number, count: number): { at: number; label: string }[] {
  const start = new Date(from)
  const found = []
  for (let month = 1; ; month++) {
    const day = new Date(start.getFullYear(), start.getMonth() + month, 1)
    if (day.getTime() >= to) break
    const label =
      day.getMonth() === 0
        ? String(day.getFullYear())
        : day.toLocaleDateString('de-DE', { month: 'short' }).slice(0, 3)
    found.push({ at: day.getTime(), label })
  }
  const step = Math.ceil(found.length / Math.max(count, 1))
  return found.filter((_, index) => index % step === 0)
}

type Point = { x: number; y: number }

/**
 * Runde Kurve durch alle Punkte. Sie schwingt nicht über, zeigt also nie eine Zeit, die
 * schneller oder langsamer ist als die beiden Läufe daneben (monotone kubische Kurve).
 */
function curve(points: Point[]): string {
  const slopes = points.slice(1).map((point, index) => {
    const before = points[index]
    return (point.y - before.y) / Math.max(point.x - before.x, 0.1)
  })
  const tangents = points.map((_, index) => {
    const before = slopes[index - 1] ?? 0
    const after = slopes[index] ?? 0
    return before * after <= 0 ? 0 : (2 * before * after) / (before + after)
  })
  return points
    .map(({ x, y }, index) => {
      if (index === 0) return `M${x},${y}`
      const before = points[index - 1]
      const third = (x - before.x) / 3
      return (
        `C${before.x + third},${before.y + third * tangents[index - 1]}` +
        ` ${x - third},${y - third * tangents[index]} ${x},${y}`
      )
    })
    .join('')
}

/**
 * Die schnellsten Läufe des letzten Jahres über eine Distanz, schneller ist oben. Die drei
 * besten tragen Medaillen. Ist die Bestzeit älter, steht sie als goldene Linie darüber. Wie
 * bei den Verläufen eines Laufs steht der Wert über dem Graphen, nicht unter dem Finger.
 */
function BestTimeChart({ item, runs, today }: Props) {
  const { distance, best } = item
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(480)
  const [selected, setSelected] = useState<number | null>(null)
  const id = useId()

  useEffect(() => {
    const element = box.current
    if (!element) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const rankOf = (run: BestEntry) =>
    best.findIndex((entry) => entry.activity_id === run.activity_id)
  const record = best[0]
  const isRecordOld = runs.every((run) => run.activity_id !== record.activity_id)
  const seconds = runs.map((run) => run.seconds)
  const slowest = Math.max(...seconds)
  const span = Math.max(slowest - record.seconds, record.seconds * 0.02)
  const low = record.seconds - span * 0.08
  const high = slowest + span * 0.12

  const left = high >= 3600 ? 58 : 46
  const bottom = HEIGHT - MARGIN.bottom
  const end = width - MARGIN.right
  const from = time(runs[0])
  const to = Math.max(Date.parse(`${today}T23:59:59`), time(runs[runs.length - 1]))
  const xAt = (at: number) =>
    left + 10 + ((at - from) / Math.max(to - from, 1)) * Math.max(end - left - 10, 10)
  const yAt = (seconds: number) =>
    MARGIN.top + ((seconds - low) / (high - low)) * (bottom - MARGIN.top)
  const points = runs.map((run) => ({ x: xAt(time(run)), y: yAt(run.seconds) }))
  const line = curve(points)
  // Gold zuletzt, damit es bei wenig Platz vorne liegt.
  const medals = runs
    .map((run, index) => ({ rank: rankOf(run), index }))
    .filter(({ rank }) => rank >= 0)
    .sort((a, b) => b.rank - a.rank)

  function selectAt(event: PointerEvent<SVGSVGElement>) {
    const bounds = event.currentTarget.getBoundingClientRect()
    const x = event.clientX - bounds.left
    const y = event.clientY - bounds.top
    // Vor allem waagerecht, damit man die Läufe einfach abfahren kann.
    const away = points.map((point) => Math.hypot(point.x - x, (point.y - y) / 3))
    setSelected(away.indexOf(Math.min(...away)))
  }

  function onKeyDown(event: KeyboardEvent) {
    const index = selected ?? runs.length
    const next: Record<string, number | null> = {
      ArrowLeft: Math.max(index - 1, 0),
      ArrowRight: Math.min(index + 1, runs.length - 1),
      Home: 0,
      End: runs.length - 1,
      Escape: null,
    }
    if (!(event.key in next)) return
    event.preventDefault()
    setSelected(next[event.key])
  }

  const entry = selected === null ? null : runs[selected]

  return (
    <div
      ref={box}
      className="best-chart"
      onPointerLeave={(event) => {
        if (event.pointerType === 'mouse') setSelected(null)
      }}
    >
      <p className="best-chart-readout">
        {entry ? (
          <>
            <a
              href={activityHref(entry.activity_id, 'fortschritt', distance)}
              onClick={() => rememberBest(distance)}
            >
              {formatDuration(entry.seconds)}
            </a>
            <span>{formatPace(entry.seconds / (item.distance_m / 1000))}</span>
            <span>{formatDate(entry.start_time)}</span>
          </>
        ) : (
          <>
            <strong>{runs.length < CHART_TOP ? `${runs.length} Läufe` : `Top ${CHART_TOP}`}</strong>
            <span>letzte 12 Monate</span>
          </>
        )}
      </p>
      <div
        className="best-chart-plot"
        tabIndex={0}
        role="group"
        aria-label={`Zeiten über ${DISTANCE_NAMES[distance]}. Mit den Pfeiltasten durchgehen.`}
        aria-describedby={`${id}-summary`}
        onKeyDown={onKeyDown}
      >
        <p id={`${id}-summary`} className="visually-hidden">
          {runs.length} Läufe in {formatDuration(Math.min(...seconds))} bis{' '}
          {formatDuration(slowest)}.
        </p>
        <svg
          width={width}
          height={HEIGHT}
          aria-hidden="true"
          onPointerMove={selectAt}
          onPointerDown={selectAt}
        >
          <defs>
            <linearGradient id={`${id}-area`} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" className="best-chart-shade" />
              <stop offset="1" className="best-chart-shade-end" />
            </linearGradient>
          </defs>
          {ticks(low, high, STEPS, 3).map((value) => (
            <g key={value} className="best-chart-grid">
              <line x1={left} x2={end} y1={yAt(value)} y2={yAt(value)} />
              <text x={left - 10} y={yAt(value)} dy="0.32em" textAnchor="end">
                {formatDuration(value)}
              </text>
            </g>
          ))}
          {monthTicks(from, to, Math.floor((end - left) / 46)).map((month) => (
            <text key={month.at} x={xAt(month.at)} y={HEIGHT - 6} textAnchor="middle">
              {month.label}
            </text>
          ))}
          <path fill={`url(#${id}-area)`} d={`${line}V${bottom}H${points[0].x}Z`} />
          <path className="best-chart-line" d={line} />
          {isRecordOld && (
            <g className="best-chart-record">
              <line x1={left} x2={end} y1={yAt(record.seconds)} y2={yAt(record.seconds)} />
              <text x={left + 32} y={yAt(record.seconds)} dy="-0.5em">
                {formatDate(record.start_time)}
              </text>
              <PersonalRecord x={left + 14} y={yAt(record.seconds)} rank={0} />
            </g>
          )}
          {points.map(({ x, y }, index) => (
            <circle key={runs[index].activity_id} className="best-chart-run" cx={x} cy={y} r="4" />
          ))}
          {medals.map(({ rank, index }) => (
            <PersonalRecord key={rank} {...points[index]} rank={rank} />
          ))}
          {selected !== null && (
            <circle
              className="best-chart-selected"
              cx={points[selected].x}
              cy={points[selected].y}
              r={rankOf(runs[selected]) >= 0 ? 15 : 8}
            />
          )}
        </svg>
      </div>
    </div>
  )
}

/** Kleine Medaille im Graphen, ohne Band. rank zählt ab 0. */
function PersonalRecord({ x, y, rank }: Point & { rank: number }) {
  return (
    <g className={`best-chart-medal ${METALS[rank]}`} transform={`translate(${x},${y})`}>
      <circle r={rank === 0 ? 12 : 10.5} />
      <text dy="0.36em" textAnchor="middle">
        PR
      </text>
    </g>
  )
}

export default BestTimeChart
