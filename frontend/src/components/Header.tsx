import { hrefFor, NAV_ITEMS, START_ROUTE, type Route } from '../routing'

function Header({ route }: { route: Route }) {
  const current = (target: Route) => (target === route ? 'page' : undefined)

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
        <nav aria-label="Hauptnavigation">
          {NAV_ITEMS.map((item) => (
            <a key={item.route} href={hrefFor(item.route)} aria-current={current(item.route)}>
              {item.label}
            </a>
          ))}
        </nav>
        <div className="header-actions">
          <a className="header-action" href={hrefFor('import')} aria-current={current('import')}>
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <path d="M8 2v12M2 8h12" />
            </svg>
            Import
          </a>
          <a
            className="header-action round"
            href={hrefFor('profil')}
            aria-label="Profil"
            aria-current={current('profil')}
          >
            <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
              <circle cx="10" cy="6.5" r="3.5" />
              <path d="M3 17.5c1-4 4-5.5 7-5.5s6 1.5 7 5.5" />
            </svg>
          </a>
        </div>
      </div>
    </header>
  )
}

export default Header
