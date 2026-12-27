import { lazy, Suspense, useCallback, useRef, useState } from 'react'
import type { Sample } from '../api/activities'
import { isMapAllowed, MAP_NOTE, setMapAllowed } from '../map'
import { metricRange, METRICS, type Metric } from '../metrics'
import { routePoints } from '../route'
import RouteTrace from './RouteTrace'
import Toggle from './Toggle'

// Die Karten-Bibliothek lädt erst, wenn jemand die Karte öffnet.
const RouteMap = lazy(() => import('./RouteMap'))

type Props = {
  samples: Sample[]
  /** Breite und Höhe der gezeichneten Strecke, die längere Seite ist 100. */
  size: [number, number]
  /** Färbt die Strecke wie das Diagramm. Ohne Werte bleibt sie kreideweiß. */
  metric: Metric | undefined
  /** Bis hierhin ist die Strecke kräftig, danach blass, dazu ein Punkt. */
  cursor: number | null
  /** Hervorgehobener Abschnitt, der Rest wird blass. */
  highlight: [number, number] | null
}

/**
 * Die Strecke eines Laufs: gezeichnet oder auf der echten Karte (US-19). Am Anfang steht immer
 * die Zeichnung, dann geht ohne einen Klick nichts an den Kartendienst.
 */
function RouteView({ samples, size, metric, cursor, highlight }: Props) {
  const [view, setView] = useState<'shape' | 'ask' | 'map'>('shape')
  const [hasFailed, setHasFailed] = useState(false)
  const fail = useCallback(() => {
    setView('shape')
    setHasFailed(true)
  }, [])

  const box = useRef<HTMLElement>(null)
  /** Beantwortet die Frage. Ihre Knöpfe verschwinden, der Fokus geht zurück auf "Karte". */
  function answer(isAllowed: boolean) {
    if (isAllowed) setMapAllowed(true)
    setView(isAllowed ? 'map' : 'shape')
    box.current?.querySelector<HTMLElement>('[aria-pressed="true"]')?.focus()
  }

  const range = metric ? metricRange(routePoints(samples), metric) : null
  const info = metric && METRICS[metric]
  const trace = { samples, metric, cursor, highlight }

  return (
    <figure ref={box} className="route-view">
      <Toggle
        label="Strecke"
        value={view === 'shape' ? 'shape' : 'map'}
        onChange={(value) => {
          setHasFailed(false)
          setView(value === 'shape' ? 'shape' : isMapAllowed() ? 'map' : 'ask')
        }}
        options={[
          { value: 'shape', label: 'Form' },
          { value: 'map', label: 'Karte' },
        ]}
      />
      {view === 'ask' && (
        <div className="route-ask">
          <p>
            Die Karte wird aus dem Internet geladen. {MAP_NOTE} Ausschalten kannst du sie jederzeit
            im Profil.
          </p>
          <div>
            <button type="button" className="button small" onClick={() => answer(true)}>
              Karte einschalten
            </button>
            <button type="button" className="button secondary small" onClick={() => answer(false)}>
              Abbrechen
            </button>
          </div>
        </div>
      )}
      {view === 'shape' && <RouteTrace {...trace} size={size} />}
      {view === 'map' && (
        <Suspense fallback={<div className="route-map" />}>
          <RouteMap {...trace} onFail={fail} />
        </Suspense>
      )}
      <p role="status" className="route-status">
        {hasFailed && 'Die Karte lässt sich gerade nicht laden.'}
      </p>
      {view !== 'ask' && (
        <figcaption>
          <span>
            <span className="route-key start" aria-hidden="true" /> Start
          </span>
          <span>
            <span className="route-key finish" aria-hidden="true" /> Ziel
          </span>
          {info && range && (
            <span className="route-scale">
              {info.format(info.inverted ? range[1] : range[0])}
              <span
                className="route-scale-bar"
                aria-hidden="true"
                style={{ background: `linear-gradient(90deg, ${info.scale.join(', ')})` }}
              />
              {info.format(info.inverted ? range[0] : range[1])} {info.unit}
            </span>
          )}
        </figcaption>
      )}
    </figure>
  )
}

export default RouteView
