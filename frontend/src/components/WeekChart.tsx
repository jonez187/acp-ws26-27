import type { Week } from '../api/dashboard'
import { formatDistance, formatHours, formatNumber, formatWeekRange } from '../format'

/**
 * Kilometer pro Kalenderwoche als Balken. Jeder Wert steht direkt am Balken, beim
 * Darüberfahren oder per Tastatur kommen Zeitraum, Läufe und Laufzeit dazu.
 */
function WeekChart({ weeks }: { weeks: Week[] }) {
  const maximum = Math.max(...weeks.map((week) => week.distance_m))

  return (
    <ol className="week-chart">
      {weeks.map((week) => {
        const share = maximum > 0 ? week.distance_m / maximum : 0
        const runs = `${week.run_count} ${week.run_count === 1 ? 'Lauf' : 'Läufe'}`
        const range = formatWeekRange(week.start)
        return (
          <li
            key={week.start}
            className={week.is_current ? 'current' : undefined}
            tabIndex={0}
            aria-label={
              `KW ${week.iso_week}${week.is_current ? ' (läuft noch)' : ''}, ${range}: ` +
              `${formatDistance(week.distance_m)}, ${runs}, ${formatHours(week.moving_time_s)}`
            }
          >
            <div className="plot" aria-hidden="true">
              <span className="bar-value">{formatNumber(week.distance_m / 1000)}</span>
              <span className="bar" style={{ height: `${share * 100}%` }} />
            </div>
            <span className="tick" aria-hidden="true">
              KW {week.iso_week}
              {week.is_current && <span className="tick-note">läuft</span>}
            </span>
            <span className="chart-tooltip" aria-hidden="true">
              <strong>{formatDistance(week.distance_m)}</strong>
              <span>{range}</span>
              <span>
                {runs} · {formatHours(week.moving_time_s)}
              </span>
            </span>
          </li>
        )
      })}
    </ol>
  )
}

export default WeekChart
