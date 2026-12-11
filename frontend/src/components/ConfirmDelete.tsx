import { useEffect, useId, useRef, useState, type ReactNode } from 'react'

type Props = {
  /** Text des Knopfs, der die Rückfrage öffnet. */
  label: string
  question: string
  /** Was genau gelöscht wird. */
  children: ReactNode
  confirmLabel: string
  /** Wirft, wenn nicht gelöscht werden konnte. */
  onConfirm: () => Promise<void>
  /** Zeichen im Knopf, sonst ein Papierkorb. */
  icon?: ReactNode
  /** Text im Knopf, während gelöscht wird. */
  busyLabel?: string
}

/** Papierkorb. */
function TrashIcon() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" className="trash-icon">
      <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" />
    </svg>
  )
}

/** Löschen erst nach einer Rückfrage (US-12). */
function ConfirmDelete(props: Props) {
  const { label, question, children, confirmLabel, onConfirm } = props
  const { icon = <TrashIcon />, busyLabel = 'Wird gelöscht …' } = props
  const [isAsking, setIsAsking] = useState(false)
  const [state, setState] = useState<'idle' | 'deleting' | 'error'>('idle')
  const openButton = useRef<HTMLButtonElement>(null)
  const cancelButton = useRef<HTMLButtonElement>(null)
  // Wohin der Fokus nach einem Wechsel der Ansicht soll.
  const focusNext = useRef<'open' | 'cancel' | null>(null)
  const id = useId()
  const deleting = state === 'deleting'

  useEffect(() => {
    if (focusNext.current === 'open') openButton.current?.focus()
    // Abbrechen zuerst, damit Enter nicht aus Versehen löscht.
    if (focusNext.current === 'cancel') cancelButton.current?.focus()
    focusNext.current = null
  })

  function cancel() {
    if (deleting) return
    setIsAsking(false)
    setState('idle')
    focusNext.current = 'open'
  }

  async function confirm() {
    if (deleting) return
    setState('deleting')
    try {
      await onConfirm()
    } catch {
      setState('error')
    }
  }

  if (!isAsking) {
    return (
      <button
        ref={openButton}
        key="ask"
        type="button"
        className="button secondary danger reveal"
        onClick={() => {
          setIsAsking(true)
          focusNext.current = 'cancel'
        }}
      >
        {icon}
        {label}
      </button>
    )
  }

  return (
    <div
      key="confirm"
      className="confirm-delete reveal"
      role="group"
      aria-labelledby={`${id}-question`}
      aria-describedby={`${id}-details`}
      onKeyDown={(event) => {
        if (event.key === 'Escape') cancel()
      }}
    >
      <p id={`${id}-question`} className="confirm-delete-question">
        {question}
      </p>
      <div id={`${id}-details`} className="confirm-delete-details">
        {children}
      </div>
      <div className="confirm-delete-actions">
        <button
          type="button"
          className="button danger"
          aria-disabled={deleting}
          onClick={() => void confirm()}
        >
          {deleting ? busyLabel : confirmLabel}
        </button>
        <button
          ref={cancelButton}
          type="button"
          className="button secondary"
          aria-disabled={deleting}
          onClick={cancel}
        >
          Abbrechen
        </button>
      </div>
      {state === 'error' && (
        <p className="error" role="alert">
          Das konnte nicht gelöscht werden. Lade die Seite neu und versuche es noch einmal.
        </p>
      )}
    </div>
  )
}

export default ConfirmDelete
