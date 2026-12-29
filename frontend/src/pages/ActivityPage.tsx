import { Fragment, useEffect, useRef, useState } from 'react'
import { forgetOpened, rememberDeleted, rememberOpened } from '../activityList'
import { deleteActivity, fetchActivity, type Activity, type ActivityDetail } from '../api/activities'
import { HttpError } from '../api/client'
import type { BestDistance } from '../api/progress'
import type { Intervals } from '../api/today'
import ActivityName from '../components/ActivityName'
import ConfirmDelete from '../components/ConfirmDelete'
import MetricChart from '../components/MetricChart'
import RouteView from '../components/RouteView'
import { RunBests, RunMedals } from '../components/RunBests'
import SplitsTable from '../components/SplitsTable'
import Toggle from '../components/Toggle'
import {
  formatDuration,
  formatDurationShort,
  formatKilometers,
  formatNumber,
  formatTime,
  formatWeekdayTime,
} from '../format'
import { availableMetrics, METRICS, type Metric } from '../metrics'
import { activityHref, hrefFor, navigateTo, openedBest, openedFrom, type Route } from '../routing'
import { RUN_KINDS } from '../sessions'
import { nameByTimeOfDay } from '../weeks'
import Skeleton from '../components/Skeleton'
import TrackMark from '../components/TrackMark'
import { EASY_HIGH_SHARE, ZoneCard } from '../components/ZoneTime'

type LoadState =
  | { kind: 'loading' }
  | { kind: 'missing' }
  | { kind: 'error' }
  | { kind: 'ready'; detail: ActivityDetail }

/** 4 × 240 s → "4 × 4 min" */
function intervalsText({ count, work_s: work }: Intervals): string {
  const span = work < 120 ? `${work} s` : `${formatNumber(work / 60)} min`
  return `${count} × ${span}`
}

/** Ein Lauf im Detail (US-07), unter #/aktivitaeten/<id>. */
function ActivityPage({ id }: { id: number }) {
  const [state, setState] = useState<LoadState>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)
  // Zurück dorthin, woher der Lauf geöffnet wurde.
  const from = openedFrom()
  const back: { route: Route; label: string } =
    from === 'heute'
      ? { route: 'heute', label: 'Heute' }
      : from === 'fortschritt'
        ? { route: 'fortschritt', label: 'Fortschritt' }
        : { route: 'aktivitaeten', label: 'Alle Aktivitäten' }

  useEffect(() => {
    window.scrollTo(0, 0)
    rememberOpened(id)
  }, [id])

  useEffect(() => {
    const controller = new AbortController()
    fetchActivity(id, controller.signal)
      .then((detail) => setState({ kind: 'ready', detail }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setState({ kind: error instanceof HttpError && error.status === 404 ? 'missing' : 'error' })
      })
    return () => controller.abort()
  }, [id, attempt])

  return (
    <>
      <a className="back-link" href={hrefFor(back.route)}>
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
          <path d="M10 3 5 8l5 5" />
        </svg>
        {back.label}
      </a>

      {state.kind === 'loading' && <Skeleton variant="run" label="Der Lauf wird geladen …" />}
      {state.kind === 'missing' && (
        <section className="card empty-state">
          <TrackMark />
          <h1>Diesen Lauf gibt es nicht</h1>
          <p>Vielleicht wurde er gelöscht. In den Aktivitäten stehen alle deine Läufe.</p>
        </section>
      )}
      {state.kind === 'error' && (
        <div role="alert">
          <p className="error">Der Lauf konnte gerade nicht geladen werden. Versuch es gleich noch einmal.</p>
          <button
            type="button"
            className="button secondary"
            onClick={() => {
              setState({ kind: 'loading' })
              setAttempt((current) => current + 1)
            }}
          >
            Erneut versuchen
          </button>
        </div>
      )}
      {state.kind === 'ready' && (
        <Detail
          // Zu einer anderen Aufzeichnung derselben Einheit: Auswahl im Verlauf neu beginnen.
          key={state.detail.activity.id}
          detail={state.detail}
          onRenamed={(activity) =>
            setState({ kind: 'ready', detail: { ...state.detail, activity } })
          }
        />
      )}
    </>
  )
}

type DetailProps = {
  detail: ActivityDetail
  onRenamed: (activity: Activity) => void
}

