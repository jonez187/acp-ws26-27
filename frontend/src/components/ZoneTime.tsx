import { formatDurationShort } from '../format'
import { ZONE_NAMES, zoneColor, zoneShares } from '../zones'

/** Ab diesem Anteil in Zone 4 und 5 gilt ein lockerer Lauf als zu schnell. */
export const EASY_HIGH_SHARE = 20

/** Zeit pro Zone als Balken, Zone 1 oben, wie im Profil (US-22). */
export function ZoneRows({ seconds }: { seconds: number[] }) {
  const shares = zoneShares(seconds)
  const longest = Math.max(...seconds, 1)
  return (
    <ol className="zone-time">
      {seconds.map((value, index) => (
        <li key={ZONE_NAMES[index]}>
          <span className="zone-name">
            Zone {index + 1} <span>{ZONE_NAMES[index]}</span>
          </span>
          <span className="zone-bar" aria-hidden="true">
            <span
              style={{
                width: value > 0 ? `max(${(value / longest) * 100}%, 4px)` : 0,
                background: zoneColor(index),
              }}
            />
          </span>
          <span className="zone-value">{formatDurationShort(value)}</span>
          <span className="zone-share">{shares[index]} %</span>
        </li>
      ))}
    </ol>
  )
}

/** Verteilung auf die Zonen als ein Band, darunter jede Zone mit Anteil. Für die Woche. */
export function ZoneStrip({ seconds }: { seconds: number[] }) {
  const shares = zoneShares(seconds)
  const total = seconds.reduce((sum, value) => sum + value, 0)
  return (
    <div className="zone-strip">
      <div className="zone-strip-bar" aria-hidden="true">
        {seconds.map((value, index) =>
          value > 0 ? (
            <span
              key={index}
              style={{ flexGrow: value / total, background: zoneColor(index) }}
              title={`Zone ${index + 1}: ${shares[index]} %`}
            />
          ) : null,
        )}
      </div>
      <ul className="zone-strip-legend">
        {seconds.map((value, index) => (
          <li key={ZONE_NAMES[index]}>
            <span
              className="zone-swatch"
              style={{ background: zoneColor(index) }}
              aria-hidden="true"
            />
            Zone {index + 1}
            <strong>{shares[index]} %</strong>
            <span className="visually-hidden">, {formatDurationShort(value)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
