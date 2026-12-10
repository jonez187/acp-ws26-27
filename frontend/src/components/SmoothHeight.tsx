import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'

/**
 * Wächst und schrumpft fließend mit seinem Inhalt, z. B. wenn aus einem Knopf ein Formular
 * wird (US-18). Die Höhe wird gemessen und per CSS-Übergang angepasst, siehe index.css.
 */
function SmoothHeight({ children, className }: { children: ReactNode; className?: string }) {
  const inner = useRef<HTMLDivElement>(null)
  const [height, setHeight] = useState<number>()

  useLayoutEffect(() => {
    const element = inner.current
    if (!element) return
    const measure = () => setHeight(element.offsetHeight)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  return (
    <div className={`smooth-height ${className ?? ''}`.trim()} style={{ height }}>
      <div ref={inner}>{children}</div>
    </div>
  )
}

export default SmoothHeight
