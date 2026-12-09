import { useState } from 'react'
import type { Segment, SegmentKind } from '../api/activities'
import { formatDuration, formatKilometers } from '../format'
import { axisRange, colorAt } from '../metrics'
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

/** "+7 m", "−3 m", "±0 m" */
function formatElevation(meters: number): string {
  if (meters === 0) return '±0 m'
  return `${meters > 0 ? '+' : '−'}${Math.abs(meters)} m`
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
 * danach (US-07). Der Balken zeigt das Tempo: je länger, desto schneller.
 */
function SplitsTable({ splits, segments, onRange }: Props) {
  const isIntervals = segments?.some((segment) => segment.kind === 'work') ?? false
  const segmentsLabel = isIntervals ? 'Intervalle' : 'Runden'
  const [view, setView] = useState<View>(isIntervals ? 'segments' : 'km')
  const rows = view === 'segments' && segments ? segments : splits
  const names = view === 'segments' ? segmentNames(rows) : null

  const speeds = rows.map((row) => 1 / row.pace_s_per_km)
  const slowest = Math.min(...speeds)
  const fastest = Math.max(...speeds)
  // Der schnellste Abschnitt füllt den Balken. Bei fast gleichem Tempo sollen kleine
  // Unterschiede nicht wie große aussehen, deshalb zählt mindestens eine Spanne von 10 %.
  const spread = Math.max(fastest - slowest, 0.1 * fastest)
  const share = (speed: number) => 1 - (0.7 * (fastest - speed)) / spread
  // Gefärbt wie die Pace im Diagramm: je schneller, desto wärmer.
  const paceRange = axisRange(
    rows.map((row) => row.pace_s_per_km),
    60,
  )
  const hasHr = rows.some((row) => row.avg_hr !== null)
  const hasElevation = rows.some((row) => row.elevation_m !== null)
  const hasCadence = rows.some((row) => row.avg_cadence_spm !== null)
  // Auf schmalen Bildschirmen fehlt bei Abschnitten der Platz für alle Spalten.
  const optional = names ? 'col-optional' : undefined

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
            <th scope="col">{names ? 'Abschnitt' : 'km'}</th>
            {names && (
              <th scope="col" className="col-optional">
                Distanz
              </th>
            )}
            {/* Pro Kilometer sagt die Zeit dasselbe wie die Pace. */}
            {names && <th scope="col">Zeit</th>}
            <th scope="col" className="pace-head">
              Pace
            </th>
            {hasHr && <th scope="col">Puls</th>}
            {hasCadence && (
              <th scope="col" className="col-optional">
                Kadenz
              </th>
            )}
            {hasElevation && (
              <th scope="col" className={optional}>
                Höhe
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
                className={row.kind === 'work' ? 'is-work' : undefined}
                onMouseEnter={() => onRange([starts[index], starts[index] + row.distance_m])}
              >
                <th scope="row">
                  {names
                    ? names[index]
                    : isPartial
                      ? `${formatKilometers(row.distance_m)} km`
                      : index + 1}
                </th>
                {names && <td className="col-optional">{formatKilometers(row.distance_m)} km</td>}
                {names && <td>{formatDuration(row.moving_time_s)}</td>}
                <td className="pace-cell">
                  <span className="pace-value">{formatDuration(row.pace_s_per_km)} /km</span>
                  <span className="pace-track" aria-hidden="true">
                    <span
                      className="pace-bar"
                      style={{
                        inlineSize: `${share(speeds[index]) * 100}%`,
                        background: colorAt('pace', row.pace_s_per_km, paceRange),
                      }}
                    />
                  </span>
                </td>
                {hasHr && <td>{row.avg_hr === null ? '–' : `${row.avg_hr} bpm`}</td>}
                {hasCadence && (
                  <td className="col-optional">
                    {row.avg_cadence_spm === null ? '–' : `${row.avg_cadence_spm} spm`}
                  </td>
                )}
                {hasElevation && (
                  <td className={optional}>
                    {row.elevation_m === null ? '–' : formatElevation(row.elevation_m)}
                  </td>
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
