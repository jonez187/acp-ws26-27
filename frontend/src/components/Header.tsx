import { useEffect, useState } from 'react'
import { fetchGarmin, GARMIN_CHANGED } from '../api/garmin'
import { fetchProfile, PROFILE_SAVED } from '../api/profile'
import { fetchGarminRuns, useImport } from '../importStore'
import { useIndicator } from '../motion'
import { hrefFor, NAV_ITEMS, START_ROUTE, type Route } from '../routing'

const NAV_ICONS = {
  // Kalenderblatt mit dem heutigen Tag
  heute: 'M5 6.5A1.5 1.5 0 0 1 6.5 5h11A1.5 1.5 0 0 1 19 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 17.5ZM5 9.5h14M9 3v4M15 3v4M11 13.5h2v2h-2Z',
  // Liste
  aktivitaeten: 'M9 7h10M9 12h10M9 17h10M5 7h.01M5 12h.01M5 17h.01',
  // Säulen
  fortschritt: 'M5 19h14M7 19v-5M12 19V8M17 19v-9',
}

function Header({ route }: { route: Route }) {
  const current = (target: Route) => (target === route ? 'page' : undefined)
  const marker = useIndicator<HTMLElement>('a[aria-current="page"]', route)
  // Punkt am Profil, solange keins angelegt ist. Bei einem Fehler kein Punkt.
  const [needsProfile, setNeedsProfile] = useState(false)

  // Knopf zum Abrufen aus Garmin, nur wenn verbunden (US-20).
  const [garminConnected, setGarminConnected] = useState(false)
  const { running, items } = useImport()
  const fetching = running && items.some((item) => item.file === null && item.state !== 'done')

  useEffect(() => {
    const controller = new AbortController()
    const check = () =>
      fetchGarmin(controller.signal)
        .then((status) => setGarminConnected(status.connected))
        .catch(() => undefined)
    void check()
    window.addEventListener(GARMIN_CHANGED, check)
    return () => {
      controller.abort()
      window.removeEventListener(GARMIN_CHANGED, check)
    }
  }, [route])

  useEffect(() => {
    const controller = new AbortController()
    const check = () =>
      fetchProfile(controller.signal)
        .then((profile) => setNeedsProfile(profile === null))
        .catch(() => undefined)
    void check()
    window.addEventListener(PROFILE_SAVED, check)
    return () => {
      controller.abort()
      window.removeEventListener(PROFILE_SAVED, check)
    }
  }, [route])

  return (
    <header className="header">
      <div className="header-inner">
        <a className="brand" href={hrefFor(START_ROUTE)}>
          {/* Laufbahn von oben */}
          <svg viewBox="0 0 34 22" width="34" height="22" aria-hidden="true">
            <rect x="1.5" y="1.5" width="31" height="19" rx="9.5" className="track" />
            <rect x="7.5" y="7.5" width="19" height="7" rx="3.5" className="infield" />
          </svg>
          Running Coach
        </a>
        <nav ref={marker.ref} aria-label="Hauptnavigation">
          {/* Gleitet zum gewählten Reiter. */}
          <span
            className={`nav-marker${marker.isReady ? ' ready' : ''}`}
            style={marker.style}
            aria-hidden="true"
          />
          {NAV_ITEMS.map((item) => (
            <a key={item.route} href={hrefFor(item.route)} aria-current={current(item.route)}>
              {/* Nur auf dem Handy, wo die Reiter als Leiste unten stehen */}
              <svg className="nav-icon" viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
                <path d={NAV_ICONS[item.route]} />
              </svg>
              {item.label}
            </a>
          ))}
        </nav>
        <div className={`header-actions${garminConnected ? ' with-sync' : ''}`}>
          <a className="header-action" href={hrefFor('import')} aria-current={current('import')}>
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <path d="M8 10.5V2.5M4.75 5.75 8 2.5l3.25 3.25M2.5 10v2.5a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1V10" />
            </svg>
            <span className="header-action-label">Import</span>
          </a>
          {garminConnected && (
            <button
              type="button"
              className={`header-action round header-sync${fetching ? ' fetching' : ''}`}
              aria-label={
                fetching ? 'Läufe werden aus Garmin abgerufen' : 'Neue Läufe aus Garmin abrufen'
              }
              title="Neue Läufe aus Garmin abrufen"
              aria-disabled={running}
              onClick={() => {
                if (running) return
                // Den Fortschritt zeigt eine Meldung unten, man bleibt auf der Seite.
                void fetchGarminRuns()
              }}
            >
              <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
                <path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.7M20 4v4.7h-4.7M20 12a8 8 0 0 1-13.7 5.6L4 15.3M4 20v-4.7h4.7" />
              </svg>
            </button>
          )}
          <a
            className="header-action round"
            href={hrefFor('profil')}
            aria-label={needsProfile ? 'Profil, noch nicht angelegt' : 'Profil'}
            aria-current={current('profil')}
          >
            <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
              <circle cx="10" cy="6.5" r="3.5" />
              <path d="M3 17.5c1-4 4-5.5 7-5.5s6 1.5 7 5.5" />
            </svg>
            {needsProfile && <span className="header-dot" aria-hidden="true" />}
          </a>
        </div>
      </div>
    </header>
  )
}

export default Header
