import { useEffect, useRef, useState, type CSSProperties, type PointerEvent } from 'react'
import type { PlanDay, PlanKind, PlanLevel, Verdict } from '../api/plan'
import { formatDayMonth, formatLongDay, formatShortWeekday } from '../format'
import { SESSION_LABELS, describeSession, formatMinutes } from '../sessions'

/** Ein Lauf, der gerade gezogen wird, von Tag zu Tag. */
export type Drag = { from: number; to: number }

type Props = {
  days: PlanDay[]
  /** Kennt jeden Balken auch nach dem Verschieben, damit er zum neuen Tag gleitet. */
  ids: (string | null)[]
  today: string
  selected: number | null
  drag: Drag | null
  /** Wohin der Coach einen Lauf mitverschieben würde. */
  suggestion: { day: string; kind: PlanKind } | null
  /** Wie gut ein Tausch passt. null: Beide Tage sind gleich. */
  verdictOf: (from: number, to: number) => Verdict | null
  onDrag: (drag: Drag | null) => void
  onDrop: (from: number, to: number) => void
  onTap: (index: number) => void
}

type Bar = { id: string; index: number; kind: PlanKind; minutes: number; isOwn: boolean }

const MARKS: Record<PlanLevel, string> = { fits: '✓', not_ideal: '!', impossible: '✕' }
const MARK_TEXTS: Record<PlanLevel, string> = {
  fits: 'passt',
  not_ideal: 'nicht ideal',
  impossible: 'geht nicht',
}

/** Höhe des Umrisses für einen Vorschlag, die genaue Dauer kommt erst danach. */
const OUTLINE_MINUTES: Record<PlanKind, number> = { rest: 0, easy: 50, hard: 50, long: 85 }
/** So viele Minuten passen mindestens auf die Höhe, danach werden alle Balken niedriger. */
const FULL_MINUTES = 90
/** Ab so vielen Pixeln zur Seite ist es Ziehen und kein Antippen. */
const DRAG_START = 8
/** So lange wachsen die Balken beim Öffnen der Seite nacheinander. */
const ENTER_MS = 900

function middle({ session }: PlanDay): number {
  return session.minutes ? (session.minutes[0] + session.minutes[1]) / 2 : 0
}

function placed(index: number, minutes: number): CSSProperties {
  return { '--index': index, '--minutes': minutes } as CSSProperties
}

function barsOf(days: PlanDay[], ids: (string | null)[]): Bar[] {
  return days.flatMap((entry, index) => {
    const id = ids[index]
    const isOwn = entry.kind !== entry.coach_kind
    return id ? [{ id, index, kind: entry.kind, minutes: middle(entry), isOwn }] : []
  })
}

/**
 * Die 7 Tage als Balken zum Ziehen oder Antippen. Beim Verschieben zeigt jeder Tag, ob der Lauf
 * dort passt. Liegt dort schon einer, macht er Platz.
 */
