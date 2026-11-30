import { useEffect, useState } from 'react'
import { fetchActivities, type Activity } from '../api/activities'
import { fetchDashboard, type Dashboard } from '../api/dashboard'
import KeyFigures from '../components/KeyFigures'
import RunList from '../components/RunList'
import WeekChart from '../components/WeekChart'
import { formatWeekRange } from '../format'
import { hrefFor } from '../routing'

type LoadState =
  | { kind: 'loading' }
  | { kind: 'error' }
  | { kind: 'ready'; dashboard: Dashboard; runs: Activity[] }

function DashboardPage() {
  const [state, setState] = useState<LoadState>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([fetchDashboard(controller.signal), fetchActivities(controller.signal)])
      .then(([dashboard, runs]) => setState({ kind: 'ready', dashboard, runs }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: 'error' })
      })
    return () => controller.abort()
  }, [attempt])

  function retry() {
    setState({ kind: 'loading' })
    setAttempt((current) => current + 1)
  }

  const currentWeek = state.kind === 'ready' ? state.dashboard.weeks.at(-1) : undefined

  return (
    <>
      <h1>Dashboard</h1>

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

      {state.kind === 'ready' && state.dashboard.run_count === 0 && (
        <section className="card empty-state">
          <h2>Noch keine Läufe</h2>
          <p>Importiere deine ersten Läufe, dann siehst du hier deinen Trainingsumfang.</p>
          <a className="button" href={hrefFor('import')}>
            Läufe importieren
          </a>
        </section>
      )}

      {state.kind === 'ready' && state.dashboard.run_count > 0 && currentWeek && (
        <>
          <p className="subtitle">
            Diese Woche · KW {currentWeek.iso_week} · {formatWeekRange(currentWeek.start)}
          </p>
          <KeyFigures
            week={currentWeek}
            plannedDays={state.dashboard.planned_days}
            comparison={state.dashboard.comparison}
          />
          <section className="card dashboard-section">
            <h2>Umfang pro Woche</h2>
            <p className="hint">Kilometer pro Kalenderwoche, die laufende Woche ist heller</p>
            <WeekChart weeks={state.dashboard.weeks} />
          </section>
          <section className="card dashboard-section">
            <RunList runs={state.runs} />
          </section>
        </>
      )}
    </>
  )
}

export default DashboardPage
