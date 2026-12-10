import type { ReactNode, Ref } from 'react'

const ICONS = {
  check: 'm7.5 12.5 3 3 6-6.5',
  trash:
    'M8 9v7M12 9v7M16 9v7M5.5 6.5h13M10 6.5V5h4v1.5M7 6.5l.8 11.2a1.5 1.5 0 0 0 1.5 1.3h5.4a1.5 1.5 0 0 0 1.5-1.3L17 6.5',
}

/**
 * Kurze Bestätigung wie "Gespeichert." oder "… wurde gelöscht.", mit Zeichen, das sich
 * zeigt. Ein neuer key spielt das Erscheinen erneut ab.
 */
function Notice({
  icon = 'check',
  children,
  noticeRef,
}: {
  icon?: keyof typeof ICONS
  children: ReactNode
  noticeRef?: Ref<HTMLSpanElement>
}) {
  return (
    <span ref={noticeRef} className={`notice ${icon}`} tabIndex={noticeRef ? -1 : undefined}>
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
        {icon === 'check' && <circle cx="12" cy="12" r="10" />}
        <path d={ICONS[icon]} />
      </svg>
      <span>{children}</span>
    </span>
  )
}

export default Notice
