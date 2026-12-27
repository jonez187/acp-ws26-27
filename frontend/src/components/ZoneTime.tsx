import { useState, type ReactNode } from 'react'
import type { Zones } from '../api/profile'
import { formatDurationShort } from '../format'
import { useTapElsewhere } from '../tapElsewhere'
import { ZONE_NAMES, zoneColor, zoneRangeText, zoneShares } from '../zones'

/** Ab diesem Anteil in Zone 4 und 5 gilt ein lockerer Lauf als zu schnell. */
export const EASY_HIGH_SHARE = 20

type ZoneCardProps = {
  seconds: number[]
  zones: Zones
  /** Steht zwischen Überschrift und Balken, z. B. ein Hinweis. */
  children?: ReactNode
}

/**
 * Anteil jeder Zone als Balken, Zone 1 oben (US-22). Ein Tipp auf eine Zone zeigt oben rechts
 * ihren Namen und die genaue Zeit, ohne dass sich etwas verschiebt.
 */
export function ZoneCard({ seconds, zones, children }: ZoneCardProps) {
  const [selected, setSelected] = useState<number | null>(null)
  useTapElsewhere(selected !== null, '.zone-time', setSelected)
  const shares = zoneShares(seconds)
  const longest = Math.max(...seconds, 1)
  // Ohne Auswahl steht dort die Zone mit der meisten Zeit.
  const shown = selected ?? seconds.indexOf(Math.max(...seconds))
  return (
    <section className="card heart-zones" aria-labelledby="zones-heading">
      <div className="zones-head">
        <h2 id="zones-heading">Pulszonen</h2>
        <p className="zones-readout" aria-live="polite">
          {/* Neu eingesetzt, damit der Wechsel weich einblendet. */}
          <span key={selected}>
            <span className="zones-label">
              <span
                className="metric-swatch"
                style={{ background: zoneColor(shown) }}
                aria-hidden="true"
              />
              {selected === null
                ? `Meiste Zeit in Zone ${shown + 1}`
                : `Zone ${shown + 1}: ${ZONE_NAMES[shown]}`}
            </span>
            <strong>{formatDurationShort(seconds[shown])}</strong>
          </span>
        </p>
      </div>
      {children}
      <ol className={selected === null ? 'zone-time' : 'zone-time has-selected'}>
        {seconds.map((value, index) => (
          <li key={ZONE_NAMES[index]}>
            <button
              type="button"
              aria-pressed={selected === index}
              onClick={() => setSelected(selected === index ? null : index)}
            >
              <span className="zone-name">
                <span aria-hidden="true">Z{index + 1}</span>
                <span className="visually-hidden">Zone {index + 1}</span>
              </span>
              <span className="zone-bar">
                <span
                  style={{
                    flexGrow: value / longest,
                    minWidth: value > 0 ? 4 : 0,
                    background: zoneColor(index),
                  }}
                />
                <span className="zone-share">{shares[index]} %</span>
                <span style={{ flexGrow: 1 - value / longest }} />
              </span>
              <span className="zone-bpm">{zoneRangeText(zones.upper, index)} bpm</span>
            </button>
          </li>
        ))}
      </ol>
    </section>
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
