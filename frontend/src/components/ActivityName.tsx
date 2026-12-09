import { useEffect, useRef, useState } from 'react'
import { renameActivity, type Activity } from '../api/activities'
import { nameByTimeOfDay } from '../weeks'

type Props = {
  activity: Activity
  /** id der Überschrift, damit die Seite auf sie verweisen kann. */
  headingId: string
  onRenamed: (activity: Activity) => void
}

/** Name des Laufs als Überschrift der Detailseite. Mit dem Stift lässt er sich ändern. */
function ActivityName({ activity, headingId, onRenamed }: Props) {
  const name = activity.title ?? nameByTimeOfDay(activity.start_time)
  // null: Der Name wird gerade nicht bearbeitet.
  const [draft, setDraft] = useState<string | null>(null)
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'error'>('idle')
  const inputRef = useRef<HTMLInputElement>(null)
  const editButtonRef = useRef<HTMLButtonElement>(null)
  const isEditing = draft !== null
  const wasEditing = useRef(false)

  useEffect(() => {
    // Der Fokus folgt der Bearbeitung, sonst ginge er per Tastatur verloren.
    if (isEditing) inputRef.current?.select()
    else if (wasEditing.current) editButtonRef.current?.focus()
    wasEditing.current = isEditing
  }, [isEditing])

  function stopEditing() {
    setDraft(null)
    setSaveState('idle')
  }

  async function save() {
    // Unverändert: Ein Name nach Tageszeit soll nicht zum eigenen Namen werden.
    if (draft === null || draft.trim() === name) return stopEditing()
    setSaveState('saving')
    try {
      onRenamed(await renameActivity(activity.id, draft.trim()))
      stopEditing()
    } catch {
      setSaveState('error')
    }
  }

  if (!isEditing) {
    return (
      <div className="activity-name">
        <h1 id={headingId}>{name}</h1>
        <button
          ref={editButtonRef}
          type="button"
          className="edit-button"
          aria-label={`${name} umbenennen`}
          onClick={() => setDraft(name)}
        >
          <svg viewBox="0 0 18 18" width="20" height="20" aria-hidden="true">
            <path d="M3 15l.8-3.6L12 3.2 14.8 6l-8.2 8.2z" />
          </svg>
        </button>
      </div>
    )
  }

  return (
    <form
      className="activity-name-form"
      onSubmit={(event) => {
        event.preventDefault()
        void save()
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') stopEditing()
      }}
    >
      {/* Die Überschrift bleibt für Screenreader bestehen, solange das Feld offen ist. */}
      <h1 id={headingId} className="visually-hidden">
        {name}
      </h1>
      <input
        ref={inputRef}
        aria-label="Name des Laufs"
        value={draft}
        maxLength={100}
        disabled={saveState === 'saving'}
        onChange={(event) => setDraft(event.target.value)}
      />
      <button type="submit" className="button small" disabled={saveState === 'saving'}>
        Speichern
      </button>
      <button type="button" className="button secondary small" onClick={stopEditing}>
        Abbrechen
      </button>
      {saveState === 'error' && (
        <p className="error" role="alert">
          Der Name konnte nicht gespeichert werden.
        </p>
      )}
      <p className="hint">Leer speichern, um den ursprünglichen Namen zurückzuholen.</p>
    </form>
  )
}

export default ActivityName
