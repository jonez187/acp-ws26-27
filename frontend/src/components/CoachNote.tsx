import { useEffect, useId, useRef, useState } from 'react'
import {
  destination,
  fetchAiSettings,
  modelName,
  saveNoteConsent,
  type AiSettings,
} from '../api/ai'
import type { Note, NoteOutcome, Reaction } from '../api/today'
import SmoothHeight from './SmoothHeight'

type Props = {
  note: Note | null
  reaction: Reaction | null
  /** Tag der Empfehlung, "heute" oder "morgen". */
  day: string
  /** Wirft, wenn der Hinweis nicht gesendet werden konnte. null entfernt ihn. */
  onSend: (text: string | null) => Promise<NoteOutcome>
  /** Beginnt die Pause, siehe PauseControls. Wirft, wenn das nicht ging. */
  onPause: () => Promise<void>
}

type SendState = 'idle' | 'sending' | 'error' | 'invalid' | 'failed'

const MAX_LENGTH = 500

const PROBLEMS: Partial<Record<SendState, string>> = {
  error: 'Die KI ist gerade nicht erreichbar. Es gilt die Empfehlung der Regeln.',
  invalid: 'Die Antwort der KI passte nicht zu den Angaben. Es gilt die Empfehlung der Regeln.',
  failed: 'Das konnte nicht gesendet werden. Lade die Seite neu und versuche es noch einmal.',
}

/**
 * Hinweis zum Tag in eigenen Worten (US-15). Die KI wählt danach aus dem, was die Regeln
 * erlauben. Vor dem ersten Senden wird die Einwilligung abgefragt.
 */
