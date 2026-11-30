import { hrefFor, NAV_ITEMS, type Route } from '../routing'

function Header({ route }: { route: Route }) {
  return (
    <header className="header">
      <div className="header-inner">
        <a className="brand" href={hrefFor('start')}>
          <svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true">
            <circle cx="14" cy="14" r="12.5" />
            <path d="M7.5 17.5 11.5 12l4 3.5 5-6" />
          </svg>
          Running Coach
        </a>
        <nav aria-label="Hauptnavigation">
          {NAV_ITEMS.map((item) => (
            <a
              key={item.route}
              href={hrefFor(item.route)}
              aria-current={item.route === route ? 'page' : undefined}
            >
              {item.label}
            </a>
          ))}
        </nav>
      </div>
    </header>
  )
}

export default Header
