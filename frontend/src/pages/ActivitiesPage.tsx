import { useEffect, useId, useRef, useState } from 'react'
import {
  forgetOpened,
  getOpened,
  getSavedQuery,
  matchesQuery,
  saveQuery,
  takeDeleted,
} from '../activityList'
import { fetchActivities, type Activity } from '../api/activities'
import ActivityItem from '../components/ActivityItem'
import SessionItem from '../components/SessionItem'
import { formatDistance, formatHours, formatLongDate } from '../format'
import { hrefFor } from '../routing'
import { groupByWeek, groupSessions, mainOf, type ActivityWeek } from '../weeks'
import Skeleton from '../components/Skeleton'
import Notice from '../components/Notice'
import TrackMark from '../components/TrackMark'

// Zunächst sind so viele Wochen sichtbar, bis mindestens so viele Läufe dastehen.
const INITIAL_RUNS = 10

type LoadState =
  | { kind: 'loading' }
  | { kind: 'error' }
  // now: Zeitpunkt des Ladens, danach richtet sich "Diese Woche".
  | { kind: 'ready'; runs: Activity[]; now: Date }

// Ein- und Auslaufen gehören zur Einheit und zählen nicht als eigene Läufe (US-32).
const sessionsOf = (runs: Activity[]) => groupSessions(runs, (run) => run)

function firstWeeks(weeks: ActivityWeek[]): ActivityWeek[] {
  let runs = 0
  return weeks.filter((week) => {
    const isVisible = runs < INITIAL_RUNS
    runs += sessionsOf(week.runs).length
    return isVisible
  })
}

/** Passt eine Aufzeichnung einer Einheit, erscheint die ganze Einheit. */
function findRuns(runs: Activity[], search: string): Activity[] {
  const matches = new Set(runs.filter((run) => matchesQuery(run, search)).map((run) => run.id))
  const sessions = new Set(
    runs.filter((run) => matches.has(run.id) && run.session_id != null).map((run) => run.session_id),
  )
  return runs.filter(
    (run) => matches.has(run.id) || (run.session_id != null && sessions.has(run.session_id)),
  )
}

