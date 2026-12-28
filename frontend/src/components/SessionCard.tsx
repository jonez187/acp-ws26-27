import { useRef, useState } from 'react'
import type { Activity } from '../api/activities'
import type {
  Note,
  NoteOutcome,
  Pause,
  Reaction,
  Recommendation,
  RunSummary,
} from '../api/today'
import { formatHours, formatShortDay, formatWeekdayOnly } from '../format'
import { useHasChanged } from '../motion'
import { describeSession, formatMinutes, RUN_KINDS } from '../sessions'
import { nameByTimeOfDay } from '../weeks'
import AiAlternative from './AiAlternative'
import AiExplanation from './AiExplanation'
import AiPanel from './AiPanel'
import CoachNote from './CoachNote'
import DayReaction from './DayReaction'
import PauseControls from './PauseControls'
import PlanLink from './PlanLink'

type Props = {
  recommendation: Recommendation
  usedRuns: RunSummary[]
  activities: Activity[]
  /** Tag der Empfehlung, z. B. "Heute". */
  dayLabel: string
  reaction: Reaction | null
  canShorten: boolean
  onReact: (reaction: Reaction | null) => Promise<void>
  pause: Pause | null
  today: string
  /** Wie dayLabel, als Datum. */
  day: string
  onFit: (since: string) => Promise<void>
  /** Siehe DayReaction. */
  shortRun: boolean | null
  onShortRun: (chosen: boolean) => Promise<void>
  note: Note | null
  onNote: (text: string | null) => Promise<NoteOutcome>
  /** Übernimmt oder verwirft die Alternative der KI. Wirft, wenn das nicht ging. */
  onDecideAlternative: (accept: boolean) => Promise<void>
  /** Welche Begründung zu sehen ist, sobald sie aufgeklappt und geladen ist. */
  onTextShown: (source: 'ai' | 'rules') => void
}

