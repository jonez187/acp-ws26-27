import { useId } from 'react'
import { METALS } from '../bestTimes'

const NAMES = ['Bestzeit', 'Zweitbeste Zeit', 'Drittbeste Zeit']

type Props = {
  rank: number
  /** Breite in Pixeln. */
  size?: number
}

/** Medaille für die drei besten Zeiten über eine Distanz (US-23). */
function Medal({ rank, size = 26 }: Props) {
  const faceId = useId()
  return (
    <svg
      className={`medal ${METALS[rank - 1]}`}
      viewBox="0 0 32 40"
      width={size}
      height={size * 1.25}
      role="img"
      aria-label={NAMES[rank - 1]}
    >
      <defs>
        <linearGradient id={faceId} x1="0.15" y1="0" x2="0.85" y2="1">
          <stop offset="0" className="medal-light" />
          <stop offset="0.5" className="medal-mid" />
          <stop offset="1" className="medal-dark" />
        </linearGradient>
      </defs>
      {/* Zwei gekreuzte Bänder mit Kreidestreifen, wie Bahnlinien auf Tartan. */}
      <path className="medal-ribbon-back" d="M24.5 0h-8L10 13h8z" />
      <path className="medal-stripe" d="M21.7 0h-1.8l-6.5 13h1.8z" />
      <path className="medal-ribbon" d="M7.5 0h8L22 13h-8z" />
      <path className="medal-stripe" d="M10.3 0h1.8l6.5 13h-1.8z" />
      <circle cx="16" cy="25.5" r="14" className="medal-edge" />
      <circle cx="16" cy="25.5" r="12.6" fill={`url(#${faceId})`} />
      <circle cx="16" cy="25.5" r="10.4" className="medal-groove" />
      <text x="16" y="29.6" textAnchor="middle" aria-hidden="true">
        PR
      </text>
    </svg>
  )
}

export default Medal
