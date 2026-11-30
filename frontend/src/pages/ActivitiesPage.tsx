import { useEffect, useState } from 'react'
import { fetchActivities, type Activity } from '../api/activities'
import ActivityItem from '../components/ActivityItem'
import { formatDistance, formatHours } from '../format'
import { hrefFor } from '../routing'
import { groupByWeek, type ActivityWeek } from '../weeks'

// Zunächst sind so viele Wochen sichtbar, bis mindestens so viele Läufe dastehen.
const INITIAL_RUNS = 10

type LoadState =
  | { kind: 'loading' }
  | { kind: 'error' }
  // now: Zeitpunkt des Ladens, danach richtet sich "Diese Woche".
  | { kind: 'ready'; runs: Activity[]; now: Date }

function firstWeeks(weeks: ActivityWeek[]): ActivityWeek[] {
  let runs = 0
  return weeks.filter((week) => {
    const isVisible = runs < INITIAL_RUNS
    runs += week.runs.length
    return isVisible
  })
}

function ActivitiesPage() {
  const [state, setState] = useState<LoadState>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [showAll, setShowAll] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    fetchActivities(controller.signal)
      .then((runs) => setState({ kind: 'ready', runs, now: new Date() }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: 'error' })
      })
    return () => controller.abort()
  }, [attempt])

  function retry() {
    setState({ kind: 'loading' })
    setAttempt((current) => current + 1)
  }

  function replaceRun(changed: Activity) {
    setState((current) =>
      current.kind === 'ready'
        ? {
            ...current,
            runs: current.runs.map((run) => (run.id === changed.id ? changed : run)),
          }
        : current,
    )
  }

  const weeks = state.kind === 'ready' ? groupByWeek(state.runs, state.now) : []
  const visibleWeeks = showAll ? weeks : firstWeeks(weeks)

  return (
    <>
      <h1>Aktivitäten</h1>

      {state.kind === 'loading' && (
        <p className="subtitle" role="status">
          Deine Läufe werden geladen …
        </p>
      )}

      {state.kind === 'error' && (
        <div role="alert">
          <p className="error">Deine Läufe konnten nicht geladen werden. Läuft das Backend?</p>
          <button type="button" className="button secondary" onClick={retry}>
            Erneut versuchen
          </button>
        </div>
      )}

      {state.kind === 'ready' && state.runs.length === 0 && (
        <section className="card empty-state">
          <h2>Noch keine Läufe</h2>
          <p>Importiere deine ersten Läufe, dann stehen sie hier nach Wochen geordnet.</p>
          <a className="button" href={hrefFor('import')}>
            Läufe importieren
          </a>
        </section>
      )}

      {visibleWeeks.map((week) => (
        <section key={week.monday.getTime()} className="activity-week" aria-label={week.title}>
          <div className="week-header">
            <h2>{week.title}</h2>
            <p>
              <span>
                {week.runs.length} {week.runs.length === 1 ? 'Lauf' : 'Läufe'}
              </span>
              <span>{formatDistance(week.distance_m)}</span>
              <span>{formatHours(week.moving_time_s)}</span>
            </p>
          </div>
          <ul>
            {week.runs.map((run) => (
              <ActivityItem key={run.id} run={run} onRenamed={replaceRun} />
            ))}
          </ul>
        </section>
      ))}

      {weeks.length > visibleWeeks.length && (
        <button type="button" className="button secondary" onClick={() => setShowAll(true)}>
          Ältere Läufe anzeigen
        </button>
      )}
    </>
  )
}

export default ActivitiesPage
