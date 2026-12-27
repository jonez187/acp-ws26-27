import { useState } from 'react'
import type { Segment, SegmentKind } from '../api/activities'
import { formatDuration, formatKilometers } from '../format'
import { METRICS } from '../metrics'
import Toggle from './Toggle'

type Props = {
  splits: Segment[]
  /** Abschnitte nach den Runden der Uhr, null ohne eigene Runden. */
  segments: Segment[] | null
  /** Hebt den Abschnitt in Strecke und Diagramm hervor, null beendet das. */
  onRange: (range: [number, number] | null) => void
}

type View = 'km' | 'segments'

const SEGMENT_NAMES: Record<SegmentKind, string> = {
  warmup: 'Einlaufen',
  work: 'Intervall',
  rest: 'Trabpause',
  cooldown: 'Auslaufen',
  lap: 'Runde',
}

/** "+7", "−3", "0" */
function formatElevation(meters: number): string {
  if (meters === 0) return '0'
  return `${meters > 0 ? '+' : '−'}${Math.abs(meters)}`
}

/** Abschnitte mit Namen, nummeriert, wo es mehrere gleiche gibt. */
function segmentNames(segments: Segment[]): string[] {
  const counts: Partial<Record<SegmentKind, number>> = {}
  return segments.map(({ kind }) => {
    if (!kind) return ''
    counts[kind] = (counts[kind] ?? 0) + 1
    const isNumbered = kind === 'work' || kind === 'lap'
    return isNumbered ? `${SEGMENT_NAMES[kind]} ${counts[kind]}` : SEGMENT_NAMES[kind]
  })
}

/**
 * Splits pro Kilometer und, wenn die Uhr eigene Runden aufgezeichnet hat, die Abschnitte
 * danach (US-07). Der Balken zeigt das Tempo: je länger, desto schneller. Einheiten stehen
 * nicht in jeder Zeile, die Spalten sagen genug.
 */
function SplitsTable({ splits, segments, onRange }: Props) {
  const isIntervals = segments?.some((segment) => segment.kind === 'work') ?? false
  const segmentsLabel = isIntervals ? 'Intervalle' : 'Runden'
  const [view, setView] = useState<View>(isIntervals ? 'segments' : 'km')
  const rows = view === 'segments' && segments ? segments : splits
  const names = view === 'segments' ? segmentNames(rows) : null

  const speeds = rows.map((row) => 1 / row.pace_s_per_km)
  const fastest = Math.max(...speeds)
  // Der schnellste Abschnitt füllt den Balken. Bei fast gleichem Tempo sollen kleine
  // Unterschiede nicht wie große aussehen, und ein Kilometer mit Gehen soll die anderen nicht
  // gleich lang machen. Deshalb liegt die Spanne zwischen 10 und 35 %.
  const spread = Math.min(Math.max(1 - Math.min(...speeds) / fastest, 0.1), 0.35)
  const share = (speed: number) => Math.max(1 - (0.8 * (1 - speed / fastest)) / spread, 0.12)
  const hasHr = rows.some((row) => row.avg_hr !== null)
  const hasElevation = rows.some((row) => row.elevation_m !== null)
  const hasCadence = rows.some((row) => row.avg_cadence_spm !== null)
  // Auf schmalen Bildschirmen fehlt bei Abschnitten der Platz für alle Spalten.
  const optional = names ? 'col-optional' : ''

  const starts: number[] = []
  rows.reduce((start, row) => {
    starts.push(start)
    return start + row.distance_m
  }, 0)

  return (
    <section className="card detail-splits" aria-labelledby="splits-heading">
      <div className="card-header">
        <h2 id="splits-heading">{view === 'km' ? 'Splits' : segmentsLabel}</h2>
        {segments && (
          <Toggle
            label="Ansicht"
            value={view}
            onChange={setView}
            options={[
              { value: 'km', label: 'Kilometer' },
              { value: 'segments', label: segmentsLabel },
            ]}
          />
        )}
      </div>
      <div className="splits-scroll">
        <table className="splits">
          <thead>
            <tr>
              <th scope="col">{names ? 'Abschnitt' : 'Km'}</th>
              {names && (
                <th scope="col" className="col-optional">
                  Km
                </th>
              )}
              {/* Pro Kilometer sagt die Zeit dasselbe wie die Pace. */}
              {names && <th scope="col">Zeit</th>}
              <th scope="col" colSpan={2}>
                Pace
              </th>
              {hasElevation && (
                <th scope="col" className={`is-number ${optional}`}>
                  Anstieg
                </th>
              )}
              {hasHr && (
                <th scope="col" className="is-number">
                  <abbr title="Herzfrequenz in Schlägen pro Minute">HF</abbr>
                </th>
              )}
              {hasCadence && (
                <th scope="col" className="is-number col-optional">
                  Kadenz
                </th>
              )}
            </tr>
          </thead>
          <tbody onMouseLeave={() => onRange(null)}>
            {rows.map((row, index) => {
              const isPartial = !names && row.distance_m < 999
              return (
                <tr
                  key={index}
                  onMouseEnter={() => onRange([starts[index], starts[index] + row.distance_m])}
                >
                  <th scope="row">
                    {names
                      ? names[index]
                      : isPartial
                        ? formatKilometers(row.distance_m)
                        : index + 1}
                  </th>
                  {names && <td className="col-optional">{formatKilometers(row.distance_m)}</td>}
                  {names && <td>{formatDuration(row.moving_time_s)}</td>}
                  <td>{formatDuration(row.pace_s_per_km)}</td>
                  <td className="pace-track" aria-hidden="true">
                    <span
                      // Bei Intervallen stehen die schnellen Abschnitte vorne.
                      className={
                        isIntervals && names && row.kind !== 'work' ? 'is-quiet' : undefined
                      }
                      style={{
                        inlineSize: `${share(speeds[index]) * 100}%`,
                        background: METRICS.pace.color,
                      }}
                    />
                  </td>
                  {hasElevation && (
                    <td className={`is-number ${optional}`}>
                      {row.elevation_m === null ? '–' : formatElevation(row.elevation_m)}
                    </td>
                  )}
                  {hasHr && <td className="is-number">{row.avg_hr ?? '–'}</td>}
                  {hasCadence && (
                    <td className="is-number col-optional">{row.avg_cadence_spm ?? '–'}</td>
                  )}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export default SplitsTable
