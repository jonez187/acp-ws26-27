import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { fetchProgress, type Progress } from '../api/progress'
import BestTimes from '../components/BestTimes'
import WeekHistory from '../components/WeekHistory'
import WeekView from '../components/WeekView'
import { formatWeekRange } from '../format'
import { comparisonFor, firstRunWeek, takeReturnWeek } from '../progress'
import { hrefFor } from '../routing'
import Skeleton from '../components/Skeleton'
import TrackMark from '../components/TrackMark'

type LoadState = { kind: 'loading' } | { kind: 'error' } | { kind: 'ready'; progress: Progress }

/** Wochen zum Blättern, der Verlauf über zwölf Wochen (US-14) und Bestzeiten (US-23). */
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
          <Skeleton variant="progress" label="Deine Läufe werden geladen …" />
        ) : (
          <div role="alert">
            <p className="error">Deine Läufe konnten gerade nicht geladen werden. Versuch es gleich noch einmal.</p>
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
          <TrackMark />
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
  function select(target: number, slide = true) {
    const next = target === last ? null : weeks[target].start
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (!slide || !document.startViewTransition || reduced || target === index) {
      setSelected(next)
      return
    }
    // Die alte Woche gleitet hinaus, die neue aus der Gegenrichtung herein, siehe index.css.
    const root = document.documentElement
    root.dataset.slide = target > index ? 'forward' : 'back'
    const transition = document.startViewTransition(() => flushSync(() => setSelected(next)))
    void transition.finished.finally(() => delete root.dataset.slide)
  }

  function selectFromChart(target: number) {
    const top = weekRef.current?.getBoundingClientRect().top ?? 0
    // Wird dabei gescrollt, gleitet nichts, sonst verrutscht das Bild der alten Woche.
    select(target, top >= 0)
    if (top < 0) {
      const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
      weekRef.current?.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' })
    }
  }

  return (
    <>
      <h1>Fortschritt</h1>
      <p className="subtitle">Deine Wochen, dein Umfang und deine Bestzeiten.</p>
      <div ref={weekRef} className="progress-week">
        <WeekView
          week={week}
          position={index}
          title={index === last ? 'Diese Woche' : older ? dates : 'Letzte Woche'}
          note={older ? `vor ${last - index} Wochen` : dates}
          today={today}
          comparison={comparisonFor(weeks, index)}
          // Vor dem ersten Lauf gibt es nichts zu sehen.
          onOlder={index > first ? () => select(index - 1) : null}
          onNewer={index < last ? () => select(index + 1) : null}
          onLatest={index < last ? () => select(last) : null}
          zones={state.progress.zones}
        />
      </div>
      <WeekHistory weeks={weeks} selected={index} onSelect={selectFromChart} />
      <BestTimes bests={state.progress.best_times} today={today} />
    </>
  )
}

export default ProgressPage
