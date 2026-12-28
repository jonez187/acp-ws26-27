import { useRef, useState } from 'react'
import type { Pause } from '../api/today'
import { formatLongDay, formatMonthShort, formatShortDay, formatShortWeekday } from '../format'
import { addDays } from '../progress'
import SmoothHeight from './SmoothHeight'

type Props = {
  pause: Pause
  today: string
  /** Tag der Empfehlung. */
  day: string
  /** since: erster Tag, an dem es wieder ging. Wirft, wenn das nicht gespeichert wurde. */
  onFit: (since: string) => Promise<void>
}

/** Bis hierhin steht jeder Tag als Knopf da, darüber hinaus führt "Früher" zum Kalender. */
const MAX_BUTTONS = 3

function dayName(day: string, today: string): string {
  if (day === today) return 'Heute'
  return day === addDays(today, -1) ? 'Gestern' : formatShortDay(day)
}

/** Im Satz: "seit heute", "seit Fr, 1.1." */
function sinceName(day: string, today: string): string {
  return day < addDays(today, -1) ? formatShortDay(day) : dayName(day, today).toLowerCase()
}

/** Der erste neue Knopf bekommt den Fokus, per Tastatur ginge er sonst verloren. */
function focusOnce(button: HTMLButtonElement | null) {
  button?.focus()
}

/** Tage nach dem Beginn der Pause, der jüngste zuerst. */
function possibleDays({ start, latest }: Pause): string[] {
  const days = []
  for (let day = latest; day > start; day = addDays(day, -1)) days.push(day)
  return days
}

type CalendarProps = {
  /** Der jüngste zuerst. */
  days: string[]
  today: string
  selected: string | null
  isDisabled: boolean
  onSelect: (day: string) => void
}

/** Alle Tage der Pause, Montag bis Sonntag in einer Zeile. */
function PauseCalendar({ days, today, selected, isDisabled, onSelect }: CalendarProps) {
  const sorted = [...days].reverse()
  const weekday = (day: string) => (new Date(`${day}T12:00`).getDay() + 6) % 7
  const monday = addDays(sorted[0], -weekday(sorted[0]))
  return (
    <div className="pause-calendar">
      {Array.from({ length: 7 }, (_, index) => (
        <span key={index} aria-hidden="true">
          {formatShortWeekday(addDays(monday, index))}
        </span>
      ))}
      {sorted.map((item, index) => {
        const date = Number(item.slice(8))
        return (
          <button
            key={item}
            type="button"
            ref={index === 0 ? focusOnce : undefined}
            style={index === 0 ? { gridColumnStart: weekday(item) + 1 } : undefined}
            aria-label={formatLongDay(item)}
            aria-current={item === today ? 'date' : undefined}
            aria-pressed={item === selected}
            aria-disabled={isDisabled}
            onClick={() => onSelect(item)}
          >
            {date}
            {(index === 0 || date === 1) && <small>{formatMonthShort(item)}</small>}
          </button>
        )
      })}
    </div>
  )
}

/**
 * Beendet die Pause nach "Fühl mich nicht gut" oder korrigiert danach, seit wann es wieder ging
 * (US-38). Am ersten Tag der Pause gibt es nichts zu beenden, sie lässt sich zurücknehmen.
 */
function PauseControls({ pause, today, day, onFit }: Props) {
  const [isAsking, setIsAsking] = useState(false)
  const [showsCalendar, setShowsCalendar] = useState(false)
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'error'>('idle')
  const openButton = useRef<HTMLButtonElement>(null)
  const saving = saveState === 'saving'
  const isSick = pause.fit === null
  const days = possibleDays(pause)
  const buttons = days.length > MAX_BUTTONS ? days.slice(0, MAX_BUTTONS - 1) : days

  async function save(since: string) {
    if (saving) return
    setSaveState('saving')
    try {
      await onFit(since)
      setSaveState('idle')
      setIsAsking(false)
      setShowsCalendar(false)
      requestAnimationFrame(() => document.getElementById('session-title')?.focus())
    } catch {
      setSaveState('error')
    }
  }

  function open() {
    if (isSick && days.length === 1) {
      void save(day)
      return
    }
    // Beim Korrigieren geht es um frühere Tage.
    setShowsCalendar(!isSick && days.length > MAX_BUTTONS)
    setIsAsking(true)
  }

  function cancel() {
    setIsAsking(false)
    setShowsCalendar(false)
    setSaveState('idle')
    requestAnimationFrame(() => openButton.current?.focus())
  }

  if (isSick ? pause.start === day : !pause.can_change) return null

  return (
    <SmoothHeight className="pause-frame">
      {isAsking ? (
        <div key="ask" className="pause-days reveal" role="group" aria-label="Seit wann wieder fit?">
          <p>Seit wann?</p>
          {showsCalendar ? (
            <PauseCalendar
              days={days}
              today={today}
              selected={pause.fit}
              isDisabled={saving}
              onSelect={(item) => void save(item)}
            />
          ) : (
            buttons.map((item, index) => (
              <button
                key={item}
                type="button"
                className="reaction-button"
                ref={index === 0 ? focusOnce : undefined}
                aria-pressed={item === pause.fit}
                aria-disabled={saving}
                onClick={() => void save(item)}
              >
                {dayName(item, today)}
              </button>
            ))
          )}
          {!showsCalendar && days.length > buttons.length && (
            <button
              type="button"
              className="reaction-button"
              onClick={() => setShowsCalendar(true)}
            >
              Früher
            </button>
          )}
          <button type="button" className="link-button" onClick={cancel}>
            Abbrechen
          </button>
        </div>
      ) : (
        <div key="open" className="pause-days reveal">
          <p>
            {pause.fit
              ? `Wieder fit seit ${sinceName(pause.fit, today)}`
              : 'Geht es dir wieder gut?'}
          </p>
          <button
            ref={openButton}
            type="button"
            className={isSick ? 'reaction-button primary' : 'link-button'}
            aria-disabled={saving}
            onClick={open}
          >
            {isSick ? 'Wieder fit' : 'Ändern'}
          </button>
        </div>
      )}
      {saveState === 'error' && (
        <p className="reaction-error" role="alert">
          Das konnte nicht gespeichert werden. Lade die Seite neu und versuche es noch einmal.
        </p>
      )}
    </SmoothHeight>
  )
}

export default PauseControls
