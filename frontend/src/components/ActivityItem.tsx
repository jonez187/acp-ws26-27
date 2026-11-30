import { useEffect, useRef, useState } from 'react'
import { renameActivity, type Activity } from '../api/activities'
import { formatDistance, formatDurationShort, formatPace, formatWeekdayTime } from '../format'
import { nameByTimeOfDay } from '../weeks'
import RouteShape from './RouteShape'

type Props = {
  run: Activity
  onRenamed: (run: Activity) => void
}

function Figure({ value }: { value: string }) {
  const [number, unit] = value.split(' ')
  return (
    <span className="figure">
      <strong>{number}</strong> {unit}
    </span>
  )
}

/** Ein Lauf in der Liste. Der Name lässt sich an Ort und Stelle ändern. */
function ActivityItem({ run, onRenamed }: Props) {
  const name = run.title ?? nameByTimeOfDay(run.start_time)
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
      onRenamed(await renameActivity(run.id, draft.trim()))
      stopEditing()
    } catch {
      setSaveState('error')
    }
  }

  return (
    <li className="activity">
      <RouteShape route={run.route} />
      <div className="activity-body">
        <div className="activity-title">
          {isEditing ? (
            <form
              onSubmit={(event) => {
                event.preventDefault()
                void save()
              }}
              onKeyDown={(event) => {
                if (event.key === 'Escape') stopEditing()
              }}
            >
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
            </form>
          ) : (
            <h3>
              <span title={name}>{name}</span>
              <button
                ref={editButtonRef}
                type="button"
                className="edit-button"
                aria-label={`${name} umbenennen`}
                onClick={() => setDraft(name)}
              >
                <svg viewBox="0 0 18 18" width="18" height="18" aria-hidden="true">
                  <path d="M3 15l.8-3.6L12 3.2 14.800 6l-8.200 8.200z" />
                </svg>
              </button>
            </h3>
          )}
          <p>{formatWeekdayTime(run.start_time)}</p>
        </div>
        <div className="activity-figures">
          <Figure value={formatDistance(run.distance_m)} />
          <Figure value={formatDurationShort(run.moving_time_s)} />
          <Figure value={formatPace(run.avg_pace_s_per_km)} />
          {run.avg_hr !== null && <Figure value={`${run.avg_hr} bpm`} />}
        </div>
      </div>
    </li>
  )
}

export default ActivityItem
