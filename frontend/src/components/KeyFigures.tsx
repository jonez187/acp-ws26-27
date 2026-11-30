import type { ReactNode } from 'react'
import type { Comparison, Week } from '../api/dashboard'
import { formatDistance, formatHours, formatNumber, formatPace } from '../format'
import { hrefFor } from '../routing'

type Props = {
  week: Week
  plannedDays: number | null
  comparison: Comparison | null
}

function KeyFigure({ label, value, note }: { label: string; value: string; note: ReactNode }) {
  return (
    <div className="card key-figure">
      <dt>{label}</dt>
      <dd className="value">{value}</dd>
      <dd className="note">{note}</dd>
    </div>
  )
}

/** Laufende Woche im Vergleich zu den letzten abgeschlossenen Wochen. */
function KeyFigures({ week, plannedDays, comparison }: Props) {
  const noComparison = 'noch kein Vergleich'
  const period =
    comparison?.week_count === 1 ? 'letzte Woche' : `letzte ${comparison?.week_count} Wochen`

  return (
    <dl className="key-figures">
      <KeyFigure
        label="Distanz"
        value={formatDistance(week.distance_m)}
        note={comparison ? `Ø ${formatDistance(comparison.distance_m)} pro Woche` : noComparison}
      />
      <KeyFigure
        label="Laufzeit"
        value={formatHours(week.moving_time_s)}
        note={comparison ? `Ø ${formatHours(comparison.moving_time_s)} pro Woche` : noComparison}
      />
      <KeyFigure
        label="Lauftage"
        value={plannedDays !== null ? `${week.run_days} von ${plannedDays}` : `${week.run_days}`}
        note={
          <>
            {week.run_count} {week.run_count === 1 ? 'Lauf' : 'Läufe'}
            {comparison && ` · Ø ${formatNumber(comparison.run_count)} pro Woche`}
            {plannedDays === null && (
              <>
                {' · '}
                <a href={hrefFor('profil')}>Ziel im Profil festlegen</a>
              </>
            )}
          </>
        }
      />
      <KeyFigure
        label="Ø-Pace"
        value={comparison?.pace_s_per_km != null ? formatPace(comparison.pace_s_per_km) : '–'}
        note={comparison ? `${period}, ohne Pausen` : noComparison}
      />
    </dl>
  )
}

export default KeyFigures
