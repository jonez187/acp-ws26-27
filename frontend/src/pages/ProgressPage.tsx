import { useEffect, useRef, useState } from 'react'
import { fetchProgress, type Progress } from '../api/progress'
import WeekHistory from '../components/WeekHistory'
import WeekView from '../components/WeekView'
import { formatWeekRange } from '../format'
import { comparisonFor, firstRunWeek, takeReturnWeek } from '../progress'
import { hrefFor } from '../routing'

type LoadState = { kind: 'loading' } | { kind: 'error' } | { kind: 'ready'; progress: Progress }


/** Wochen zum Blättern und der Verlauf über zwölf Wochen (US-14). */
function ProgressPage() {
  const [state, setState] = useState<LoadState>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)
  // Montag der gewählten Woche, null: die laufende Woche
  const [selected, setSelected] = useState<string | null>(takeReturnWeek)
  const weekRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetchProgress(controller.signal)
      .then((progress) => setState({ kind: 'ready', progress }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: 'error' })
      })
    return () => controller.abort()
  }, [attempt])

  function retry() {
    setState({ kind: 'loading' })
    setAttempt((current) => current + 1)
  }

  if (state.kind !== 'ready') {
    return (
      <>
        <h1>Fortschritt</h1>
        {state.kind === 'loading' ? (
          <p className="subtitle" role="status">
            Deine Läufe werden geladen …
          </p>
        ) : (
          <div role="alert">
            <p className="error">Deine Läufe konnten nicht geladen werden. Läuft das Backend?</p>
            <button type="button" className="button secondary" onClick={retry}>
              Erneut versuchen
            </button>
          </div>
        )}
      </>
    )
  }

  const { weeks, today } = state.progress
  const last = weeks.length - 1
  const first = firstRunWeek(weeks)

  if (first < 0) {
    return (
      <>
        <h1>Fortschritt</h1>
        <section className="card empty-state">
          <h2>Noch keine Läufe</h2>
          <p>Importiere deine ersten Läufe, dann siehst du hier deine Wochen und ihren Verlauf.</p>
          <a className="button" href={hrefFor('import')}>
            Läufe importieren
          </a>
        </section>
      </>
    )
  }

  const found = weeks.findIndex((week) => week.start === selected)
  const index = found >= 0 ? found : last
  const week = weeks[index]
  const year = week.start.slice(0, 4)
  const dates = formatWeekRange(week.start) + (year === today.slice(0, 4) ? '' : ` ${year}`)
  const older = index < last - 1
  const select = (target: number) => setSelected(target === last ? null : weeks[target].start)

  function selectFromChart(target: number) {
    select(target)
    const top = weekRef.current?.getBoundingClientRect().top ?? 0
    if (top < 0) {
      const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
      weekRef.current?.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' })
    }
  }

  return (
    <>
      <h1>Fortschritt</h1>
      <p className="subtitle">Deine Wochen im Überblick und wie sich dein Umfang entwickelt.</p>
      <div ref={weekRef} className="progress-week">
        <WeekView
          week={week}
          title={index === last ? 'Diese Woche' : older ? dates : 'Letzte Woche'}
          note={older ? `vor ${last - index} Wochen` : dates}
          today={today}
          comparison={comparisonFor(weeks, index)}
          // Vor dem ersten Lauf gibt es nichts zu sehen.
          onOlder={index > first ? () => select(index - 1) : null}
          onNewer={index < last ? () => select(index + 1) : null}
          onLatest={index < last ? () => select(last) : null}
        />
      </div>
      <WeekHistory
        weeks={weeks}
        selected={index}
        onSelect={selectFromChart}
      />
    </>
  )
}

export default ProgressPage