function PlanBoard(props: Props) {
  const { days, ids, today, selected, drag, suggestion, verdictOf, onDrag, onDrop, onTap } = props
  const board = useRef<HTMLDivElement>(null)
  // Der Balken folgt dem Zeiger direkt, ohne neu zu rendern.
  const pull = useRef<{ from: number; to: number; id: number; x: number; y: number } | null>(null)
  const isDragging = useRef(false)
  const wasDragged = useRef(false)

  const [isEntering, setIsEntering] = useState(true)
  useEffect(() => {
    const timer = setTimeout(() => setIsEntering(false), ENTER_MS)
    return () => clearTimeout(timer)
  }, [])

  // Ein gestrichener Lauf bleibt noch, bis sein Balken im Boden verschwunden ist.
  const bars = barsOf(days, ids)
  const key = ids.join()
  const [last, setLast] = useState({ key, bars, leaving: [] as Bar[] })
  if (last.key !== key) {
    const isGone = ({ id }: Bar) => !ids.includes(id)
    setLast({ key, bars, leaving: [...last.leaving, ...last.bars].filter(isGone) })
  }

  const lifted = drag?.from ?? selected
  const isLifted = lifted !== null && days[lifted].kind !== 'rest'
  const longest = Math.max(FULL_MINUTES, ...days.map(middle))
  // Über einem Tag, an dem es geht, tauscht der andere Lauf schon den Platz.
  const over = drag && drag.to !== drag.from ? verdictOf(drag.from, drag.to) : null
  const swap = drag && over && over.level !== 'impossible' ? drag : null
  const isOriginFree = drag && (!swap || days[swap.to].kind === 'rest')
  const suggested = suggestion ? days.findIndex((entry) => entry.day === suggestion.day) : -1

  function heldBar(): HTMLElement | null {
    const id = pull.current && ids[pull.current.from]
    return id ? (board.current?.querySelector<HTMLElement>(`[data-bar="${id}"]`) ?? null) : null
  }

  function stop(isDropped: boolean) {
    const held = pull.current
    const bar = heldBar()
    pull.current = null
    if (!held || !isDragging.current) return
    isDragging.current = false
    // Der Klick nach dem Loslassen gehört noch zum Ziehen.
    wasDragged.current = true
    setTimeout(() => (wasDragged.current = false))
    bar?.style.removeProperty('--pull')
    onDrag(null)
    if (isDropped && held.to !== held.from) onDrop(held.from, held.to)
  }

  function move(event: PointerEvent) {
    const held = pull.current
    if (!held || event.pointerId !== held.id || !board.current) return
    // Außerhalb des Fensters losgelassen.
    if (event.pointerType === 'mouse' && !event.buttons) return stop(false)
    const x = event.clientX - held.x
    const y = event.clientY - held.y
    if (!isDragging.current) {
      if (days[held.from].kind === 'rest' || Math.abs(x) < DRAG_START) return
      isDragging.current = true
      event.currentTarget.setPointerCapture(event.pointerId)
      onDrag({ from: held.from, to: held.from })
    }
    heldBar()?.style.setProperty('--pull', `${x}px`)
    // Es zählt die Mitte des Balkens, nicht wo er angefasst wurde. Weit daneben bleibt er hier.
    const { width, height } = board.current.getBoundingClientRect()
    const column = width / 7
    const center = (held.from + 0.5) * column + x
    const isAway = center < -column / 2 || center > width + column / 2 || Math.abs(y) > height
    const to = isAway ? held.from : Math.max(0, Math.min(6, Math.floor(center / column)))
    if (to !== held.to) {
      held.to = to
      onDrag({ from: held.from, to })
    }
  }

  const stopRef = useRef(stop)
  useEffect(() => {
    stopRef.current = stop
  })
  useEffect(() => {
    const cancel = () => stopRef.current(false)
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && cancel()
    window.addEventListener('blur', cancel)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('blur', cancel)
      window.removeEventListener('keydown', onKey)
    }
  }, [])

  return (
    <div
      ref={board}
      className={['plan-board', drag && 'dragging', isEntering && 'entering']
        .filter(Boolean)
        .join(' ')}
      style={{ '--longest': longest } as CSSProperties}
      onPointerMove={move}
      onPointerUp={(event) => event.pointerId === pull.current?.id && stop(true)}
      onPointerCancel={() => stop(false)}
    >
      <ol className="plan-days">
        {days.map((entry, index) => {
          const verdict = isLifted && index !== lifted ? verdictOf(lifted, index) : null
          const { title } = describeSession(entry.session)
          const minutes = entry.session.minutes ? `, ${formatMinutes(entry.session.minutes)}` : ''
          const own = entry.kind === entry.coach_kind ? '' : ', von dir geplant'
          return (
            <li key={entry.day} aria-current={entry.day === today ? 'date' : undefined}>
              <button
                type="button"
                className={[
                  'plan-day',
                  verdict?.level,
                  entry.kind !== 'rest' && 'has-run',
                  index === lifted && 'source',
                  drag?.to === index && 'over',
                ]
                  .filter(Boolean)
                  .join(' ')}
                data-day={entry.day}
                aria-pressed={index === selected}
                aria-label={
                  `${formatLongDay(entry.day)}: ${title}${minutes}${own}` +
                  (verdict ? `. Hierhin legen: ${MARK_TEXTS[verdict.level]}` : '')
                }
                onPointerDown={(event) => {
                  if (event.button !== 0) return
                  const { pointerId: id, clientX: x, clientY: y } = event
                  pull.current = { from: index, to: index, id, x, y }
                }}
                onClick={() => wasDragged.current || onTap(index)}
              >
                <span className="plan-mark">{verdict && MARKS[verdict.level]}</span>
                <span className="week-day">{formatShortWeekday(entry.day)}</span>
                <span className="plan-date">{formatDayMonth(entry.day)}</span>
                <span className="plan-kind">{SESSION_LABELS[entry.kind]}</span>
              </button>
            </li>
          )
        })}
      </ol>

      <div aria-hidden="true">
        {drag && isOriginFree && (
          <span
            className={`plan-outline ${days[drag.from].kind}`}
            style={placed(drag.from, middle(days[drag.from]))}
          />
        )}
        {suggestion && suggested >= 0 && !drag && (
          <span
            className={`plan-outline ${suggestion.kind}`}
            style={placed(suggested, OUTLINE_MINUTES[suggestion.kind])}
          />
        )}
        {/* Immer in derselben Reihenfolge, sonst gleiten die Balken nicht. */}
        {[...bars, ...last.leaving]
          .sort((a, b) => a.id.localeCompare(b.id))
          .map((bar) => {
            const isLeaving = last.leaving.includes(bar)
            const isSwapped = !isLeaving && swap?.to === bar.index
            return (
              <span
                key={bar.id}
                data-bar={bar.id}
                className={[
                  'plan-bar',
                  bar.kind,
                  isLeaving && 'leaving',
                  bar.isOwn && 'own',
                  !isLeaving && bar.index === lifted && 'lift',
                  !isLeaving && bar.index === drag?.from && 'held',
                ]
                  .filter(Boolean)
                  .join(' ')}
                style={placed(isSwapped ? swap.from : bar.index, bar.minutes)}
                onAnimationEnd={() => {
                  if (!isLeaving) return
                  setLast((now) => ({ ...now, leaving: now.leaving.filter((it) => it !== bar) }))
                }}
              >
                <span>
                  {Math.round(bar.minutes / 5) * 5}
                  <small>min</small>
                </span>
              </span>
            )
          })}
      </div>
    </div>
  )
}

export default PlanBoard
