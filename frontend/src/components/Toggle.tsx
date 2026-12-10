import { useIndicator } from '../motion'

type Props<T extends string> = {
  /** Wofür die Auswahl steht, für Screenreader. */
  label: string
  /** swatch: Farbe oder Verlauf als kleiner Punkt vor dem Text. */
  options: { value: T; label: string; swatch?: string }[]
  value: T
  onChange: (value: T) => void
}

/** Umschalter zwischen Ansichten, z. B. Puls, Pace und Höhe. */
function Toggle<T extends string>({ label, options, value, onChange }: Props<T>) {
  const marker = useIndicator<HTMLDivElement>('button[aria-pressed="true"]', value)

  return (
    <div ref={marker.ref} className="toggle" role="group" aria-label={label}>
      <span
        className={`toggle-marker${marker.isReady ? ' ready' : ''}`}
        style={marker.style}
        aria-hidden="true"
      />
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.swatch && (
            <span
              className="toggle-swatch"
              aria-hidden="true"
              style={{ background: option.swatch }}
            />
          )}
          {option.label}
        </button>
      ))}
    </div>
  )
}

export default Toggle
