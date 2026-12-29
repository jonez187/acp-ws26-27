import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent,
  type PointerEvent,
} from 'react'
import type { BestDistance, DistanceBests } from '../api/progress'
import { DISTANCE_NAMES } from '../bestTimes'
import { formatDuration } from '../format'
import { useIndicator } from '../motion'

type Props = {
  bests: DistanceBests[]
  selected: BestDistance
  onSelect: (distance: BestDistance) => void
}

/** So lange steht die Bahn still, bis die Distanz in der Mitte gilt. */
const SETTLED_MS = 120
/** Ab so vielen Pixeln ist es mit der Maus ein Ziehen und kein Klick. */
const DRAG_PX = 5
/** So lange rutscht die Bahn nach dem Loslassen der Maus in Gedanken weiter. */
const GLIDE_MS = 180

type Drag = { x: number; left: number; lastX: number; lastAt: number; speed: number }

const current = 'button[aria-pressed="true"]'

/** Die Distanz, die am nächsten an dieser Stelle der Bahn liegt. */
function nearest(track: HTMLElement, middle: number): BestDistance {
  const offset = (button: HTMLElement) =>
    Math.abs(button.offsetLeft + button.offsetWidth / 2 - middle)
  const buttons = [...track.querySelectorAll<HTMLElement>('button')]
  const found = buttons.reduce((best, button) => (offset(button) < offset(best) ? button : best))
  return found.dataset.distance as BestDistance
}

/**
 * Die Distanzen als Laufbahn, von kurz nach lang (US-23). Gewählt ist die Distanz in der Mitte.
 * Wischen, Ziehen mit der Maus und Antippen schieben die Bahn weiter.
 */
function DistancePicker({ bests, selected, onSelect }: Props) {
  // Beim Wischen wandert die Auswahl schon mit, das Treppchen wechselt erst am Ende.
  const [passing, setPassing] = useState<BestDistance>(selected)
  const { ref: track, style, isReady } = useIndicator<HTMLDivElement>(current, passing)
  const settled = useRef<number | undefined>(undefined)
  const drag = useRef<Drag | null>(null)
  const wasDragged = useRef(false)

  const center = useCallback(
    (selector: string, behavior: ScrollBehavior) => {
      const element = track.current
      const button = element?.querySelector<HTMLElement>(selector)
      if (!element || !button) return
      const left = button.offsetLeft - (element.clientWidth - button.offsetWidth) / 2
      element.scrollTo({ left, behavior })
    },
    [track],
  )

  useLayoutEffect(() => {
    const element = track.current
    if (!element) return
    center(current, 'instant')
    // Etwa nach dem Drehen des Handys.
    const observer = new ResizeObserver(() => center(current, 'instant'))
    observer.observe(element)
    return () => observer.disconnect()
  }, [track, center])

  useEffect(() => () => window.clearTimeout(settled.current), [])

  useEffect(() => {
    const element = track.current
    if (!element) return
    let from = 0
    const start = (event: TouchEvent) => {
      from = event.touches[0].clientX
    }
    // Am Ende der Bahn weiterzuwischen, blättert in manchen Browsern sonst eine Seite zurück.
    const move = (event: TouchEvent) => {
      const by = event.touches[0].clientX - from
      const atStart = element.scrollLeft <= 0
      const atEnd = element.scrollLeft >= element.scrollWidth - element.clientWidth - 1
      const isSideways = Math.abs(by) > 4
      if (event.cancelable && isSideways && ((by > 0 && atStart) || (by < 0 && atEnd))) {
        event.preventDefault()
      }
    }
    element.addEventListener('touchstart', start, { passive: true })
    element.addEventListener('touchmove', move, { passive: false })
    return () => {
      element.removeEventListener('touchstart', start)
      element.removeEventListener('touchmove', move)
    }
  }, [track])

  function handleScroll() {
    const element = track.current
    if (!element) return
    setPassing(nearest(element, element.scrollLeft + element.clientWidth / 2))
    settle()
  }

  function settle() {
    window.clearTimeout(settled.current)
    settled.current = window.setTimeout(() => {
      const element = track.current
      if (!element || drag.current) return
      element.classList.remove('is-dragged')
      onSelect(nearest(element, element.scrollLeft + element.clientWidth / 2))
    }, SETTLED_MS)
  }

  function slideTo(distance: BestDistance) {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    center(`[data-distance="${distance}"]`, reduced ? 'instant' : 'smooth')
  }

  function choose(distance: BestDistance) {
    onSelect(distance)
    slideTo(distance)
  }

  // Mit Finger und Touchpad schiebt der Browser die Bahn selbst, mit der Maus nicht.
  function startDrag(event: PointerEvent<HTMLDivElement>) {
    wasDragged.current = false
    if (event.pointerType !== 'mouse' || event.button !== 0) return
    const { clientX: x, timeStamp: lastAt } = event
    drag.current = { x, left: event.currentTarget.scrollLeft, lastX: x, lastAt, speed: 0 }
  }

  function moveDrag(event: PointerEvent<HTMLDivElement>) {
    const held = drag.current
    if (!held) return
    const element = event.currentTarget
    const by = event.clientX - held.x
    if (!wasDragged.current) {
      if (Math.abs(by) < DRAG_PX) return
      wasDragged.current = true
      element.setPointerCapture(event.pointerId)
      // Ohne Einrasten folgt die Bahn der Maus, siehe index.css.
      element.classList.add('is-dragged')
    }
    element.scrollLeft = held.left - by
    held.speed = (event.clientX - held.lastX) / Math.max(event.timeStamp - held.lastAt, 1)
    held.lastX = event.clientX
    held.lastAt = event.timeStamp
  }

  function endDrag(event: PointerEvent<HTMLDivElement>) {
    const held = drag.current
    drag.current = null
    if (!held || !wasDragged.current) return
    const element = event.currentTarget
    const isMoving = event.timeStamp - held.lastAt < 60
    const glide = isMoving ? held.speed * GLIDE_MS : 0
    slideTo(nearest(element, element.scrollLeft - glide + element.clientWidth / 2))
    settle()
  }

  function handleClickCapture(event: MouseEvent) {
    // Das Loslassen nach dem Ziehen ist kein Klick auf die Distanz darunter.
    if (wasDragged.current && event.detail > 0) event.stopPropagation()
  }

  return (
    <div
      ref={track}
      className="distance-track"
      role="group"
      aria-label="Distanz"
      onScroll={handleScroll}
      onPointerDown={startDrag}
      onPointerMove={moveDrag}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onClickCapture={handleClickCapture}
    >
      <span
        className={isReady ? 'distance-runner ready' : 'distance-runner'}
        style={style}
        aria-hidden="true"
      />
      {bests.map(({ distance, best }) => (
        <button
          key={distance}
          type="button"
          data-distance={distance}
          aria-pressed={distance === passing}
          onClick={() => choose(distance)}
        >
          <span className="distance-stop">
            <span>{DISTANCE_NAMES[distance]}</span>
            <strong>{formatDuration(best[0].seconds)}</strong>
          </span>
        </button>
      ))}
    </div>
  )
}

export default DistancePicker
