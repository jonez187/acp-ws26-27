import type { RunBest } from '../api/activities'
import type { BestDistance } from '../api/progress'
import { DISTANCE_NAMES, formatGain } from '../bestTimes'
import { formatDuration, formatPace } from '../format'
import Medal from './Medal'

type Props = {
  bests: RunBest[]
  marked: BestDistance | null
  /** Markiert den Abschnitt auf der Strecke und im Diagramm, noch einmal hebt das auf. */
  onMark: (distance: BestDistance) => void
}

/** Kurz im Kopf des Laufs: welche Medaillen er geholt hat (US-23). */
export function RunMedals({ bests, marked, onMark }: Props) {
  const won = bests.filter((best) => best.rank !== null)
  if (won.length === 0) return null
  return (
    <ul className="run-medals" aria-label="Medaillen">
      {won.map(({ distance, rank }) => (
        <li key={distance}>
          <button type="button" aria-pressed={distance === marked} onClick={() => onMark(distance)}>
            <Medal rank={rank!} size={24} />
            {DISTANCE_NAMES[distance]}
          </button>
        </li>
      ))}
    </ul>
  )
}

/** Die schnellsten Abschnitte des Laufs über alle Distanzen, die er erreicht (US-23). */
export function RunBests({ bests, marked, onMark }: Props) {
  return (
    <section className="card run-bests" aria-labelledby="run-bests-heading">
      <h2 id="run-bests-heading">Schnellste Abschnitte</h2>
      <ul>
        {bests.map((best) => (
          <li key={best.distance}>
            <button
              type="button"
              aria-pressed={best.distance === marked}
              onClick={() => onMark(best.distance)}
            >
              <span className="run-best-name">
                {DISTANCE_NAMES[best.distance]}
                {best.improvement_s !== null && (
                  <span className="run-best-gain">
                    {formatGain(best.improvement_s)}
                    <span className="run-best-word"> schneller</span>
                  </span>
                )}
              </span>
              <strong>{formatDuration(best.seconds)}</strong>
              <span className="run-best-pace">
                {formatPace(best.seconds / (best.distance_m / 1000))}
              </span>
              <span className="run-best-medal">{best.rank && <Medal rank={best.rank} size={28} />}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