function CoachNote({ note, reaction, day, onSend, onPause }: Props) {
  const [settings, setSettings] = useState<AiSettings>()
  const [isEditing, setIsEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [sendState, setSendState] = useState<SendState>('idle')
  const openButton = useRef<HTMLButtonElement>(null)
  const changeButton = useRef<HTMLButtonElement>(null)
  const textField = useRef<HTMLTextAreaElement>(null)
  // Wohin der Fokus nach einem Wechsel der Ansicht soll.
  const focusNext = useRef<'open' | 'change' | 'text' | null>(null)
  const id = useId()
  const sending = sendState === 'sending'

  useEffect(() => {
    const controller = new AbortController()
    fetchAiSettings(controller.signal)
      .then(setSettings)
      // Ohne Einstellung kein Hinweis. Die Empfehlung der Regeln gilt ohnehin.
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const target = { open: openButton, change: changeButton, text: textField }[
      focusNext.current ?? 'open'
    ]
    if (focusNext.current) target.current?.focus()
    focusNext.current = null
  })

  if (!settings?.available || !settings.enabled || reaction === 'unwell') return null

  function edit(text: string) {
    setDraft(text)
    setSendState('idle')
    setIsEditing(true)
    focusNext.current = 'text'
  }

  function cancel() {
    if (sending) return
    setIsEditing(false)
    setSendState('idle')
    focusNext.current = note ? 'change' : 'open'
  }

  async function send(text: string | null) {
    if (sending) return
    setSendState('sending')
    try {
      if (text && !settings?.note_consent) setSettings(await saveNoteConsent(true))
      const outcome = await onSend(text)
      if (outcome === 'error' || outcome === 'invalid') {
        setSendState(outcome)
        return
      }
      setSendState('idle')
      setIsEditing(false)
      focusNext.current = outcome === 'chosen' ? 'change' : 'open'
    } catch {
      setSendState('failed')
    }
  }

  async function pause() {
    if (sending) return
    setSendState('sending')
    try {
      await onPause()
      setSendState('idle')
      requestAnimationFrame(() => document.getElementById('session-title')?.focus())
    } catch {
      setSendState('failed')
    }
  }

  if (!isEditing && note) {
    return (
      <SmoothHeight className="coach-note-frame">
        <div key="note" className="coach-note reveal">
          <p role="status">
            <strong>Dein Hinweis:</strong> „{note.text}“
          </p>
          {note.complaint && (
            <>
              <p>Bei starken oder anhaltenden Beschwerden lass das bitte ärztlich abklären.</p>
              <button
                type="button"
                className="reaction-button"
                aria-disabled={sending}
                onClick={() => void pause()}
              >
                Pause, bis ich wieder fit bin
              </button>
            </>
          )}
          <div className="coach-note-actions">
            <button
              ref={changeButton}
              type="button"
              className="link-button"
              aria-disabled={sending}
              onClick={() => edit(note.text)}
            >
              Ändern
            </button>
            <button
              type="button"
              className="link-button"
              aria-disabled={sending}
              onClick={() => void send(null)}
            >
              Entfernen
            </button>
          </div>
          {sendState === 'failed' && (
            <p className="coach-note-problem" role="alert">
              {PROBLEMS.failed}
            </p>
          )}
        </div>
      </SmoothHeight>
    )
  }

  if (!isEditing) {
    return (
      <SmoothHeight className="coach-note-frame">
        <div key="open" className="coach-note reveal">
          <button
            ref={openButton}
            type="button"
            className="coach-note-open"
            onClick={() => edit('')}
          >
            <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
              <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H11l-4.5 4v-4h0A2.5 2.5 0 0 1 4 13.5Z" />
              <path d="M8.5 8.5h7M8.5 11.5h4.5" />
            </svg>
            <span>
              <span className="coach-note-title">
                Sag dem Coach, was {day} los ist <span className="beta">Beta</span>
              </span>
              <span className="coach-note-sub">
                Wenig Zeit, müde oder richtig Lust? Die Empfehlung passt sich an, im Rahmen der
                Regeln.
              </span>
            </span>
          </button>
        </div>
      </SmoothHeight>
    )
  }

  const needsConsent = !settings.note_consent
  return (
    <SmoothHeight className="coach-note-frame">
      <form
        key="form"
        className="coach-note reveal"
        onSubmit={(event) => {
          event.preventDefault()
          const text = draft.trim()
          if (text) void send(text)
          else textField.current?.focus()
        }}
      >
        <div className="coach-note-heading">
          <label htmlFor={`${id}-text`}>Was sollte der Coach {day} wissen?</label>
          <span className="beta">Beta</span>
        </div>
        <textarea
          ref={textField}
          id={`${id}-text`}
          rows={3}
          maxLength={MAX_LENGTH}
          value={draft}
          aria-describedby={`${id}-hint`}
          onChange={(event) => setDraft(event.target.value)}
        />
        <p id={`${id}-hint`} className="coach-note-hint">
          Zum Beispiel wenig Zeit, schlecht geschlafen oder richtig Lust. Die KI wählt aus dem, was
          die Regeln {day} erlauben.
        </p>
        {needsConsent && (
          <div className="coach-note-consent">
            <p>
              <strong>Bevor dein Hinweis rausgeht:</strong> Er geht {destination(settings.host)}
              {settings.model && ` (Modell ${modelName(settings.model)})`}, zusammen mit den Angaben
              zu deiner Empfehlung. Schreib nur, was du teilen möchtest, denn auch Angaben zu deiner
              Gesundheit gehen dann dorthin.
            </p>
            <p>Gespeichert wird der Hinweis nur für diesen Tag. Widerrufen kannst du im Profil.</p>
          </div>
        )}
        <div className="coach-note-actions">
          <button type="submit" className="reaction-button primary" aria-disabled={sending}>
            {sending ? 'Wird gesendet …' : needsConsent ? 'Einverstanden und senden' : 'Senden'}
          </button>
          <button type="button" className="link-button" aria-disabled={sending} onClick={cancel}>
            Abbrechen
          </button>
        </div>
        <p className="coach-note-problem" role="status">
          {sending ? 'Die KI wählt passend zu deinem Hinweis …' : (PROBLEMS[sendState] ?? '')}
        </p>
      </form>
    </SmoothHeight>
  )
}

export default CoachNote