/** "in deinem Rhythmus ein harter Tag" → "In deinem Rhythmus ein harter Tag" */
function sentence(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** 40.1 → "40 min", 75 → "1:15 h" */
function runMinutes(minutes: number): string {
  return minutes < 59.5 ? `${Math.round(minutes)} min` : formatHours(minutes * 60)
}

/** Die empfohlene Einheit mit Ablauf und Begründung. Die Farbe zeigt die Art. */
function SessionCard(props: Props) {
  const { recommendation, usedRuns, activities, dayLabel, reaction, canShorten, onReact } = props
  const { note, onNote, onDecideAlternative, onTextShown, pause } = props
  const { session, is_general: isGeneral, facts, rule_text: ruleText } = recommendation
  const text = describeSession(session)
  const isSick = pause !== null && pause.fit === null
  // Die KI wird erst gefragt, wenn jemand die Begründung sehen will. Danach bleibt die
  // Erklärung stehen, auch beim Zuklappen, sonst springt der Inhalt beim Schließen.
  const [isOpen, setIsOpen] = useState(false)
  const explanationKey = JSON.stringify([dayLabel, recommendation])
  const [openedFor, setOpenedFor] = useState<string | null>(null)
  if (isOpen && openedFor !== explanationKey) setOpenedFor(explanationKey)
  const details = useRef<HTMLDetailsElement>(null)
  const hasSuggestion = !!note?.alternative && note.accepted !== false
  // Eine neue Einheit, etwa nach "Weniger Zeit", blendet sichtbar über.
  const shown = JSON.stringify([session, isGeneral, note?.text ?? null])
  const swap = useHasChanged(shown) ? ' session-swap' : ''

  return (
    <section className={`session ${session.kind}`} aria-labelledby="session-title">
      <div key={`header-${shown}`} className={`session-header${swap}`}>
        <div>
          <p className="session-day">
            {dayLabel}
            {note ? ', nach deinem Hinweis' : isGeneral && ', allgemeine Empfehlung'}
          </p>
          {/* Fokusziel, wenn die Alternative der KI übernommen wurde. */}
          <h2 id="session-title" tabIndex={-1}>
            {text.title}
          </h2>
        </div>
        {session.minutes && (
          <dl>
            <div>
              <dt>Dauer</dt>
              <dd>{formatMinutes(session.minutes)}</dd>
            </div>
            <div>
              <dt>Intensität</dt>
              <dd>{text.intensity}</dd>
            </div>
          </dl>
        )}
      </div>

      <div key={`steps-${shown}`} className={swap.trim() || undefined}>
        {/* Der Ablauf steht darunter als Text, das Bild ist nur eine Ergänzung. */}
        {text.steps.length > 0 && (
          <div className="session-steps" aria-hidden="true">
            {text.steps.map((step, index) => (
              <span key={index} className={step.effort} style={{ flexGrow: step.minutes }} />
            ))}
          </div>
        )}
        <p className="session-summary">
          {isSick ? 'Pause, bis du wieder fit bist.' : text.summary}
        </p>
        {recommendation.plan_problem && !note && (
          <p className="session-plan-problem">{recommendation.plan_problem}</p>
        )}
      </div>

      {/* Ab dem zweiten Tag der Pause zählt nur, ob es wieder geht. */}
      {(!isSick || pause.start === props.day) && (
        <DayReaction
          reaction={reaction}
          day={dayLabel.toLowerCase()}
          canShorten={canShorten}
          onReact={async (next) => {
            await onReact(next)
            // Nach einem Rückfall verschwinden diese Knöpfe, per Tastatur ginge der Fokus verloren.
            requestAnimationFrame(() => {
              if (document.activeElement === document.body) {
                document.getElementById('session-title')?.focus()
              }
            })
          }}
          shortRun={props.shortRun}
          onShortRun={props.onShortRun}
        />
      )}
      {pause && (
        <PauseControls
          key={pause.start}
          pause={pause}
          today={props.today}
          day={props.day}
          onFit={props.onFit}
        />
      )}

      <CoachNote
        note={note}
        reaction={reaction}
        day={dayLabel.toLowerCase()}
        onPause={() => onReact('unwell')}
        onSend={async (text) => {
          const outcome = await onNote(text)
          // Sonst sieht man nicht, dass der Hinweis angekommen ist und was die KI dazu sagt.
          if (outcome === 'chosen' && details.current) {
            details.current.open = true
            const opened = details.current
            requestAnimationFrame(() => opened.scrollIntoView({ block: 'nearest' }))
          }
          return outcome
        }}
      />

      {isSick && (
        <details>
          <summary>Wann wieder laufen?</summary>
          <ul className="pause-help">
            <li>Nach Fieber oder Grippe: nach 2 bis 3 Tagen ohne Beschwerden</li>
            <li>Nach einer Verletzung: wenn 30 min schnelles Gehen nicht wehtut</li>
            <li>
              Bei Schmerzen in der Brust, Atemnot oder Herzrasen: erst ärztlich abklären lassen
            </li>
          </ul>
        </details>
      )}

      <details
        ref={details}
        onToggle={(event) => {
          const open = event.currentTarget.open
          setIsOpen(open)
          if (open && note) onTextShown('ai')
        }}
      >
        <summary>Warum gerade das?</summary>
        <div className="why">
          {/* Mit Hinweis begründet die KI ihre Wahl, sonst erklärt sie die Empfehlung. */}
          {note ? (
            <div
              className={`ai-answer${hasSuggestion || note.to_plan ? ' has-suggestion' : ''}${note.to_plan ? ' has-plan' : ''}`}
            >
              <AiPanel title="Warum die KI so gewählt hat" model={note.model}>
                <p className="ai-text">{note.reason}</p>
              </AiPanel>
              <AiAlternative
                note={note}
                onDecide={async (accept) => {
                  await onDecideAlternative(accept)
                  if (!accept) return
                  requestAnimationFrame(() => document.getElementById('session-title')?.focus())
                }}
              />
              {note.to_plan && (
                <PlanLink className="answer-plan">
                  {note.plan_day ? `${formatWeekdayOnly(note.plan_day)} planen` : 'Nächste 7 Tage planen'}
                </PlanLink>
              )}
            </div>
          ) : (
            openedFor === explanationKey && (
              <AiExplanation key={explanationKey} onShown={onTextShown} />
            )
          )}
          <div className="why-rules">
            <div>
              <h3>Regel</h3>
              <p className="why-rule">{sentence(ruleText)}</p>
              <ul className="why-facts">
                {facts.map((fact) => (
                  <li key={fact}>{fact}</li>
                ))}
              </ul>
            </div>
            {usedRuns.length > 0 && (
              <div>
                <h3>{usedRuns.length === 1 ? 'Dein Lauf dazu' : 'Deine Läufe dazu'}</h3>
                <ul className="why-runs">
                  {usedRuns.map((run) => {
                    const activity = activities.find((item) => item.id === run.id)
                    return (
                      activity && (
                        <li key={run.id}>
                          <span className="why-run-day">{formatShortDay(run.day)}</span>
                          <span className="why-run-name">
                            {activity.title ?? nameByTimeOfDay(activity.start_time)}
                          </span>
                          <span className="why-run-meta">
                            {runMinutes(run.minutes)}, {RUN_KINDS[run.kind]}
                          </span>
                        </li>
                      )
                    )
                  })}
                </ul>
              </div>
            )}
          </div>
        </div>
      </details>
    </section>
  )
}

export default SessionCard