function ActivitiesPage() {
  const [state, setState] = useState<LoadState>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [showAll, setShowAll] = useState(false)
  const [query, setQuery] = useState(getSavedQuery)
  // Zurück aus einem Lauf: Dort geht es weiter, wo man ihn geöffnet hat.
  const [opened] = useState(getOpened)
  // Nach dem Löschen eines Laufs auf dessen Seite.
  const [deleted] = useState(takeDeleted)
  const deletedNote = useRef<HTMLSpanElement>(null)
  const searchId = useId()
  const searchField = useRef<HTMLInputElement>(null)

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

  useEffect(() => {
    // Der Knopf zum Löschen ist weg, per Tastatur geht es hier weiter.
    deletedNote.current?.focus()
  }, [])

  useEffect(() => {
    if (state.kind !== 'ready' || opened === null) return
    const link = document.querySelector<HTMLElement>(`[data-activity="${opened}"]`)
    link?.scrollIntoView({ block: 'center' })
    link?.focus({ preventScroll: true })
    forgetOpened()
  }, [state.kind, opened])

  const search = query.trim()
  const found = state.kind === 'ready' ? findRuns(state.runs, search) : []
  const foundCount = sessionsOf(found).length
  const weeks = state.kind === 'ready' ? groupByWeek(found, state.now) : []
  // Beim Suchen und nach dem Öffnen eines älteren Laufs sollen alle Treffer dastehen.
  const isOpenedHidden =
    opened !== null && !firstWeeks(weeks).some((week) => week.runs.some((run) => run.id === opened))
  const visibleWeeks = showAll || search || isOpenedHidden ? weeks : firstWeeks(weeks)

  function changeQuery(value: string) {
    setQuery(value)
    saveQuery(value)
  }

  const runs = state.kind === 'ready' ? state.runs : []
  const hasRuns = runs.length > 0
  const runCount = sessionsOf(runs).length

  return (
    <>
      <div className="activities-head">
        <div>
          <h1>Aktivitäten</h1>
          {hasRuns && (
            <p className="activities-summary">
              {runCount} {runCount === 1 ? 'Lauf' : 'Läufe'},{' '}
              {formatDistance(runs.reduce((sum, run) => sum + run.distance_m, 0))} seit dem{' '}
              {formatLongDate(runs.at(-1)!.start_time)}
            </p>
          )}
        </div>
        {deleted && (
          <p className="deleted-note" role="status">
            <Notice icon="trash" noticeRef={deletedNote}>
              „{deleted}“ wurde gelöscht.
            </Notice>
          </p>
        )}
        {hasRuns && (
          <div className="activity-search" role="search">
            <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
              <circle cx="8.5" cy="8.5" r="5.5" />
              <path d="m13 13 4.5 4.5" />
            </svg>
            <input
              ref={searchField}
              id={searchId}
              type="search"
              value={query}
              aria-label="Läufe durchsuchen"
              placeholder="Name, Wochentag, Monat, Datum"
              aria-describedby={`${searchId}-result`}
              onChange={(event) => changeQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Escape') changeQuery('')
              }}
            />
            {query && (
              <button
                type="button"
                className="search-clear"
                aria-label="Suche leeren"
                onClick={() => {
                  changeQuery('')
                  searchField.current?.focus()
                }}
              >
                <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
                  <path d="m4 4 8 8M12 4l-8 8" />
                </svg>
              </button>
            )}
          </div>
        )}
      </div>
      {hasRuns && (
        <p id={`${searchId}-result`} className="search-result" role="status">
          {!search
            ? ''
            : foundCount === 0
              ? `Keine Läufe zu „${search}“ gefunden.`
              : `${foundCount} ${foundCount === 1 ? 'Lauf' : 'Läufe'} zu „${search}“`}
        </p>
      )}

      {state.kind === 'loading' && <Skeleton variant="list" label="Deine Läufe werden geladen …" />}

      {state.kind === 'error' && (
        <div role="alert">
          <p className="error">Deine Läufe konnten gerade nicht geladen werden. Versuch es gleich noch einmal.</p>
          <button type="button" className="button secondary" onClick={retry}>
            Erneut versuchen
          </button>
        </div>
      )}

      {state.kind === 'ready' && state.runs.length === 0 && (
        <section className="card empty-state">
          <TrackMark />
          <h2>Noch keine Läufe</h2>
          <p>Importiere deine ersten Läufe, dann stehen sie hier nach Wochen geordnet.</p>
          <a className="button" href={hrefFor('import')}>
            Läufe importieren
          </a>
        </section>
      )}

      {visibleWeeks.map((week) => {
        const sessions = sessionsOf(week.runs)
        return (
          <section
            key={week.monday.getTime()}
            className="activity-week reveal"
            aria-label={week.title}
          >
            <div className="week-header">
              <h2>{week.title}</h2>
              <p>
                <span>
                  {sessions.length} {sessions.length === 1 ? 'Lauf' : 'Läufe'}
                </span>
                <span>{formatDistance(week.distance_m)}</span>
                <span>{formatHours(week.moving_time_s)}</span>
              </p>
            </div>
            <ul>
              {sessions.map((parts) => {
                if (parts.length === 1) {
                  return <ActivityItem key={parts[0].id} run={parts[0]} search={search} />
                }
                // Aufklappen, wenn die gesuchte oder zuletzt geöffnete Aufzeichnung darin steckt.
                const main = mainOf(parts, (run) => run)
                const isInside = parts.some(
                  (run) =>
                    run.id !== main.id &&
                    (run.id === opened || (search !== '' && matchesQuery(run, search))),
                )
                return (
                  <SessionItem
                    key={parts[0].id}
                    parts={parts}
                    search={search}
                    initiallyOpen={isInside}
                  />
                )
              })}
            </ul>
          </section>
        )
      })}

      {weeks.length > visibleWeeks.length && (
        <button type="button" className="button secondary" onClick={() => setShowAll(true)}>
          Ältere Läufe anzeigen
        </button>
      )}
    </>
  )
}

export default ActivitiesPage