function Detail({ detail, onRenamed }: DetailProps) {
  const { activity, samples } = detail
  const metrics = availableMetrics(samples)
  // Von einer Bestzeit aus geöffnet, ist ihr Abschnitt schon markiert (US-23).
  const [marked, setMarked] = useState(
    () => detail.best_times.find((best) => best.distance === openedBest())?.distance ?? null,
  )
  const [metric, setMetric] = useState<Metric | undefined>(
    marked && metrics.includes('pace') ? 'pace' : metrics[0],
  )
  const [cursor, setCursor] = useState<number | null>(null)
  const [range, setRange] = useState<[number, number] | null>(null)
  const markedBest = detail.best_times.find((best) => best.distance === marked)
  // Ein Split unter der Maus geht vor.
  const highlight: [number, number] | null =
    range ??
    (markedBest ? [markedBest.start_m, markedBest.start_m + markedBest.distance_m] : null)

  const course = useRef<HTMLElement>(null)
  const isOpenedMarked = useRef(marked !== null)
  useEffect(() => {
    if (isOpenedMarked.current) course.current?.scrollIntoView({ block: 'start' })
  }, [])

  /** Markiert einen Abschnitt oder hebt das auf. Strecke und Diagramm sollen zu sehen sein. */
  function mark(distance: BestDistance) {
    if (distance === marked) {
      setMarked(null)
      return
    }
    setMarked(distance)
    const top = course.current?.getBoundingClientRect().top ?? 0
    if (top > -80 && top < window.innerHeight / 2) return
    const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    course.current?.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' })
  }
  const pauseSeconds = activity.elapsed_time_s - activity.moving_time_s
  // Getrennt aufgezeichnetes Ein- und Auslaufen gehört zur selben Einheit (US-32).
  const others = detail.session_parts.filter((part) => part.id !== activity.id)
  const from = openedFrom()
  const backTo = from === 'heute' || from === 'fortschritt' ? from : undefined

  // Dieselben Werte wie in den Kennzahlen oben.
  const averages: Partial<Record<Metric, number | null>> = {
    hr: activity.avg_hr,
    pace: activity.avg_pace_s_per_km,
    cadence: detail.avg_cadence_spm,
  }

  const figures: { label: string; value: string; unit?: string; note?: string }[] = [
    { label: 'Distanz', value: formatKilometers(activity.distance_m), unit: 'km' },
    { label: 'Zeit', value: formatDuration(activity.moving_time_s), note: 'ohne Pausen' },
    { label: 'Pace', value: formatDuration(activity.avg_pace_s_per_km), unit: '/km' },
  ]
  if (activity.avg_hr !== null) {
    figures.push({ label: 'Ø Puls', value: String(activity.avg_hr), unit: 'bpm' })
  }
  if (detail.max_hr !== null) {
    figures.push({ label: 'Max. Puls', value: String(detail.max_hr), unit: 'bpm' })
  }
  if (detail.avg_cadence_spm !== null) {
    figures.push({
      label: 'Ø Kadenz',
      value: String(detail.avg_cadence_spm),
      unit: 'spm',
      note: 'Schritte pro Minute',
    })
  }
  if (detail.elevation_gain_m !== null && detail.elevation_loss_m !== null) {
    figures.push({
      label: 'Höhenmeter',
      value: String(detail.elevation_gain_m),
      unit: 'm',
      note: `bergauf, ${detail.elevation_loss_m} m bergab`,
    })
  }
  if (pauseSeconds >= 1) {
    const count = detail.pauses.length
    const pauses = count === 0 ? '' : count === 1 ? 'eine Pause, ' : `${count} Pausen, `
    figures.push({
      label: 'Pausen',
      value: formatDuration(pauseSeconds),
      unit: 'min',
      note: `${pauses}insgesamt ${formatDuration(activity.elapsed_time_s)}`,
    })
  }

  return (
    <article className="activity-detail" aria-labelledby="activity-heading">
      <header className="detail-head">
        <ActivityName activity={activity} headingId="activity-heading" onRenamed={onRenamed} />
        <p>
          {formatWeekdayTime(activity.start_time)}
          {/* "unklar" hieße nur, dass die Daten nicht reichen. Das hilft hier nicht weiter. */}
          {detail.kind !== 'unknown' && (
            <span className={`kind-tag ${detail.kind}`}>
              {RUN_KINDS[detail.kind]}
              {detail.intervals && `, ${intervalsText(detail.intervals)}`}
            </span>
          )}
        </p>
        {others.length > 0 && (
          <p className="session-note">
            Teil einer Einheit mit{' '}
            {others.length === 1 ? 'einer weiteren Aufzeichnung' : `${others.length} weiteren Aufzeichnungen`}
            :{' '}
            {others.map((part, index) => (
              <Fragment key={part.id}>
                {index > 0 && ', '}
                <a href={activityHref(part.id, backTo)}>
                  {formatTime(part.start_time)} ({formatDurationShort(part.moving_time_s)})
                </a>
              </Fragment>
            ))}
          </p>
        )}
        <RunMedals bests={detail.best_times} marked={marked} onMark={mark} />
      </header>

      <dl className="detail-figures">
        {figures.map((figure) => (
          <div key={figure.label}>
            <dt>{figure.label}</dt>
            <dd>
              <span className="detail-value">{figure.value}</span>
              {figure.unit && <span className="detail-unit"> {figure.unit}</span>}
              {figure.note && <span className="detail-note">{figure.note}</span>}
            </dd>
          </div>
        ))}
      </dl>

      {(detail.route_size || metric) && (
        <section ref={course} className="card detail-course" aria-labelledby="course-heading">
          <div className="card-header">
            <h2 id="course-heading">{detail.route_size ? 'Strecke und Verlauf' : 'Verlauf'}</h2>
            {metric && metrics.length > 1 && (
              <Toggle
                label="Verlauf"
                value={metric}
                onChange={setMetric}
                options={metrics.map((value) => ({
                  value,
                  label: METRICS[value].label,
                  swatch: `linear-gradient(135deg, ${METRICS[value].scale.join(', ')})`,
                }))}
              />
            )}
          </div>
          <div className={detail.route_size ? 'detail-course-body' : undefined}>
            {detail.route_size && (
              <RouteView
                samples={samples}
                size={detail.route_size}
                metric={metric}
                cursor={cursor}
                highlight={highlight}
              />
            )}
            {metric && (
              <MetricChart
                samples={samples}
                pauses={detail.pauses}
                metric={metric}
                average={averages[metric] ?? null}
                climb={metric === 'altitude' ? detail.elevation_gain_m : null}
                cursor={cursor}
                highlight={highlight}
                onCursor={setCursor}
                // Die Pulskurve in den Farben der Zonen (US-22).
                zones={metric === 'hr' ? detail.zones : null}
              />
            )}
          </div>
        </section>
      )}

      {detail.best_times.length > 0 && (
        <RunBests bests={detail.best_times} marked={marked} onMark={mark} />
      )}

      <HeartZones detail={detail} />

      {detail.splits.length > 0 && (
        <SplitsTable splits={detail.splits} segments={detail.segments} onRange={setRange} />
      )}

      {samples.length === 0 && (
        <p className="hint">
          Zu diesem Lauf sind keine Messpunkte gespeichert. Strecke, Verlauf und Splits gibt es
          deshalb nicht.
        </p>
      )}

      <footer className="detail-delete">
        <ConfirmDelete
          label="Lauf löschen"
          question="Diesen Lauf wirklich löschen?"
          confirmLabel="Endgültig löschen"
          onConfirm={async () => {
            await deleteActivity(activity.id)
            forgetOpened()
            rememberDeleted(activity.title ?? nameByTimeOfDay(activity.start_time))
            navigateTo('aktivitaeten')
          }}
        >
          <p>
            Er verschwindet mit Strecke und Messpunkten aus der App. Mit der Datei kannst du ihn
            später wieder importieren.
          </p>
        </ConfirmDelete>
      </footer>
    </article>
  )
}

/** Zeit in den Pulszonen (US-22). */
function HeartZones({ detail }: { detail: ActivityDetail }) {
  const { zones, zone_seconds: seconds } = detail
  if (!seconds || !zones) {
    return (
      <p className="hint">
        Zu diesem Lauf gibt es keinen Puls, deshalb auch keine Zeit in den Pulszonen.
      </p>
    )
  }
  const total = seconds.reduce((sum, value) => sum + value, 0)
  const high = total > 0 ? Math.round(((seconds[3] + seconds[4]) / total) * 100) : 0
  return (
    <ZoneCard seconds={seconds} zones={zones}>
      {detail.kind === 'easy' && high >= EASY_HIGH_SHARE && (
        <p className="zone-warning">
          Für einen lockeren Lauf warst du lange in Zone 4 oder höher: {high} % der Zeit.
        </p>
      )}
    </ZoneCard>
  )
}

export default ActivityPage
