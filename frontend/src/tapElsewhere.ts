import { useEffect } from 'react'

/** Bis zu so vielen Pixeln Bewegung ist es ein Antippen und kein Scrollen. */
const TAP_MOVE = 10

/**
 * Hebt eine Auswahl auf, wenn man daneben tippt. Nicht über click, das kommt auf dem iPhone
 * bei Flächen ohne Knopf nicht an. inside ist der Selektor für alles, was dazugehört.
 */
export function useTapElsewhere(
  isSelected: boolean,
  inside: string,
  setSelected: (selected: null) => void,
) {
  useEffect(() => {
    if (!isSelected) return
    let start: PointerEvent | null = null
    const onDown = (event: PointerEvent) => {
      const isOutside = !(event.target as Element).closest(inside)
      start = isOutside && event.isPrimary ? event : null
    }
    const onUp = (event: PointerEvent) => {
      const isTap =
        start && Math.hypot(event.clientX - start.clientX, event.clientY - start.clientY) < TAP_MOVE
      start = null
      if (isTap) setSelected(null)
    }
    // Beim Scrollen bricht der Browser die Berührung ab.
    const onCancel = () => {
      start = null
    }
    window.addEventListener('pointerdown', onDown)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onCancel)
    return () => {
      window.removeEventListener('pointerdown', onDown)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', onCancel)
    }
  }, [isSelected, inside, setSelected])
}
