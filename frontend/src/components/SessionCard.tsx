import type { Activity } from '../api/activities'
import type { Recommendation, RunSummary } from '../api/today'
import { formatDurationShort, formatWeekday } from '../format'
import { describeSession, formatMinutes, RUN_KINDS } from '../sessions'
import { nameByTimeOfDay } from '../weeks'

type Props = {
  recommendation: Recommendation
  usedRuns: RunSummary[]
  activities: Activity[]
  /** Tag der Empfehlung, z. B. "Heute". */
  dayLabel: string
}

/** Die empfohlene Einheit mit Ablauf und Begründung. Die Farbe zeigt die Art. */
function SessionCard({ recommendation, usedRuns, activities, dayLabel }: Props) {
  const { session, is_general: isGeneral, facts, rule_text: ruleText } = recommendation
  const text = describeSession(session)

  return (
    <section className={`session ${session.kind}`} aria-labelledby="session-title">
      <div className="session-header">
        <div>
          <p className="session-day">
            {dayLabel}
            {isGeneral && ', allgemeine Empfehlung'}
          </p>
          <h2 id="session-title">{text.title}</h2>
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

      <div>
        {/* Der Ablauf steht darunter als Text, das Bild ist nur eine Ergänzung. */}
        {text.steps.length > 0 && (
          <div className="session-steps" aria-hidden="true">
            {text.steps.map((step, index) => (
              <span key={index} className={step.effort} style={{ flexGrow: step.minutes }} />
            ))}
          </div>
        )}
        <p className="session-summary">{text.summary}</p>
      </div>

      <details>
        <summary>Warum gerade das?</summary>
        <div className="why">
          <div>
            <p>
              Angewandte Regel: <strong>{ruleText}</strong>
            </p>
            <ul>
              {facts.map((fact) => (
                <li key={fact}>{fact}</li>
              ))}
            </ul>
          </div>
          {usedRuns.length > 0 && (
            <div>
              <p>
                {usedRuns.length === 1 ? 'Dieser Lauf hat' : 'Diese Läufe haben'} dazu geführt:
              </p>
              <ul>
                {usedRuns.map((run) => {
                  const activity = activities.find((item) => item.id === run.id)
                  return (
                    activity && (
                      <li key={run.id}>
                        {formatWeekday(activity.start_time)}:{' '}
                        {activity.title ?? nameByTimeOfDay(activity.start_time)},{' '}
                        {formatDurationShort(run.minutes * 60)}, {RUN_KINDS[run.kind]}
                      </li>
                    )
                  )
                })}
              </ul>
            </div>
          )}
        </div>
      </details>
    </section>
  )
}

export default SessionCard
