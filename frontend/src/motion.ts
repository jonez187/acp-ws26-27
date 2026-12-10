import { useLayoutEffect, useRef, useState, type CSSProperties, type RefObject } from 'react'

/*
 * Hilfen für Animationen (US-18). Bewegt wird nur mit CSS. Wer im System weniger Bewegung
 * eingestellt hat, bekommt höchstens ein kurzes Überblenden, siehe index.css.
 */

type Indicator<T> = {
  ref: RefObject<T | null>
  /** Lage und Größe des gewählten Elements, für die Markierung dahinter. */
  style: CSSProperties
  /** Erst nach dem ersten Messen gleitet die Markierung, sonst käme sie von links oben. */
  isReady: boolean
}

/**
 * Eine Markierung, die zum gewählten Element gleitet, z. B. zum Reiter der Navigation.
 * selector: das gewählte Element im Container. active: ändert sich mit der Wahl.
 */
export function useIndicator<T extends HTMLElement>(
  selector: string,
  active: unknown,
): Indicator<T> {
  const ref = useRef<T>(null)
  const [style, setStyle] = useState<CSSProperties>({ opacity: 0 })
  const [isReady, setIsReady] = useState(false)

  useLayoutEffect(() => {
    const container = ref.current
    if (!container) return
    const measure = () => {
      const target = container.querySelector<HTMLElement>(selector)
      setStyle((current) =>
        target
          ? {
              width: target.offsetWidth,
              height: target.offsetHeight,
              transform: `translate(${target.offsetLeft}px, ${target.offsetTop}px)`,
            }
          : { ...current, opacity: 0 },
      )
    }
    measure()
    // Gleiten erst, wenn es etwas Gewähltes gibt, sonst käme die Markierung von links oben.
    const frame = requestAnimationFrame(() => setIsReady(!!container.querySelector(selector)))
    // Schriften laden nach, das Fenster ändert sich: Dann sitzt die Markierung neu.
    // Auch die Einträge selbst beobachten, sie können breiter werden, ohne den Container.
    const observer = new ResizeObserver(measure)
    for (const element of [container, ...container.children]) observer.observe(element)
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
    }
  }, [selector, active])

  return { ref, style, isReady }
}

/** Ob sich key seit dem ersten Anzeigen geändert hat, z. B. die Empfehlung. */
export function useHasChanged(key: string): boolean {
  const [last, setLast] = useState({ key, hasChanged: false })
  if (last.key !== key) {
    setLast({ key, hasChanged: true })
    return true
  }
  return last.hasChanged
}

export type Direction = 'forward' | 'back' | 'none'

/**
 * Richtung eines Wechsels, z. B. von einer Woche zur nächsten. Beim ersten Anzeigen
 * "none", damit beim Laden nichts hereingleitet.
 */
export function useDirection(position: number, key: string): Direction {
  const [last, setLast] = useState({ key, position, direction: 'none' as Direction })
  if (last.key !== key) {
    const direction: Direction =
      position === last.position ? 'none' : position > last.position ? 'forward' : 'back'
    setLast({ key, position, direction })
    return direction
  }
  return last.direction
}
